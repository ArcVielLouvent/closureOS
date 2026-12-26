"""Event-driven State Observer for kernel PSI, core/server systemd units, drivers, Desktop UI, Linux apps, and Proton runtimes."""

from __future__ import annotations

import asyncio
import json
import subprocess
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional

from .config import (
    CardinalConfig,
    extract_driver_token,
    is_driver_target,
    is_proton_target,
    is_unsaved_data_protected,
)


@dataclass
class PsiMetrics:
    cpu_some_avg10: float = 0.0
    mem_some_avg10: float = 0.0
    mem_full_avg10: float = 0.0
    io_some_avg10: float = 0.0
    available: bool = False


@dataclass
class AnomalyEvent:
    source: str
    classification: str  # "CORE_OS" | "SERVER_SERVICE" | "DRIVER" | "DESKTOP_UI" | "PROTON_APP" | "LINUX_APP"
    severity: str        # "WARN" | "CRITICAL"
    target: str
    detail: str
    is_proton: bool = False
    unsaved_data_protected: bool = False

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def _parse_psi_file(path: Path) -> Dict[str, float]:
    values = {"some_avg10": 0.0, "full_avg10": 0.0}
    if not path.exists():
        return values
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if not parts:
                continue
            kind = parts[0]
            for kv in parts[1:]:
                if kv.startswith("avg10="):
                    val = float(kv.split("=", 1)[1])
                    if kind == "some":
                        values["some_avg10"] = val
                    elif kind == "full":
                        values["full_avg10"] = val
    except Exception:
        pass
    return values


class StateObserver:
    """Passively observes kernel PSI, core/server units, drivers, Desktop UI, Linux apps, and Proton runtimes."""

    def __init__(self, cfg: CardinalConfig) -> None:
        self.cfg = cfg

    def read_psi(self) -> PsiMetrics:
        proc_psi = Path("/proc/pressure")
        if not proc_psi.exists():
            return PsiMetrics(available=False)
        cpu = _parse_psi_file(proc_psi / "cpu")
        mem = _parse_psi_file(proc_psi / "memory")
        io = _parse_psi_file(proc_psi / "io")
        return PsiMetrics(
            cpu_some_avg10=cpu["some_avg10"],
            mem_some_avg10=mem["some_avg10"],
            mem_full_avg10=mem["full_avg10"],
            io_some_avg10=io["some_avg10"],
            available=True,
        )

    def check_monitored_units(self) -> List[AnomalyEvent]:
        anomalies: List[AnomalyEvent] = []
        for unit in self.cfg.core_units:
            ev = self._probe_unit(unit, classification="CORE_OS", only_if_enabled=False)
            if ev:
                anomalies.append(ev)

        for unit in self.cfg.server_units:
            ev = self._probe_unit(unit, classification="SERVER_SERVICE", only_if_enabled=True)
            if ev:
                anomalies.append(ev)
        return anomalies

    def _probe_unit(self, unit: str, classification: str, only_if_enabled: bool) -> Optional[AnomalyEvent]:
        try:
            res = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, timeout=3)
            status = res.stdout.strip()
            if status == "failed":
                return AnomalyEvent(
                    source="systemd",
                    classification=classification,
                    severity="CRITICAL",
                    target=unit,
                    detail=f"Unit {unit} entered failed state",
                )
            if status == "inactive" and not only_if_enabled:
                exists = subprocess.run(["systemctl", "status", unit], capture_output=True, text=True, timeout=3)
                if "could not be found" not in exists.stderr.lower() and exists.returncode != 4:
                    return AnomalyEvent(
                        source="systemd",
                        classification=classification,
                        severity="CRITICAL",
                        target=unit,
                        detail=f"Core unit {unit} reported state={status}",
                    )
        except Exception:
            pass
        return None

    def classify_log_line(self, unit_or_comm: str, message: str) -> Optional[AnomalyEvent]:
        low_msg = message.lower()
        target = unit_or_comm or "unknown"
        is_proton = is_proton_target(target) or is_proton_target(message)
        protected = is_unsaved_data_protected(target)

        crash_markers = (
            "out of memory",
            "oom-killer",
            "segfault",
            "core dumped",
            "killed process",
            "unhandled exception",
            "hung task",
            "wineserver: error",
            "dxvk: err",
            "vkd3d: err",
            "failed with result",
            "firmware: failed to load",
            "gpu reset",
            "ring gfx timeout",
            "device not responding",
            "probe failed",
            "hardware error",
            "driver error",
        )
        if not any(k in low_msg for k in crash_markers):
            return None

        if is_proton:
            return AnomalyEvent(
                source="journald",
                classification="PROTON_APP",
                severity="CRITICAL",
                target=target,
                detail=message[:240],
                is_proton=True,
                unsaved_data_protected=False,
            )

        if any(ui in target or ui in message for ui in self.cfg.desktop_ui_components):
            return AnomalyEvent(
                source="journald",
                classification="DESKTOP_UI",
                severity="CRITICAL",
                target=target,
                detail=message[:240],
                is_proton=False,
                unsaved_data_protected=False,
            )

        if target in self.cfg.server_units:
            return AnomalyEvent(
                source="journald",
                classification="SERVER_SERVICE",
                severity="CRITICAL",
                target=target,
                detail=message[:240],
                is_proton=False,
                unsaved_data_protected=False,
            )

        if target in self.cfg.core_units or target.startswith("systemd-"):
            return AnomalyEvent(
                source="journald",
                classification="CORE_OS",
                severity="CRITICAL",
                target=target,
                detail=message[:240],
                is_proton=False,
                unsaved_data_protected=False,
            )

        if is_driver_target(target) or (target == "kernel" and is_driver_target(message)):
            driver_name = extract_driver_token(target) or extract_driver_token(message) or target
            return AnomalyEvent(
                source="journald",
                classification="DRIVER",
                severity="CRITICAL",
                target=driver_name,
                detail=message[:240],
                is_proton=False,
                unsaved_data_protected=False,
            )

        return AnomalyEvent(
            source="journald",
            classification="LINUX_APP",
            severity="WARN",
            target=target,
            detail=message[:240],
            is_proton=False,
            unsaved_data_protected=protected,
        )

    async def stream_journal_events(self, queue: "asyncio.Queue[AnomalyEvent]") -> None:
        """Asynchronously tails journald JSON output with automatic reconnect on EOF."""
        cmd = ["journalctl", "-f", "-n", "0", "-o", "json", "-p", "err..emerg"]
        while True:
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
            except FileNotFoundError:
                return

            assert proc.stdout is not None
            try:
                while True:
                    raw = await proc.stdout.readline()
                    if not raw:
                        break
                    try:
                        entry = json.loads(raw.decode("utf-8", errors="ignore"))
                        unit = entry.get("_SYSTEMD_UNIT") or entry.get("SYSLOG_IDENTIFIER") or entry.get("_COMM") or "kernel"
                        msg = str(entry.get("MESSAGE", ""))
                        ev = self.classify_log_line(str(unit), msg)
                        if ev is not None:
                            await queue.put(ev)
                    except Exception:
                        continue
            finally:
                if proc.returncode is None:
                    proc.terminate()
                    try:
                        await asyncio.wait_for(proc.wait(), timeout=2.0)
                    except asyncio.TimeoutError:
                        proc.kill()
                # drain to EOF so the pipe is closed while the event loop still exists
                try:
                    await asyncio.wait_for(proc.stdout.read(), timeout=1.0)
                except (asyncio.TimeoutError, OSError, RuntimeError):
                    pass
            await asyncio.sleep(2.0)
