#!/usr/bin/env python3
"""
Cardinal SAO Main Event-Driven Daemon for Closure OS.
Runs passively under systemd, exposes a lightweight UNIX socket JSON API for Closure HUD & Companion,
and enforces autonomous core OS self-healing with zero Wine/Proton runtime interference.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

from .config import CardinalConfig, WINE_PROTON_NO_AUTO_RECOVERY
from .containment_controller import ContainmentController
from .integrity_checker import IntegrityChecker
from .recovery_dispatcher import RecoveryDispatcher
from .state_observer import AnomalyEvent, StateObserver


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

    def _record_event(self, payload: Dict[str, Any]) -> None:
        self.recent_events.append({"ts": round(time.time(), 2), **payload})
        if len(self.recent_events) > 50:
            self.recent_events = self.recent_events[-50:]

    def snapshot_state(self) -> Dict[str, Any]:
        psi = self.observer.read_psi()
        return {
            "service": "cardinal-sao",
            "status": self.status,
            "uptime_sec": round(time.time() - self.started_at, 1),
            "policy_locked": {
                "core_os_self_healing": True,
                "wine_proton_no_auto_recovery": WINE_PROTON_NO_AUTO_RECOVERY,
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
                "core_recoveries": self.recovery.recovery_count,
                "blocked_wine_recovery_attempts": self.recovery.blocked_wine_attempts,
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
        self._record_event(ev.to_dict())
        if ev.classification == "CORE_OS":
            self.status = "RECOVERING_CORE"
            res = await self.recovery.dispatch_core_recovery("unit", ev.target)
            self._record_event({"action": res.action, "target": res.target, "succeeded": res.succeeded})
            self.status = "NOMINAL" if res.succeeded else "DEGRADED"
        elif ev.classification == "APP_LAYER":
            action = self.containment.apply_psi_containment(
                self.observer.read_psi().mem_some_avg10,
                is_wine_event=ev.is_wine_proton,
            )
            self._record_event({"containment": action.action, "slice": action.slice_name, "reason": action.reason})
        self._persist_state()

    async def _psi_and_unit_loop(self) -> None:
        while self._running:
            psi = self.observer.read_psi()
            if psi.available and psi.mem_some_avg10 >= self.cfg.psi_memory_critical:
                action = self.containment.apply_psi_containment(psi.mem_some_avg10, is_wine_event=False)
                self._record_event({"containment": action.action, "mem_psi": psi.mem_some_avg10})

            for anomaly in self.observer.check_core_units():
                await self.event_queue.put(anomaly)

            self._persist_state()
            await asyncio.sleep(self.cfg.psi_interval_sec)

    async def _integrity_loop(self) -> None:
        while self._running:
            report = self.integrity.verify()
            if not report.healthy:
                for path in report.corrupted + report.missing:
                    res = await self.recovery.dispatch_core_recovery("file", path)
                    self._record_event({"integrity_heal": path, "succeeded": res.succeeded})
            await asyncio.sleep(self.cfg.integrity_interval_sec)

    async def _consumer_loop(self) -> None:
        while self._running:
            ev = await self.event_queue.get()
            await self._handle_event(ev)

    async def _handle_ipc_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw = await asyncio.wait_for(reader.readline(), timeout=2.0)
            req = json.loads(raw.decode("utf-8")) if raw else {"cmd": "status"}
            cmd = req.get("cmd", "status")
            if cmd == "status":
                resp = self.snapshot_state()
            elif cmd == "heal_core":
                target = str(req.get("target", "cache"))
                res = await self.recovery.dispatch_core_recovery(str(req.get("fault_type", "cache")), target)
                resp = {
                    "allowed": res.allowed,
                    "succeeded": res.succeeded,
                    "action": res.action,
                    "message": res.message,
                }
            elif cmd == "verify_integrity":
                rep = self.integrity.verify()
                resp = {"healthy": rep.healthy, "checked": rep.checked, "corrupted": rep.corrupted, "missing": rep.missing}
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
        os.chmod(self.cfg.socket_path, 0o666)
        self._persist_state()

        tasks = [
            asyncio.create_task(self.observer.stream_journal_events(self.event_queue)),
            asyncio.create_task(self._psi_and_unit_loop()),
            asyncio.create_task(self._integrity_loop()),
            asyncio.create_task(self._consumer_loop()),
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


def main() -> int:
    daemon = CardinalDaemon()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def _stop(*_: Any) -> None:
        for task in asyncio.all_tasks(loop):
            task.cancel()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _stop)
        except NotImplementedError:
            pass

    try:
        loop.run_until_complete(daemon.run())
    except asyncio.CancelledError:
        pass
    finally:
        loop.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
