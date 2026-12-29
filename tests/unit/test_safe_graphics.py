"""Safe graphics loads no GPU driver: every boot path must hand the kernel a framebuffer."""
import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def installed_menu(section: str) -> str:
    env = dict(os.environ, CLOSURE_ROOT_UUID="1111-2222", CLOSURE_FS="btrfs", CLOSURE_BOOTDIR="/@/boot",
               CLOSURE_ROOTFLAGS="rootflags=subvol=@", CLOSURE_ESP_UUID="AAAA-BBBB", CLOSURE_VERSION_FILE="/nonexistent")
    return subprocess.run(["bash", str(ROOT / "src/boot/grub-menu.sh"), section], env=env, check=True,
                          capture_output=True, text=True).stdout


class SafeGraphicsTest(unittest.TestCase):
    def test_installed_safe_entry_sets_a_video_mode(self):
        entry = installed_menu("closure").split('menuentry "Safe graphics"', 1)[1].split("\n}", 1)[0]
        self.assertIn("load_video", entry)
        self.assertIn("set gfxpayload=1024x768", entry)
        self.assertIn("nomodeset", entry)

    def test_live_bios_safe_entry_asks_for_a_vesa_framebuffer(self):
        text = (ROOT / "archiso/syslinux/archiso_sys-linux.cfg").read_text()
        entry = text.split("LABEL closure_safe", 1)[1].split("\nLABEL ", 1)[0]
        append = next(line.strip() for line in entry.splitlines() if line.strip().startswith("APPEND "))
        self.assertIn("vga=791", append.split())


if __name__ == "__main__":
    unittest.main()
