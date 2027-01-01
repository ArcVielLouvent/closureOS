#!/usr/bin/env python3
"""The boot check that runs inside the built system must match the boot theme the build really ships.

It only runs after an ISO is built, so a stale expectation costs a whole build. This runs it here in seconds.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "e2e"))

import guest_e2e_suite  # noqa: E402


def _theme_as_built(directory: Path) -> Path:
    """The same two copies build/build-iso.sh makes into usr/share/plymouth/themes/prts-crimson."""
    for source in (ROOT / "themes" / "plymouth-prts-crimson").iterdir():
        shutil.copy(source, directory)
    for source in (ROOT / "assets" / "plymouth").glob("*.png"):
        shutil.copy(source, directory)
    return directory


class GuestBootCheckTest(unittest.TestCase):
    def test_the_shipped_boot_theme_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            frames = guest_e2e_suite.boot_theme_frames(_theme_as_built(Path(tmp)))
        self.assertEqual((frames[0], frames[-1], len(frames)), ("frame-1.png", "frame-240.png", 240))

    def test_a_missing_frame_fails_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            theme = _theme_as_built(Path(tmp))
            (theme / "frame-57.png").unlink()
            with self.assertRaisesRegex(AssertionError, "frame-57.png"):
                guest_e2e_suite.boot_theme_frames(theme)


if __name__ == "__main__":
    unittest.main()
