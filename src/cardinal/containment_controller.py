"""cgroups v2 Containment Controller — shields system.slice while balancing Server, Linux Apps, and Proton slices."""

from __future__ import annotations

from dataclasses import dataclass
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
      - closure-proton.slice: isolated containment for Proton prefixes during runaway loops or crashes
    """

    def __init__(self, cfg: CardinalConfig) -> None:
        self.cfg = cfg

    def is_cgroup_v2_active(self) -> bool:
        return (self.cfg.cgroup_root / "cgroup.controllers").exists()

    def _write_cgroup(self, slice_name: str, attr: str, value: str) -> bool:
        target = self.cfg.cgroup_root / slice_name / attr
        if not target.exists():
            return False
        try:
            target.write_text(f"{value}\n", encoding="utf-8")
            return True
        except (PermissionError, OSError):
            return False

    def enforce_baseline_protection(self) -> Dict[str, bool]:
        """Applies baseline cgroups v2 slice protection tuned for 8GB DDR4 multitasking & Server Mode."""
        if not self.is_cgroup_v2_active():
            return {"cgroup_v2": False}
        return {
            "cgroup_v2": True,
            "core_cpu_weight": self._write_cgroup(self.cfg.core_slice, "cpu.weight", "200"),
            "services_cpu_weight": self._write_cgroup(self.cfg.services_slice, "cpu.weight", "140"),
            "apps_cpu_weight": self._write_cgroup(self.cfg.apps_slice, "cpu.weight", "100"),
            "proton_cpu_weight": self._write_cgroup(self.cfg.proton_slice, "cpu.weight", "90"),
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
            return ContainmentAction(
                slice_name=self.cfg.apps_slice,
                action="THROTTLE_BACKGROUND_APPS",
                applied=applied,
                reason=f"PSI memory pressure critical ({mem_some_avg10:.2f}%)",
            )

        return ContainmentAction(
            slice_name=self.cfg.apps_slice,
            action="NOMINAL",
            applied=True,
            reason="Resource pressure within nominal envelope",
        )
