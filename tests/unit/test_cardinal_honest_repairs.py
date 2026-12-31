"""Cardinal only counts a repair when it repaired something (field report 2026-12-28: "1 repair since boot"
on a fresh laptop, caused by a unit failure message that nothing was done about)."""
import asyncio
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from cardinal.cardinal_daemon import CardinalDaemon  # noqa: E402
from cardinal.config import CardinalConfig  # noqa: E402
from cardinal.recovery_dispatcher import RecoveryDispatcher  # noqa: E402
from cardinal.state_observer import StateObserver, journal_target  # noqa: E402

HELPER = ROOT / "src" / "cardinal" / "recovery" / "heal_core.sh"


class Classification(unittest.TestCase):
    def setUp(self) -> None:
        self.obs = StateObserver(CardinalConfig())

    def kind(self, target: str, message: str):
        ev = self.obs.classify_log_line(target, message)
        return None if ev is None else (ev.classification, ev.target)

    def test_systemd_messages_name_the_failed_unit_not_init_scope(self) -> None:
        entry = {"_SYSTEMD_UNIT": "init.scope", "UNIT": "bluetooth.service", "SYSLOG_IDENTIFIER": "systemd",
                 "MESSAGE": "bluetooth.service: Failed with result 'exit-code'."}
        self.assertEqual(journal_target(entry), "bluetooth.service")

    def test_unmanaged_unit_failure_is_a_notice_not_an_app_repair(self) -> None:
        self.assertEqual(self.kind("bluetooth.service", "bluetooth.service: Failed with result 'exit-code'."),
                         ("NOTICE", "bluetooth.service"))

    def test_kernel_probe_failure_is_not_an_app(self) -> None:
        self.assertEqual(self.kind("kernel", "rtw_8821ce 0000:01:00.0: probe failed with error -22")[0], "NOTICE")

    def test_app_segfault_reported_by_the_kernel_names_the_app(self) -> None:
        self.assertEqual(self.kind("kernel", "firefox[1234]: segfault at 0 ip 00007f sp 00007f error 4"),
                         ("LINUX_APP", "firefox"))

    def test_oom_kill_names_the_app(self) -> None:
        self.assertEqual(self.kind("kernel", "Out of memory: Killed process 4321 (chromium) total-vm:1kB"),
                         ("LINUX_APP", "chromium"))


class HonestCounting(unittest.TestCase):
    def setUp(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.base = Path(td.name)
        os.chmod(HELPER, os.stat(HELPER).st_mode | stat.S_IXUSR)
        self.cfg = replace(CardinalConfig(), state_file=self.base / "state.json",
                           audit_log=self.base / "audit.jsonl", update_marker=self.base / "none",
                           recovery_script=HELPER)

    def test_notice_is_recorded_once_and_counts_no_repair(self) -> None:
        daemon = CardinalDaemon(self.cfg)
        ev = StateObserver(self.cfg).classify_log_line(
            "bluetooth.service", "bluetooth.service: Failed with result 'exit-code'.")

        async def run() -> None:
            await daemon._handle_event(ev)
            await daemon._handle_event(ev)

        asyncio.run(run())
        state = daemon.snapshot_state()
        self.assertEqual(state["counters"]["total_recoveries"], 0)
        self.assertEqual(state["status"], "NOMINAL")
        self.assertEqual([e.get("notice") for e in state["recent_events"]], ["bluetooth.service"])

    def test_app_recovery_with_nothing_to_clean_is_not_counted(self) -> None:
        dispatcher = RecoveryDispatcher(self.cfg)
        res = asyncio.run(dispatcher.dispatch_recovery("app", "closure-no-such-app"))
        self.assertTrue(res.succeeded, res.message)
        self.assertEqual(res.action, "NOTHING_TO_REPAIR")
        self.assertEqual(dispatcher.total_recoveries, 0)

    def test_app_recovery_that_removes_a_stale_lock_is_counted(self) -> None:
        lock = Path("/tmp/closure-unit-lockapp.lock")
        lock.write_text("stale", encoding="utf-8")
        self.addCleanup(lambda: lock.unlink(missing_ok=True))
        dispatcher = RecoveryDispatcher(self.cfg)
        res = asyncio.run(dispatcher.dispatch_recovery("app", "closure-unit-lockapp"))
        self.assertEqual(res.action, "HEAL_APP", res.message)
        self.assertEqual(dispatcher.app_recoveries, 1)
        self.assertFalse(lock.exists())

    def test_app_recovery_never_kills_running_processes(self) -> None:
        self.assertNotIn("pkill -TERM -u", HELPER.read_text(encoding="utf-8"))

    def test_state_separates_services_from_desktop_parts(self) -> None:
        state = CardinalDaemon(self.cfg).snapshot_state()
        self.assertEqual(state["monitored_services"], 9)
        self.assertEqual(state["monitored_desktop"], 4)


class UnitProbe(unittest.TestCase):
    def test_all_units_are_probed_with_one_systemctl_call(self) -> None:
        calls = []

        def fake_run(argv, **_kw):
            calls.append(argv)
            units = [a for a in argv if a.endswith(".service")]
            blocks = []
            for unit in units:
                state = "failed" if unit == "tlp.service" else "active"
                blocks.append(f"Id={unit}\nLoadState=loaded\nActiveState={state}")
            return subprocess.CompletedProcess(argv, 0, "\n\n".join(blocks) + "\n", "")

        obs = StateObserver(CardinalConfig())
        obs.run = fake_run
        found = obs.check_monitored_units()
        self.assertEqual(len(calls), 1)
        self.assertEqual([(e.classification, e.target) for e in found], [("CORE_OS", "tlp.service")])

    def _boot_probe(self, job: str, system: str) -> list:
        """Core units not started yet; `system` is what `systemctl is-system-running` answers."""
        def fake_run(argv, **_kw):
            if "is-system-running" in argv:
                return subprocess.CompletedProcess(argv, 1, system + "\n", "")
            blocks = [f"Id={u}\nLoadState=loaded\nActiveState={'inactive' if u == 'tlp.service' else 'active'}\n"
                      f"Job={job if u == 'tlp.service' else ''}" for u in argv if u.endswith(".service")]
            return subprocess.CompletedProcess(argv, 0, "\n\n".join(blocks) + "\n", "")

        obs = StateObserver(CardinalConfig())
        obs.run = fake_run
        return [e.target for e in obs.check_monitored_units()]

    def test_a_unit_that_has_not_started_yet_is_not_a_fault(self) -> None:
        # seen on the installed system: tlp starts 17 s after Cardinal and was "repaired" on every boot
        self.assertEqual(self._boot_probe("", "starting"), [])
        self.assertEqual(self._boot_probe("123", "running"), [])

    def test_a_unit_still_down_after_boot_is_a_fault(self) -> None:
        self.assertEqual(self._boot_probe("", "running"), ["tlp.service"])
        self.assertEqual(self._boot_probe("", "degraded"), ["tlp.service"])


class SystemdIsNotPolledConstantly(unittest.TestCase):
    def test_units_are_checked_far_less_often_than_memory_pressure(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ.setdefault("CARDINAL_STATE_FILE", str(Path(tmp) / "state.json"))
            cfg = replace(CardinalConfig(), psi_interval_sec=0.01, unit_interval_sec=0.1)
            daemon = CardinalDaemon(cfg)
            calls = {"psi": 0, "units": 0}
            read_psi = daemon.observer.read_psi

            def psi():
                calls["psi"] += 1
                daemon._running = calls["psi"] < 25
                return read_psi()

            def units():
                calls["units"] += 1
                return []

            daemon.observer.read_psi = psi
            daemon.observer.check_monitored_units = units
            daemon._persist_state = lambda: None
            asyncio.run(daemon._psi_and_unit_loop())
        self.assertEqual(calls["psi"], 25)
        self.assertGreaterEqual(calls["units"], 2)
        self.assertLessEqual(calls["units"], 8)


if __name__ == "__main__":
    unittest.main()
