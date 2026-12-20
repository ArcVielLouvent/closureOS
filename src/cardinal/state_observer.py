"""Event-driven State Observer for kernel PSI, systemd core units, and journald anomalies."""

from __future__ import annotations

import asyncio
import json
import subprocess
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional

from .config import CardinalConfig, is_wine_proton_target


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
    classification: str  # "CORE_OS" | "APP_LAYER"
    severity: str        # "WARN" | "CRITICAL"
    target: str
    detail: str
    is_wine_proton: bool = False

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
    """Passively observes kernel PSI, core systemd units, and system logs without blocking syscalls."""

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

    def check_core_units(self) -> List[AnomalyEvent]:
        anomalies: List[AnomalyEvent] = []
        for unit in self.cfg.core_units:
            try:
                res = subprocess.run(
                    ["systemctl", "is-active", unit],
                    capture_output=True,
                    text=True,
                    timeout=3,
                )
                status = res.stdout.strip()
                if status in ("failed", "inactive"):
                    # Only flag units that exist on this installation
                    exists = subprocess.run(
                        ["systemctl", "status", unit],
                        capture_output=True,
                        text=True,
                        timeout=3,
                    )
                    if "could not be found" not in exists.stderr.lower() and exists.returncode != 4:
                        anomalies.append(
                            AnomalyEvent(
                                source="systemd",
                                classification="CORE_OS",
                                severity="CRITICAL",
                                target=unit,
                                detail=f"Core systemd unit reported state={status}",
                                is_wine_proton=False,
                            )
                        )
            except Exception:
                continue
        return anomalies

    def classify_log_line(self, unit_or_comm: str, message: str) -> Optional[AnomalyEvent]:
        low_msg = message.lower()
        target = unit_or_comm or "unknown"
        is_wine = is_wine_proton_target(target) or is_wine_proton_target(message)

        # Kernel / OOM / Crash signatures
        if any(k in low_msg for k in ("out of memory", "oom-killer", "segfault", "core dumped", "killed process")):
            if is_wine:
                return AnomalyEvent(
                    source="journald",
                    classification="APP_LAYER",
                    severity="WARN",
                    target=target,
                    detail=message[:240],
                    is_wine_proton=True,
                )
            if target in self.cfg.core_units or target.startswith("systemd-"):
                return AnomalyEvent(
                    source="journald",
                    classification="CORE_OS",
                    severity="CRITICAL",
                    target=target,
                    detail=message[:240],
                    is_wine_proton=False,
                )
            return AnomalyEvent(
                source="journald",
                classification="APP_LAYER",
                severity="WARN",
                target=target,
                detail=message[:240],
                is_wine_proton=False,
            )
        return None

    async def stream_journal_events(self, queue: "asyncio.Queue[AnomalyEvent]") -> None:
        """Asynchronously tails journald JSON output with zero busy-wait CPU load."""
        cmd = ["journalctl", "-f", "-n", "0", "-o", "json", "-p", "err..emerg"]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except FileNotFoundError:
            return

        assert proc.stdout is not None
        while True:
            raw = await proc.stdout.readline()
            if not raw:
                await asyncio.sleep(1.0)
                continue
            try:
                entry = json.loads(raw.decode("utf-8", errors="ignore"))
                unit = entry.get("_SYSTEMD_UNIT") or entry.get("SYSLOG_IDENTIFIER") or entry.get("_COMM") or "kernel"
                msg = str(entry.get("MESSAGE", ""))
                ev = self.classify_log_line(str(unit), msg)
                if ev is not None:
                    await queue.put(ev)
            except Exception:
                continue
