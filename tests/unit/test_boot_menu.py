"""The installed boot menu: waits for a choice, finds other systems, recovery entries use stable ids."""
import shutil
import subprocess
import unittest

from test_safe_graphics import installed_menu


class BootMenuTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parts = {name: installed_menu(name) for name in ("theme", "closure", "systems", "power")}
        cls.menu = "\n".join(cls.parts.values())

    def test_no_countdown(self):
        self.assertIn("set timeout=-1", self.parts["theme"])
        self.assertNotRegex(self.menu, r"set timeout=\d")

    def test_entries_the_recovery_tests_and_users_rely_on(self):
        for entry in ("closure", "closure-recovery", "closure-safe", "closure-usb", "closure-console"):
            self.assertIn(f"--id {entry}", self.parts["closure"])
        self.assertIn("rootflags=subvol=@", self.parts["closure"])

    def test_the_usb_fix_entry_never_leaves_a_disk_without_a_driver(self):
        # usb-storage refuses disks that can speak UAS, so removing uas removes their only driver
        self.assertNotIn("blacklist=uas", self.menu)
        self.assertIn("closure.usbcompat", self.parts["closure"])

    def test_finds_windows_and_other_linux(self):
        for token in ("bootmgfw.efi", "Windows Boot Manager", "/@/boot/grub/grub.cfg", "connectefi"):
            self.assertIn(token, self.parts["systems"])

    @unittest.skipUnless(shutil.which("grub-script-check"), "grub-script-check is not installed")
    def test_grub_accepts_the_menu(self):
        result = subprocess.run(["grub-script-check"], input=self.menu, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
