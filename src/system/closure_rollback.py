#!/usr/bin/env python3
"""Closure OS — put the system back the way it was before an update.

Works on the Btrfs layout created by the installer (@, @home, @snapshots). snap-pac takes a
"pre" snapshot before every pacman transaction; rolling back swaps the @ subvolume for a
writable copy of that snapshot. The broken system is kept as @broken-<time> and /home is
never touched.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Optional

SNAPSHOT_DIR = Path("/.snapshots")
TOP_MOUNT = Path("/run/closure-rollback")


@dataclass
class Snapshot:
    number: int
    kind: str
    date: str
    description: str


def list_snapshots(directory: Path = SNAPSHOT_DIR) -> List[Snapshot]:
    """Snapshots as snapper stores them: <dir>/<n>/info.xml next to <dir>/<n>/snapshot."""
    found: List[Snapshot] = []
    for info in directory.glob("*/info.xml"):
        if not info.parent.name.isdigit() or not (info.parent / "snapshot").is_dir():
            continue
        text = info.read_text(encoding="utf-8", errors="ignore")

        def field(tag: str) -> str:
            match = re.search(rf"<{tag}>(.*?)</{tag}>", text, re.S)
            return match.group(1).strip() if match else ""

        found.append(Snapshot(int(info.parent.name), field("type"), field("date"), field("description")))
    return sorted(found, key=lambda s: s.number)


def pick_snapshot(snapshots: List[Snapshot], number: Optional[int] = None) -> Optional[Snapshot]:
    """The requested snapshot, else the newest one taken before an update, else the newest."""
    if number is not None:
        return next((s for s in snapshots if s.number == number), None)
    before_update = [s for s in snapshots if s.kind == "pre"]
    candidates = before_update or snapshots
    return candidates[-1] if candidates else None


def swap_root(top: Path, number: int, stamp: str) -> Path:
    """Replace <top>/@ by a writable copy of snapshot `number`. Returns where the old root went."""
    source = top / "@snapshots" / str(number) / "snapshot"
    root = top / "@"
    if not source.is_dir() or not root.is_dir():
        raise RuntimeError("This disk does not use the Closure OS snapshot layout.")
    broken = top / f"@broken-{stamp}"
    os.rename(root, broken)
    try:
        subprocess.run(["btrfs", "subvolume", "snapshot", str(source), str(root)], check=True, capture_output=True)
    except (subprocess.CalledProcessError, OSError):
        os.rename(broken, root)  # never leave the disk without a root
        raise
    return broken


def root_device() -> str:
    out = subprocess.check_output(["findmnt", "-nvo", "SOURCE,FSTYPE", "/"], text=True).split()
    if len(out) != 2 or out[1] != "btrfs":
        raise RuntimeError("Rollback needs a Btrfs system. This system was not installed with snapshots.")
    return out[0]


def rollback(number: Optional[int]) -> str:
    chosen = pick_snapshot(list_snapshots(), number)
    if chosen is None:
        raise RuntimeError("There is no snapshot to roll back to yet.")
    device = root_device()
    TOP_MOUNT.mkdir(parents=True, exist_ok=True)
    subprocess.run(["mount", "-o", "subvolid=5", device, str(TOP_MOUNT)], check=True)
    try:
        swap_root(TOP_MOUNT, chosen.number, time.strftime("%Y%m%d-%H%M%S"))
    finally:
        subprocess.run(["umount", str(TOP_MOUNT)], check=False)
    return f"Snapshot {chosen.number} ({chosen.date}) restored. Restart the computer to finish."


def main() -> int:
    parser = argparse.ArgumentParser(description="Roll Closure OS back to a snapshot")
    parser.add_argument("number", nargs="?", type=int, help="snapshot number (default: before the last update)")
    parser.add_argument("--list", action="store_true", help="print the snapshots as JSON")
    args = parser.parse_args()
    try:
        if args.list:
            print(json.dumps([asdict(s) for s in list_snapshots()]))
            return 0
        if os.geteuid() != 0:
            raise RuntimeError("Run with administrator rights: sudo closure-rollback")
        print(rollback(args.number))
        return 0
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Rollback failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
