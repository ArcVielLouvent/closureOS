"""Event-driven State Observer for kernel PSI, core/server systemd units, drivers, Desktop UI, Linux apps, and Proton runtimes."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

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


APP_CRASH_MARKERS = ("out of memory", "oom-killer", "segfault", "core dumped", "killed process",
                     "unhandled exception")
UNIT_SUFFIXES = (".service", ".mount", ".socket", ".scope", ".timer", ".device", ".target", ".swap", ".path")
KERNEL_CRASH_RE = re.compile(r"Killed process \d+ \((?P<oom>[^)]+)\)|^(?P<seg>[\w.+-]+)\[\d+\]: segfault")


def journal_target(entry: Dict[str, object]) -> str:
    """Who a journal entry is about. systemd (PID 1) reports on behalf of the unit named in UNIT."""
    for key in ("UNIT", "USER_UNIT", "_SYSTEMD_UNIT", "SYSLOG_IDENTIFIER", "_COMM"):
        value = str(entry.get(key) or "")
        # a session scope is the login, not the program that spoke
        if value and not (key == "_SYSTEMD_UNIT" and value.endswith(".scope")):
            return value
    return "kernel"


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
        self.run = subprocess.run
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
        """One `systemctl show` for every managed unit (one process per unit cost real CPU on a 2-core APU)."""
        watched = [(u, "CORE_OS", False) for u in self.cfg.core_units]
        watched += [(u, "SERVER_SERVICE", True) for u in self.cfg.server_units]
        states = self._unit_states([u for u, _, _ in watched])
        anomalies: List[AnomalyEvent] = []
        booting: Optional[bool] = None
        for unit, classification, only_if_enabled in watched:
            load, active, job = states.get(unit, ("not-found", "unknown", ""))
            if load == "not-found":
                continue
            if active == "failed":
                detail = f"Unit {unit} entered failed state"
            elif active == "inactive" and not only_if_enabled:
                # not down, only not up yet: queued to start, or the machine is still booting
                if booting is None:
                    booting = self._still_booting()
                if job or booting:
                    continue
                detail = f"Core unit {unit} reported state={active}"
            else:
                continue
            anomalies.append(AnomalyEvent(source="systemd", classification=classification, severity="CRITICAL",
                                          target=unit, detail=detail))
        return anomalies

    def _still_booting(self) -> bool:
        try:
            res = self.run(["systemctl", "is-system-running"], capture_output=True, text=True, timeout=5)
        except Exception:
            return False
        return res.stdout.strip() in ("initializing", "starting")

    def _unit_states(self, units: List[str]) -> Dict[str, Tuple[str, str, str]]:
        """{unit: (LoadState, ActiveState, queued job)}"""
        try:
            res = self.run(["systemctl", "show", "--property=Id,LoadState,ActiveState,Job", *units],
                           capture_output=True, text=True, timeout=5)
        except Exception:
            return {}
        states: Dict[str, Tuple[str, str, str]] = {}
        # one block per unit, in the order asked
        for unit, block in zip(units, res.stdout.strip().split("\n\n")):
            fields = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
            states[unit] = (fields.get("LoadState", "not-found"), fields.get("ActiveState", "unknown"), fields.get("Job", ""))
        return states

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

        # The kernel names the crashed program inside the message, not in the unit field.
        if target == "kernel":
            crashed = KERNEL_CRASH_RE.search(message)
            if crashed:
                target = crashed.group("oom") or crashed.group("seg")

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

        # A service outside the managed list, or a device that could not start: tell the user, repair nothing.
        app_crashed = any(k in low_msg for k in APP_CRASH_MARKERS)
        if target == "kernel" or target.endswith(UNIT_SUFFIXES) or not app_crashed:
            return AnomalyEvent(source="journald", classification="NOTICE", severity="WARN",
                                target=target, detail=message[:240])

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
                        unit = journal_target(entry)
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
