#!/usr/bin/env python3
"""
Closure OS — data source for the ">_" Command Palette (Quickshell Launcher.qml, labwc/Wayland).
Categories:
  1. Applications (.desktop entries, read directly by Quickshell DesktopEntries)
  2. Desktop      (workspaces 0-4, lock screen, reload labwc, admin terminal)
  3. Settings     (7-tab Control Hub, Wi-Fi/BT/audio, tasks/services, SSD installer, modes, Proton update)
  4. Programs     (free-form `sh -c` command, including .exe through Proton binfmt)

This script is the ONLY source of the Desktop and Settings entries:
  --dump-json        -> {"prompt", "categories", "desktop": [{label, cmd}], "settings": [...]}
  --list-categories  -> summary used by tests
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from typing import Dict, List

DESKTOP_ENTRIES: Dict[str, List[str]] = {
    "Workspace 0 — Main Focus": ["closure-ws", "goto", "0"],
    "Workspace 1 — Browser (9 Chrome profiles)": ["closure-ws", "goto", "1"],
    "Workspace 2 — Coding (VS Code / Terminal)": ["closure-ws", "goto", "2"],
    "Workspace 3 — Proton / Gaming": ["closure-ws", "goto", "3"],
    "Workspace 4 — Monitoring / Server": ["closure-ws", "goto", "4"],
    "Open Admin Terminal (Alacritty — full access)": ["alacritty"],
    "Open System Monitor": ["python3", "/usr/lib/closure-os/ui/closure_sysmon.py"],
    "Lock Screen": ["swaylock", "-f", "-C", "/etc/closure-os/labwc/swaylock.conf"],
    "Reload labwc Configuration": ["labwc", "--reconfigure"],
    # the shell guard restarts Quickshell itself; the flag stops it from counting this as a crash
    "Restart Shell (Quickshell)": [
        "sh", "-c", 'touch "$XDG_RUNTIME_DIR/closure/shell-restart"; pkill -x qs',
    ],
}

SETTINGS_ENTRIES: Dict[str, List[str]] = {
    "Open Control Hub (7-tab Arch GUI)": ["python3", "/usr/lib/closure-os/compat/closure_app_hub.py"],
    "Wi-Fi, Bluetooth & Audio Settings": ["python3", "/usr/lib/closure-os/compat/closure_app_hub.py", "--tab", "connectivity"],
    "Task Manager & Systemd Service Manager": ["python3", "/usr/lib/closure-os/compat/closure_app_hub.py", "--tab", "tasks"],
    "Arch Applications & Packages (pacman GUI)": ["python3", "/usr/lib/closure-os/compat/closure_app_hub.py", "--tab", "packages"],
    "Install Closure OS to SSD (Graphical Installer)": ["closure-installer-gui"],
    "Work Mode: Productivity (TLP AC)": ["pkexec", "/usr/bin/tlp", "ac"],
    "Work Mode: Battery Saver (TLP BAT)": ["pkexec", "/usr/bin/tlp", "bat"],
    "Work Mode: Gaming Mode (Freeze Background)": ["python3", "/usr/lib/closure-os/compat/closure_app_hub.py", "--gaming-mode", "on"],
    "Switch to Headless Server Mode": ["pkexec", "/usr/local/bin/closure-mode", "server"],
    "Return to Workstation Desktop Mode": ["pkexec", "/usr/local/bin/closure-mode", "desktop"],
    "Check & Update Proton (independent of the OS)": ["pkexec", "/usr/local/bin/closure-proton-update", "update"],
    "Launch Browser Profile (9-profile Memory Saver)": ["python3", "/usr/lib/closure-os/ui/chrome_profile_manager.py", "--launch", "profile-1"],
}

CATEGORIES = ["Applications", "Desktop", "Settings", "Programs"]


# First matching word in the label picks the icon shown by the shell launcher.
ENTRY_ICONS = (
    ("Workspace", "apps"), ("Terminal", "terminal"), ("System Monitor", "shield"), ("Lock", "lock"),
    ("Reload", "restart"), ("Restart", "restart"), ("Wi-Fi", "wifi"), ("Task Manager", "apps"),
    ("Packages", "store"), ("Install", "store"), ("Battery", "brightness"), ("Productivity", "brightness"),
    ("Gaming", "gamepad"), ("Server", "shield"), ("Desktop Mode", "apps"), ("Proton", "gamepad"),
    ("Browser", "browser"), ("Control Hub", "settings"),
)


def icon_for(label: str) -> str:
    return next((icon for word, icon in ENTRY_ICONS if word in label), "apps")


def as_entries(mapping: Dict[str, List[str]]) -> List[Dict[str, object]]:
    return [{"label": label, "cmd": cmd, "icon": icon_for(label)} for label, cmd in mapping.items()]


def dump_json() -> str:
    return json.dumps(
        {
            "prompt": ">_",
            "categories": CATEGORIES,
            "desktop": as_entries(DESKTOP_ENTRIES),
            "settings": as_entries(SETTINGS_ENTRIES),
        },
        ensure_ascii=False,
    )


def run_selection(entries: Dict[str, List[str]], selection: str | None) -> int:
    """CLI mode: no argument -> print labels; with a label -> run its command."""
    if not selection:
        for label in entries:
            print(label)
        return 0
    cmd = entries.get(selection)
    if cmd:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 0
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS Command Palette data source")
    parser.add_argument("--mode", choices=("desktop", "settings"), default=None)
    parser.add_argument("--dump-json", action="store_true", help="Print category entries as JSON for Quickshell")
    parser.add_argument("--list-categories", action="store_true", help="Print categories as JSON for tests")
    parser.add_argument("--launch", action="store_true", help="Open the command palette in the running shell")
    parser.add_argument("selection", nargs="?", default=None)
    args = parser.parse_args()

    if args.dump_json:
        print(dump_json())
        return 0
    if args.list_categories:
        print(
            json.dumps(
                {
                    "prompt": ">_",
                    "categories": CATEGORIES,
                    "desktop_actions": list(DESKTOP_ENTRIES.keys()),
                    "settings_actions": list(SETTINGS_ENTRIES.keys()),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0
    if args.mode == "desktop":
        return run_selection(DESKTOP_ENTRIES, args.selection)
    if args.mode == "settings":
        return run_selection(SETTINGS_ENTRIES, args.selection)
    # default / --launch: toggle palet Quickshell
    return subprocess.call(["qs", "-c", "prts", "ipc", "call", "launcher", "toggle"])


if __name__ == "__main__":
    sys.exit(main())
