#!/usr/bin/env python3
"""
Closure OS — Foreground Window Focus Prioritizer (i3 / X11 -> Nice Priority)
Boosts responsiveness of the actively focused window (e.g. active Chrome profile or VS Code)
while keeping unfocused background tabs/apps at lower scheduling priority on Dual-Core 8GB hardware.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from typing import Optional

PRIORITIZED_APPS = {"chromium", "chrome", "firefox-esr", "firefox", "code", "codium", "alacritty"}


def get_focused_pid() -> Optional[int]:
    try:
        out = subprocess.check_output(["xdotool", "getwindowfocus", "getwindowpid"], text=True, timeout=1.5).strip()
        return int(out)
    except Exception:
        return None


def get_comm(pid: int) -> str:
    try:
        return open(f"/proc/{pid}/comm", encoding="utf-8").read().strip().lower()
    except OSError:
        return ""


def set_nice(pid: int, nice_val: int) -> None:
    try:
        os.setpriority(os.PRIO_PROCESS, pid, nice_val)
    except OSError:
        pass


def main() -> int:
    running = True

    def _stop(*_args) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    last_pid: Optional[int] = None
    while running:
        pid = get_focused_pid()
        if pid and pid != last_pid:
            if last_pid and get_comm(last_pid) in PRIORITIZED_APPS:
                set_nice(last_pid, 6)
            if get_comm(pid) in PRIORITIZED_APPS:
                set_nice(pid, 0)
            last_pid = pid
        time.sleep(2.0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
