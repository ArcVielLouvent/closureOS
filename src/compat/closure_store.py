#!/usr/bin/env python3
"""
Closure OS app store: one catalogue over the Arch repositories, Flathub and curated Windows programs.

Nothing is hosted by Closure OS. Arch results come from the local package database, Flathub results from
its public API, and Windows programs from windows_recipes.json (downloaded from their publisher and run in
their own Proton prefix). No GTK here: the Control Hub draws what this module returns.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))
import closure_proton_runner as runner  # noqa: E402
from closure_install_any import _quote_exec, write_desktop_entry, slugify  # noqa: E402

FLATHUB_API = "https://flathub.org/api/v2"
FLATHUB_REPO = "https://dl.flathub.org/repo/flathub.flatpakrepo"
RECIPES_FILE = Path(__file__).resolve().parent / "windows_recipes.json"
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "closure"
FLATHUB_ID_RE = re.compile(r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+){2,}$")
RECIPE_ID_RE = re.compile(r"^[a-z0-9]+$")
USER_AGENT = "ClosureOS-AppStore/1.0"
POPULAR_TTL = 86400
INSTALLER_MAGIC = (b"MZ", b"\xd0\xcf\x11\xe0")  # .exe and .msi

Opener = Callable[..., Any]


class StoreApp(NamedTuple):
    source: str  # "arch", "flathub" or "windows"
    id: str
    name: str
    summary: str
    installed: bool = False
    meta: str = ""

    @property
    def platform(self) -> str:
        return "WINDOWS" if self.source == "windows" else "LINUX"


def _open(url: str, data: Optional[bytes] = None, timeout: float = 10) -> Any:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, application/octet-stream, */*"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    return urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=timeout)


# ------------------------------------------------------------------ Flathub
def flathub_apps(payload: Dict[str, Any], installed: Set[str]) -> List[StoreApp]:
    apps = []
    for hit in payload.get("hits", []) if isinstance(payload, dict) else []:
        app_id = str(hit.get("app_id") or "")
        arches = hit.get("arches")
        if not FLATHUB_ID_RE.match(app_id) or (arches and "x86_64" not in arches):
            continue
        apps.append(StoreApp("flathub", app_id, str(hit.get("name") or app_id), str(hit.get("summary") or ""),
                             app_id in installed, "Flathub"))
    return apps


def flathub_search(query: str, installed: Set[str], opener: Opener = _open) -> List[StoreApp]:
    body = json.dumps({"query": query, "hits_per_page": 30, "page": 1, "filters": []}).encode("utf-8")
    with opener(f"{FLATHUB_API}/search", data=body, timeout=10) as reply:
        return flathub_apps(json.load(reply), installed)


def flathub_popular(installed: Set[str], opener: Opener = _open) -> List[StoreApp]:
    """The front page of the store, kept for a day so opening the Hub does not wait for the network."""
    cache = CACHE_DIR / "flathub-popular.json"
    try:
        if time.time() - cache.stat().st_mtime < POPULAR_TTL:
            return flathub_apps(json.loads(cache.read_text(encoding="utf-8")), installed)
    except (OSError, ValueError):
        pass
    try:
        with opener(f"{FLATHUB_API}/collection/popular?page=1&per_page=30", timeout=8) as reply:
            payload = json.load(reply)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(payload), encoding="utf-8")
    except (OSError, ValueError):
        try:  # offline: yesterday's list is better than none
            payload = json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise OSError("Flathub is not reachable (offline?)") from None
    return flathub_apps(payload, installed)


def flatpak_installed() -> Set[str]:
    if not shutil.which("flatpak"):
        return set()
    try:
        out = subprocess.run(["flatpak", "list", "--app", "--columns=application"],
                             capture_output=True, text=True, timeout=20, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return {line.strip() for line in out.splitlines() if FLATHUB_ID_RE.match(line.strip())}


def flatpak_commands(action: str, app_id: str) -> List[List[str]]:
    """Per-user, so no password is needed; the remote is added the first time."""
    if not FLATHUB_ID_RE.match(app_id):
        raise ValueError(f"not a Flathub application id: {app_id}")
    if action == "remove":
        return [["flatpak", "uninstall", "--user", "-y", "--noninteractive", app_id]]
    return [["flatpak", "remote-add", "--user", "--if-not-exists", "flathub", FLATHUB_REPO],
            ["flatpak", "install", "--user", "-y", "--noninteractive", "flathub", app_id]]


# ------------------------------------------------------------------ Windows programs
def load_recipes(path: Path = RECIPES_FILE) -> List[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in data.get("recipes", [])
            if RECIPE_ID_RE.match(str(r.get("id", ""))) and r.get("name") and r.get("url") and r.get("launch")]


def recipe_by_id(recipe_id: str) -> Dict[str, Any]:
    for recipe in load_recipes():
        if recipe["id"] == recipe_id:
            return recipe
    raise KeyError(f"unknown Windows program: {recipe_id}")


def recipe_prefix(recipe: Dict[str, Any]) -> str:
    return f"win-{recipe['id']}"


def launch_path(recipe: Dict[str, Any]) -> Optional[Path]:
    drive = runner.PREFIX_ROOT / recipe_prefix(recipe) / "pfx" / "drive_c"
    for pattern in recipe["launch"]:
        for match in sorted(drive.glob(pattern)):
            if match.is_file():
                return match
    return None


def windows_apps(recipes: Optional[List[Dict[str, Any]]] = None) -> List[StoreApp]:
    return [StoreApp("windows", r["id"], r["name"], r.get("summary", ""), launch_path(r) is not None,
                     "runs with Proton")
            for r in (load_recipes() if recipes is None else recipes)]


def resolve_url(recipe: Dict[str, Any], opener: Opener = _open) -> str:
    """The newest GitHub release when the recipe names one, else the pinned address."""
    if recipe.get("github") and recipe.get("asset"):
        try:
            with opener(f"https://api.github.com/repos/{recipe['github']}/releases/latest", timeout=10) as reply:
                assets = json.load(reply).get("assets", [])
            for asset in assets:
                url = str(asset.get("browser_download_url", ""))
                if re.search(recipe["asset"], str(asset.get("name", ""))) and url.startswith("https://"):
                    return url
        except (OSError, ValueError):
            pass
    return recipe["url"]


def download(url: str, dest: Path, log: Callable[[str], None] = lambda _m: None, opener: Opener = _open) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    try:
        with opener(url, timeout=60) as reply, part.open("wb") as out:
            total = 0
            shown = 0
            while True:
                chunk = reply.read(1 << 16)
                if not chunk:
                    break
                out.write(chunk)
                total += len(chunk)
                if total - shown >= 20 << 20:
                    shown = total
                    log(f"  {total >> 20} MB downloaded")
        with part.open("rb") as check:
            head = check.read(4)
        if not head.startswith(INSTALLER_MAGIC):
            raise ValueError("the publisher did not send an installer (the address may have changed)")
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)
    return dest


def _entry_name(recipe: Dict[str, Any]) -> str:
    return f"{recipe['name']} (Windows)"  # never confused with a native Linux package of the same program


def _entry_path(recipe: Dict[str, Any], home: Path) -> Path:
    return home / ".local" / "share" / "applications" / f"closure-{slugify(_entry_name(recipe))}.desktop"


def install_windows(recipe_id: str, home: Optional[Path] = None, run: Callable[..., int] = runner.run_windows_app,
                    opener: Opener = _open, wait: float = 30, log: Callable[[str], None] = print) -> int:
    recipe = recipe_by_id(recipe_id)
    home = home or Path.home()
    prefix = recipe_prefix(recipe)
    url = resolve_url(recipe, opener=opener)
    name = recipe.get("filename") or url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
    if not name.lower().endswith((".exe", ".msi")):
        name = f"{recipe_id}-setup.exe"
    log(f"Downloading {recipe['name']} from {url}")
    try:
        installer = download(url, CACHE_DIR / "installers" / recipe_id / name, log, opener=opener)
    except (OSError, ValueError) as exc:
        log(f"Download failed: {exc}")
        return 1
    log("Preparing the Windows environment (the first time can take several minutes) and starting the installer.")
    log("Follow the installer window, keep the suggested folder.")
    rc = run(prefix, str(installer), [], verbs=recipe.get("verbs", []))
    deadline = time.monotonic() + wait  # some installers hand over to a second process and exit early
    target = launch_path(recipe)
    while target is None and time.monotonic() < deadline:
        time.sleep(2)
        target = launch_path(recipe)
    if target is None:
        log(f"{recipe['name']} is not installed (the installer ended with code {rc}).")
        return rc or 1
    entry = _entry_path(recipe, home)
    write_desktop_entry(_entry_name(recipe), f"closure-proton --prefix {prefix} {_quote_exec(str(target))}",
                        home, "Windows application (Proton)")
    installer.unlink(missing_ok=True)
    log(f"{recipe['name']} is installed and listed in the app launcher ({entry.name}).")
    return 0


def remove_windows(recipe_id: str, home: Optional[Path] = None, log: Callable[[str], None] = print) -> int:
    recipe = recipe_by_id(recipe_id)  # only a known id ever reaches rmtree
    home = home or Path.home()
    folder = runner.PREFIX_ROOT / recipe_prefix(recipe)
    if folder.is_dir() and not folder.is_symlink():
        if shutil.which("wineserver"):  # programs of this prefix still running would write into a deleted folder
            subprocess.run(["wineserver", "-k", "-w"], env=dict(os.environ, WINEPREFIX=str(folder / "pfx")),
                           check=False, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        shutil.rmtree(folder)
    _entry_path(recipe, home).unlink(missing_ok=True)
    log(f"{recipe['name']} and its Windows prefix were removed.")
    return 0


# ------------------------------------------------------------------ merged list
def rank(apps: List[StoreApp], query: str) -> List[StoreApp]:
    """Exact name first, then names that start with or contain the words; source order breaks ties."""
    q = query.strip().lower()
    if not q:
        return list(apps)

    def score(app: StoreApp) -> int:
        name = app.name.lower()
        if name == q:
            return 0
        if name.startswith(q):
            return 1
        return 2 if q in name else 3

    return sorted(apps, key=score)


def matches(app: StoreApp, query: str) -> bool:
    text = f"{app.name} {app.summary} {app.id}".lower()
    return all(word in text for word in query.lower().split())


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS app store helper")
    parser.add_argument("action", choices=("list", "install", "remove"))
    parser.add_argument("id", nargs="?", help="Windows program id (see 'list')")
    opts = parser.parse_args()
    if opts.action == "list":
        print(json.dumps([app._asdict() for app in windows_apps()], indent=2))
        return 0
    if not opts.id:
        parser.error("give the id of a Windows program")
    try:
        return install_windows(opts.id) if opts.action == "install" else remove_windows(opts.id)
    except KeyError as exc:
        print(exc.args[0], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
