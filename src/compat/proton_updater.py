#!/usr/bin/env python3
"""
Closure OS — Independent & Decoupled Proton Runtime Updater (`closure-proton-update`)

Architecture:
  - Proton is built directly into Closure OS as an integrated OS subsystem (binfmt_misc + MIME +
    per-app isolated prefixes), NOT a separate user-installed app.
  - HOWEVER, Proton runtime binaries live in a dedicated decoupled state tree:
        /var/lib/closure-os/proton/
          ├── runtimes/
          │     ├── builtin-wow64/          (immutable OS fallback shipped with the OS image)
          │     ├── GE-Proton10-x/          (independently updated Proton runtime slots)
          │     └── ...
          ├── active -> runtimes/<version>  (atomic symlink switched without touching OS packages)
          ├── previous -> runtimes/<prev>   (instant rollback pointer)
          └── state.json                    (channel, active version, last check timestamp)
  - Updating Proton NEVER modifies Arch/pacman OS packages, and updating the OS (`pacman -Syu`)
    NEVER overwrites the user's decoupled Proton runtime slot.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

PROTON_STATE_ROOT = Path(os.environ.get("CLOSURE_PROTON_STATE_ROOT", "/var/lib/closure-os/proton"))
RUNTIMES_DIR = PROTON_STATE_ROOT / "runtimes"
ACTIVE_LINK = PROTON_STATE_ROOT / "active"
PREVIOUS_LINK = PROTON_STATE_ROOT / "previous"
STATE_FILE = PROTON_STATE_ROOT / "state.json"
BUILTIN_DIR = Path(os.environ.get("CLOSURE_PROTON_BUILTIN_DIR", "/usr/lib/closure-os/proton/builtin"))

DEFAULT_RELEASE_API = os.environ.get(
    "CLOSURE_PROTON_RELEASE_API",
    "https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases/latest",
)


def _read_state() -> Dict[str, Any]:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "decoupled_from_os_updates": True,
        "channel": "ge-proton-stable",
        "active_version": "builtin",
        "previous_version": None,
        "last_checked_at": None,
        "last_updated_at": None,
    }


def _write_state(data: Dict[str, Any]) -> None:
    PROTON_STATE_ROOT.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def list_installed_runtimes() -> List[Dict[str, Any]]:
    runtimes: List[Dict[str, Any]] = []
    active_resolved = ACTIVE_LINK.resolve() if ACTIVE_LINK.exists() else None

    if RUNTIMES_DIR.exists():
        for entry in sorted(RUNTIMES_DIR.iterdir()):
            if entry.is_dir():
                proton_bin = entry / "proton"
                runtimes.append(
                    {
                        "name": entry.name,
                        "path": str(entry),
                        "has_proton_binary": proton_bin.is_file(),
                        "active": active_resolved == entry.resolve(),
                    }
                )

    if BUILTIN_DIR.exists():
        runtimes.append(
            {
                "name": "builtin",
                "path": str(BUILTIN_DIR),
                "has_proton_binary": (BUILTIN_DIR / "proton").is_file(),
                "active": active_resolved == BUILTIN_DIR.resolve(),
            }
        )
    return runtimes


def get_status() -> Dict[str, Any]:
    state = _read_state()
    active_target = str(ACTIVE_LINK.resolve()) if ACTIVE_LINK.exists() else None
    prev_target = str(PREVIOUS_LINK.resolve()) if PREVIOUS_LINK.exists() else None
    return {
        "ok": True,
        "integrated_os_subsystem": True,
        "decoupled_from_os_updates": True,
        "binfmt_registered": Path("/proc/sys/fs/binfmt_misc/closure-proton-pe").exists()
        or Path("/etc/binfmt.d/closure-proton.conf").exists(),
        "state_root": str(PROTON_STATE_ROOT),
        "active_symlink": str(ACTIVE_LINK),
        "active_target": active_target,
        "previous_target": prev_target,
        "installed_runtimes": list_installed_runtimes(),
        **state,
    }


def fetch_latest_release_info(api_url: str = DEFAULT_RELEASE_API, timeout: int = 15) -> Dict[str, Any]:
    req = urllib.request.Request(api_url, headers={"User-Agent": "ClosureOS-ProtonUpdater/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        rel = json.loads(resp.read().decode("utf-8"))

    tag = str(rel.get("tag_name", "unknown"))
    tar_url: Optional[str] = None
    sha_url: Optional[str] = None
    for asset in rel.get("assets", []):
        name = str(asset.get("name", ""))
        url = str(asset.get("browser_download_url", ""))
        if name.endswith(".tar.gz"):
            tar_url = url
        elif name.endswith(".sha512sum") or name.endswith(".sha256sum"):
            sha_url = url

    state = _read_state()
    state["last_checked_at"] = round(time.time(), 2)
    try:
        _write_state(state)
    except OSError:
        pass

    return {
        "ok": bool(tar_url),
        "latest_version": tag,
        "current_version": state.get("active_version"),
        "update_available": tag != state.get("active_version"),
        "tarball_url": tar_url,
        "checksum_url": sha_url,
    }


def _atomic_symlink(link_path: Path, target: Path) -> None:
    link_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_link = link_path.with_name(f".{link_path.name}.tmp.{os.getpid()}")
    if tmp_link.exists() or tmp_link.is_symlink():
        tmp_link.unlink()
    tmp_link.symlink_to(target)
    os.replace(tmp_link, link_path)


def switch_runtime(version_name: str) -> Dict[str, Any]:
    if version_name == "builtin":
        target = BUILTIN_DIR
    else:
        target = RUNTIMES_DIR / version_name

    if not target.exists():
        return {"ok": False, "error": f"Proton runtime slot '{version_name}' not found at {target}"}

    prev_resolved = ACTIVE_LINK.resolve() if ACTIVE_LINK.exists() else None
    if prev_resolved and prev_resolved != target.resolve():
        _atomic_symlink(PREVIOUS_LINK, prev_resolved)

    _atomic_symlink(ACTIVE_LINK, target)
    state = _read_state()
    state["previous_version"] = state.get("active_version")
    state["active_version"] = version_name
    state["last_updated_at"] = round(time.time(), 2)
    _write_state(state)
    return {"ok": True, "active_version": version_name, "active_target": str(target)}


def rollback_runtime() -> Dict[str, Any]:
    if not PREVIOUS_LINK.exists():
        return {"ok": False, "error": "No previous Proton runtime slot recorded for rollback."}
    prev_target = PREVIOUS_LINK.resolve()
    if not prev_target.exists():
        return {"ok": False, "error": f"Previous Proton runtime target missing: {prev_target}"}
    return switch_runtime("builtin" if prev_target == BUILTIN_DIR.resolve() else prev_target.name)


def install_from_tarball(tarball_path: Path, expected_sha512: Optional[str] = None) -> Dict[str, Any]:
    if not tarball_path.exists():
        return {"ok": False, "error": f"Tarball not found: {tarball_path}"}

    if expected_sha512:
        h = hashlib.sha512()
        with tarball_path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        actual = h.hexdigest().lower()
        if actual != expected_sha512.strip().lower():
            return {"ok": False, "error": f"SHA-512 mismatch: expected {expected_sha512}, got {actual}"}

    RUNTIMES_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(PROTON_STATE_ROOT)) as stage:
        stage_dir = Path(stage)
        with tarfile.open(tarball_path, "r:*") as tf:
            tf.extractall(stage_dir)

        extracted_dirs = [p for p in stage_dir.iterdir() if p.is_dir()]
        if not extracted_dirs:
            return {"ok": False, "error": "Proton archive did not contain a top-level runtime directory."}

        src_dir = extracted_dirs[0]
        dest_dir = RUNTIMES_DIR / src_dir.name
        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        shutil.move(str(src_dir), str(dest_dir))

    return switch_runtime(dest_dir.name)


def perform_online_update(api_url: str = DEFAULT_RELEASE_API, dry_run: bool = False) -> Dict[str, Any]:
    info = fetch_latest_release_info(api_url=api_url)
    if not info.get("ok"):
        return {"ok": False, "error": "Could not resolve Proton release asset URL.", "info": info}
    if not info.get("update_available"):
        return {"ok": True, "updated": False, "message": "Proton runtime is already up to date.", **info}
    if dry_run:
        return {"ok": True, "dry_run": True, "planned_update": info}

    tar_url = str(info["tarball_url"])
    expected_sha512: Optional[str] = None
    if info.get("checksum_url"):
        try:
            req = urllib.request.Request(str(info["checksum_url"]), headers={"User-Agent": "ClosureOS-ProtonUpdater/2.0"})
            with urllib.request.urlopen(req, timeout=15) as r:
                txt = r.read().decode("utf-8", errors="ignore").strip()
                if txt:
                    expected_sha512 = txt.split()[0]
        except Exception:
            expected_sha512 = None

    with tempfile.TemporaryDirectory() as td:
        archive = Path(td) / Path(tar_url).name
        req = urllib.request.Request(tar_url, headers={"User-Agent": "ClosureOS-ProtonUpdater/2.0"})
        with urllib.request.urlopen(req, timeout=300) as r, archive.open("wb") as out:
            shutil.copyfileobj(r, out)
        res = install_from_tarball(archive, expected_sha512=expected_sha512)
        return {"updated": bool(res.get("ok")), **res}


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS Independent Proton Runtime Updater (Decoupled from OS Updates)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("list")
    sub.add_parser("check")
    p_upd = sub.add_parser("update")
    p_upd.add_argument("--dry-run", action="store_true")
    p_sw = sub.add_parser("switch")
    p_sw.add_argument("version")
    sub.add_parser("rollback")
    p_inst = sub.add_parser("install-tarball")
    p_inst.add_argument("tarball")
    p_inst.add_argument("--sha512", default=None)

    args = parser.parse_args()
    if args.cmd == "status":
        out = get_status()
    elif args.cmd == "list":
        out = {"ok": True, "installed_runtimes": list_installed_runtimes()}
    elif args.cmd == "check":
        try:
            out = fetch_latest_release_info()
        except Exception as exc:
            out = {"ok": False, "error": str(exc)}
    elif args.cmd == "update":
        try:
            out = perform_online_update(dry_run=args.dry_run)
        except Exception as exc:
            out = {"ok": False, "error": str(exc)}
    elif args.cmd == "switch":
        out = switch_runtime(args.version)
    elif args.cmd == "rollback":
        out = rollback_runtime()
    elif args.cmd == "install-tarball":
        out = install_from_tarball(Path(args.tarball), expected_sha512=args.sha512)
    else:
        out = {"ok": False, "error": "Unknown subcommand"}

    print(json.dumps(out, indent=2))
    return 0 if out.get("ok", False) else 1


if __name__ == "__main__":
    sys.exit(main())
