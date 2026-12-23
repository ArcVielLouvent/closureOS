#!/usr/bin/env python3
"""
Closure OS — Foreground Window Focus Prioritizer (labwc / Wayland -> Nice Priority)
Quickshell (SysInfo.qml) records the active window's app_id in $XDG_RUNTIME_DIR/closure/focus
(via `closure-ws focus <app_id>`). This script reads that file, raises the priority of the focused
application (active Chrome profile / VS Code) and lowers the previous one, so the foreground stays
responsive on a dual-core APU with 8 GB.
"""

from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path
from typing import List, Optional

PRIORITIZED_APPS = {"chromium", "chrome", "google-chrome", "firefox-esr", "firefox", "code", "code-oss", "codium", "alacritty"}
FOCUS_FILE = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "closure" / "focus"


def read_focused_app_id(path: Path = FOCUS_FILE) -> str:
    try:
        return path.read_text(encoding="utf-8").strip().lower()
    except OSError:
        return ""


def normalize_app(app_id: str) -> str:
    """Wayland app_id -> process name (e.g. 'google-chrome' / 'Code - OSS' / 'org.alacritty')."""
    low = app_id.lower().strip()
    for known in sorted(PRIORITIZED_APPS, key=len, reverse=True):
        if low == known or low.endswith("." + known) or low.startswith(known):
            return known
    return ""


def pids_for_app(name: str) -> List[int]:
    """PIDs of this user whose `comm` matches the app (renderer/GPU processes included)."""
    out: List[int] = []
    me = os.getuid()
    try:
        entries = os.listdir("/proc")
    except OSError:
        return out
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            if os.stat(f"/proc/{entry}").st_uid != me:
                continue
            comm = Path(f"/proc/{entry}/comm").read_text(encoding="utf-8").strip().lower()
        except OSError:
            continue
        if comm == name or comm.startswith(name):
            out.append(int(entry))
    return out


def set_nice(pid: int, nice_val: int) -> None:
    try:
        os.setpriority(os.PRIO_PROCESS, pid, nice_val)
    except OSError:
        # lowering priority is always allowed; raising it again needs CAP_SYS_NICE -> ignore
        pass


def main() -> int:
    running = True

    def _stop(*_args) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    last_app: Optional[str] = None
    while running:
        app = normalize_app(read_focused_app_id())
        if app and app != last_app:
            if last_app:
                for pid in pids_for_app(last_app):
                    set_nice(pid, 6)
            for pid in pids_for_app(app):
                set_nice(pid, 0)
            last_app = app
        time.sleep(2.0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
