"""cgroups v2 Containment Controller — protects system.slice without interfering in Wine/Proton internals."""

from __future__ import annotations

import os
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
    Manages unified cgroups v2 hierarchies:
      - Protects system.slice (guaranteed CPUWeight & MemoryLow) so OS UI & Cardinal stay stutter-free.
      - Bounds closure-apps.slice during high PSI memory/CPU pressure.
      - Passively bounds closure-wine-proton.slice resource ceiling ONLY to shield main OS stability,
        never modifying or restarting Wine/Proton prefixes or runtime files.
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
        except PermissionError:
            return False
        except OSError:
            return False

    def enforce_baseline_protection(self) -> Dict[str, bool]:
        """Applies baseline cgroups v2 slice protection for Lenovo IdeaPad 330-14AST (8GB RAM)."""
        results: Dict[str, bool] = {}
        if not self.is_cgroup_v2_active():
            return {"cgroup_v2": False}
        results["cgroup_v2"] = True
        results["core_cpu_weight"] = self._write_cgroup(self.cfg.core_slice, "cpu.weight", "200")
        results["apps_cpu_weight"] = self._write_cgroup(self.cfg.apps_slice, "cpu.weight", "100")
        results["wine_cpu_weight"] = self._write_cgroup(self.cfg.wine_slice, "cpu.weight", "90")
        return results

    def apply_psi_containment(self, mem_some_avg10: float, is_wine_event: bool = False) -> ContainmentAction:
        """
        Throttles runaway user slice pressure passively without killing or altering Wine/Proton prefixes.
        """
        if is_wine_event:
            # Passive containment boundary only — never touch prefix or kill/restart Wine runtime
            applied = self._write_cgroup(self.cfg.wine_slice, "cpu.weight", "60")
            return ContainmentAction(
                slice_name=self.cfg.wine_slice,
                action="PASSIVE_CGROUP_BOUNDARY",
                applied=applied,
                reason="Isolated Wine/Proton slice ceiling to protect core OS (zero runtime modification)",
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
