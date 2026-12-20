"""cgroups v2 Containment Controller — CPUWeight throttling, cgroup.freeze, and Gaming Mode."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict

from .config import CardinalConfig


@dataclass
class ContainmentAction:
    slice_name: str
    action: str
    applied: bool
    reason: str


class ContainmentController:
    """
    Manages unified cgroups v2 hierarchies across the entire OS:
      - system.slice: guaranteed priority for kernel/UI/Cardinal responsiveness
      - closure-services.slice: protected priority for Server Mode workloads
      - closure-apps.slice: dynamic CPUWeight throttling for background Linux apps during PSI spikes
      - closure-background.slice: freezable via `cgroup.freeze` in Gaming Mode or runaway loops
      - closure-proton.slice: isolated containment for Proton prefixes during runaway loops or crashes
    """

    def __init__(self, cfg: CardinalConfig) -> None:
        self.cfg = cfg
        self.gaming_mode: bool = False

    def is_cgroup_v2_active(self) -> bool:
        return (self.cfg.cgroup_root / "cgroup.controllers").exists()

    def _ensure_slice_present(self, slice_name: str) -> None:
        """Materializes a configured systemd slice on live cgroups v2 if not yet instantiated."""
        if self.cfg.cgroup_root != Path("/sys/fs/cgroup"):
            return
        slice_dir = self.cfg.cgroup_root / slice_name
        if not slice_dir.exists() and shutil.which("systemctl"):
            try:
                subprocess.run(["systemctl", "start", slice_name], capture_output=True, timeout=3)
            except Exception:
                pass

    def _write_cgroup(self, slice_name: str, attr: str, value: str) -> bool:
        self._ensure_slice_present(slice_name)
        target = self.cfg.cgroup_root / slice_name / attr
        if not target.exists():
            return False
        try:
            target.write_text(f"{value}\n", encoding="utf-8")
            return True
        except (PermissionError, OSError):
            return False

    def enforce_baseline_protection(self) -> Dict[str, bool]:
        if not self.is_cgroup_v2_active():
            return {"cgroup_v2": False}
        return {
            "cgroup_v2": True,
            "core_cpu_weight": self._write_cgroup(self.cfg.core_slice, "cpu.weight", "200"),
            "services_cpu_weight": self._write_cgroup(self.cfg.services_slice, "cpu.weight", "140"),
            "apps_cpu_weight": self._write_cgroup(self.cfg.apps_slice, "cpu.weight", "100"),
            "background_cpu_weight": self._write_cgroup(self.cfg.background_slice, "cpu.weight", "40"),
            "proton_cpu_weight": self._write_cgroup(self.cfg.proton_slice, "cpu.weight", "90"),
        }

    def freeze_slice(self, slice_name: str, reason: str = "Containment freeze") -> ContainmentAction:
        """Freezes a non-core cgroups v2 slice using cgroup.freeze=1 (NEVER freezes system.slice)."""
        if slice_name == self.cfg.core_slice:
            return ContainmentAction(
                slice_name=slice_name,
                action="REJECTED_CORE_FREEZE",
                applied=False,
                reason="Refused to freeze protected system.slice.",
            )
        applied = self._write_cgroup(slice_name, "cgroup.freeze", "1")
        return ContainmentAction(
            slice_name=slice_name,
            action="CGROUP_FREEZE",
            applied=applied,
            reason=reason,
        )

    def unfreeze_slice(self, slice_name: str, reason: str = "Containment thaw") -> ContainmentAction:
        applied = self._write_cgroup(slice_name, "cgroup.freeze", "0")
        return ContainmentAction(
            slice_name=slice_name,
            action="CGROUP_UNFREEZE",
            applied=applied,
            reason=reason,
        )

    def set_gaming_mode(self, enabled: bool) -> Dict[str, object]:
        """In Gaming Mode: freezes closure-background.slice and boosts closure-proton.slice CPU weight."""
        self.gaming_mode = enabled
        if enabled:
            frz = self.freeze_slice(self.cfg.background_slice, "Gaming Mode active: paused non-essential background slice")
            boost = self._write_cgroup(self.cfg.proton_slice, "cpu.weight", "160")
            return {
                "ok": True,
                "gaming_mode": True,
                "background_freeze_action": frz.action,
                "background_freeze_applied": frz.applied,
                "proton_boost_applied": boost,
            }
        thaw = self.unfreeze_slice(self.cfg.background_slice, "Gaming Mode exited: resumed background slice")
        norm = self._write_cgroup(self.cfg.proton_slice, "cpu.weight", "90")
        return {
            "ok": True,
            "gaming_mode": False,
            "background_thaw_action": thaw.action,
            "background_thaw_applied": thaw.applied,
            "proton_normal_applied": norm,
        }

    def apply_psi_containment(self, mem_some_avg10: float, is_proton_event: bool = False) -> ContainmentAction:
        if is_proton_event:
            applied = self._write_cgroup(self.cfg.proton_slice, "cpu.weight", "55")
            return ContainmentAction(
                slice_name=self.cfg.proton_slice,
                action="ISOLATE_PROTON_SLICE",
                applied=applied,
                reason="Isolated Proton slice ceiling while Cardinal performs prefix self-healing",
            )

        if mem_some_avg10 >= self.cfg.psi_memory_critical:
            applied = self._write_cgroup(self.cfg.apps_slice, "cpu.weight", "40")
            self.freeze_slice(self.cfg.background_slice, f"Critical PSI memory stall ({mem_some_avg10:.1f}%)")
            return ContainmentAction(
                slice_name=self.cfg.apps_slice,
                action="THROTTLE_AND_FREEZE_BACKGROUND",
                applied=applied,
                reason=f"PSI memory pressure critical ({mem_some_avg10:.2f}%)",
            )

        return ContainmentAction(
            slice_name=self.cfg.apps_slice,
            action="NOMINAL",
            applied=True,
            reason="Resource pressure within nominal envelope",
        )
