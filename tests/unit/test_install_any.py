#!/usr/bin/env python3
"""Universal "open a file to install it" helper."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src"))

from compat.closure_install_any import detect_kind, plan, search_term, slugify  # noqa: E402


class TestDetectKind(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _file(self, name: str, head: bytes = b"") -> Path:
        p = self.dir / name
        p.write_bytes(head + b"\0" * 64)
        return p

    def test_kinds(self) -> None:
        cases = [
            ("Setup.EXE", b"MZ", "windows-exe"),
            ("downloaded-without-suffix", b"MZ", "windows-exe"),
            ("tool.msi", b"\xd0\xcf\x11\xe0", "windows-msi"),
            ("run.bat", b"@echo off", "windows-batch"),
            ("foo-1.0-1-x86_64.pkg.tar.zst", b"", "pacman"),
            ("Obsidian-1.5.AppImage", b"\x7fELF", "appimage"),
            ("org.gimp.GIMP.flatpakref", b"", "flatpak"),
            ("app_1.0_amd64.deb", b"!<arch>", "deb"),
            ("app-1.0.x86_64.rpm", b"", "rpm"),
            ("something.iso", b"", "unknown"),
        ]
        for name, head, kind in cases:
            self.assertEqual(detect_kind(self._file(name, head)), kind, name)

    def test_plan_never_uses_a_shell_string(self) -> None:
        path = self._file("evil; rm -rf ~.pkg.tar.zst")
        steps = plan(path)
        self.assertEqual(steps.argv[-1], str(path))
        self.assertEqual(steps.argv[:3], ["pkexec", "/usr/bin/pacman", "-U"])

    def test_windows_files_run_in_their_own_prefix(self) -> None:
        steps = plan(self._file("My Game Setup.exe", b"MZ"))
        self.assertEqual(steps.argv[:3], ["closure-proton", "--prefix", "my-game-setup"])

    def test_foreign_packages_fall_back_to_a_name_search(self) -> None:
        steps = plan(self._file("discord-canary_0.0.1_amd64.deb"))
        self.assertIsNone(steps.argv)
        self.assertEqual(steps.search, "discord-canary")
        self.assertEqual(search_term("google-chrome-stable-124.0-1.x86_64.rpm"), "google-chrome-stable")
        self.assertEqual(slugify("  Ünïcode App!! "), "n-code-app")


if __name__ == "__main__":
    unittest.main()


class TestWindowsArgv(unittest.TestCase):
    def test_msi_and_batch_need_an_interpreter(self) -> None:
        from compat.closure_proton_runner import windows_argv

        self.assertEqual(windows_argv("/x/a.MSI", []), ["msiexec", "/i", "/x/a.MSI"])
        self.assertEqual(windows_argv("/x/a.bat", ["1"]), ["cmd", "/c", "/x/a.bat", "1"])
        self.assertEqual(windows_argv("/x/a.exe", []), ["/x/a.exe"])
