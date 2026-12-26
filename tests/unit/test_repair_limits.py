"""A fault that cannot be repaired must not be retried forever (restart storm, notification flood)."""
import asyncio
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from cardinal.cardinal_daemon import CardinalDaemon  # noqa: E402
from cardinal.config import CardinalConfig  # noqa: E402
from cardinal.recovery_dispatcher import RecoveryResult  # noqa: E402
from cardinal.state_observer import AnomalyEvent  # noqa: E402


def failed(unit: str = "tlp.service") -> AnomalyEvent:
    return AnomalyEvent("systemd", "CORE_OS", "CRITICAL", unit, f"Unit {unit} entered failed state")


class RepairLimits(unittest.TestCase):
    def setUp(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        base = Path(td.name)
        cfg = replace(CardinalConfig(), state_file=base / "state.json", audit_log=base / "audit.jsonl",
                      update_marker=base / "none")
        self.daemon = CardinalDaemon(cfg)
        self.calls = []
        self.now = 1000.0
        self.daemon.clock = lambda: self.now

        async def dispatch(fault, target):
            self.calls.append((fault, target))
            return RecoveryResult(fault, target, True, False, f"HEAL_{fault.upper()}", "still broken")

        self.daemon.recovery.dispatch_recovery = dispatch

    def feed(self, count: int, step: float, ev=None) -> None:
        async def run() -> None:
            for _ in range(count):
                await self.daemon._handle_event(ev or failed())
                self.now += step

        asyncio.run(run())

    def test_gives_up_after_three_attempts_and_says_so_once(self) -> None:
        self.feed(150, 2.0)  # five minutes of the 2 s unit poll
        self.assertEqual(len(self.calls), 3)
        state = self.daemon.snapshot_state()
        self.assertEqual(state["status"], "DEGRADED")
        self.assertEqual(state["gave_up"], ["tlp.service"])
        gave_up = [e for e in state["recent_events"] if e.get("kind") == "GAVE_UP"]
        self.assertEqual(len(gave_up), 1)
        self.assertLess(len(self.daemon.recent_events), 12)

    def test_attempts_are_spaced_apart(self) -> None:
        self.feed(5, 2.0)
        self.assertEqual(len(self.calls), 1)

    def test_a_healthy_unit_clears_the_verdict(self) -> None:
        self.feed(150, 2.0)
        self.daemon.forget_recovered(failing=set())
        self.assertEqual(self.daemon.snapshot_state()["status"], "NOMINAL")
        self.feed(1, 0.0)
        self.assertEqual(len(self.calls), 4)

    def test_other_targets_are_not_blocked(self) -> None:
        self.feed(150, 2.0)
        self.feed(1, 0.0, failed("NetworkManager.service"))
        self.assertIn(("unit", "NetworkManager.service"), self.calls)


if __name__ == "__main__":
    unittest.main()
