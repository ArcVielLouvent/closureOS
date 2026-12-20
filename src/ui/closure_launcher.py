#!/usr/bin/env python3
"""
Closure OS — 4-Category Command Palette Helper (>_) for Rofi (Arch Linux Minimal)
Categories:
  1. Aplikasi   (Rofi drun)
  2. Desktop    (Workspaces 0-4, Companion, Lock Screen, Reload i3, Admin Terminal)
  3. Pengaturan (7-Tab Control Hub, Wi-Fi/BT/Audio, Task/Service, SSD Installer GUI, Modes, Proton Update)
  4. Program    (Rofi run + direct Proton .exe commands)
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from typing import Dict, List

DESKTOP_ENTRIES: Dict[str, List[str]] = {
    "Workspace 0 — Fokus Utama": ["i3-msg", "workspace", "0"],
    "Workspace 1 — Browser (9 Profil Chrome)": ["i3-msg", "workspace", "1"],
    "Workspace 2 — Coding (VS Code / Terminal)": ["i3-msg", "workspace", "2"],
    "Workspace 3 — Proton / Gaming": ["i3-msg", "workspace", "3"],
    "Workspace 4 — Monitoring / Server": ["i3-msg", "workspace", "4"],
    "Buka Admin Terminal (Alacritty — Akses Penuh)": ["alacritty"],
    "Buka Closure & Oktordus Companion": ["python3", "/usr/lib/closure-os/ui/closure_companion.py"],
    "Buka System Monitor": ["python3", "/usr/lib/closure-os/ui/closure_sysmon.py"],
    "Kunci Layar (Stage 7 Authentication)": ["python3", "/usr/lib/closure-os/auth/closure_greeter.py", "--lock"],
    "Muat Ulang Layout i3": ["i3-msg", "reload"],
}

PENGATURAN_ENTRIES: Dict[str, List[str]] = {
    "Buka Control Hub Utama (7-Tab Arch GUI)": ["python3", "/usr/lib/closure-os/compat/closure_app_hub.py"],
    "Pengaturan Wi-Fi, Bluetooth & Audio": ["python3", "/usr/lib/closure-os/compat/closure_app_hub.py", "--tab", "connectivity"],
    "Task Manager & Systemd Service Manager": ["python3", "/usr/lib/closure-os/compat/closure_app_hub.py", "--tab", "tasks"],
    "Aplikasi & Paket Arch (pacman GUI)": ["python3", "/usr/lib/closure-os/compat/closure_app_hub.py", "--tab", "packages"],
    "Install Closure OS ke SSD (Graphical Installer)": ["closure-installer-gui"],
    "Mode Kerja: Productivity (TLP AC)": ["pkexec", "/usr/bin/tlp", "ac"],
    "Mode Kerja: Battery Saver (TLP BAT)": ["pkexec", "/usr/bin/tlp", "bat"],
    "Mode Kerja: Gaming Mode (Freeze Background)": ["python3", "/usr/lib/closure-os/compat/closure_app_hub.py", "--gaming-mode", "on"],
    "Beralih ke Headless Server OS Mode": ["pkexec", "/usr/local/bin/closure-mode", "server"],
    "Kembali ke Workstation Desktop Mode": ["pkexec", "/usr/local/bin/closure-mode", "desktop"],
    "Periksa & Perbarui Proton (Independen dari OS)": ["pkexec", "/usr/local/bin/closure-proton-update", "update"],
    "Luncurkan Profil Browser (9-Profile Memory Saver)": ["python3", "/usr/lib/closure-os/ui/chrome_profile_manager.py", "--launch", "profile-1"],
}


def handle_script_mode(entries: Dict[str, List[str]], selection: str | None) -> int:
    if not selection:
        for label in entries:
            print(label)
        return 0
    cmd = entries.get(selection)
    if cmd:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


def launch_rofi() -> int:
    modi = (
        "Aplikasi:drun,"
        "Desktop:/usr/lib/closure-os/ui/closure_launcher.py --mode desktop,"
        "Pengaturan:/usr/lib/closure-os/ui/closure_launcher.py --mode pengaturan,"
        "Program:run"
    )
    return subprocess.call(
        [
            "rofi",
            "-show",
            "Aplikasi",
            "-modi",
            modi,
            "-theme",
            "/etc/closure-os/rofi/closure.rasi",
            "-p",
            ">_",
        ]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS 4-Category Command Palette")
    parser.add_argument("--mode", choices=("desktop", "pengaturan"), default=None)
    parser.add_argument("--launch", action="store_true", help="Launch Rofi with all 4 categories")
    parser.add_argument("--list-categories", action="store_true", help="Output categories as JSON for tests")
    parser.add_argument("selection", nargs="?", default=None)
    args = parser.parse_args()

    if args.list_categories:
        print(
            json.dumps(
                {
                    "prompt": ">_",
                    "categories": ["Aplikasi", "Desktop", "Pengaturan", "Program"],
                    "desktop_actions": list(DESKTOP_ENTRIES.keys()),
                    "pengaturan_actions": list(PENGATURAN_ENTRIES.keys()),
                },
                indent=2,
            )
        )
        return 0

    if args.launch:
        return launch_rofi()
    if args.mode == "desktop":
        return handle_script_mode(DESKTOP_ENTRIES, args.selection)
    if args.mode == "pengaturan":
        return handle_script_mode(PENGATURAN_ENTRIES, args.selection)

    return launch_rofi()


if __name__ == "__main__":
    sys.exit(main())
