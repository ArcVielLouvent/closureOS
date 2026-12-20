"""Asynchronous Core OS Recovery Dispatcher with hard Wine/Proton non-interference guard."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Dict

from .config import CardinalConfig, WINE_PROTON_NO_AUTO_RECOVERY, is_wine_proton_target


@dataclass
class RecoveryResult:
    target: str
    allowed: bool
    succeeded: bool
    action: str
    message: str


class RecoveryDispatcher:
    """
    Executes autonomous background recovery helpers strictly for main Closure OS faults.
    HARD INVARIANT: Any request targeting Wine/Proton is rejected immediately with zero interference.
    """

    def __init__(self, cfg: CardinalConfig) -> None:
        self.cfg = cfg
        self.recovery_count: int = 0
        self.blocked_wine_attempts: int = 0

    def _audit(self, record: Dict[str, object]) -> None:
        try:
            self.cfg.audit_log.parent.mkdir(parents=True, exist_ok=True)
            with self.cfg.audit_log.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.time(), **record}) + "\n")
        except OSError:
            pass

    async def dispatch_core_recovery(self, fault_type: str, target: str) -> RecoveryResult:
        # HARD LOCKED GUARD: Never auto-recover Wine/Proton
        if WINE_PROTON_NO_AUTO_RECOVERY and is_wine_proton_target(target):
            self.blocked_wine_attempts += 1
            res = RecoveryResult(
                target=target,
                allowed=False,
                succeeded=False,
                action="REJECTED_POLICY_WINE_NON_INTERFERENCE",
                message="Cardinal policy strictly forbids auto-recovery or modification of Wine/Proton runtime.",
            )
            self._audit({"event": "recovery_blocked", "fault_type": fault_type, "target": target, "action": res.action})
            return res

        # Validate target belongs to core OS domain
        if fault_type == "unit" and target not in self.cfg.core_units:
            res = RecoveryResult(
                target=target,
                allowed=False,
                succeeded=False,
                action="SKIPPED_NON_CORE_UNIT",
                message=f"Unit {target} is outside Closure OS core unit whitelist.",
            )
            self._audit({"event": "recovery_skipped", "target": target, "action": res.action})
            return res

        if not self.cfg.recovery_script.exists():
            res = RecoveryResult(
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
            self.recovery_count += 1

        res = RecoveryResult(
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
                "message": res.message[:200],
            }
        )
        return res
