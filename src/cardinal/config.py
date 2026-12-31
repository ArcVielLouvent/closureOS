"""Full-Spectrum Configuration for Cardinal SAO on Closure OS (Arch Minimal: OS + pacman + Drivers + UI + Apps + Server + Proton)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import FrozenSet, Tuple

# Full-Spectrum Self-Healing Policy Flags
FULL_SPECTRUM_SELF_HEALING: bool = True
PROTON_PREFIX_SELF_HEALING: bool = True
DRIVER_SELF_HEALING: bool = True
APP_LAYER_SELF_HEALING: bool = True
UI_LAYER_SELF_HEALING: bool = True
PACKAGE_SELF_HEALING: bool = True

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

# Kernel / hardware driver modules & subsystem tokens eligible for safe driver recovery
DRIVER_TOKENS: FrozenSet[str] = frozenset(
    {
        "amdgpu",
        "radeon",
        "drm",
        "iwlwifi",
        "rtw88",
        "ath9k",
        "ath10k",
        "ath11k",
        "btusb",
        "snd_hda_intel",
        "xhci_hcd",
        "nvme",
        "ahci",
        "uvcvideo",
        "r8169",
        "e1000e",
        # other PCs the SSD may be plugged into
        "i915",
        "nouveau",
        "mt7921e",
        "rtw89",
        "brcmfmac",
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
        "quickshell",
        "swaybg",
        "closure_sysmon.py",
        "dunst",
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
    update_marker: Path = Path(
        os.environ.get("CARDINAL_UPDATE_MARKER", "/var/lib/closure-os/update-pending.json")
    )
    update_check_delay_sec: float = 75.0   # let services and drivers settle after boot
    cgroup_root: Path = Path(os.environ.get("CARDINAL_CGROUP_ROOT", "/sys/fs/cgroup"))
    proton_prefix_root: Path = Path(
        os.environ.get("CLOSURE_PROTON_PREFIX_ROOT", "/home/closure/.local/share/closure/proton-prefixes")
    )

    core_units: Tuple[str, ...] = (
        "systemd-journald.service",
        "systemd-udevd.service",
        "NetworkManager.service",
        "tlp.service",
        "closure-agentd.service",
        "dbus.service",
    )

    # Arch Linux Server Mode units (OpenSSH uses `sshd.service`)
    server_units: Tuple[str, ...] = (
        "sshd.service",
        "nftables.service",
        "fail2ban.service",
    )

    desktop_ui_components: FrozenSet[str] = field(default_factory=lambda: DESKTOP_UI_COMPONENTS)
    unsaved_data_protected_apps: FrozenSet[str] = field(default_factory=lambda: UNSAVED_DATA_PROTECTED_APPS)

    # Slices managed by Containment Controller
    core_slice: str = "system.slice"
    services_slice: str = "closure-services.slice"
    apps_slice: str = "closure-apps.slice"
    background_slice: str = "closure-background.slice"
    proton_slice: str = "closure-proton.slice"

    psi_memory_warn: float = 15.0
    psi_memory_critical: float = 40.0
    psi_cpu_warn: float = 35.0
    psi_io_warn: float = 30.0

    psi_interval_sec: float = 2.0
    unit_interval_sec: float = 10.0  # asking systemd costs PID 1 time, reading PSI does not
    integrity_interval_sec: float = 30.0

    full_spectrum_self_healing: bool = FULL_SPECTRUM_SELF_HEALING
    proton_prefix_self_healing: bool = PROTON_PREFIX_SELF_HEALING
    driver_self_healing: bool = DRIVER_SELF_HEALING
    app_layer_self_healing: bool = APP_LAYER_SELF_HEALING
    ui_layer_self_healing: bool = UI_LAYER_SELF_HEALING
    package_self_healing: bool = PACKAGE_SELF_HEALING


def is_proton_target(identifier: str) -> bool:
    low = identifier.lower()
    return any(tok in low for tok in PROTON_RUNTIME_TOKENS)


def is_driver_target(identifier: str) -> bool:
    low = identifier.lower()
    return any(tok in low for tok in DRIVER_TOKENS)


def extract_driver_token(text: str) -> str | None:
    low = text.lower()
    for tok in sorted(DRIVER_TOKENS, key=len, reverse=True):
        if tok in low:
            return tok
    return None


def is_unsaved_data_protected(process_or_app: str) -> bool:
    name = Path(process_or_app.strip()).name.lower()
    return name in UNSAVED_DATA_PROTECTED_APPS
