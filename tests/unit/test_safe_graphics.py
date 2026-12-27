"""Safe graphics loads no GPU driver: every boot path must hand the kernel a framebuffer."""
import importlib.util
import tempfile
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


class FirmwareRetryTest(unittest.TestCase):
    def test_retry_only_when_the_bios_log_proves_the_disk_was_never_started(self):
        spec = importlib.util.spec_from_file_location("qs", ROOT / "tests/stability/qemu_stability.py")
        qs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(qs)
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "bios.log"
            self.assertFalse(qs.firmware_skipped_disk(log))  # no evidence, no retry
            log.write_text("Booting from Hard Disk...\nBoot failed\n")
            self.assertTrue(qs.firmware_skipped_disk(log))
            log.write_text("Booting from Hard Disk...\nBooting from 0000:7c00\n")
            self.assertFalse(qs.firmware_skipped_disk(log))


if __name__ == "__main__":
    unittest.main()
