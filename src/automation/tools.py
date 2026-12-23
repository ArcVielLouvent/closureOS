"""Standard Tool Registry & Safe Executors for Closure OS MCP / Tool-Calling Daemon (Arch Minimal)."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .policy import PolicyGuardrail

CARDINAL_SOCK = Path(os.environ.get("CARDINAL_SOCKET", "/run/cardinal/cardinal.sock"))
ACTIVE_MODE_FILE = Path(os.environ.get("CLOSURE_ACTIVE_MODE_FILE", "/etc/closure-os/active-mode.json"))


def _run_argv(argv: List[str], timeout: int = 20, max_bytes: int = 32768) -> Dict[str, Any]:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, shell=False)
        return {
            "returncode": proc.returncode,
            "stdout": proc.stdout[:max_bytes],
            "stderr": proc.stderr[:max_bytes],
        }
    except FileNotFoundError:
        return {"returncode": 127, "stdout": "", "stderr": f"Executable not found: {argv[0]}"}
    except subprocess.TimeoutExpired:
        return {"returncode": 124, "stdout": "", "stderr": f"Command timed out after {timeout}s"}


def _query_cardinal(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not CARDINAL_SOCK.exists():
        return {"status": "OFFLINE", "error": f"Cardinal socket not found at {CARDINAL_SOCK}"}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(30.0)
            s.connect(str(CARDINAL_SOCK))
            s.sendall((json.dumps(payload) + "\n").encode("utf-8"))
            raw = s.recv(65536).decode("utf-8", errors="ignore")
            return json.loads(raw)
    except Exception as exc:
        return {"status": "ERROR", "error": str(exc)}


TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "name": "system.telemetry",
        "description": "Read real-time Closure OS CPU load, RAM, disk usage, kernel PSI pressure, and active OS profile.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "cardinal.status",
        "description": "Query Cardinal SAO full-spectrum supervisor live status, Gaming Mode freeze state, cgroups v2, PSI, and counters.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "cardinal.verify_integrity",
        "description": "Trigger Cardinal SAO SHA-256 core OS file integrity verification.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "cardinal.heal",
        "description": (
            "Dispatch full-spectrum Cardinal SAO self-healing across Core OS, Arch Linux packages (`pacman -Qkk`), "
            "kernel drivers, Server units, Desktop UI, Linux apps (with unsaved-data whitelist), and isolated Proton prefixes."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "fault_type": {"type": "string", "enum": ["unit", "file", "package", "driver", "cache", "ui", "app", "proton_prefix"]},
                "target": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
            },
            "required": ["fault_type", "target"],
            "additionalProperties": False,
        },
    },
    {
        "name": "cardinal.heal_core",
        "description": "Backward-compatible alias of cardinal.heal supporting full-spectrum OS, Package, Driver, UI, App, and Proton recovery.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "fault_type": {"type": "string", "enum": ["unit", "file", "package", "driver", "cache", "ui", "app", "proton_prefix"]},
                "target": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
            },
            "required": ["fault_type", "target"],
            "additionalProperties": False,
        },
    },
    {
        "name": "cardinal.gaming_mode",
        "description": "Toggle Cardinal Gaming Mode (uses cgroups v2 cgroup.freeze on non-essential background slice & boosts Proton).",
        "inputSchema": {
            "type": "object",
            "properties": {"enabled": {"type": "boolean"}},
            "required": ["enabled"],
            "additionalProperties": False,
        },
    },
    {
        "name": "service.control",
        "description": "Inspect or control allowlisted systemd services safely.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "unit": {"type": "string"},
                "action": {"type": "string", "enum": ["status", "is-active", "start", "stop", "restart", "reload"]},
                "dry_run": {"type": "boolean", "default": False},
            },
            "required": ["unit", "action"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mode.get",
        "description": "Return current Closure OS operating mode (desktop or server) and subsystem configuration.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "mode.switch",
        "description": "Switch Closure OS between 'desktop' workstation and 'server' headless optimized mode.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["desktop", "server"]},
                "dry_run": {"type": "boolean", "default": False},
            },
            "required": ["mode"],
            "additionalProperties": False,
        },
    },
    {
        "name": "exec.safe_command",
        "description": "Run an allowlisted read/diagnostic system command without shell interpolation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "args": {"type": "array", "items": {"type": "string"}, "default": []},
                "dry_run": {"type": "boolean", "default": False},
            },
            "required": ["command"],
            "additionalProperties": False,
        },
    },
    {
        "name": "ui.automate",
        "description": "Inspect the active Wayland (labwc) display or capture a screen snapshot via grim; X11 window listing needs XWayland tooling.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["display_info", "screenshot", "list_windows"]},
                "output_path": {"type": "string", "default": "/tmp/closure-agent-shot.png"},
                "dry_run": {"type": "boolean", "default": False},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
    {
        "name": "proton.probe",
        "description": "Inspect Closure OS integrated Proton subsystem capabilities (binfmt_misc, /dev/ntsync, DXVK, VKD3D-Proton, slots).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "proton.update_status",
        "description": "Inspect decoupled independent Proton runtime slots, active symlink, and rollback state (separate from OS updates).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "wine.probe",
        "description": "Backward-compatible alias of proton.probe.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "server.network_status",
        "description": "Inspect Server OS readiness: TCP BBR congestion control, nftables firewall, OpenSSH hardening, and listening ports.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


class ToolExecutor:
    """Executes policy-validated Closure OS tools cleanly and deterministically."""

    def __init__(self, guardrail: PolicyGuardrail) -> None:
        self.guardrail = guardrail
        self._handlers: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {
            "system.telemetry": self._system_telemetry,
            "cardinal.status": self._cardinal_status,
            "cardinal.verify_integrity": self._cardinal_verify_integrity,
            "cardinal.heal": self._cardinal_heal,
            "cardinal.heal_core": self._cardinal_heal,
            "cardinal.gaming_mode": self._cardinal_gaming_mode,
            "service.control": self._service_control,
            "mode.get": self._mode_get,
            "mode.switch": self._mode_switch,
            "exec.safe_command": self._exec_safe_command,
            "ui.automate": self._ui_automate,
            "proton.probe": self._proton_probe,
            "proton.update_status": self._proton_update_status,
            "wine.probe": self._proton_probe,
            "server.network_status": self._server_network_status,
        }

    def list_tools(self) -> List[Dict[str, Any]]:
        allowed = set(self.guardrail.policy.get("allowed_tools", []))
        return [t for t in TOOL_SCHEMAS if t["name"] in allowed]

    def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None, client_id: str = "local") -> Dict[str, Any]:
        args = arguments or {}
        dry_run = bool(args.get("dry_run", False))
        decision = self.guardrail.evaluate(name, args)
        if not decision.allowed:
            self.guardrail.audit(name, args, decision, dry_run=dry_run, ok=False, client_id=client_id)
            return {
                "ok": False,
                "blocked": True,
                "policy_code": decision.code,
                "error": decision.reason,
            }

        handler = self._handlers.get(name)
        if not handler:
            self.guardrail.audit(name, args, decision, dry_run=dry_run, ok=False, client_id=client_id)
            return {"ok": False, "error": f"No handler registered for tool '{name}'"}

        try:
            result = handler(args)
            ok = bool(result.get("ok", True))
            self.guardrail.audit(name, args, decision, dry_run=dry_run, ok=ok, client_id=client_id)
            return result
        except Exception as exc:
            self.guardrail.audit(name, args, decision, dry_run=dry_run, ok=False, client_id=client_id)
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def _system_telemetry(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        mem = {}
        if Path("/proc/meminfo").exists():
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    mem[k] = int(v.strip().split()[0])
        total_mb = round(mem.get("MemTotal", 0) / 1024.0, 1)
        avail_mb = round(mem.get("MemAvailable", 0) / 1024.0, 1)
        used_mb = round(max(0.0, total_mb - avail_mb), 1)
        st = os.statvfs("/")
        disk_total_gb = round((st.f_blocks * st.f_frsize) / (1024**3), 2)
        disk_avail_gb = round((st.f_bavail * st.f_frsize) / (1024**3), 2)
        load1, load5, load15 = os.getloadavg() if hasattr(os, "getloadavg") else (0.0, 0.0, 0.0)
        mode_info = self._mode_get({})
        return {
            "ok": True,
            "timestamp": round(time.time(), 2),
            "kernel": os.uname().release,
            "mode": mode_info.get("mode", "desktop"),
            "loadavg": [round(load1, 2), round(load5, 2), round(load15, 2)],
            "ram_mb": {"total": total_mb, "used": used_mb, "available": avail_mb},
            "disk_gb": {"total": disk_total_gb, "used": round(disk_total_gb - disk_avail_gb, 2), "available": disk_avail_gb},
            "cgroup_v2": Path("/sys/fs/cgroup/cgroup.controllers").exists(),
            "psi_available": Path("/proc/pressure/memory").exists(),
        }

    def _cardinal_status(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        resp = _query_cardinal({"cmd": "status"})
        return {"ok": "error" not in resp, "cardinal": resp}

    def _cardinal_verify_integrity(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        resp = _query_cardinal({"cmd": "verify_integrity"})
        return {"ok": "error" not in resp, "integrity": resp}

    def _cardinal_heal(self, args: Dict[str, Any]) -> Dict[str, Any]:
        if args.get("dry_run"):
            return {"ok": True, "dry_run": True, "planned": {"fault_type": args["fault_type"], "target": args["target"]}}
        resp = _query_cardinal({"cmd": "heal", "fault_type": args["fault_type"], "target": args["target"]})
        return {"ok": bool(resp.get("succeeded", False)), "recovery": resp}

    def _cardinal_gaming_mode(self, args: Dict[str, Any]) -> Dict[str, Any]:
        resp = _query_cardinal({"cmd": "gaming_mode", "enabled": bool(args.get("enabled", True))})
        return {"ok": bool(resp.get("ok", False)), **resp}

    def _service_control(self, args: Dict[str, Any]) -> Dict[str, Any]:
        unit = str(args["unit"])
        action = str(args["action"])
        if args.get("dry_run"):
            return {"ok": True, "dry_run": True, "planned_argv": ["systemctl", action, unit]}
        argv = ["systemctl", "--no-pager", action, unit] if action == "status" else ["systemctl", action, unit]
        res = _run_argv(argv, timeout=self.guardrail.policy.get("command_timeout_sec", 20))
        return {"ok": res["returncode"] == 0, "unit": unit, "action": action, **res}

    def _mode_get(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        if ACTIVE_MODE_FILE.exists():
            try:
                data = json.loads(ACTIVE_MODE_FILE.read_text(encoding="utf-8"))
                return {"ok": True, **data}
            except Exception:
                pass
        return {"ok": True, "mode": "desktop", "source": "default"}

    def _mode_switch(self, args: Dict[str, Any]) -> Dict[str, Any]:
        target_mode = str(args["mode"])
        dry_run = bool(args.get("dry_run", False))
        cli = shutil.which("closure-mode") or "/usr/local/bin/closure-mode"
        argv = [cli, target_mode, "--json"]
        if dry_run:
            argv.append("--dry-run")
        if not Path(cli).exists():
            argv = ["python3", str(Path(__file__).resolve().parent.parent / "server" / "closure_mode.py"), target_mode, "--json"]
            if dry_run:
                argv.append("--dry-run")
        res = _run_argv(argv, timeout=30)
        parsed: Any = res["stdout"].strip()
        try:
            parsed = json.loads(parsed) if parsed else {}
        except Exception:
            pass
        return {"ok": res["returncode"] == 0, "mode": target_mode, "dry_run": dry_run, "result": parsed, "stderr": res["stderr"]}

    def _exec_safe_command(self, args: Dict[str, Any]) -> Dict[str, Any]:
        cmd = str(args["command"])
        cmd_args = [str(a) for a in args.get("args", [])]
        argv = [cmd, *cmd_args]
        if args.get("dry_run"):
            return {"ok": True, "dry_run": True, "planned_argv": argv}
        res = _run_argv(
            argv,
            timeout=self.guardrail.policy.get("command_timeout_sec", 20),
            max_bytes=self.guardrail.policy.get("max_output_bytes", 32768),
        )
        return {"ok": res["returncode"] == 0, "argv": argv, **res}

    def _ui_automate(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """Inspect the Wayland (labwc) session and take screenshots with grim. XWayland is used when X11 exists."""
        action = str(args["action"])
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
        sockets = sorted(p.name for p in runtime.glob("wayland-*") if not p.name.endswith(".lock")) if runtime.is_dir() else []
        wayland = os.environ.get("WAYLAND_DISPLAY") or (sockets[0] if sockets else "")
        display = os.environ.get("DISPLAY", ":0")
        has_x11 = Path("/tmp/.X11-unix/X0").exists()
        if action == "display_info":
            return {
                "ok": True,
                "session": "wayland" if wayland else ("x11" if has_x11 else "none"),
                "wayland_display": wayland,
                "wayland_socket_active": bool(wayland),
                "display": display,
                "x11_socket_active": has_x11,
                "grim_available": bool(shutil.which("grim")),
                "wlr_randr_available": bool(shutil.which("wlr-randr")),
            }
        if args.get("dry_run"):
            return {"ok": True, "dry_run": True, "action": action, "wayland_display": wayland}
        if action == "list_windows":
            # Listing Wayland windows needs a foreign-toplevel client, so
            # the running UI processes are reported instead.
            ps = subprocess.run(["ps", "-eo", "comm"], capture_output=True, text=True, timeout=10).stdout.split()
            ui = sorted({c for c in ps if c in {"labwc", "qs", "quickshell", "swaybg", "dunst", "alacritty", "chromium", "code"}})
            return {"ok": True, "windows_unavailable": True, "ui_processes": ui}
        if action == "screenshot":
            out = str(args.get("output_path", "/tmp/closure-agent-shot.png"))
            if not out.startswith("/tmp/"):
                return {"ok": False, "error": "Screenshot output_path must reside inside /tmp/"}
            if not shutil.which("grim"):
                return {"ok": False, "error": "grim not installed"}
            if not wayland:
                return {"ok": False, "error": "no active Wayland session"}
            env = os.environ.copy()
            env["WAYLAND_DISPLAY"] = wayland
            env["XDG_RUNTIME_DIR"] = str(runtime)
            proc = subprocess.run(["grim", out], capture_output=True, text=True, env=env, timeout=15)
            return {"ok": proc.returncode == 0 and Path(out).exists(), "output_path": out, "stderr": proc.stderr}
        return {"ok": False, "error": f"Unsupported UI action: {action}"}

    def _proton_probe(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        runner = Path("/usr/lib/closure-os/compat/closure_proton_runner.py")
        if not runner.exists():
            runner = Path(__file__).resolve().parent.parent / "compat" / "closure_proton_runner.py"
        res = _run_argv(["python3", str(runner), "--probe"], timeout=10)
        try:
            data = json.loads(res["stdout"]) if res["stdout"].strip() else {}
        except Exception:
            data = {"raw": res["stdout"]}
        return {"ok": res["returncode"] == 0, "proton": data}

    def _proton_update_status(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        updater = Path("/usr/lib/closure-os/compat/proton_updater.py")
        if not updater.exists():
            updater = Path(__file__).resolve().parent.parent / "compat" / "proton_updater.py"
        res = _run_argv(["python3", str(updater), "status"], timeout=10)
        try:
            data = json.loads(res["stdout"]) if res["stdout"].strip() else {}
        except Exception:
            data = {"raw": res["stdout"]}
        return {"ok": res["returncode"] == 0, "proton_updater": data}

    def _server_network_status(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        cc_path = Path("/proc/sys/net/ipv4/tcp_congestion_control")
        qdisc_path = Path("/proc/sys/net/core/default_qdisc")
        swappiness_path = Path("/proc/sys/vm/swappiness")
        bbr = cc_path.read_text(encoding="utf-8").strip() if cc_path.exists() else "unknown"
        qdisc = qdisc_path.read_text(encoding="utf-8").strip() if qdisc_path.exists() else "unknown"
        swappiness = swappiness_path.read_text(encoding="utf-8").strip() if swappiness_path.exists() else "unknown"
        nft_conf = Path("/etc/closure-os/server/nftables-closure.conf")
        ssh_hard = Path("/etc/ssh/sshd_config.d/99-closure-hardening.conf")
        ss_res = _run_argv(["ss", "-tuln"], timeout=5)
        return {
            "ok": True,
            "tcp_congestion_control": bbr,
            "default_qdisc": qdisc,
            "vm_swappiness": swappiness,
            "nftables_config_present": nft_conf.exists(),
            "sshd_hardening_present": ssh_hard.exists(),
            "listening_sockets_preview": ss_res["stdout"].splitlines()[:15],
        }
