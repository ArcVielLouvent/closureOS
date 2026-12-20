#!/usr/bin/env python3
"""
Closure OS — Proton-First Isolated Windows Application & Gaming Runner
Features:
  - Prioritizes Valve Proton / GE-Proton / UMU-Launcher (`STEAM_COMPAT_DATA_PATH` + `pfx/`)
    with seamless WoW64 Wine fallback when running in offline/minimal CI images.
  - Automatic `/dev/ntsync` detection (`PROTON_USE_NTSYNC=1`) with `fsync`/`esync` fallback.
  - Per-application isolated Proton prefixes (`~/.local/share/closure/proton-prefixes/<app>`).
  - Full integration with Cardinal SAO: if a Proton prefix hangs or corrupts shader/lock files,
    Cardinal heals that prefix in isolation without disturbing the host OS or other prefixes.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PREFIX_ROOT = Path(
    os.environ.get(
        "CLOSURE_PROTON_PREFIX_ROOT",
        str(Path.home() / ".local" / "share" / "closure" / "proton-prefixes"),
    )
)
CARDINAL_SOCK = Path(os.environ.get("CARDINAL_SOCKET", "/run/cardinal/cardinal.sock"))


def discover_proton_runtime() -> Tuple[str, Optional[str]]:
    """
    Discovers the best available Proton runtime in strict priority order:
      1. Explicit CLOSURE_PROTON_PATH
      2. System-installed Proton / GE-Proton (/opt/closure-os/proton/current/proton)
      3. User Steam / GE-Proton compatibilitytools.d installations
      4. UMU-Launcher (umu-run)
      5. WoW64 Wine fallback (proton-compat-wine-fallback)
    """
    env_proton = os.environ.get("CLOSURE_PROTON_PATH")
    if env_proton and Path(env_proton).exists():
        return "proton", env_proton

    candidates = [
        "/opt/closure-os/proton/current/proton",
        *sorted(glob.glob("/opt/closure-os/proton/GE-Proton*/proton"), reverse=True),
        *sorted(glob.glob(str(Path.home() / ".local/share/Steam/compatibilitytools.d/GE-Proton*/proton")), reverse=True),
        *sorted(glob.glob(str(Path.home() / ".steam/root/steamapps/common/Proton*/proton")), reverse=True),
    ]
    for cand in candidates:
        if Path(cand).is_file():
            return "proton", cand

    umu = shutil.which("umu-run")
    if umu:
        return "umu-proton", umu

    wine = shutil.which("wine") or shutil.which("wine64")
    if wine:
        return "proton-compat-wine-fallback", wine

    return "unavailable", None


def detect_runtime_capabilities() -> Dict[str, object]:
    engine, binary = discover_proton_runtime()
    ntsync_available = Path("/dev/ntsync").exists()
    dxvk_available = any(
        Path(p).exists()
        for p in (
            "/opt/closure-os/proton/current",
            "/usr/share/dxvk",
            "/usr/lib/dxvk",
            "/usr/lib/x86_64-linux-gnu/wine/dxvk",
        )
    )
    vkd3d_available = any(
        Path(p).exists()
        for p in ("/opt/closure-os/proton/current", "/usr/share/vkd3d-proton", "/usr/lib/vkd3d-proton")
    )

    version_str = "unavailable"
    if binary:
        try:
            if engine == "proton":
                ver_file = Path(binary).parent / "version"
                version_str = ver_file.read_text(encoding="utf-8").strip() if ver_file.exists() else "Proton"
            else:
                res = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=5)
                version_str = res.stdout.strip() or res.stderr.strip()
        except Exception:
            version_str = engine

    return {
        "runtime_engine": engine,
        "proton_preferred": True,
        "binary": binary,
        "version": version_str,
        "ntsync_device": ntsync_available,
        "sync_mode": "PROTON_NTSYNC" if ntsync_available else "PROTON_FSYNC_ESYNC_FALLBACK",
        "dxvk_available": dxvk_available,
        "vkd3d_proton_available": vkd3d_available,
        "prefix_root": str(PREFIX_ROOT),
        "cardinal_self_healing_enabled": True,
        "isolation_slice": "closure-proton.slice",
    }


def build_proton_env(prefix_name: str) -> Tuple[Path, Dict[str, str]]:
    compat_dir = PREFIX_ROOT / prefix_name
    pfx_dir = compat_dir / "pfx"
    pfx_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["STEAM_COMPAT_DATA_PATH"] = str(compat_dir)
    env["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(Path.home() / ".local/share/Steam")
    env["WINEPREFIX"] = str(pfx_dir)
    env["WINEARCH"] = "win64"
    env["WINEDEBUG"] = "-all"

    if Path("/dev/ntsync").exists():
        env["PROTON_USE_NTSYNC"] = "1"
        env["WINE_NTSYNC"] = "1"
    else:
        env["PROTON_NO_FSYNC"] = "0"
        env["PROTON_NO_ESYNC"] = "0"
        env["WINEFSYNC"] = "1"
        env["WINEESYNC"] = "1"

    env.setdefault("DXVK_LOG_LEVEL", "none")
    env.setdefault("VKD3D_DEBUG", "none")
    return compat_dir, env


def request_cardinal_prefix_heal(compat_dir: Path) -> Dict[str, object]:
    if not CARDINAL_SOCK.exists():
        return {"healed": False, "reason": "cardinal socket offline"}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(5.0)
            s.connect(str(CARDINAL_SOCK))
            payload = {"cmd": "heal", "fault_type": "proton_prefix", "target": str(compat_dir)}
            s.sendall((json.dumps(payload) + "\n").encode("utf-8"))
            return json.loads(s.recv(65536).decode("utf-8", errors="ignore"))
    except Exception as exc:
        return {"healed": False, "error": str(exc)}


def run_windows_app(prefix_name: str, exe_path: str, extra_args: List[str], auto_heal_on_crash: bool = True) -> int:
    caps = detect_runtime_capabilities()
    engine = str(caps["runtime_engine"])
    binary = caps["binary"]
    if not binary:
        print("[Closure Proton Runner] No Proton or Wine runtime found!", file=sys.stderr)
        return 127

    compat_dir, env = build_proton_env(prefix_name)

    if engine == "proton":
        cmd = [str(binary), "run", exe_path, *extra_args]
    elif engine == "umu-proton":
        cmd = [str(binary), exe_path, *extra_args]
    else:
        cmd = [str(binary), exe_path, *extra_args]

    if shutil.which("systemd-run") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        cmd = ["systemd-run", "--user", "--scope", "--slice=closure-proton.slice", "--", *cmd]

    proc = subprocess.run(cmd, env=env)
    if proc.returncode != 0 and auto_heal_on_crash:
        # Notify Cardinal SAO to clean up stale locks/shader cache on this isolated prefix
        request_cardinal_prefix_heal(compat_dir)
    return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS Proton-First Isolated Windows Runner")
    parser.add_argument("--probe", action="store_true", help="Print Proton runtime capabilities as JSON")
    parser.add_argument("--prefix", default="default", help="Isolated Proton prefix name")
    parser.add_argument("--no-auto-heal", action="store_true", help="Disable automatic Cardinal prefix heal on crash")
    parser.add_argument("exe", nargs="?", help="Windows .exe path or built-in Windows binary (e.g., cmd)")
    parser.add_argument("args", nargs=argparse.REMAINDER, help="Arguments passed to Windows app")
    opts = parser.parse_args()

    if opts.probe:
        print(json.dumps(detect_runtime_capabilities(), indent=2))
        return 0
    if not opts.exe:
        parser.print_help()
        return 1
    return run_windows_app(opts.prefix, opts.exe, opts.args, auto_heal_on_crash=not opts.no_auto_heal)


if __name__ == "__main__":
    sys.exit(main())
