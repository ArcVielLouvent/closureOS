"""The virtual PCs of the stability harness must be able to reach their own disk."""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("qemu_stability", ROOT / "tests" / "stability" / "qemu_stability.py")
qs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qs)


class MachineMatrixTest(unittest.TestCase):
    def test_seabios_can_reach_the_nvme_disk(self) -> None:
        # From 2816 MB up, q35 puts RAM above 4 GiB and SeaBIOS then moves the NVMe registers above 4 GiB,
        # where its own driver cannot read them ("Can not map memory bar over 4Gig").
        for name, (firmware, bus, *_, ram, _sound) in qs.MACHINES.items():
            if firmware == "bios" and bus == "nvme":
                self.assertLess(ram, 2816, name)


if __name__ == "__main__":
    unittest.main()
