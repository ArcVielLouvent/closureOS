"""closure-boot-apply on a scratch tree: the USB hook for older installs and the loader of portable disks."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "src/boot/closure-boot-apply"
HOOKS_OLD = "HOOKS=(base udev modconf keyboard block autodetect filesystems fsck)\n"
BIOS_BOOT = "21686148-6449-6e6f-744e-656564454649"


class ApplyTree:
    def __init__(self, directory: str, transport="usb", fstypes="vfat\\nbtrfs", parttypes=BIOS_BOOT):
        self.root = Path(directory)
        self.log = self.root / "calls.log"
        for folder in ("etc/default", "boot/grub", "boot/efi", "usr/lib/closure-os",
                       "usr/lib/initcpio/hooks", "bin"):
            (self.root / folder).mkdir(parents=True, exist_ok=True)
        (self.root / "etc/mkinitcpio.conf").write_text(HOOKS_OLD)
        (self.root / "usr/lib/closure-os/VERSION").write_text("1.1.0\n")
        (self.root / "usr/lib/initcpio/hooks/closure-usbcompat").write_text("run_hook() { :; }\n")
        self.stub("mkinitcpio", 'echo "mkinitcpio $*" >>"$CALLS"')
        self.stub("grub-install", 'echo "grub-install $*" >>"$CALLS"')
        self.stub("findmnt", "echo /dev/sdb2")
        self.stub("lsblk", f"""
case "$*" in
*PKNAME*) echo sdb ;;
*TRAN*) echo {transport} ;;
*PARTTYPE*) printf '{parttypes}\\n' ;;
*FSTYPE*) printf '{fstypes}\\n' ;;
esac""")
        self.stub("systemctl", ":")
        # the host may have grub installed; the scratch tree must not reach it
        self.stub("grub-mkconfig", """printf 'menuentry x --id closure {\\n linux /vmlinuz-linux-zen\\n}\\n' >"$2" """)
        self.stub("grub-script-check", ":")

    def stub(self, name: str, body: str):
        path = self.root / "bin" / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def apply(self, *args):
        env = dict(os.environ, CLOSURE_APPLY_ROOT=str(self.root), CALLS=str(self.log),
                   PATH=f"{self.root / 'bin'}:{os.environ['PATH']}")
        result = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True)
        assert result.returncode == 0, result.stdout + result.stderr
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        self.log.unlink(missing_ok=True)
        return calls


class UsbHookTest(unittest.TestCase):
    def test_an_older_install_gets_the_hook_once_and_a_new_boot_image(self):
        with tempfile.TemporaryDirectory() as directory:
            tree = ApplyTree(directory, transport="sata")
            self.assertIn("mkinitcpio -P", tree.apply())
            conf = (tree.root / "etc/mkinitcpio.conf").read_text()
            self.assertIn("block closure-usbcompat autodetect", conf)
            self.assertNotIn("mkinitcpio -P", tree.apply())
            self.assertEqual(conf, (tree.root / "etc/mkinitcpio.conf").read_text())

    def test_without_the_hook_file_the_configuration_is_left_alone(self):
        with tempfile.TemporaryDirectory() as directory:
            tree = ApplyTree(directory)
            (tree.root / "usr/lib/initcpio/hooks/closure-usbcompat").unlink()
            tree.apply()
            self.assertEqual(HOOKS_OLD, (tree.root / "etc/mkinitcpio.conf").read_text())


class UsbCompatHookTest(unittest.TestCase):
    HOOK = REPO / "src/boot/initcpio/hooks/closure-usbcompat"

    def run_hook(self, cmdline: str, directory: str) -> str:
        sys_dir = Path(directory) / "sys"
        for folder in ("bus/usb/devices/2-1", "bus/usb/devices/2-1:1.0", "bus/usb/drivers/uas/2-1:1.0",
                       "bus/usb/drivers/usb-storage", "module/usb_storage/parameters"):
            (sys_dir / folder).mkdir(parents=True, exist_ok=True)
        (sys_dir / "bus/usb/devices/2-1/idVendor").write_text("152d\n")
        (sys_dir / "bus/usb/devices/2-1/idProduct").write_text("0578\n")
        (sys_dir / "bus/usb/devices/2-1:1.0/bInterfaceClass").write_text("08\n")
        line = Path(directory) / "cmdline"
        line.write_text(cmdline + "\n")
        script = f'modprobe() {{ :; }}; udevadm() {{ :; }}; . "{self.HOOK}"; run_hook'
        env = dict(os.environ, CLOSURE_SYS=str(sys_dir), CLOSURE_CMDLINE=str(line))
        subprocess.run(["sh", "-c", script], env=env, check=True, capture_output=True, text=True)
        quirks = sys_dir / "module/usb_storage/parameters/quirks"
        return quirks.read_text().strip() if quirks.exists() else ""

    def test_the_fix_entry_moves_the_disk_off_uas(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.run_hook("root=UUID=x rw closure.usbcompat", directory), "152d:0578:u")
            self.assertEqual((Path(directory) / "sys/bus/usb/drivers/uas/unbind").read_text(), "2-1:1.0\n")
            self.assertEqual((Path(directory) / "sys/bus/usb/drivers/usb-storage/bind").read_text(), "2-1:1.0\n")

    def test_other_boots_are_left_alone(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.run_hook("root=UUID=x rw quiet splash", directory), "")


class PortableLoaderTest(unittest.TestCase):
    def installs(self, calls):
        return [c for c in calls if c.startswith("grub-install")]

    def test_a_usb_disk_gets_its_loader_rewritten_once_per_release(self):
        with tempfile.TemporaryDirectory() as directory:
            tree = ApplyTree(directory)
            first = self.installs(tree.apply())
            uefi = [c for c in first if "x86_64-efi" in c]
            self.assertEqual(len(uefi), 1, first)
            self.assertIn("--removable", uefi[0])
            self.assertIn("--no-nvram", uefi[0])
            self.assertTrue(any("--target=i386-pc" in c and c.endswith(" /dev/sdb") for c in first), first)
            self.assertEqual(self.installs(tree.apply()), [])
            (tree.root / "usr/lib/closure-os/VERSION").write_text("1.2.0\n")
            self.assertTrue(self.installs(tree.apply()))

    def test_internal_disks_and_disks_shared_with_windows_are_not_touched(self):
        for options in ({"transport": "sata"}, {"fstypes": "vfat\\nntfs\\nbtrfs"}):
            with tempfile.TemporaryDirectory() as directory:
                self.assertEqual(self.installs(ApplyTree(directory, **options).apply()), [], options)

    def test_the_installer_run_leaves_the_loader_it_just_wrote(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.installs(ApplyTree(directory).apply("--installer")), [])


class BootMenuSettingsTest(unittest.TestCase):
    def test_firmware_entries_are_not_listed_a_second_time(self):
        with tempfile.TemporaryDirectory() as directory:
            tree = ApplyTree(directory)
            (tree.root / "etc/grub.d").mkdir(parents=True)
            script = tree.root / "etc/grub.d/31_efi_bootnext"
            script.write_text("#!/bin/sh\n")
            script.chmod(0o755)
            tree.apply()
            self.assertIn("GRUB_DISABLE_BOOTNEXT=true", (tree.root / "etc/default/grub").read_text())


if __name__ == "__main__":
    unittest.main()
