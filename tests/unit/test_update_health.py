"""Post-update health verification: what worked before an update must still work after the reboot."""
import asyncio
import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from cardinal import update_check  # noqa: E402
from cardinal.cardinal_daemon import CardinalDaemon  # noqa: E402
from cardinal.config import CardinalConfig  # noqa: E402


class _Done:
    def __init__(self, stdout: str = "", returncode: int = 0) -> None:
        self.stdout, self.returncode, self.stderr = stdout, returncode, ""


def fake_system(base: Path, nics=("wlan0",), cards=("card0",), boot="boot-a", virtual=("docker0",)) -> Path:
    for nic in nics:
        (base / "sys/class/net" / nic / "device").mkdir(parents=True, exist_ok=True)
    for nic in (*virtual, "lo"):
        (base / "sys/class/net" / nic).mkdir(parents=True, exist_ok=True)
    (base / "sys/class/drm").mkdir(parents=True, exist_ok=True)
    for card in cards:
        (base / "sys/class/drm" / card).mkdir(exist_ok=True)
        (base / "sys/class/drm" / f"{card}-eDP-1").mkdir(exist_ok=True)
    (base / "proc/sys/kernel/random").mkdir(parents=True, exist_ok=True)
    (base / "proc/sys/kernel/random/boot_id").write_text(boot + "\n")
    return base


def runner(failed: str = ""):
    return lambda argv, **kw: _Done(failed)


class SnapshotAndEvaluate(unittest.TestCase):
    def test_snapshot_ignores_virtual_interfaces_and_connectors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = fake_system(Path(td))
            snap = update_check.snapshot(root, runner("tlp.service loaded failed failed TLP\n"))
        self.assertEqual(snap["interfaces"], ["wlan0"])
        self.assertEqual(snap["graphics"], ["card0"])
        self.assertEqual(snap["failed_units"], ["tlp.service"])
        self.assertEqual(snap["boot_id"], "boot-a")

    def test_lost_wifi_lost_graphics_and_new_failures_are_reported(self) -> None:
        before = {"interfaces": ["wlan0"], "graphics": ["card0"], "failed_units": ["old.service"]}
        after = {"interfaces": [], "graphics": [], "failed_units": ["old.service", "sddm.service"]}
        problems = update_check.evaluate(before, after)
        text = " | ".join(problems)
        self.assertIn("wlan0", text)
        self.assertIn("graphics", text)
        self.assertIn("sddm.service", text)
        self.assertNotIn("old.service", text)

    def test_unchanged_system_is_healthy(self) -> None:
        state = {"interfaces": ["wlan0"], "graphics": ["card0"], "failed_units": []}
        self.assertEqual(update_check.evaluate(state, dict(state)), [])

    def test_second_update_before_reboot_keeps_the_last_good_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = fake_system(Path(td))
            marker = root / "marker.json"
            update_check.write_marker(marker, root, runner())
            fake_system(root, nics=())
            import shutil
            shutil.rmtree(root / "sys/class/net/wlan0")
            update_check.write_marker(marker, root, runner())
            self.assertEqual(json.loads(marker.read_text())["before"]["interfaces"], ["wlan0"])


class DaemonPostUpdate(unittest.TestCase):
    def _daemon(self, td: Path, before: dict) -> CardinalDaemon:
        marker = td / "update-pending.json"
        marker.write_text(json.dumps({"boot_id": "boot-before-update", "before": before}))
        cfg = replace(CardinalConfig(), state_file=td / "state.json", audit_log=td / "audit.jsonl",
                      update_marker=marker, update_check_delay_sec=0)
        daemon = CardinalDaemon(cfg)
        daemon.system_root = fake_system(td / "root", boot="boot-after")
        daemon.system_run = runner()
        return daemon

    def test_failed_check_degrades_and_a_later_recovery_cannot_hide_it(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            daemon = self._daemon(Path(td), {"interfaces": ["wlan0", "enp1s0"], "graphics": ["card0"], "failed_units": []})
            asyncio.run(daemon.post_update_check())
            daemon.status = "NOMINAL"  # what a successful unrelated recovery does
            state = daemon.snapshot_state()
            self.assertEqual(state["status"], "DEGRADED")
            self.assertIn("enp1s0", " ".join(state["update_problems"]))
            self.assertTrue(daemon.cfg.update_marker.exists(), "re-check on the next boot")

    def test_healthy_check_clears_the_marker(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            daemon = self._daemon(Path(td), {"interfaces": ["wlan0"], "graphics": ["card0"], "failed_units": []})
            asyncio.run(daemon.post_update_check())
            state = daemon.snapshot_state()
            self.assertEqual(state["status"], "NOMINAL")
            self.assertFalse(state["update_pending"])
            self.assertFalse(daemon.cfg.update_marker.exists())
            self.assertTrue(state["recent_events"][-1]["healthy"])

    def test_state_reports_what_is_being_watched(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            daemon = CardinalDaemon(replace(CardinalConfig(), state_file=Path(td) / "s.json"))
            state = daemon.snapshot_state()
            self.assertGreater(state["monitored"], 3)
            self.assertIn("integrity_checked", state)


if __name__ == "__main__":
    unittest.main()
