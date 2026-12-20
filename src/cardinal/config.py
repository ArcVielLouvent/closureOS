"""Full-Spectrum Configuration for Cardinal SAO on Closure OS (OS + UI + Linux Apps + Server + Proton)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import FrozenSet, Tuple

# Full-Spectrum Self-Healing Policy Flags
FULL_SPECTRUM_SELF_HEALING: bool = True
PROTON_PREFIX_SELF_HEALING: bool = True
APP_LAYER_SELF_HEALING: bool = True
UI_LAYER_SELF_HEALING: bool = True

PROTON_RUNTIME_TOKENS: FrozenSet[str] = frozenset(
    {
        "proton",
        "ge-proton",
        "umu-run",
        "wine",
        "wineserver",
        "wine64",
        "wine-preloader",
        "dxvk",
        "vkd3d",
        "pressure-vessel",
        "closure-proton.slice",
        "proton-prefixes",
        ".wine",
        "pfx",
    }
)

# Interactive apps with potential unsaved user buffers: protected from destructive force-kill
UNSAVED_DATA_PROTECTED_APPS: FrozenSet[str] = frozenset(
    {
        "code",
        "code-oss",
        "vscodium",
        "vim",
        "nvim",
        "nano",
        "soffice.bin",
        "libreoffice",
        "gimp",
        "blender",
        "inkscape",
    }
)

DESKTOP_UI_COMPONENTS: FrozenSet[str] = frozenset(
    {
        "closure_dock.py",
        "closure_hud.py",
        "closure_companion.py",
        "closure_sysmon.py",
        "picom",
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
    proton_prefix_root: Path = Path(
        os.environ.get("CLOSURE_PROTON_PREFIX_ROOT", "/home/closure/.local/share/closure/proton-prefixes")
    )

    # Protected Core Systemd Units eligible for autonomous self-healing
    core_units: Tuple[str, ...] = (
        "systemd-journald.service",
        "systemd-udevd.service",
        "NetworkManager.service",
        "tlp.service",
        "closure-agentd.service",
        "dbus.service",
    )

    # Server Mode units eligible for autonomous self-healing when enabled/active
    server_units: Tuple[str, ...] = (
        "ssh.service",
        "nftables.service",
        "fail2ban.service",
    )

    # Desktop UI components eligible for autonomous self-healing
    desktop_ui_components: FrozenSet[str] = field(default_factory=lambda: DESKTOP_UI_COMPONENTS)

    # Interactive apps protected against unsaved-data-destroying force kills
    unsaved_data_protected_apps: FrozenSet[str] = field(default_factory=lambda: UNSAVED_DATA_PROTECTED_APPS)

    # Slices managed by Containment Controller
    core_slice: str = "system.slice"
    services_slice: str = "closure-services.slice"
    apps_slice: str = "closure-apps.slice"
    proton_slice: str = "closure-proton.slice"

    # PSI thresholds (avg10 percentage)
    psi_memory_warn: float = 15.0
    psi_memory_critical: float = 40.0
    psi_cpu_warn: float = 35.0
    psi_io_warn: float = 30.0

    # Event loop cadence (seconds) — low overhead event-driven polling + journald stream
    psi_interval_sec: float = 2.0
    integrity_interval_sec: float = 30.0

    # Full-spectrum self-healing policy flags
    full_spectrum_self_healing: bool = FULL_SPECTRUM_SELF_HEALING
    proton_prefix_self_healing: bool = PROTON_PREFIX_SELF_HEALING
    app_layer_self_healing: bool = APP_LAYER_SELF_HEALING
    ui_layer_self_healing: bool = UI_LAYER_SELF_HEALING


def is_proton_target(identifier: str) -> bool:
    """Returns True if a unit, process, slice, or path belongs to Proton/Wine runtime."""
    low = identifier.lower()
    return any(tok in low for tok in PROTON_RUNTIME_TOKENS)


def is_unsaved_data_protected(process_or_app: str) -> bool:
    """Returns True if an application holds interactive unsaved buffers and must not be force-killed."""
    name = Path(process_or_app.strip()).name.lower()
    return name in UNSAVED_DATA_PROTECTED_APPS
