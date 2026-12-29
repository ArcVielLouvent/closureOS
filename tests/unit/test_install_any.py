#!/usr/bin/env python3
"""Universal "open a file to install it" helper."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src"))

from compat import closure_install_any as install_any  # noqa: E402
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


class TestNativeAndJava(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_windows_installer_of_a_native_program_offers_the_linux_package(self) -> None:
        path = self.dir / "ZAP_2_17_0_windows.exe"
        path.write_bytes(b"MZ" + b"\0" * 64)
        steps = plan(path)
        self.assertEqual(steps.native, ("zaproxy", "OWASP ZAP"))
        self.assertIn("cannot see Java", steps.summary)
        self.assertIsNone(install_any.native_package("zapfdingbats-viewer.exe"))
        self.assertIsNone(install_any.native_package("MyGame.exe"))

    def test_jar_runs_with_java_and_says_when_it_must_be_installed_first(self) -> None:
        path = self.dir / "tool.jar"
        path.write_bytes(b"PK\3\4" + b"\0" * 64)
        with mock.patch.object(install_any, "java_available", return_value=False):
            steps = plan(path)
        self.assertEqual(steps.kind, "java")
        self.assertEqual(steps.argv, ["java", "-jar", str(path)])
        self.assertIn("Needs Java", steps.summary)


class TestStartedWithoutAFile(unittest.TestCase):
    def test_launcher_start_asks_for_a_file_instead_of_exiting_silently(self) -> None:
        with mock.patch.object(sys, "argv", ["closure-install"]), \
                mock.patch.object(install_any, "choose_file", return_value=None) as choose:
            self.assertEqual(install_any.main(), 0)
        choose.assert_called_once()


class TestWindowsArgv(unittest.TestCase):
    def test_msi_and_batch_need_an_interpreter(self) -> None:
        from compat.closure_proton_runner import windows_argv

        self.assertEqual(windows_argv("/x/a.MSI", []), ["msiexec", "/i", "/x/a.MSI"])
        self.assertEqual(windows_argv("/x/a.bat", ["1"]), ["cmd", "/c", "/x/a.bat", "1"])
        self.assertEqual(windows_argv("/x/a.exe", []), ["/x/a.exe"])
