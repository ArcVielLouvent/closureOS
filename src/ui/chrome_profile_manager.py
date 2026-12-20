#!/usr/bin/env python3
"""
Closure OS — Multi-Profile Browser Manager (Optimized for 9 Chrome/Chromium Profiles on 8GB RAM)
Launches isolated browser profiles inside `closure-apps.slice` with Memory Saver flags
and reports per-profile RAM usage for the Closure Control Hub.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

PROFILE_BASE = Path.home() / ".config" / "closure-browser-profiles"
DEFAULT_PROFILES = [f"profile-{i}" for i in range(1, 10)]


def find_browser() -> str | None:
    for cand in ("chromium", "google-chrome", "google-chrome-stable", "firefox", "firefox-esr"):
        path = shutil.which(cand)
        if path:
            return path
    return None


def launch_profile(profile_name: str, url: str = "") -> int:
    browser = find_browser()
    if not browser:
        print("No supported browser installed.", file=sys.stderr)
        return 127

    pdir = PROFILE_BASE / profile_name
    pdir.mkdir(parents=True, exist_ok=True)
    bname = Path(browser).name

    if "firefox" in bname:
        cmd = [browser, "--no-remote", "--profile", str(pdir)]
    else:
        cmd = [
            browser,
            f"--user-data-dir={pdir}",
            "--enable-features=HighEfficiencyModeAvailable,BatterySaverModeAvailable",
            "--disable-background-mode",
            "--process-per-site",
        ]
    if url:
        cmd.append(url)

    if shutil.which("systemd-run") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        cmd = ["systemd-run", "--user", "--scope", "--slice=closure-apps.slice", "--", *cmd]

    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


def inspect_profile_usage() -> Dict[str, Any]:
    """Reads live RAM usage grouped by browser profile / IDE / Proton."""
    groups: Dict[str, float] = {
        "Browser (Chrome/Chromium/Firefox)": 0.0,
        "VS Code / IDE": 0.0,
        "Proton / Windows Apps": 0.0,
        "Cardinal SAO & Closure UI": 0.0,
    }
    try:
        out = subprocess.check_output(["ps", "-eo", "comm,rss,args", "--no-headers"], text=True, timeout=3)
        for line in out.splitlines():
            parts = line.split(None, 2)
            if len(parts) < 3:
                continue
            comm, rss_kb, cmdline = parts[0].lower(), int(parts[1]), parts[2].lower()
            mb = rss_kb / 1024.0
            if any(k in comm or k in cmdline for k in ("chrome", "chromium", "firefox")):
                groups["Browser (Chrome/Chromium/Firefox)"] += mb
            elif any(k in comm or k in cmdline for k in ("code", "codium", "alacritty")):
                groups["VS Code / IDE"] += mb
            elif any(k in comm or k in cmdline for k in ("proton", "wine", "wineserver", "dxvk", "vkd3d")):
                groups["Proton / Windows Apps"] += mb
            elif any(k in cmdline for k in ("cardinal", "closure_", "closure-agentd")):
                groups["Cardinal SAO & Closure UI"] += mb
    except Exception:
        pass

    return {
        "browser_binary": find_browser(),
        "policy_chromium_exists": Path("/etc/chromium/policies/managed/closure-memory-saver.json").exists(),
        "policy_chrome_exists": Path("/etc/opt/chrome/policies/managed/closure-memory-saver.json").exists(),
        "managed_profiles": DEFAULT_PROFILES,
        "group_ram_mb": {k: round(v, 1) for k, v in groups.items()},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS 9-Profile Browser Memory Saver Manager")
    parser.add_argument("--launch", metavar="PROFILE", help="Launch named browser profile (e.g. profile-1)")
    parser.add_argument("--url", default="")
    parser.add_argument("--stats", action="store_true", help="Print per-group RAM breakdown as JSON")
    args = parser.parse_args()

    if args.stats:
        print(json.dumps(inspect_profile_usage(), indent=2))
        return 0
    if args.launch:
        return launch_profile(args.launch, args.url)
    print(json.dumps(inspect_profile_usage(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
