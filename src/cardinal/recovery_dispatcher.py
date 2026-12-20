"""Full-Spectrum Asynchronous Recovery Dispatcher for Closure OS (Core OS + UI + Apps + Server + Proton Prefixes)."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Dict

from .config import CardinalConfig, is_unsaved_data_protected


@dataclass
class RecoveryResult:
    fault_type: str
    target: str
    allowed: bool
    succeeded: bool
    action: str
    message: str


class RecoveryDispatcher:
    """
    Executes autonomous self-healing across every layer of Closure OS:
      - `unit`: restarts failed Core OS or enabled Server OS systemd units
      - `file`: restores tampered/missing core OS files from immutable golden backups
      - `cache`: cleans safe temporary OS, journal, and stale app caches
      - `ui`: restarts crashed Closure Desktop UI widgets (Dock, HUD, Companion, Picom)
      - `app`: recovers hung/crashed Linux apps while protecting unsaved-data editors via whitelist
      - `proton_prefix`: performs isolated Proton prefix self-healing (terminates hung wineserver
        scoped to that prefix, purges stale locks & corrupted DXVK/VKD3D shader caches, repairs prefix layout)
    """

    def __init__(self, cfg: CardinalConfig) -> None:
        self.cfg = cfg
        self.core_recoveries: int = 0
        self.ui_recoveries: int = 0
        self.app_recoveries: int = 0
        self.proton_recoveries: int = 0
        self.protected_whitelist_skips: int = 0

    @property
    def total_recoveries(self) -> int:
        return self.core_recoveries + self.ui_recoveries + self.app_recoveries + self.proton_recoveries

    def _audit(self, record: Dict[str, object]) -> None:
        try:
            self.cfg.audit_log.parent.mkdir(parents=True, exist_ok=True)
            with self.cfg.audit_log.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.time(), **record}) + "\n")
        except OSError:
            pass

    async def dispatch_recovery(self, fault_type: str, target: str) -> RecoveryResult:
        # 1. Validate allowed fault types
        valid_types = ("unit", "file", "cache", "ui", "app", "proton_prefix")
        if fault_type not in valid_types:
            res = RecoveryResult(
                fault_type=fault_type,
                target=target,
                allowed=False,
                succeeded=False,
                action="UNSUPPORTED_FAULT_TYPE",
                message=f"Unsupported recovery fault_type '{fault_type}'. Expected one of {valid_types}.",
            )
            self._audit({"event": "recovery_rejected", "fault_type": fault_type, "target": target, "action": res.action})
            return res

        # 2. Enforce unit allowlist (Core OS + Server OS units)
        if fault_type == "unit":
            allowed_units = set(self.cfg.core_units) | set(self.cfg.server_units)
            if target not in allowed_units:
                res = RecoveryResult(
                    fault_type=fault_type,
                    target=target,
                    allowed=False,
                    succeeded=False,
                    action="SKIPPED_UNLISTED_UNIT",
                    message=f"Unit {target} is outside Closure OS managed Core/Server unit list.",
                )
                self._audit({"event": "recovery_skipped", "target": target, "action": res.action})
                return res

        # 3. Unsaved-data whitelist protection for interactive editors (VS Code, vim, LibreOffice, etc.)
        if fault_type == "app" and is_unsaved_data_protected(target):
            self.protected_whitelist_skips += 1
            res = RecoveryResult(
                fault_type=fault_type,
                target=target,
                allowed=False,
                succeeded=False,
                action="PROTECTED_UNSAVED_DATA_WHITELIST",
                message=(
                    f"Application '{target}' is protected by unsaved-data whitelist; "
                    "skipping destructive restart and keeping gentle cgroup containment."
                ),
            )
            self._audit({"event": "recovery_whitelist_protected", "target": target, "action": res.action})
            return res

        # 4. Execute recovery helper
        if not self.cfg.recovery_script.exists():
            res = RecoveryResult(
                fault_type=fault_type,
                target=target,
                allowed=True,
                succeeded=False,
                action="MISSING_HELPER",
                message=f"Recovery helper not found at {self.cfg.recovery_script}",
            )
            self._audit({"event": "recovery_error", "target": target, "message": res.message})
            return res

        proc = await asyncio.create_subprocess_exec(
            str(self.cfg.recovery_script),
            fault_type,
            target,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        ok = proc.returncode == 0
        if ok:
            if fault_type in ("unit", "file", "cache"):
                self.core_recoveries += 1
            elif fault_type == "ui":
                self.ui_recoveries += 1
            elif fault_type == "app":
                self.app_recoveries += 1
            elif fault_type == "proton_prefix":
                self.proton_recoveries += 1

        res = RecoveryResult(
            fault_type=fault_type,
            target=target,
            allowed=True,
            succeeded=ok,
            action=f"HEAL_{fault_type.upper()}",
            message=(stdout.decode("utf-8", errors="ignore").strip() or stderr.decode("utf-8", errors="ignore").strip()),
        )
        self._audit(
            {
                "event": "recovery_executed",
                "fault_type": fault_type,
                "target": target,
                "succeeded": ok,
                "message": res.message[:240],
            }
        )
        return res

    # Backward-compatible alias
    async def dispatch_core_recovery(self, fault_type: str, target: str) -> RecoveryResult:
        return await self.dispatch_recovery(fault_type, target)
