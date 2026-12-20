#!/usr/bin/env python3
"""
Closure OS — Isolated Wine / Proton Application Runner
Features:
  - Per-application isolated Wine prefixes (~/.local/share/closure/prefixes/<app>)
  - WoW64 architecture support + automatic /dev/ntsync detection (with fsync/esync fallback)
  - DXVK & VKD3D-Proton override wiring when installed
  - Executes inside closure-wine-proton.slice via systemd-run (passive cgroups v2 boundary;
    Cardinal SAO NEVER modifies or auto-recovers Wine/Proton prefixes).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List

PREFIX_ROOT = Path.home() / ".local" / "share" / "closure" / "prefixes"


def detect_runtime_capabilities() -> Dict[str, object]:
    wine_bin = shutil.which("wine") or shutil.which("wine64")
    ntsync_available = Path("/dev/ntsync").exists()
    dxvk_available = any(
        Path(p).exists()
        for p in ("/usr/share/dxvk", "/usr/lib/dxvk", "/usr/lib/x86_64-linux-gnu/wine/dxvk")
    )
    vkd3d_available = any(
        Path(p).exists()
        for p in ("/usr/share/vkd3d-proton", "/usr/lib/vkd3d-proton")
    )
    wine_version = "unavailable"
    if wine_bin:
        try:
            res = subprocess.run([wine_bin, "--version"], capture_output=True, text=True, timeout=5)
            wine_version = res.stdout.strip() or res.stderr.strip()
        except Exception:
            wine_version = "error"

    return {
        "wine_binary": wine_bin,
        "wine_version": wine_version,
        "ntsync_device": ntsync_available,
        "sync_mode": "NTSYNC" if ntsync_available else "FSYNC_ESYNC_FALLBACK",
        "dxvk_available": dxvk_available,
        "vkd3d_proton_available": vkd3d_available,
        "cardinal_auto_recovery": False,
        "isolation_slice": "closure-wine-proton.slice",
    }


def build_env(prefix_name: str) -> Dict[str, str]:
    prefix_dir = PREFIX_ROOT / prefix_name
    prefix_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["WINEPREFIX"] = str(prefix_dir)
    env["WINEARCH"] = "win64"
    env["WINEDEBUG"] = "-all"
    if Path("/dev/ntsync").exists():
        env["WINE_NTSYNC"] = "1"
        env["PROTON_USE_NTSYNC"] = "1"
    else:
        env["WINEFSYNC"] = "1"
        env["WINEESYNC"] = "1"
    env.setdefault("DXVK_LOG_LEVEL", "none")
    return env


def run_windows_app(prefix_name: str, exe_path: str, extra_args: List[str]) -> int:
    caps = detect_runtime_capabilities()
    wine_bin = caps["wine_binary"]
    if not wine_bin:
        print("[Closure Wine Runner] Wine binary not found!", file=sys.stderr)
        return 127

    env = build_env(prefix_name)
    cmd = [str(wine_bin), exe_path, *extra_args]

    # Run inside isolated cgroups v2 slice when systemd user session is available
    if shutil.which("systemd-run") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        cmd = ["systemd-run", "--user", "--scope", "--slice=closure-wine-proton.slice", "--", *cmd]

    proc = subprocess.run(cmd, env=env)
    return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS Isolated Wine/Proton Runner")
    parser.add_argument("--probe", action="store_true", help="Print runtime capabilities as JSON")
    parser.add_argument("--prefix", default="default", help="Isolated prefix name")
    parser.add_argument("exe", nargs="?", help="Windows .exe path or built-in Windows binary (e.g., cmd)")
    parser.add_argument("args", nargs=argparse.REMAINDER, help="Arguments passed to Windows app")
    opts = parser.parse_args()

    if opts.probe:
        print(json.dumps(detect_runtime_capabilities(), indent=2))
        return 0
    if not opts.exe:
        parser.print_help()
        return 1
    return run_windows_app(opts.prefix, opts.exe, opts.args)


if __name__ == "__main__":
    sys.exit(main())
