"""Safe graphics loads no GPU driver: every boot path must hand the kernel a framebuffer."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class SafeGraphicsTest(unittest.TestCase):
    def test_installed_safe_entry_sets_a_video_mode(self):
        text = (ROOT / "installer/install-closure-os.sh").read_text()
        entry = text.split('menuentry "Closure OS (safe graphics)"', 1)[1].split("\n}", 1)[0]
        self.assertIn("load_video", entry)
        self.assertIn("set gfxpayload=1024x768", entry)

    def test_live_bios_safe_entry_asks_for_a_vesa_framebuffer(self):
        text = (ROOT / "archiso/syslinux/archiso_sys-linux.cfg").read_text()
        entry = text.split("LABEL closure_safe", 1)[1].split("\nLABEL ", 1)[0]
        append = next(line.strip() for line in entry.splitlines() if line.strip().startswith("APPEND "))
        self.assertIn("vga=791", append.split())


if __name__ == "__main__":
    unittest.main()
