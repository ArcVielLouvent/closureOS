#!/usr/bin/env python3
"""Closure OS — post-update health verification.

A pacman hook records what worked before the upgrade (``--mark``). After the next reboot Cardinal
compares the running system with that record; anything that disappeared or newly fails marks the
system DEGRADED, and Control Hub offers the rollback to the snapshot taken before the upgrade.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

MARKER = Path("/var/lib/closure-os/update-pending.json")
CARD_RE = re.compile(r"^card\d+$")
Runner = Callable[..., Any]


def boot_id(root: Path = Path("/")) -> str:
    try:
        return (root / "proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def physical_interfaces(root: Path = Path("/")) -> List[str]:
    """Network interfaces backed by real hardware (virtual bridges come and go)."""
    base = root / "sys/class/net"
    return sorted(p.name for p in base.iterdir() if (p / "device").exists()) if base.is_dir() else []


def graphics_cards(root: Path = Path("/")) -> List[str]:
    base = root / "sys/class/drm"
    return sorted(p.name for p in base.iterdir() if CARD_RE.match(p.name)) if base.is_dir() else []


def failed_units(run: Runner = subprocess.run) -> List[str]:
    try:
        res = run(["systemctl", "--failed", "--no-legend", "--plain"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted(line.split()[0] for line in res.stdout.splitlines() if line.strip())


def snapshot(root: Path = Path("/"), run: Runner = subprocess.run) -> Dict[str, Any]:
    return {
        "boot_id": boot_id(root),
        "interfaces": physical_interfaces(root),
        "graphics": graphics_cards(root),
        "failed_units": failed_units(run),
    }


def evaluate(before: Dict[str, Any], after: Dict[str, Any]) -> List[str]:
    problems = [
        f"network device {name} disappeared"
        for name in before.get("interfaces", [])
        if name not in after.get("interfaces", [])
    ]
    if before.get("graphics") and not after.get("graphics"):
        problems.append("graphics device disappeared")
    problems += [
        f"{unit} now fails"
        for unit in after.get("failed_units", [])
        if unit not in before.get("failed_units", [])
    ]
    return problems


def read_marker(path: Path = MARKER) -> Dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("before"), dict) else None


def write_marker(path: Path = MARKER, root: Path = Path("/"), run: Runner = subprocess.run) -> None:
    # A marker that is still there belongs to an update that was never verified: keep its baseline,
    # it describes the last system known to work.
    previous = read_marker(path)
    before = previous["before"] if previous else snapshot(root, run)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"boot_id": boot_id(root), "time": int(time.time()), "before": before}), encoding="utf-8")
    tmp.replace(path)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mark", action="store_true", help="record the system state (pacman hook)")
    parser.add_argument("--show", action="store_true", help="print the current snapshot and marker")
    args = parser.parse_args(argv)
    if args.mark:
        write_marker()
        print("Closure OS: the system will be verified after the next reboot.")
        return 0
    print(json.dumps({"now": snapshot(), "marker": read_marker()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
