"""Locked configuration constants for Cardinal SAO on Closure OS."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import FrozenSet, Tuple

# HARD LOCKED POLICY — DO NOT ALTER
WINE_PROTON_NO_AUTO_RECOVERY: bool = True

WINE_PROTON_EXCLUDED_TOKENS: FrozenSet[str] = frozenset(
    {
        "wine",
        "wineserver",
        "wine64",
        "wine-preloader",
        "proton",
        "dxvk",
        "vkd3d",
        "pressure-vessel",
        "closure-wine-proton.slice",
        ".wine",
        "pfx",
    }
)


@dataclass(frozen=True)
class CardinalConfig:
    socket_path: Path = Path(os.environ.get("CARDINAL_SOCKET", "/run/cardinal/cardinal.sock"))
    state_file: Path = Path(os.environ.get("CARDINAL_STATE_FILE", "/run/cardinal/state.json"))
    audit_log: Path = Path(os.environ.get("CARDINAL_AUDIT_LOG", "/var/log/cardinal-sao.jsonl"))
    integrity_manifest: Path = Path(
        os.environ.get("CARDINAL_INTEGRITY_MANIFEST", "/etc/closure-os/core-integrity.sha256")
    )
    recovery_script: Path = Path(
        os.environ.get("CARDINAL_RECOVERY_SCRIPT", "/usr/libexec/closure-os/heal_core.sh")
    )
    cgroup_root: Path = Path(os.environ.get("CARDINAL_CGROUP_ROOT", "/sys/fs/cgroup"))

    # Protected Core Systemd Units eligible for autonomous self-healing
    core_units: Tuple[str, ...] = (
        "systemd-journald.service",
        "systemd-udevd.service",
        "NetworkManager.service",
        "tlp.service",
        "closure-agentd.service",
        "dbus.service",
    )

    # Slices managed by Containment Controller
    core_slice: str = "system.slice"
    apps_slice: str = "closure-apps.slice"
    services_slice: str = "closure-services.slice"
    wine_slice: str = "closure-wine-proton.slice"

    # PSI thresholds (avg10 percentage)
    psi_memory_warn: float = 15.0
    psi_memory_critical: float = 40.0
    psi_cpu_warn: float = 35.0
    psi_io_warn: float = 30.0

    # Event loop cadence (seconds) — low overhead event-driven polling + journald stream
    psi_interval_sec: float = 2.0
    integrity_interval_sec: float = 30.0

    # Locked policy flags
    wine_proton_no_auto_recovery: bool = WINE_PROTON_NO_AUTO_RECOVERY
    excluded_runtime_tokens: FrozenSet[str] = field(default_factory=lambda: WINE_PROTON_EXCLUDED_TOKENS)


def is_wine_proton_target(identifier: str) -> bool:
    """Returns True if a unit, process, slice, or path belongs to Wine/Proton runtime."""
    low = identifier.lower()
    return any(tok in low for tok in WINE_PROTON_EXCLUDED_TOKENS)
