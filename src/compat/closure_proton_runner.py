#!/usr/bin/env python3
"""
Closure OS — Integrated OS-Level Proton Subsystem Runner
Features:
  - Integrated directly into Closure OS (kernel binfmt_misc + MIME handler + isolated prefixes),
    NOT a standalone user app.
  - Resolves decoupled Proton runtime slots in strict priority order:
      1. CLOSURE_PROTON_PATH override
      2. Decoupled active runtime symlink (/var/lib/closure-os/proton/active/proton)
      3. Built-in OS integrated Proton layer (/usr/lib/closure-os/proton/builtin/proton)
      4. Steam / GE-Proton / UMU-Launcher installations
      5. Built-in WoW64 compatibility shim (wine/wine64) so .exe always executes even offline
  - Per-prefix JSON configuration (`prefix.json`) for toggling DXVK, VKD3D-Proton, & NTSYNC.
  - Sets `WINEDLLOVERRIDES="mscoree,mshtml="` by default to avoid headless Wine-Mono/Gecko popup stalls.
  - Integrated with Cardinal SAO full-spectrum self-healing on prefix crash.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import closure_gpu  # noqa: E402  (sibling module, installed next to this script)

PREFIX_ROOT = Path(
    os.environ.get(
        "CLOSURE_PROTON_PREFIX_ROOT",
        str(Path.home() / ".local" / "share" / "closure" / "proton-prefixes"),
    )
)
DECOUPLED_ACTIVE = Path(os.environ.get("CLOSURE_PROTON_STATE_ROOT", "/var/lib/closure-os/proton")) / "active"
BUILTIN_RUNTIME = Path(os.environ.get("CLOSURE_PROTON_BUILTIN_DIR", "/usr/lib/closure-os/proton/builtin"))
CARDINAL_SOCK = Path(os.environ.get("CARDINAL_SOCKET", "/run/cardinal/cardinal.sock"))

DEFAULT_PREFIX_CONFIG: Dict[str, Any] = {
    "dxvk": True,
    "vkd3d_proton": True,
    "ntsync": True,
    "esync_fsync_fallback": True,
    "gamemode_auto_freeze": False,
}


# Names that say nothing about the program: two of these must never share one prefix
GENERIC_STEMS = frozenset({"setup", "install", "installer", "setup_x64", "setup-x64", "update", "updater",
                           "launcher", "start", "game", "app", "main", "run"})
GENERIC_FOLDERS = frozenset({"", "downloads", "desktop", "documents", "tmp", "temp", "home", "bin", "app",
                             "x64", "x86", "win32", "win64"})
# What a new Wine prefix gets on first use (GE-Proton and UMU ship their own)
DEFAULT_COMPONENTS = ("corefonts", "vcrun2022")
MAX_COMPONENT_ATTEMPTS = 3
COMPONENT_TIMEOUT_SEC = 900
DXVK_DLLS = "d3d8,d3d9,d3d10core,d3d11,dxgi"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", text.strip().lower()).strip("-.") or "app"


def prefix_for(exe_path: str) -> str:
    """The prefix a program belongs to: where it already lives, else its name, its folder or its path."""
    path = Path(exe_path).absolute()
    try:
        return path.relative_to(PREFIX_ROOT.absolute()).parts[0]
    except (ValueError, IndexError):
        pass
    stem = _slug(path.stem)
    if stem not in GENERIC_STEMS:
        return stem
    folder = _slug(path.parent.name) if path.parent.name else ""
    if folder not in GENERIC_FOLDERS:
        return folder
    return f"{stem}-{hashlib.sha1(str(path).encode('utf-8', 'surrogateescape')).hexdigest()[:6]}"


def _read_components(compat_dir: Path) -> Dict[str, Any]:
    try:
        data = json.loads((compat_dir / "components.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _notify(message: str) -> None:
    print(f"[Closure Proton] {message}", file=sys.stderr, flush=True)
    if shutil.which("notify-send") and os.environ.get("WAYLAND_DISPLAY"):
        subprocess.run(["notify-send", "-a", "Closure OS", "Windows apps", message], check=False)


def ensure_components(compat_dir: Path, env: Dict[str, str], engine: str, wine: str, verbs: Any = (),
                      use_dxvk: bool = False, run: Any = subprocess.run) -> None:
    """Fonts, the Visual C++ runtime and DXVK, installed by winetricks the first time a prefix is used.

    A download that fails (offline, or the publisher changed a file) never blocks the program: it is tried
    again on a later start, at most MAX_COMPONENT_ATTEMPTS times.
    """
    if engine != "proton-integrated-wow64" or os.environ.get("CLOSURE_SKIP_COMPONENTS"):
        return
    state = _read_components(compat_dir)
    installed = list(state.get("installed", []))
    attempts = dict(state.get("attempts", {}))
    wanted = list(state.get("wanted", DEFAULT_COMPONENTS))
    wanted += [v for v in [*verbs, *(["dxvk"] if use_dxvk else [])] if v not in wanted]
    pending = [v for v in wanted if v not in installed and attempts.get(v, 0) < MAX_COMPONENT_ATTEMPTS]
    if not pending:
        return
    winetricks = shutil.which("winetricks")
    if not winetricks:
        print("[Closure Proton] winetricks is missing: no extra components installed", file=sys.stderr)
        return
    _notify(f"Preparing Windows components ({', '.join(pending)}). First start only, needs internet.")
    for verb in pending:
        try:
            ok = run([winetricks, "-q", verb], env=dict(env, WINE=wine), timeout=COMPONENT_TIMEOUT_SEC,
                     check=False).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            ok = False
        if ok:
            installed.append(verb)
        else:
            attempts[verb] = attempts.get(verb, 0) + 1
            print(f"[Closure Proton] component {verb} could not be installed", file=sys.stderr)
        compat_dir.mkdir(parents=True, exist_ok=True)
        (compat_dir / "components.json").write_text(
            json.dumps({"wanted": wanted, "installed": installed, "attempts": attempts}), encoding="utf-8")


def apply_dxvk_override(compat_dir: Path, env: Dict[str, str]) -> None:
    """The SSD can move to a PC without Vulkan: use Wine's own Direct3D there, even if DXVK is installed."""
    if env.get("PROTON_USE_WINED3D") != "1" or "dxvk" not in _read_components(compat_dir).get("installed", []):
        return
    current = env.get("WINEDLLOVERRIDES", "")
    env["WINEDLLOVERRIDES"] = ";".join(filter(None, [current, f"{DXVK_DLLS}=b"]))


def discover_proton_runtime() -> Tuple[str, Optional[str], str]:
    """Returns (engine_type, binary_path, runtime_source)."""
    env_proton = os.environ.get("CLOSURE_PROTON_PATH")
    if env_proton and Path(env_proton).is_file():
        return "proton", env_proton, "env_override"

    active_bin = DECOUPLED_ACTIVE / "proton"
    if active_bin.is_file():
        return "proton", str(active_bin), f"decoupled_slot:{DECOUPLED_ACTIVE.resolve().name}"

    builtin_bin = BUILTIN_RUNTIME / "proton"
    if builtin_bin.is_file():
        return "proton", str(builtin_bin), "os_builtin_proton"

    candidates = [
        *sorted(glob.glob("/var/lib/closure-os/proton/runtimes/GE-Proton*/proton"), reverse=True),
        *sorted(glob.glob("/opt/closure-os/proton/GE-Proton*/proton"), reverse=True),
        *sorted(glob.glob(str(Path.home() / ".local/share/Steam/compatibilitytools.d/GE-Proton*/proton")), reverse=True),
        *sorted(glob.glob(str(Path.home() / ".steam/root/steamapps/common/Proton*/proton")), reverse=True),
    ]
    for cand in candidates:
        if Path(cand).is_file():
            return "proton", cand, f"discovered:{Path(cand).parent.name}"

    umu = shutil.which("umu-run")
    if umu:
        return "umu-proton", umu, "umu_launcher"

    wine = shutil.which("wine") or shutil.which("wine64")
    if wine:
        return "proton-integrated-wow64", wine, "os_builtin_wow64"

    return "unavailable", None, "none"


def detect_runtime_capabilities() -> Dict[str, object]:
    engine, binary, source = discover_proton_runtime()
    ntsync_available = Path("/dev/ntsync").exists()
    dxvk_available = any(
        Path(p).exists()
        for p in (
            str(DECOUPLED_ACTIVE),
            str(BUILTIN_RUNTIME),
            "/usr/share/dxvk",
            "/usr/lib/dxvk",
            "/usr/lib/wine",
        )
    )
    vkd3d_available = any(
        Path(p).exists()
        for p in (str(DECOUPLED_ACTIVE), str(BUILTIN_RUNTIME), "/usr/share/vkd3d-proton", "/usr/lib/vkd3d-proton")
    )

    version_str = "unavailable"
    if binary:
        try:
            if engine == "proton":
                ver_file = Path(binary).parent / "version"
                version_str = ver_file.read_text(encoding="utf-8").strip() if ver_file.exists() else Path(binary).parent.name
            else:
                res = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=5)
                version_str = res.stdout.strip() or res.stderr.strip()
        except Exception:
            version_str = engine

    return {
        "integrated_os_subsystem": True,
        "decoupled_updater_available": True,
        "binfmt_native_exe_enabled": Path("/proc/sys/fs/binfmt_misc/closure-proton-pe").exists()
        or Path("/etc/binfmt.d/closure-proton.conf").exists(),
        "runtime_engine": engine,
        "runtime_source": source,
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


def load_prefix_config(compat_dir: Path) -> Dict[str, Any]:
    cfg = dict(DEFAULT_PREFIX_CONFIG)
    cfg_file = compat_dir / "prefix.json"
    if cfg_file.exists():
        try:
            cfg.update(json.loads(cfg_file.read_text(encoding="utf-8")))
        except Exception:
            pass
    return cfg


def save_prefix_config(prefix_name: str, overrides: Dict[str, Any]) -> Dict[str, Any]:
    compat_dir = PREFIX_ROOT / prefix_name
    (compat_dir / "pfx").mkdir(parents=True, exist_ok=True)
    cfg = load_prefix_config(compat_dir)
    cfg.update(overrides)
    (compat_dir / "prefix.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return {"prefix": prefix_name, "path": str(compat_dir), "config": cfg}


def list_prefixes() -> List[Dict[str, Any]]:
    if not PREFIX_ROOT.exists():
        return []
    out = []
    for p in sorted(PREFIX_ROOT.iterdir()):
        if p.is_dir():
            out.append(
                {
                    "name": p.name,
                    "path": str(p),
                    "has_pfx": (p / "pfx").is_dir(),
                    "config": load_prefix_config(p),
                    "healed_stamp": (p / ".cardinal-healed").read_text().strip() if (p / ".cardinal-healed").exists() else None,
                }
            )
    return out


def build_proton_env(prefix_name: str) -> Tuple[Path, Dict[str, str]]:
    compat_dir = PREFIX_ROOT / prefix_name
    pfx_dir = compat_dir / "pfx"
    pfx_dir.mkdir(parents=True, exist_ok=True)
    cfg = load_prefix_config(compat_dir)

    env = os.environ.copy()
    env["STEAM_COMPAT_DATA_PATH"] = str(compat_dir)
    env["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(Path.home() / ".local/share/Steam")
    env["WINEPREFIX"] = str(pfx_dir)
    env["WINEARCH"] = "win64"
    env["WINEDEBUG"] = "-all"
    env.setdefault("WINEDLLOVERRIDES", "mscoree,mshtml=")

    if cfg.get("ntsync", True) and Path("/dev/ntsync").exists():
        env["PROTON_USE_NTSYNC"] = "1"
        env["WINE_NTSYNC"] = "1"
    else:
        env["PROTON_NO_FSYNC"] = "0" if cfg.get("esync_fsync_fallback", True) else "1"
        env["PROTON_NO_ESYNC"] = "0" if cfg.get("esync_fsync_fallback", True) else "1"
        env["WINEFSYNC"] = "1" if cfg.get("esync_fsync_fallback", True) else "0"
        env["WINEESYNC"] = "1" if cfg.get("esync_fsync_fallback", True) else "0"

    use_dxvk = cfg.get("dxvk", True)
    if use_dxvk:
        # decided per launch: the same SSD may be in a different PC than last time
        renderer, reason = closure_gpu.choose_renderer(
            closure_gpu.vulkan_devices(),
            closure_gpu.dxvk_baseline(DECOUPLED_ACTIVE if DECOUPLED_ACTIVE.exists() else BUILTIN_RUNTIME),
            os.environ.get("CLOSURE_GPU_MODE", ""),
        )
        use_dxvk = renderer == "dxvk"
        print(f"[Closure Proton] 3D renderer: {renderer} ({reason})", file=sys.stderr)
    env["PROTON_USE_WINED3D"] = "0" if use_dxvk else "1"
    env["PROTON_NO_D3D12"] = "0" if use_dxvk and cfg.get("vkd3d_proton", True) else "1"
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


def windows_argv(exe_path: str, extra_args: List[str]) -> List[str]:
    """.msi and batch files are not executables: they need msiexec / cmd inside the prefix."""
    lower = exe_path.lower()
    if lower.endswith(".msi"):
        return ["msiexec", "/i", exe_path, *extra_args]
    if lower.endswith((".bat", ".cmd")):
        return ["cmd", "/c", exe_path, *extra_args]
    return [exe_path, *extra_args]


def run_windows_app(prefix_name: str, exe_path: str, extra_args: List[str], auto_heal_on_crash: bool = True,
                    verbs: Any = ()) -> int:
    caps = detect_runtime_capabilities()
    engine = str(caps["runtime_engine"])
    binary = caps["binary"]
    if not binary:
        print("[Closure Proton Subsystem] No Proton or integrated WoW64 runtime found!", file=sys.stderr)
        return 127

    compat_dir, env = build_proton_env(prefix_name)
    if Path(exe_path).is_file():  # not for built-ins such as "cmd"
        ensure_components(compat_dir, env, engine, str(binary), verbs, env.get("PROTON_USE_WINED3D") == "0")
    apply_dxvk_override(compat_dir, env)

    target = windows_argv(exe_path, extra_args)
    if engine == "proton":
        cmd = [str(binary), "run", *target]
    else:
        cmd = [str(binary), *target]

    if shutil.which("systemd-run") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        cmd = ["systemd-run", "--user", "--scope", "--slice=closure-proton.slice", "--", *cmd]

    proc = subprocess.run(cmd, env=env)
    if proc.returncode != 0 and auto_heal_on_crash:
        request_cardinal_prefix_heal(compat_dir)
    return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS Integrated Proton Subsystem Runner")
    parser.add_argument("--probe", action="store_true", help="Print Proton subsystem capabilities as JSON")
    parser.add_argument("--list-prefixes", action="store_true", help="List isolated Proton prefixes as JSON")
    parser.add_argument("--create-prefix", metavar="NAME", help="Create or update an isolated Proton prefix")
    parser.add_argument("--prefix", default="auto", help="Isolated Proton prefix name (default: from the program)")
    parser.add_argument("--no-auto-heal", action="store_true", help="Disable automatic Cardinal prefix heal on crash")
    parser.add_argument("exe", nargs="?", help="Windows .exe path or built-in Windows binary (e.g., cmd)")
    parser.add_argument("args", nargs=argparse.REMAINDER, help="Arguments passed to Windows app")
    opts = parser.parse_args()

    if opts.probe:
        print(json.dumps(detect_runtime_capabilities(), indent=2))
        return 0
    if opts.list_prefixes:
        print(json.dumps({"prefixes": list_prefixes()}, indent=2))
        return 0
    if opts.create_prefix:
        print(json.dumps(save_prefix_config(opts.create_prefix, {}), indent=2))
        return 0
    if not opts.exe:
        parser.print_help()
        return 1
    prefix = opts.prefix
    if prefix == "auto":
        prefix = prefix_for(opts.exe) if Path(opts.exe).is_file() else "default"
    return run_windows_app(prefix, opts.exe, opts.args, auto_heal_on_crash=not opts.no_auto_heal)


if __name__ == "__main__":
    sys.exit(main())
