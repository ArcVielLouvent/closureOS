#!/usr/bin/env python3
"""Rolling back after a bad update, including a run on a real Btrfs image when the host allows it."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

from system.closure_rollback import list_snapshots, pick_snapshot, swap_root  # noqa: E402


def info(kind: str, number: int) -> str:
    return (f"<?xml version=\"1.0\"?>\n<snapshot>\n <type>{kind}</type>\n <num>{number}</num>\n"
            f" <date>2026-12-25 01:0{number}:00</date>\n <description>pacman -Syu</description>\n</snapshot>\n")


class TestPickSnapshot(unittest.TestCase):
    def test_newest_pre_update_snapshot_wins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for number, kind in ((1, "single"), (2, "pre"), (3, "post"), (4, "pre"), (5, "post")):
                (base / str(number) / "snapshot").mkdir(parents=True)
                (base / str(number) / "info.xml").write_text(info(kind, number))
            (base / "6").mkdir()  # half-written entry without a snapshot is ignored
            (base / "6" / "info.xml").write_text(info("pre", 6))
            snapshots = list_snapshots(base)
            self.assertEqual([s.number for s in snapshots], [1, 2, 3, 4, 5])
            self.assertEqual(pick_snapshot(snapshots).number, 4)
            self.assertEqual(pick_snapshot(snapshots, 2).number, 2)
            self.assertIsNone(pick_snapshot(snapshots, 9))
            self.assertIsNone(pick_snapshot([]))


class TestSwapRootOnBtrfs(unittest.TestCase):
    def test_root_returns_to_its_old_content_and_home_is_untouched(self) -> None:
        if os.geteuid() != 0 or not shutil.which("mkfs.btrfs"):
            self.skipTest("needs root and btrfs-progs")
        with tempfile.TemporaryDirectory() as tmp:
            image, top = Path(tmp) / "disk.img", Path(tmp) / "top"
            top.mkdir()
            with image.open("wb") as fh:
                fh.truncate(256 * 1024 * 1024)
            subprocess.run(["mkfs.btrfs", "-q", "-f", str(image)], check=True)
            if subprocess.run(["mount", "-o", "loop", str(image), str(top)], capture_output=True).returncode:
                self.skipTest("loop mounts are not allowed here")
            try:
                def btrfs(*args: str) -> None:
                    subprocess.run(["btrfs", "subvolume", *args], check=True, capture_output=True)

                for name in ("@", "@home", "@snapshots"):
                    btrfs("create", str(top / name))
                (top / "@" / "version").write_text("good\n")
                (top / "@home" / "note").write_text("keep me\n")
                (top / "@snapshots" / "1").mkdir()
                btrfs("snapshot", "-r", str(top / "@"), str(top / "@snapshots" / "1" / "snapshot"))
                (top / "@" / "version").write_text("broken by update\n")

                broken = swap_root(top, 1, "test")

                self.assertEqual((top / "@" / "version").read_text(), "good\n")
                self.assertEqual((broken / "version").read_text(), "broken by update\n")
                self.assertEqual((top / "@home" / "note").read_text(), "keep me\n")
                (top / "@" / "version").write_text("writable\n")  # the new root is not read-only
                with self.assertRaises(RuntimeError):
                    swap_root(top, 7, "nothing")
            finally:
                subprocess.run(["umount", str(top)], check=False)


if __name__ == "__main__":
    unittest.main()
