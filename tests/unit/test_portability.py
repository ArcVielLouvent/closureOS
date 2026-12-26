"""GPU fallback, parser fuzzing and installer portability contracts."""
import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "src" / "compat"))

import closure_gpu  # noqa: E402
import closure_install_any  # noqa: E402
from cardinal import update_check  # noqa: E402
from cardinal.config import CardinalConfig  # noqa: E402
from cardinal.recovery_dispatcher import AUDIT_MAX_BYTES, RecoveryDispatcher  # noqa: E402


def dev(api, software=False, driver="radv", name="gpu"):
    return {"name": name, "api": api, "driver": driver, "software": software}


class Renderer(unittest.TestCase):
    def test_modern_gpu_uses_dxvk(self):
        self.assertEqual(closure_gpu.choose_renderer([dev((1, 4))], (1, 4))[0], "dxvk")

    def test_no_vulkan_or_software_only_falls_back_to_opengl(self):
        self.assertEqual(closure_gpu.choose_renderer([], (1, 3))[0], "wined3d")
        self.assertEqual(closure_gpu.choose_renderer([dev((1, 4), software=True)], (1, 3))[0], "wined3d")

    def test_old_intel_is_too_old_for_dxvk3_but_fine_for_dxvk2(self):
        old = [dev((1, 3), driver="Intel open-source Mesa driver")]
        self.assertEqual(closure_gpu.choose_renderer(old, (1, 4))[0], "wined3d")
        self.assertEqual(closure_gpu.choose_renderer(old, (1, 3))[0], "dxvk")

    def test_early_gcn_keeps_dxvk3(self):
        self.assertEqual(closure_gpu.choose_renderer([dev((1, 3))], (1, 4))[0], "dxvk")

    def test_override(self):
        self.assertEqual(closure_gpu.choose_renderer([], (1, 4), "dxvk")[0], "dxvk")

    def test_baseline_is_read_from_the_dll(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "files/lib/wine/dxvk/x86_64-windows"
            d.mkdir(parents=True)
            (d / "d3d11.dll").write_bytes(b"MZ..VK_EXT_descriptor_buffer..")
            self.assertEqual(closure_gpu.dxvk_baseline(Path(td)), (1, 3))
            (d / "d3d11.dll").write_bytes(b"MZ..VK_EXT_descriptor_heap..")
            self.assertEqual(closure_gpu.dxvk_baseline(Path(td)), (1, 4))

    def test_firmware_failures_are_extracted(self):
        log = ("amdgpu 0000:00:01.0: Direct firmware load for amdgpu/stoney_ce.bin failed with error -2\n"
               "rtw_8821ce: failed to load rtw88/rtw8821c_fw.bin\n")
        self.assertEqual(closure_gpu.firmware_failures(log), ["amdgpu/stoney_ce.bin", "rtw88/rtw8821c_fw.bin"])


class Fuzz(unittest.TestCase):
    """Broken input must give an answer, never a traceback."""

    def test_text_parsers(self):
        rng = random.Random(7)
        atoms = ["GPU0:", "\n", "  apiVersion = ", "1.", "x", "=", "deviceType", "CPU", "\t", "\x00", "é", "-1", " "]
        for _ in range(3000):
            text = "".join(rng.choice(atoms) for _ in range(rng.randint(0, 60)))
            closure_gpu.choose_renderer(closure_gpu.parse_vulkaninfo(text), (1, 4))
            closure_gpu.firmware_failures(text)

    def test_any_file_can_be_dropped_on_the_installer(self):
        rng = random.Random(11)
        heads = [b"MZ", b"\x7fELF", b"PK\x03\x04", b"#!", b"!<arch>\n", b"\x28\xb5\x2f\xfd", b"", b"\xfd7zXZ"]
        exts = [".exe", ".msi", ".AppImage", ".deb", ".rpm", ".pkg.tar.zst", ".flatpakref", ".zip", "", ".sh", ".bat"]
        with tempfile.TemporaryDirectory() as td:
            for i in range(600):
                name = "".join(rng.choice("abc -_.'\"$;&()é") for _ in range(rng.randint(1, 20))).strip(". ") or "f"
                path = Path(td) / f"{i}{name}{rng.choice(exts)}"
                path.write_bytes(rng.choice(heads) + os.urandom(rng.randint(0, 64)))
                closure_install_any.plan(path)

    def test_corrupt_update_marker(self):
        with tempfile.TemporaryDirectory() as td:
            marker = Path(td) / "m.json"
            for blob in (b"", b"{", b"[1,2]", b"\xff\xfe", b"null", json.dumps({"boot_id": 5}).encode()):
                marker.write_bytes(blob)
                result = update_check.read_marker(marker)
                self.assertTrue(result is None or isinstance(result, dict), blob)


class AuditLog(unittest.TestCase):
    def test_log_rotates_instead_of_growing_forever(self):
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "a.jsonl"
            log.write_bytes(b"x" * (AUDIT_MAX_BYTES + 1))
            RecoveryDispatcher(CardinalConfig(audit_log=log))._audit({"k": 1})
            self.assertLess(log.stat().st_size, 200)
            self.assertTrue((Path(td) / "a.jsonl.1").exists())


class InstallerPortability(unittest.TestCase):
    script = (ROOT / "installer" / "install-closure-os.sh").read_text()

    def test_full_disk_boots_uefi_and_bios_from_any_machine(self):
        full = self.script.split('if [[ "${MODE}" == "full-disk" ]]; then\n    # Portable disk', 1)[1].split("elif", 1)[0]
        for target in ("--target=x86_64-efi", "--target=i386-pc", "--no-nvram"):
            self.assertIn(target, full)
        self.assertIn("--removable", self.script)

    def test_hardware_coverage(self):
        packages = (ROOT / "archiso" / "packages.x86_64").read_text().split()
        for pkg in ("linux-firmware", "amd-ucode", "intel-ucode", "vulkan-radeon", "vulkan-intel",
                    "vulkan-nouveau", "vulkan-swrast", "sof-firmware"):
            self.assertIn(pkg, packages)


if __name__ == "__main__":
    unittest.main()
