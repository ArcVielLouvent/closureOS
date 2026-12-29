#!/usr/bin/env python3
"""
Closure OS — update an installed system without reinstalling it.

    sudo closure-update            fetch the tested release and upgrade (kernel included)
    sudo closure-update --check    only list what would change

1. Downloads the Closure OS package repository (GitHub release "repo") and verifies each package
   against the checksums in its database.
2. `pacman -Syu`: the closure-os-mirrorlist package moves the Arch snapshot date forward only after
   CI has booted and tested that date, so Arch packages and kernels never jump ahead of testing.
snap-pac snapshots the system before and after; a bad update is undone from the boot menu or
with `closure-rollback`.

A private repository needs a read-only token in /etc/closure-os/update-token (mode 600).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable, Dict, List

GITHUB_REPO = "ArcVielLouvent/closureOS"
RELEASE_TAG = "repo"
CACHE = Path("/var/cache/closure-os/repo")
TOKEN_FILE = Path("/etc/closure-os/update-token")
VERSION_FILE = Path("/usr/lib/closure-os/VERSION")
Fetch = Callable[[str, Path], None]


class UpdateError(Exception):
    pass


class _NoAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """GitHub redirects asset downloads to a storage host that must not receive the token."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.remove_header("Authorization")
        return new


def _download(url: str, target: Path, headers: Dict[str, str] | None = None) -> None:
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.build_opener(_NoAuthOnRedirect).open(request, timeout=120) as res, target.open("wb") as out:
        shutil.copyfileobj(res, out)


def make_fetcher(token: str) -> Fetch:
    if not token:
        base = f"https://github.com/{GITHUB_REPO}/releases/download/{RELEASE_TAG}"
        return lambda name, target: _download(f"{base}/{name}", target)
    auth = {"Authorization": f"Bearer {token}", "User-Agent": "closure-update"}
    with tempfile.NamedTemporaryFile() as listing:
        _download(f"https://api.github.com/repos/{GITHUB_REPO}/releases/tags/{RELEASE_TAG}", Path(listing.name), auth)
        assets = {a["name"]: a["url"] for a in json.loads(Path(listing.name).read_text())["assets"]}

    def fetch(name: str, target: Path) -> None:
        if name not in assets:
            raise UpdateError(f"release has no file {name}")
        _download(assets[name], target, {**auth, "Accept": "application/octet-stream"})

    return fetch


def installed_version(path: Path = VERSION_FILE) -> str:
    try:
        return path.read_text().strip() or "unknown"
    except OSError:
        return "unknown"  # installations from before releases were numbered


def parse_db(db: Path) -> List[Dict[str, str]]:
    """File name and SHA-256 of every package listed in a pacman database."""
    packages = []
    with tarfile.open(db) as tar:
        for member in tar.getmembers():
            if not member.name.endswith("/desc"):
                continue
            lines = tar.extractfile(member).read().decode().splitlines()  # type: ignore[union-attr]
            fields = {lines[i].strip("%"): lines[i + 1] for i in range(len(lines) - 1) if lines[i].startswith("%")}
            name = fields.get("FILENAME", "")
            if name != os.path.basename(name) or not name.endswith(".pkg.tar.zst") or "SHA256SUM" not in fields:
                raise UpdateError("repository database is not trustworthy")
            packages.append({"file": name, "sha256": fields["SHA256SUM"]})
    if not packages:
        raise UpdateError("repository database lists no packages")
    return packages


def refresh_repo(fetch: Fetch, cache: Path = CACHE) -> int:
    """Downloads into a staging directory and swaps it in only when everything verified."""
    cache.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".repo-", dir=cache.parent))
    try:
        fetch("closure-os.db", staging / "closure-os.db")
        packages = parse_db(staging / "closure-os.db")
        for pkg in packages:
            old = cache / pkg["file"]
            target = staging / pkg["file"]
            if old.is_file() and hashlib.sha256(old.read_bytes()).hexdigest() == pkg["sha256"]:
                shutil.copy2(old, target)
            else:
                fetch(pkg["file"], target)
            if hashlib.sha256(target.read_bytes()).hexdigest() != pkg["sha256"]:
                raise UpdateError(f"checksum mismatch: {pkg['file']}")
        staging.chmod(0o755)
        previous = cache.with_name(cache.name + ".old")
        shutil.rmtree(previous, ignore_errors=True)
        if cache.exists():
            cache.rename(previous)
        staging.rename(cache)
        shutil.rmtree(previous, ignore_errors=True)
        return len(packages)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Update Closure OS in place")
    ap.add_argument("--check", action="store_true", help="only list available updates")
    args = ap.parse_args()
    if os.geteuid() != 0:
        print("Run with sudo: sudo closure-update", file=sys.stderr)
        return 1
    try:
        token = TOKEN_FILE.read_text().strip() if TOKEN_FILE.is_file() else ""
        print(f"Closure repository: {refresh_repo(make_fetcher(token))} packages verified")
    except (OSError, UpdateError, KeyError, ValueError, tarfile.TarError) as exc:
        print(f"Could not reach the Closure OS release ({exc}).\nThe tested Arch snapshot stays where it is; "
              "nothing is pulled ahead of testing.", file=sys.stderr)
    if args.check:
        subprocess.run(["pacman", "-Sy"], check=False)
        return 0 if subprocess.run(["pacman", "-Qu"], check=False).returncode in (0, 1) else 1
    before = installed_version()
    code = subprocess.run(["pacman", "-Syu"], check=False).returncode
    after = installed_version()
    if after != before:
        print(f"Closure OS updated: {before} -> {after}. Restart to use it.")
    else:
        print(f"Closure OS {after} is installed.")
    return code


if __name__ == "__main__":
    sys.exit(main())
