"""The suspend test must not count a suspend that never happened."""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("qemu_stability", ROOT / "tests" / "stability" / "qemu_stability.py")
qs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qs)


class FakeGuest:
    def __init__(self, wake_line: str, state: str = "active") -> None:
        self.output, self.commands = f"\r\n{wake_line}\r\n{state}\r\n", []

    def run(self, cmd: str, timeout: float = 120):
        self.commands.append(cmd)
        return 0, self.output


class SuspendCheckTest(unittest.TestCase):
    def results(self, guest: FakeGuest) -> dict:
        qs.report.clear()
        qs.suspend_cycles(guest, count=1, wait=0)
        found = {r["name"]: r for r in qs.report}
        qs.report.clear()
        return found

    def test_real_sleep_passes(self) -> None:
        found = self.results(FakeGuest("wake-rc=0 slept=8 pm=kept"))
        self.assertTrue(found["suspend and resume #1"]["ok"])
        self.assertTrue(found[qs.FIRMWARE_CHECK]["ok"])

    def test_instant_return_fails(self) -> None:
        self.assertFalse(self.results(FakeGuest("wake-rc=0 slept=0 pm=lost"))["suspend and resume #1"]["ok"])

    def test_answer_lost_during_sleep_is_asked_again(self) -> None:
        guest = FakeGuest("wake-rc=0 slept=8 pm=kept")
        good, answers = guest.output, []

        def run(cmd: str, timeout: float = 120):
            if cmd.startswith("tail"):
                answers.append(cmd)
                return 0, good if len(answers) > 1 else "sh: ail: not found"
            return 0, ""

        guest.run = run
        self.assertTrue(self.results(guest)["suspend and resume #1"]["ok"])

    def test_dead_display_manager_fails(self) -> None:
        found = self.results(FakeGuest("wake-rc=0 slept=8 pm=kept", state="inactive"))
        self.assertFalse(found["suspend and resume #1"]["ok"])

    def test_lost_registers_are_reported_but_do_not_block(self) -> None:
        guest = FakeGuest("wake-rc=0 slept=8 pm=lost")
        row = self.results(guest)[qs.FIRMWARE_CHECK]
        self.assertFalse(row["ok"])
        self.assertFalse(row["gating"])
        self.assertTrue(any(qs.PM_RESTORE in c for c in guest.commands))


if __name__ == "__main__":
    unittest.main()
