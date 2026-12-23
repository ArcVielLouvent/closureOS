#!/usr/bin/env python3
"""
Closure OS — Dual-Profile OS Mode Switcher (`closure-mode`, Arch Linux Minimal)
Switches cleanly between:
  - `desktop`: Workstation mode (graphical.target, SDDM/labwc/Quickshell, PipeWire, Bluetooth, Desktop zram sysctl & TLP)
  - `server` : Headless Server mode (multi-user.target, GUI/Bluetooth stopped, TCP BBR + server sysctl,
               OpenSSH hardened (`sshd.service`), nftables default-deny firewall, Server TLP without NIC/USB sleep)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

PROFILES_DIR = Path(os.environ.get("CLOSURE_PROFILES_DIR", "/etc/closure-os/profiles"))
SERVER_DIR = Path(os.environ.get("CLOSURE_SERVER_DIR", "/etc/closure-os/server"))
ACTIVE_MODE_FILE = Path(os.environ.get("CLOSURE_ACTIVE_MODE_FILE", "/etc/closure-os/active-mode.json"))
SYSCTL_TARGET = Path(os.environ.get("CLOSURE_SYSCTL_TARGET", "/etc/sysctl.d/99-closure-sysctl.conf"))
TLP_TARGET = Path(os.environ.get("CLOSURE_TLP_TARGET", "/etc/tlp.conf"))
NFT_ACTIVE = Path(os.environ.get("CLOSURE_NFT_TARGET", "/etc/nftables.conf"))
SSH_UNIT = "sshd.service"


def _run(argv: List[str], dry_run: bool = False, timeout: int = 20) -> Dict[str, Any]:
    if dry_run:
        return {"argv": argv, "dry_run": True, "returncode": 0, "stdout": "", "stderr": ""}
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, shell=False)
        return {
            "argv": argv,
            "returncode": p.returncode,
            "stdout": p.stdout.strip()[:1000],
            "stderr": p.stderr.strip()[:1000],
        }
    except FileNotFoundError:
        return {"argv": argv, "returncode": 127, "stdout": "", "stderr": f"not found: {argv[0]}"}
    except subprocess.TimeoutExpired:
        return {"argv": argv, "returncode": 124, "stdout": "", "stderr": "timeout"}


def _copy_profile(src: Path, dst: Path, dry_run: bool) -> Dict[str, Any]:
    if not src.exists():
        return {"copied": False, "src": str(src), "dst": str(dst), "warning": "source profile missing"}
    if dry_run:
        return {"copied": True, "dry_run": True, "src": str(src), "dst": str(dst)}
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return {"copied": True, "src": str(src), "dst": str(dst)}


def get_status() -> Dict[str, Any]:
    saved: Dict[str, Any] = {"mode": "desktop", "switched_at": None}
    if ACTIVE_MODE_FILE.exists():
        try:
            saved = json.loads(ACTIVE_MODE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    cc = Path("/proc/sys/net/ipv4/tcp_congestion_control")
    qdisc = Path("/proc/sys/net/core/default_qdisc")
    swap = Path("/proc/sys/vm/swappiness")
    return {
        "mode": saved.get("mode", "desktop"),
        "switched_at": saved.get("switched_at"),
        "sshd_unit": SSH_UNIT,
        "tcp_congestion_control": cc.read_text(encoding="utf-8").strip() if cc.exists() else "unknown",
        "default_qdisc": qdisc.read_text(encoding="utf-8").strip() if qdisc.exists() else "unknown",
        "vm_swappiness": swap.read_text(encoding="utf-8").strip() if swap.exists() else "unknown",
        "nftables_conf_exists": (SERVER_DIR / "nftables-closure.conf").exists(),
        "sshd_hardening_exists": Path("/etc/ssh/sshd_config.d/99-closure-hardening.conf").exists(),
    }


def switch_to_server(dry_run: bool = False) -> Dict[str, Any]:
    steps: List[Dict[str, Any]] = []

    # 1. Load TCP BBR kernel module & swap sysctl profile to Server BBR/Network tuning
    steps.append({"step": "load_tcp_bbr", **_run(["modprobe", "tcp_bbr"], dry_run=dry_run)})
    steps.append(
        {
            "step": "install_server_sysctl",
            **_copy_profile(PROFILES_DIR / "99-closure-server-sysctl.conf", SYSCTL_TARGET, dry_run=dry_run),
        }
    )
    steps.append({"step": "apply_sysctl", **_run(["sysctl", "-e", "-p", str(SYSCTL_TARGET)], dry_run=dry_run)})

    # 2. Switch TLP to Server power profile (zero NIC/USB sleep)
    steps.append(
        {
            "step": "install_server_tlp",
            **_copy_profile(PROFILES_DIR / "tlp-server.conf", TLP_TARGET, dry_run=dry_run),
        }
    )
    steps.append({"step": "apply_tlp", **_run(["tlp", "start"], dry_run=dry_run)})

    # 3. Switch to headless multi-user.target and stop desktop GUI + Bluetooth stack
    steps.append({"step": "set_default_target", **_run(["systemctl", "set-default", "multi-user.target"], dry_run=dry_run)})
    steps.append({"step": "stop_display_manager", **_run(["systemctl", "stop", "sddm.service"], dry_run=dry_run)})
    steps.append({"step": "stop_bluetooth", **_run(["systemctl", "stop", "bluetooth.service"], dry_run=dry_run)})

    # 4. Validate & activate nftables firewall + hardened Arch OpenSSH (sshd.service)
    nft_src = SERVER_DIR / "nftables-closure.conf"
    steps.append({"step": "install_nftables_conf", **_copy_profile(nft_src, NFT_ACTIVE, dry_run=dry_run)})
    steps.append({"step": "validate_nftables", **_run(["nft", "-c", "-f", str(nft_src)], dry_run=dry_run)})
    steps.append({"step": "apply_nftables", **_run(["nft", "-f", str(nft_src)], dry_run=dry_run)})
    steps.append({"step": "validate_sshd", **_run(["sshd", "-t"], dry_run=dry_run)})
    steps.append({"step": "start_sshd", **_run(["systemctl", "start", SSH_UNIT], dry_run=dry_run)})

    state = {
        "mode": "server",
        "target": "multi-user.target",
        "sshd_unit": SSH_UNIT,
        "switched_at": round(time.time(), 2),
        "dry_run": dry_run,
    }
    if not dry_run:
        ACTIVE_MODE_FILE.parent.mkdir(parents=True, exist_ok=True)
        ACTIVE_MODE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")

    return {"ok": True, **state, "steps": steps}


def switch_to_desktop(dry_run: bool = False) -> Dict[str, Any]:
    steps: List[Dict[str, Any]] = []

    # 1. Restore desktop zram/multitasking sysctl & desktop TLP profile
    steps.append(
        {
            "step": "install_desktop_sysctl",
            **_copy_profile(PROFILES_DIR / "99-closure-desktop-sysctl.conf", SYSCTL_TARGET, dry_run=dry_run),
        }
    )
    steps.append({"step": "apply_sysctl", **_run(["sysctl", "-e", "-p", str(SYSCTL_TARGET)], dry_run=dry_run)})
    steps.append(
        {
            "step": "install_desktop_tlp",
            **_copy_profile(PROFILES_DIR / "tlp-desktop.conf", TLP_TARGET, dry_run=dry_run),
        }
    )
    steps.append({"step": "apply_tlp", **_run(["tlp", "start"], dry_run=dry_run)})

    # 2. Restore graphical target and start Bluetooth + LightDM desktop session
    steps.append({"step": "set_default_target", **_run(["systemctl", "set-default", "graphical.target"], dry_run=dry_run)})
    steps.append({"step": "start_bluetooth", **_run(["systemctl", "start", "bluetooth.service"], dry_run=dry_run)})
    steps.append({"step": "start_display_manager", **_run(["systemctl", "start", "sddm.service"], dry_run=dry_run)})

    state = {
        "mode": "desktop",
        "target": "graphical.target",
        "switched_at": round(time.time(), 2),
        "dry_run": dry_run,
    }
    if not dry_run:
        ACTIVE_MODE_FILE.parent.mkdir(parents=True, exist_ok=True)
        ACTIVE_MODE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")

    return {"ok": True, **state, "steps": steps}


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS Dual-Profile Mode Switcher (desktop | server | status)")
    parser.add_argument("action", choices=("status", "desktop", "server"))
    parser.add_argument("--dry-run", action="store_true", help="Plan mode switch without mutating system state")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    if args.action == "status":
        out = get_status()
    elif args.action == "server":
        out = switch_to_server(dry_run=args.dry_run)
    else:
        out = switch_to_desktop(dry_run=args.dry_run)

    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print(f"[closure-mode] mode={out.get('mode')} dry_run={args.dry_run}")
    return 0 if out.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
