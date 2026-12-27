"""The installed system must not inherit settings that only make sense on the Arch live ISO."""

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UNITS = "etc/systemd/system"
# symlinks and files the archiso "releng" skeleton brings along (seen on a disk installed from the release ISO)
RELENG_LEFTOVERS = (
    f"{UNITS}/sysinit.target.wants/systemd-time-wait-sync.service",
    f"{UNITS}/multi-user.target.wants/systemd-networkd.service",
    f"{UNITS}/sockets.target.wants/systemd-networkd.socket",
    f"{UNITS}/dbus-org.freedesktop.network1.service",
    f"{UNITS}/dbus-org.freedesktop.ModemManager1.service",
    f"{UNITS}/multi-user.target.wants/ModemManager.service",
    f"{UNITS}/multi-user.target.wants/vboxservice.service",
    "etc/systemd/network/20-ethernet.network",
    "etc/systemd/network/20-wlan.network",
)


class ImageTest(unittest.TestCase):
    """build-iso.sh --stage populates a root tree the way the ISO build does, without needing root."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.stage = Path(cls.tmp.name) / "root"
        for name in RELENG_LEFTOVERS:
            path = cls.stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to("/usr/lib/systemd/system/placeholder.service")
        subprocess.run(["bash", str(ROOT / "build" / "build-iso.sh"), "--stage", str(cls.stage)], check=True,
                       capture_output=True, env={**os.environ, "WORK_DIR": str(Path(cls.tmp.name) / "work"),
                                                 "OUT_DIR": str(Path(cls.tmp.name) / "out")})

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_live_only_units_are_removed(self) -> None:
        left = [name for name in RELENG_LEFTOVERS if os.path.lexists(self.stage / name)]
        self.assertEqual(left, [])

    def test_first_boot_presets_do_not_bring_them_back(self) -> None:
        # systemd enables every preset unit on a first boot; only a preset in /etc with a lower number wins
        preset = (self.stage / "etc/systemd/system-preset/00-closure.preset").read_text()
        for unit in ("systemd-networkd.service", "systemd-networkd.socket", "systemd-networkd-wait-online.service",
                     "systemd-time-wait-sync.service", "systemd-homed.service"):
            self.assertIn(f"disable {unit}\n", preset)
        # /etc/resolv.conf points at the resolved stub: DNS breaks without it
        self.assertIn("enable systemd-resolved.service\n", preset)


class InstallerTest(unittest.TestCase):
    script = (ROOT / "installer" / "install-closure-os.sh").read_text()
    chroot = re.search(r"<<CHROOT_EOF\n(.*?)\nCHROOT_EOF\n", script, re.S).group(1)

    def test_installed_system_gets_its_own_pacman_keyring(self) -> None:
        self.assertIn("pacman-key --init", self.chroot)
        self.assertIn("pacman-key --populate archlinux", self.chroot)
        # the live ISO keeps the keyring in RAM; that mount would hide the installed one after every boot
        self.assertRegex(self.chroot, r"rm -f [^\n]*/etc/systemd/system/etc-pacman\.d-gnupg\.mount")

    def test_live_keeps_the_keyring_service(self) -> None:
        build = (ROOT / "build" / "build-iso.sh").read_text()
        removed = re.search(r"for unit in \\\n(.*?); do", build, re.S).group(1)
        self.assertNotIn("pacman-init.service", removed)

    def test_closing_the_lid_suspends_again(self) -> None:
        self.assertRegex(self.chroot, r"rm -f [^\n]*/etc/systemd/logind\.conf\.d/do-not-suspend\.conf")


if __name__ == "__main__":
    unittest.main()
