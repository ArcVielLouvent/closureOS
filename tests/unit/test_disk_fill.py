#!/usr/bin/env python3
"""The full-disk fault test must really fill the disk, also when one big reservation is refused.

Writing zeros cannot do it: installed systems compress them (compress=zstd:1), so the old fallback ran into
its time limit with gigabytes still free.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "stability"))

import guest_checks  # noqa: E402

MIB = 1024 * 1024


class Disk:
    """20 GiB free; like Btrfs it may refuse a request as large as the free space it reports."""

    def __init__(self, largest_accepted: int) -> None:
        self.free = 20 * 1024 * MIB
        self.largest_accepted = largest_accepted

    def reserve(self, _fd: int, _offset: int, size: int) -> None:
        if size > min(self.free, self.largest_accepted):
            raise OSError(28, "No space left on device")
        self.free -= size

    def usage(self, _path: object) -> object:
        return mock.Mock(free=self.free)


class FillDiskTest(unittest.TestCase):
    def fill(self, largest_accepted: int) -> Disk:
        disk = Disk(largest_accepted)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(guest_checks.os, "posix_fallocate", disk.reserve), \
                mock.patch.object(guest_checks.shutil, "disk_usage", disk.usage):
            guest_checks.fill_disk(Path(tmp))
        return disk

    def test_fills_the_disk_in_one_request(self) -> None:
        self.assertLess(self.fill(largest_accepted=1 << 62).free, 64 * MIB)

    def test_fills_the_disk_when_the_big_request_is_refused(self) -> None:
        self.assertLess(self.fill(largest_accepted=18 * 1024 * MIB).free, 64 * MIB)


if __name__ == "__main__":
    unittest.main()
