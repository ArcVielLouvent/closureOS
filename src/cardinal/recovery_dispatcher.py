"""Full-Spectrum Asynchronous Recovery Dispatcher for Closure OS (Arch Minimal: Core OS + pacman + Drivers + UI + Apps + Server + Proton)."""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from dataclasses import dataclass
from typing import Dict

from .config import CardinalConfig, is_unsaved_data_protected

DRIVER_TARGET_RE = re.compile(r"^[a-zA-Z0-9_.-]+$")


AUDIT_MAX_BYTES = 5 * 1024 * 1024

@dataclass
class RecoveryResult:
    fault_type: str
    target: str
    allowed: bool
    succeeded: bool
    action: str
    message: str


# exit code of heal_core.sh when it looked and found nothing to fix (never counted as a repair)
NOTHING_TO_REPAIR = 10


class RecoveryDispatcher:
    """
    Executes autonomous self-healing across every layer of Closure OS:
      - `unit`         : restarts failed Core OS or enabled Server OS systemd units
      - `file`         : restores tampered/missing core OS files from immutable golden backups
      - `package`      : verifies Arch Linux package integrity (`pacman -Qkk` / `pacman -Dk`) & repairs broken packages
      - `driver`       : verifies hardware/udev subsystems & safely reloads recoverable kernel drivers
      - `cache`        : cleans safe temporary OS, journal, and stale app caches
      - `ui`           : restarts crashed Closure Desktop UI components (Quickshell, swaybg, dunst, SysMon)
      - `app`          : recovers hung/crashed Linux apps while protecting unsaved-data editors via whitelist
      - `proton_prefix`: isolated Proton prefix self-healing (scoped wineserver cleanup, stale locks & shader caches)
    """

    def __init__(self, cfg: CardinalConfig) -> None:
        self.cfg = cfg
        self.core_recoveries: int = 0
        self.driver_recoveries: int = 0
        self.ui_recoveries: int = 0
        self.app_recoveries: int = 0
        self.proton_recoveries: int = 0
        self.protected_whitelist_skips: int = 0

    @property
    def total_recoveries(self) -> int:
        return (
            self.core_recoveries
            + self.driver_recoveries
            + self.ui_recoveries
            + self.app_recoveries
            + self.proton_recoveries
        )

    def _audit(self, record: Dict[str, object]) -> None:
        try:
            self.cfg.audit_log.parent.mkdir(parents=True, exist_ok=True)
            # keep one previous file: a noisy machine must not fill its own disk with the log
            if self.cfg.audit_log.exists() and self.cfg.audit_log.stat().st_size > AUDIT_MAX_BYTES:
                self.cfg.audit_log.replace(self.cfg.audit_log.with_name(self.cfg.audit_log.name + ".1"))
            with self.cfg.audit_log.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.time(), **record}) + "\n")
        except OSError:
            pass

    async def dispatch_recovery(self, fault_type: str, target: str) -> RecoveryResult:
        valid_types = ("unit", "file", "package", "driver", "cache", "ui", "app", "proton_prefix")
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

        if fault_type in ("file", "proton_prefix") and (
            not target.startswith("/") or os.path.normpath(target) != target
        ):
            res = RecoveryResult(
                fault_type=fault_type,
                target=target,
                allowed=False,
                succeeded=False,
                action="INVALID_PATH_TARGET",
                message="Recovery paths must be absolute and must not contain '..' or redundant parts.",
            )
            self._audit({"event": "recovery_rejected", "fault_type": fault_type, "target": target, "action": res.action})
            return res

        if fault_type == "driver" and target not in ("verify", "all") and not DRIVER_TARGET_RE.match(target):
            res = RecoveryResult(
                fault_type=fault_type,
                target=target,
                allowed=False,
                succeeded=False,
                action="INVALID_DRIVER_TARGET",
                message=f"Driver target '{target}' contains unsupported characters.",
            )
            self._audit({"event": "recovery_rejected", "fault_type": fault_type, "target": target, "action": res.action})
            return res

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
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=45.0)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            res = RecoveryResult(
                fault_type=fault_type,
                target=target,
                allowed=True,
                succeeded=False,
                action="HEAL_TIMEOUT",
                message=f"Recovery helper timed out after 45s for {fault_type}:{target}",
            )
            self._audit({"event": "recovery_timeout", "fault_type": fault_type, "target": target})
            return res

        if proc.returncode == NOTHING_TO_REPAIR:
            res = RecoveryResult(
                fault_type=fault_type,
                target=target,
                allowed=True,
                succeeded=True,
                action="NOTHING_TO_REPAIR",
                message=stdout.decode("utf-8", errors="ignore").strip(),
            )
            self._audit({"event": "nothing_to_repair", "fault_type": fault_type, "target": target})
            return res

        ok = proc.returncode == 0
        if ok:
            if fault_type in ("unit", "file", "package", "cache"):
                self.core_recoveries += 1
            elif fault_type == "driver":
                self.driver_recoveries += 1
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

    async def dispatch_core_recovery(self, fault_type: str, target: str) -> RecoveryResult:
        return await self.dispatch_recovery(fault_type, target)
