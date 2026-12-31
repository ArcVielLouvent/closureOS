#!/usr/bin/env python3
"""
Cardinal SAO Main Event-Driven Daemon for Closure OS (Arch Linux Minimal).
Provides full-spectrum autonomous self-healing across the ENTIRE OS:
  - Core OS units, files, Arch Linux package integrity (`pacman -Qkk`), & kernel PSI containment
  - Kernel & hardware driver verification and safe module recovery
  - Server OS units (sshd.service, nftables.service, fail2ban.service)
  - Gaming Mode (`cgroup.freeze` on `closure-background.slice`)
  - Desktop UI components (Quickshell, swaybg, dunst, SysMon)
  - Native Linux applications (with unsaved-data whitelist protection)
  - Integrated Proton isolated prefixes (stale lock/shader cache cleanup & scoped wineserver recovery)
"""

from __future__ import annotations

import asyncio
import gc
import json
import os
import shutil
import subprocess
import signal
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from . import update_check
from .config import (
    APP_LAYER_SELF_HEALING,
    CardinalConfig,
    DRIVER_SELF_HEALING,
    FULL_SPECTRUM_SELF_HEALING,
    PACKAGE_SELF_HEALING,
    PROTON_PREFIX_SELF_HEALING,
    UI_LAYER_SELF_HEALING,
)
from .containment_controller import ContainmentController
from .integrity_checker import IntegrityChecker
from .recovery_dispatcher import DRIVER_TARGET_RE, RecoveryDispatcher
from .state_observer import AnomalyEvent, StateObserver


# Things a user-session supervisor may report; anything else is rejected.
REPORT_KINDS = frozenset({"UPDATE_REGRESSION"})

# Automatic repair budget per fault and target; manual repairs from the Control Hub are never limited.
REPAIR_ATTEMPTS = 3
REPAIR_WINDOW_SEC = 600.0
REPAIR_COOLDOWN_SEC = 20.0
FAULT_OF = {"CORE_OS": "unit", "SERVER_SERVICE": "unit", "DRIVER": "driver", "DESKTOP_UI": "ui",
            "PROTON_APP": "proton_prefix", "LINUX_APP": "app"}


class CardinalDaemon:
    def __init__(self, cfg: CardinalConfig | None = None) -> None:
        self.cfg = cfg or CardinalConfig()
        self.observer = StateObserver(self.cfg)
        self.integrity = IntegrityChecker(self.cfg)
        self.containment = ContainmentController(self.cfg)
        self.recovery = RecoveryDispatcher(self.cfg)
        self.event_queue: asyncio.Queue[AnomalyEvent] = asyncio.Queue()
        self.started_at = time.time()
        self.status: str = "NOMINAL"
        self.recent_events: List[Dict[str, Any]] = []
        self._running = True
        # Reasons that keep the system DEGRADED until it is verified healthy again.
        self.update_problems: List[str] = []
        self.integrity_checked = 0
        self.system_root = Path("/")
        self.system_run = subprocess.run
        self.clock = time.monotonic
        self._attempts: Dict[Tuple[str, str], List[float]] = {}
        self.gave_up: Dict[Tuple[str, str], str] = {}
        self.noticed: Set[str] = set()

    def may_repair(self, fault: str, target: str) -> bool:
        """True if an automatic repair is due; records it. Gives up (once) when the budget is spent."""
        key = (fault, target)
        now = self.clock()
        recent = [t for t in self._attempts.get(key, []) if now - t < REPAIR_WINDOW_SEC]
        self._attempts[key] = recent
        if key in self.gave_up:
            if recent:
                return False
            del self.gave_up[key]  # a whole quiet window has passed, try again
        if recent and now - recent[-1] < REPAIR_COOLDOWN_SEC:
            return False
        if len(recent) >= REPAIR_ATTEMPTS:
            name = target.rsplit("/", 1)[-1]
            self.gave_up[key] = name
            self._record_event({"kind": "GAVE_UP", "target": name})
            self.recovery._audit({"event": "repair_gave_up", "fault_type": fault, "target": target})
            self._persist_state()
            return False
        recent.append(now)
        return True

    def forget_recovered(self, failing: Set[str]) -> None:
        """Units that are healthy again get a fresh budget."""
        cleared = [k for k in self.gave_up if k[0] == "unit" and k[1] not in failing]
        for key in cleared:
            del self.gave_up[key]
            self._attempts.pop(key, None)
        if cleared and not self.gave_up and self.status == "DEGRADED":
            self.status = "NOMINAL"

    def _record_event(self, payload: Dict[str, Any]) -> None:
        self.recent_events.append({"ts": round(time.time(), 2), **payload})
        if len(self.recent_events) > 60:
            self.recent_events = self.recent_events[-60:]

    def snapshot_state(self) -> Dict[str, Any]:
        psi = self.observer.read_psi()
        return {
            "service": "cardinal-sao",
            "status": "DEGRADED" if self.update_problems or self.gave_up else self.status,
            "gave_up": sorted(self.gave_up.values()),
            "update_problems": list(self.update_problems),
            "update_pending": self.cfg.update_marker.exists(),
            "monitored": len(self.cfg.core_units) + len(self.cfg.server_units) + len(self.cfg.desktop_ui_components),
            "monitored_services": len(self.cfg.core_units) + len(self.cfg.server_units),
            "monitored_desktop": len(self.cfg.desktop_ui_components),
            "integrity_checked": self.integrity_checked,
            "gaming_mode": self.containment.gaming_mode,
            "uptime_sec": round(time.time() - self.started_at, 1),
            "policy": {
                "full_spectrum_self_healing": FULL_SPECTRUM_SELF_HEALING,
                "core_os_self_healing": True,
                "package_self_healing": PACKAGE_SELF_HEALING,
                "driver_self_healing": DRIVER_SELF_HEALING,
                "server_service_self_healing": True,
                "desktop_ui_self_healing": UI_LAYER_SELF_HEALING,
                "linux_app_self_healing": APP_LAYER_SELF_HEALING,
                "proton_prefix_self_healing": PROTON_PREFIX_SELF_HEALING,
                "cgroup_freeze_supported": True,
                "unsaved_data_whitelist_enabled": True,
            },
            "cgroup_v2": self.containment.is_cgroup_v2_active(),
            "psi": {
                "available": psi.available,
                "cpu_some_avg10": psi.cpu_some_avg10,
                "mem_some_avg10": psi.mem_some_avg10,
                "mem_full_avg10": psi.mem_full_avg10,
                "io_some_avg10": psi.io_some_avg10,
            },
            "counters": {
                "total_recoveries": self.recovery.total_recoveries,
                "core_recoveries": self.recovery.core_recoveries,
                "driver_recoveries": self.recovery.driver_recoveries,
                "ui_recoveries": self.recovery.ui_recoveries,
                "app_recoveries": self.recovery.app_recoveries,
                "proton_recoveries": self.recovery.proton_recoveries,
                "protected_whitelist_skips": self.recovery.protected_whitelist_skips,
            },
            "recent_events": self.recent_events[-10:],
        }

    def _persist_state(self) -> None:
        try:
            self.cfg.state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.cfg.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.snapshot_state(), indent=2), encoding="utf-8")
            tmp.replace(self.cfg.state_file)
        except OSError:
            pass

    async def _handle_event(self, ev: AnomalyEvent) -> None:
        if ev.classification == "NOTICE":
            if ev.target not in self.noticed:  # once per boot: it is information, not a fault to repair
                self.noticed.add(ev.target)
                self._record_event({"notice": ev.target, "detail": ev.detail[:120]})
                self._persist_state()
            return
        fault = FAULT_OF.get(ev.classification)
        if fault is None or not self.may_repair(fault, ev.target):
            return
        self._record_event(ev.to_dict())
        if ev.classification in ("CORE_OS", "SERVER_SERVICE"):
            self.status = "RECOVERING_SYSTEM"
            res = await self.recovery.dispatch_recovery("unit", ev.target)
            self._record_event({"action": res.action, "target": res.target, "succeeded": res.succeeded})
            self.status = "NOMINAL" if res.succeeded else "DEGRADED"

        elif ev.classification == "DRIVER":
            self.status = "RECOVERING_DRIVER"
            res = await self.recovery.dispatch_recovery("driver", ev.target)
            self._record_event({"action": res.action, "target": res.target, "succeeded": res.succeeded})
            self.status = "NOMINAL" if res.succeeded else "DEGRADED"

        elif ev.classification == "DESKTOP_UI":
            self.status = "RECOVERING_UI"
            res = await self.recovery.dispatch_recovery("ui", ev.target)
            self._record_event({"action": res.action, "target": res.target, "succeeded": res.succeeded})
            self.status = "NOMINAL"

        elif ev.classification == "PROTON_APP":
            self.status = "RECOVERING_PROTON"
            action = self.containment.apply_psi_containment(
                self.observer.read_psi().mem_some_avg10, is_proton_event=True
            )
            prefix_target = str(self.cfg.proton_prefix_root / "default")
            res = await self.recovery.dispatch_recovery("proton_prefix", prefix_target)
            self._record_event(
                {
                    "containment": action.action,
                    "action": res.action,
                    "target": res.target,
                    "succeeded": res.succeeded,
                }
            )
            self.status = "NOMINAL"

        elif ev.classification == "LINUX_APP":
            action = self.containment.apply_psi_containment(
                self.observer.read_psi().mem_some_avg10, is_proton_event=False
            )
            res = await self.recovery.dispatch_recovery("app", ev.target)
            self._record_event(
                {
                    "containment": action.action,
                    "action": res.action,
                    "target": res.target,
                    "succeeded": res.succeeded,
                }
            )

        self._persist_state()

    async def _psi_and_unit_loop(self) -> None:
        next_unit_check = 0.0
        while self._running:
            psi = self.observer.read_psi()
            if psi.available and psi.mem_some_avg10 >= self.cfg.psi_memory_critical:
                action = self.containment.apply_psi_containment(psi.mem_some_avg10, is_proton_event=False)
                self._record_event({"containment": action.action, "mem_psi": psi.mem_some_avg10})

            now = self.clock()
            if now >= next_unit_check:
                next_unit_check = now + self.cfg.unit_interval_sec
                anomalies = self.observer.check_monitored_units()
                self.forget_recovered({a.target for a in anomalies})
                for anomaly in anomalies:
                    await self.event_queue.put(anomaly)

            self._persist_state()
            await asyncio.sleep(self.cfg.psi_interval_sec)

    async def _integrity_loop(self) -> None:
        while self._running:
            report = self.integrity.verify()
            self.integrity_checked = report.checked
            if not report.healthy:
                for path in report.corrupted + report.missing:
                    if not self.may_repair("file", path):
                        continue
                    res = await self.recovery.dispatch_recovery("file", path)
                    self._record_event({"integrity_heal": path, "succeeded": res.succeeded})
            await asyncio.sleep(self.cfg.integrity_interval_sec)

    async def _consumer_loop(self) -> None:
        while self._running:
            ev = await self.event_queue.get()
            await self._handle_event(ev)

    def _accept_report(self, kind: str, target: str) -> Dict[str, Any]:
        """A supervisor (e.g. closure-shell-guard) tells Cardinal something it cannot heal by restarting."""
        if kind not in REPORT_KINDS or not DRIVER_TARGET_RE.match(target):
            return {"error": "Unknown report"}
        self.status = "DEGRADED"
        self.update_problems.append(f"{target} keeps crashing")
        self._record_event({"kind": kind, "target": target, "action": "crash loop stopped"})
        self.recovery._audit({"event": "report", "kind": kind, "target": target})
        self._persist_state()
        return {"ok": True, "status": self.status}

    async def post_update_check(self) -> None:
        """After the first reboot that follows an upgrade, verify that nothing was lost."""
        marker = update_check.read_marker(self.cfg.update_marker)
        if marker is None or marker.get("boot_id") == update_check.boot_id(self.system_root):
            return
        await asyncio.sleep(self.cfg.update_check_delay_sec)
        after = update_check.snapshot(self.system_root, self.system_run)
        problems = update_check.evaluate(marker["before"], after)
        if problems:
            self.update_problems += problems
        else:
            try:
                self.cfg.update_marker.unlink()
            except OSError:
                pass
        self._record_event({"kind": "UPDATE_CHECK", "healthy": not problems, "target": "; ".join(problems)})
        self.recovery._audit({"event": "update_check", "healthy": not problems, "problems": problems})
        self._persist_state()

    async def _handle_ipc_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw = await asyncio.wait_for(reader.readline(), timeout=2.0)
            req = json.loads(raw.decode("utf-8")) if raw else {"cmd": "status"}
            cmd = req.get("cmd", "status")
            if cmd == "status":
                resp = self.snapshot_state()
            elif cmd in ("heal", "heal_core"):
                fault_type = str(req.get("fault_type", "cache"))
                target = str(req.get("target", "core"))
                res = await self.recovery.dispatch_recovery(fault_type, target)
                resp = {
                    "fault_type": res.fault_type,
                    "target": res.target,
                    "allowed": res.allowed,
                    "succeeded": res.succeeded,
                    "action": res.action,
                    "message": res.message,
                }
            elif cmd == "verify_integrity":
                rep = self.integrity.verify()
                resp = {"healthy": rep.healthy, "checked": rep.checked, "corrupted": rep.corrupted, "missing": rep.missing}
            elif cmd == "report":
                resp = self._accept_report(str(req.get("kind", "")), str(req.get("target", "")))
            elif cmd == "gaming_mode":
                resp = self.containment.set_gaming_mode(bool(req.get("enabled", True)))
                self._record_event({"gaming_mode": resp.get("gaming_mode")})
                self._persist_state()
            elif cmd == "freeze":
                act = self.containment.freeze_slice(str(req.get("slice", self.cfg.background_slice)))
                resp = {"slice": act.slice_name, "action": act.action, "applied": act.applied, "reason": act.reason}
            elif cmd == "unfreeze":
                act = self.containment.unfreeze_slice(str(req.get("slice", self.cfg.background_slice)))
                resp = {"slice": act.slice_name, "action": act.action, "applied": act.applied, "reason": act.reason}
            else:
                resp = {"error": f"Unknown command: {cmd}"}
            writer.write((json.dumps(resp) + "\n").encode("utf-8"))
            await writer.drain()
        except Exception as exc:
            writer.write((json.dumps({"error": str(exc)}) + "\n").encode("utf-8"))
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def run(self) -> None:
        self.containment.enforce_baseline_protection()
        self.cfg.socket_path.parent.mkdir(parents=True, exist_ok=True)
        if self.cfg.socket_path.exists():
            self.cfg.socket_path.unlink()

        server = await asyncio.start_unix_server(self._handle_ipc_client, path=str(self.cfg.socket_path))
        # Commands run as root: only administrators (wheel) may connect.
        os.chmod(self.cfg.socket_path, 0o660)
        try:
            shutil.chown(self.cfg.socket_path, group="wheel")
        except (LookupError, PermissionError):
            pass
        self._persist_state()

        tasks = [
            asyncio.create_task(self.observer.stream_journal_events(self.event_queue)),
            asyncio.create_task(self._psi_and_unit_loop()),
            asyncio.create_task(self._integrity_loop()),
            asyncio.create_task(self._consumer_loop()),
            asyncio.create_task(self.post_update_check()),
        ]
        try:
            async with server:
                await server.serve_forever()
        except asyncio.CancelledError:
            pass
        finally:
            self._running = False
            for t in tasks:
                t.cancel()
            # let the journal reader terminate its subprocess while the loop is still open
            await asyncio.gather(*tasks, return_exceptions=True)


def main() -> int:
    daemon = CardinalDaemon()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    main_task = loop.create_task(daemon.run())

    def _stop(*_: Any) -> None:
        main_task.cancel()  # run() then cancels its own workers in order

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _stop)
        except NotImplementedError:
            pass

    try:
        loop.run_until_complete(main_task)
    except asyncio.CancelledError:
        pass
    finally:
        loop.run_until_complete(loop.shutdown_asyncgens())
        gc.collect()  # close subprocess transports while the loop can still service them
        loop.run_until_complete(asyncio.sleep(0.05))
        loop.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
