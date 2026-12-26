#!/usr/bin/env python3
"""Regressions found on real hardware (Lenovo IdeaPad 330-14AST, 2026-12-23 photos)."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class TestBootSplashIsVisible(unittest.TestCase):
    """Plymouth drops to text mode when a serial console is on the cmdline, unless told to ignore it."""

    def test_every_splash_entry_ignores_serial_consoles(self) -> None:
        files = ["archiso/grub/grub.cfg", "archiso/grub/loopback.cfg", "archiso/syslinux/archiso_sys-linux.cfg",
                 "installer/install-closure-os.sh"]
        for rel in files:
            for line in _read(rel).splitlines():
                if re.search(r"\bquiet splash\b", line):
                    self.assertIn("plymouth.ignore-serial-consoles", line, f"{rel}: {line.strip()}")

    def test_reveal_is_held_before_plymouth_quits(self) -> None:
        conf = _read("archiso/airootfs/etc/systemd/system/plymouth-quit.service.d/10-closure-reveal.conf")
        self.assertIn("display-message --text=closure-reveal", conf)
        self.assertIn("--retain-splash", conf)


class TestTerminalCanBeClosed(unittest.TestCase):
    def test_alacritty_keeps_server_side_title_bar(self) -> None:
        self.assertRegex(_read("config/alacritty/alacritty.toml"), r'decorations\s*=\s*"Full"')


class TestWiring(unittest.TestCase):
    """Features only work on the ISO if the build script actually ships them."""

    def test_build_ships_theme_installer_handler_and_shell_guard(self) -> None:
        build = _read("build/build-iso.sh")
        for token in (
            "usr/share/themes/PRTS-Crimson",
            "90_closure.gschema.override",
            "usr/local/bin/closure-install\"",
            "usr/local/bin/closure-control-hub\"",
            "usr/local/bin/closure-shell-guard",
            "usr/local/bin/closure-media",
            "closure-install.desktop",
            "mimeapps.list",
        ):
            self.assertIn(token, build)
        self.assertIn("closure-shell-guard", _read("themes/labwc-prts-crimson/autostart"))
        self.assertIn("closure-shell-guard", _read("src/cardinal/recovery/heal_core.sh"))
        packages = _read("archiso/packages.x86_64").split()
        for name in ("flatpak", "wireless-regdb"):
            self.assertIn(name, packages)

    def test_rtl8821ce_power_saving_is_off(self) -> None:
        modprobe = _read("archiso/airootfs/etc/modprobe.d/closure-wifi.conf")
        self.assertIn("options rtw88_pci disable_aspm=Y", modprobe)
        self.assertIn("options rtw88_core disable_lps_deep=Y", modprobe)
        self.assertIn("wifi.powersave = 2", _read("archiso/airootfs/etc/NetworkManager/conf.d/10-closure-wifi.conf"))
        tlp = _read("config/system/tlp.conf")
        self.assertIn("WIFI_PWR_ON_BAT=off", tlp)
        self.assertNotIn("powersupersave", tlp)

    def test_installed_system_is_portable_and_not_passwordless(self) -> None:
        hooks = _read("archiso/airootfs/etc/closure-os/mkinitcpio-installed.conf").split("HOOKS=(")[1].split(")")[0].split()
        # external SSD: USB storage and keyboard drivers must not be trimmed to the installing machine
        for hook in ("block", "keyboard"):
            self.assertLess(hooks.index(hook), hooks.index("autodetect"), hooks)
        installer = _read("installer/install-closure-os.sh")
        self.assertIn("> /etc/sudoers.d/closure", installer)

    def test_installer_never_depends_on_the_boot_medium_for_the_kernel(self) -> None:
        installer = _read("installer/install-closure-os.sh")
        self.assertIn('"${MNT}"/usr/lib/modules/*/pkgbase', installer)
        self.assertNotIn("bootmnt/arch/boot/x86_64/${kfile}", installer)
        self.assertIn("/run/archiso/copytoram/airootfs.sfs", installer)

    def test_installer_lays_out_snapshots_that_rollback_understands(self) -> None:
        installer = _read("installer/install-closure-os.sh")
        for token in ('"@:/"', '"@snapshots:/.snapshots"', "mkswapfile", "SNAPPER_CONFIGS", "grub-btrfsd"):
            self.assertIn(token, installer)
        self.assertNotIn("genfstab", installer)  # it would pin subvolid= and break rollback
        packages = _read("archiso/packages.x86_64").split()
        for name in ("linux-lts", "btrfs-progs", "snapper", "snap-pac", "grub-btrfs"):
            self.assertIn(name, packages)
        self.assertIn("closure-rollback", _read("build/build-iso.sh"))


if __name__ == "__main__":
    unittest.main()
