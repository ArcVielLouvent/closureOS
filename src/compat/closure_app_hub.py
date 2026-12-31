#!/usr/bin/env python3
"""
Closure OS — One-Stop Control Hub (7-Tab Zero-Terminal Workstation & Server GUI — Arch Linux Minimal)
Daily tasks via responsive non-blocking GTK3 GUI, while Terminal (Alacritty / wheel sudo) remains
the unrestricted supreme admin console:
  1. Monitor & Mode       : Live CPU/RAM/zram/Disk, per-group app RAM, Productivity/Gaming/Battery/Server modes, Brightness
  2. Wi-Fi, BT & Audio    : Scan & connect Wi-Fi (nmcli), Bluetooth (BlueZ/Blueman), PipeWire Speaker & Mic sliders, ARandR/Pavucontrol
  3. Task & Service Mgr   : Interactive process Terminate/Kill (unsaved-data guard) + cgroup freeze + systemd Start/Stop/Restart
  4. Proton Terintegrasi  : Active OS-level Proton status, independent Check/Update/Rollback, Prefix Manager & .exe runner
  5. Applications & Pkgs  : App store over Arch (`pacman -Ss`), Flathub and curated Windows programs, with live log
  6. Storage & Server     : USB/Disk auto-mount/eject (udisksctl), GUI OS Installer, SSH key adder, nftables port toggle, MCP audit
  7. Cardinal SAO         : Live full-spectrum health, counters, readable event stream, and One-Click Recovery (`pacman -Qkk`)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

CARDINAL_SOCK = Path(os.environ.get("CARDINAL_SOCKET", "/run/cardinal/cardinal.sock"))
LOGO_PATH = Path("/usr/share/closure-os/icons/closure-logo-taskbar-64.png")
MCP_AUDIT_LOG = Path("/var/log/closure-agentd-audit.jsonl")

ARCH_PKG_RE = re.compile(r"^[a-z0-9][a-z0-9@._+-]*$")
SSH_PUBKEY_RE = re.compile(r"^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521)\s+[A-Za-z0-9+/=]+(\s+.*)?$")

UNSAVED_DATA_EDITORS = frozenset(
    {"code", "code-oss", "vscodium", "vim", "nvim", "nano", "soffice.bin", "libreoffice", "gimp", "blender", "inkscape"}
)

TABS: List[Tuple[str, str]] = [
    ("monitor", "Monitor and modes"),
    ("connectivity", "Network and audio"),
    ("tasks", "Tasks and services"),
    ("proton", "Windows apps"),
    ("packages", "App store"),
    ("server", "Storage and server"),
    ("cardinal", "Cardinal SAO"),
]

# Curated applications from the official Arch repositories
CURATED_APP_CATALOG: List[Tuple[str, str, str]] = [
    ("LibreOffice", "libreoffice-fresh", "Documents, spreadsheets and presentations"),
    ("VLC", "vlc", "Plays almost every video and audio format"),
    ("GIMP", "gimp", "Photo and raster image editor"),
    ("OBS Studio", "obs-studio", "Screen recording and streaming"),
    ("Steam", "steam", "Game store (needs the multilib repository)"),
    ("Telegram", "telegram-desktop", "Messaging"),
    ("Discord", "discord", "Voice and text chat"),
    ("Inkscape", "inkscape", "Vector graphics"),
    ("Docker", "docker", "Containers for development and servers"),
    ("Git", "git", "Version control"),
    ("Node.js and npm", "npm", "JavaScript runtime and package manager"),
    ("Python pip", "python-pip", "Python package manager"),
    ("htop", "htop", "Interactive process monitor"),
]

MANAGED_SERVICES: Tuple[str, ...] = (
    "cardinal-sao.service",
    "closure-agentd.service",
    "NetworkManager.service",
    "tlp.service",
    "bluetooth.service",
    "sshd.service",
    "nftables.service",
    "fail2ban.service",
    "sddm.service",
)


def validate_package_name(pkg: str) -> bool:
    return bool(ARCH_PKG_RE.match(pkg.strip()))


def validate_firewall_port(port_str: str) -> Optional[int]:
    try:
        p = int(port_str.strip())
    except ValueError:
        return None
    if p < 1 or p > 65535 or p == 7878:
        return None
    return p


def add_ssh_authorized_key(pubkey: str, home_dir: Optional[Path] = None) -> Tuple[bool, str]:
    key = pubkey.strip()
    if not SSH_PUBKEY_RE.match(key):
        return False, "Invalid SSH public key format (must start with ssh-ed25519 / ssh-rsa / ecdsa-sha2-*)."
    base = (home_dir or Path.home()) / ".ssh"
    base.mkdir(parents=True, exist_ok=True)
    os.chmod(base, 0o700)
    auth_file = base / "authorized_keys"
    existing = auth_file.read_text(encoding="utf-8").splitlines() if auth_file.exists() else []
    if key in existing:
        return True, "SSH public key is already in ~/.ssh/authorized_keys."
    existing.append(key)
    auth_file.write_text("\n".join(existing) + "\n", encoding="utf-8")
    os.chmod(auth_file, 0o600)
    return True, f"SSH public key added to {auth_file}."


def query_cardinal(payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(4.0)
            s.connect(str(CARDINAL_SOCK))
            s.sendall((json.dumps(payload) + "\n").encode("utf-8"))
            with s.makefile("r", encoding="utf-8", errors="ignore") as reply:
                return json.loads(reply.readline())
    except Exception as exc:
        return {"status": "OFFLINE", "error": str(exc)}


def read_zram_summary() -> str:
    mm = Path("/sys/block/zram0/mm_stat")
    if mm.exists():
        try:
            parts = [int(x) for x in mm.read_text(encoding="utf-8").split()]
            orig_mb = parts[0] / (1024 * 1024)
            compr_mb = parts[1] / (1024 * 1024)
            ratio = (orig_mb / compr_mb) if compr_mb > 0.1 else 1.0
            return f"zram0: {orig_mb:.1f} MB -> {compr_mb:.1f} MB ({ratio:.2f}x zstd)"
        except Exception:
            pass
    try:
        swaps = Path("/proc/swaps").read_text(encoding="utf-8")
        if "zram" in swaps:
            return "zram0: ACTIVE (zstd)"
    except Exception:
        pass
    return "zram0: configured (standby)"


_profile_module: Any = None


def read_group_stats() -> Dict[str, float]:
    """RAM per application group, measured in this process (starting a Python per refresh cost real CPU)."""
    global _profile_module
    script = Path("/usr/lib/closure-os/ui/chrome_profile_manager.py")
    if not script.exists():
        script = Path(__file__).resolve().parent.parent / "ui" / "chrome_profile_manager.py"
    try:
        if _profile_module is None:
            spec = importlib.util.spec_from_file_location("closure_profile_manager", script)
            module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
            spec.loader.exec_module(module)  # type: ignore[union-attr]
            _profile_module = module
        return _profile_module.inspect_profile_usage().get("group_ram_mb", {})
    except Exception:
        return {}


# ---------------------------------------------------------------------- work mode
WORK_MODES: List[Tuple[str, str, str]] = [
    ("productivity", "Productivity", "full speed, background apps keep running"),
    ("gaming", "Gaming", "full speed, background apps frozen"),
    ("battery", "Battery saver", "lower power use and a dimmer screen"),
]


def current_boot_id() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    except OSError:
        return ""


def on_ac_power(supplies: Path = Path("/sys/class/power_supply")) -> bool:
    mains = []
    for supply in supplies.glob("*"):
        try:
            if (supply / "type").read_text().strip() == "Mains":
                mains.append((supply / "online").read_text().strip() == "1")
        except OSError:
            continue
    return any(mains) if mains else True


def read_governor() -> str:
    try:
        return Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor").read_text().strip()
    except OSError:
        return "unknown"


def load_saved_mode(path: Path) -> Dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_work_mode(path: Path, mode: str, boot: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"mode": mode, "boot": boot}), encoding="utf-8")


def active_work_mode(saved: Dict[str, str], gaming: bool, on_ac: bool, boot: str) -> str:
    """What is really in effect: the game freeze, else this boot's choice, else what TLP picked by itself."""
    if gaming:
        return "gaming"
    if saved.get("boot") == boot and saved.get("mode") in ("productivity", "battery"):
        return saved["mode"]
    return "productivity" if on_ac else "battery"


def mode_detail(mode: str, governor: str, on_ac: bool) -> str:
    title, effect = next((t, e) for key, t, e in WORK_MODES if key == mode)
    power = "on charger" if on_ac else "on battery"
    return f"Active: {title} - {effect}. CPU governor: {governor}, {power}."


def list_top_processes(limit: int = 25) -> List[Tuple[int, str, float, float]]:
    rows: List[Tuple[int, str, float, float]] = []
    try:
        out = subprocess.check_output(
            ["ps", "-eo", "pid,comm,pcpu,rss", "--sort=-rss", "--no-headers"],
            text=True,
            timeout=3,
        )
        for line in out.splitlines()[:limit]:
            parts = line.split()
            if len(parts) >= 4:
                rows.append((int(parts[0]), parts[1], float(parts[2]), round(int(parts[3]) / 1024.0, 1)))
    except Exception:
        pass
    return rows


def list_block_devices() -> List[Dict[str, str]]:
    devices: List[Dict[str, str]] = []
    try:
        raw = subprocess.check_output(["lsblk", "-J", "-o", "NAME,SIZE,FSTYPE,MOUNTPOINT,RM,MODEL"], text=True, timeout=3)
        data = json.loads(raw)

        def _walk(nodes: List[Dict[str, Any]]) -> None:
            for n in nodes:
                name = str(n.get("name", ""))
                if name.startswith("loop") or name.startswith("zram"):
                    continue
                devices.append(
                    {
                        "dev": f"/dev/{name}",
                        "size": str(n.get("size") or ""),
                        "fstype": str(n.get("fstype") or "-"),
                        "mount": str(n.get("mountpoint") or "(unmounted)"),
                        "removable": "USB/Removable" if n.get("rm") in (True, 1, "1") else "Internal",
                        "model": str(n.get("model") or ""),
                    }
                )
                if n.get("children"):
                    _walk(n["children"])

        _walk(data.get("blockdevices", []))
    except Exception:
        pass
    return devices


class WifiNetwork(NamedTuple):
    ssid: str
    signal: int
    security: str
    active: bool


class PackageHit(NamedTuple):
    repo: str
    name: str
    version: str
    description: str
    installed: bool


def parse_nmcli_wifi(output: str) -> List[WifiNetwork]:
    """Parse `nmcli -t -f SSID,SIGNAL,SECURITY,ACTIVE`: ':' inside a value is escaped as '\\:'."""
    best: Dict[str, WifiNetwork] = {}
    for line in output.splitlines():
        parts = [re.sub(r"\\(.)", r"\1", p) for p in re.split(r"(?<!\\):", line)]
        if len(parts) < 4 or not parts[0]:
            continue
        net = WifiNetwork(parts[0], int(parts[1] or 0), parts[2] or "Open", parts[3] == "yes")
        seen = best.get(net.ssid)  # one entry per name: the connected or strongest access point
        if seen is None or (net.active, net.signal) > (seen.active, seen.signal):
            best[net.ssid] = net
    return sorted(best.values(), key=lambda n: (not n.active, -n.signal))


def wifi_connect_argv(ssid: str, password: str) -> List[str]:
    argv = ["nmcli", "--wait", "20", "dev", "wifi", "connect", ssid]
    return argv + ["password", password] if password else argv


def parse_pacman_search(output: str) -> List[PackageHit]:
    hits: List[PackageHit] = []
    for line in output.splitlines():
        if line.startswith((" ", "\t")):
            if hits:
                hits[-1] = hits[-1]._replace(description=line.strip())
            continue
        parts = line.split()
        if len(parts) >= 2 and "/" in parts[0]:
            repo, name = parts[0].split("/", 1)
            hits.append(PackageHit(repo, name, parts[1], "", "[installed" in line))
    return hits


def read_brightness() -> int:
    try:
        out = subprocess.check_output(["brightnessctl", "-m"], text=True, timeout=2)
        return int(out.split(",")[3].rstrip("%\n"))
    except Exception:
        return 75


def read_volume(target: str) -> int:
    try:
        out = subprocess.check_output(["wpctl", "get-volume", target], text=True, timeout=2)
        return round(float(out.split()[1]) * 100)
    except Exception:
        return 70


def read_system_load(previous: Optional[Tuple[int, int]]) -> Tuple[Dict[str, Tuple[float, str]], Optional[Tuple[int, int]]]:
    """CPU (since the previous call), RAM, swap and root filesystem as (fraction, text)."""
    data: Dict[str, Tuple[float, str]] = {}
    current = previous
    try:
        fields = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
        current = (sum(fields), fields[3] + fields[4])
        total = current[0] - (previous[0] if previous else 0)
        idle = current[1] - (previous[1] if previous else 0)
        busy = 1.0 - idle / total if total > 0 else 0.0
        data["cpu"] = (busy, f"{busy * 100:.0f}%")
        mem = {k: int(v.split()[0]) for k, v in (ln.split(":", 1) for ln in Path("/proc/meminfo").read_text().splitlines())}
        for key, total_key, free_key in (("ram", "MemTotal", "MemAvailable"), ("swap", "SwapTotal", "SwapFree")):
            size = mem.get(total_key, 0)
            used = size - mem.get(free_key, 0)
            data[key] = (used / size if size else 0.0, f"{used / 1048576:.1f} / {size / 1048576:.1f} GiB")
        disk = shutil.disk_usage("/")
        data["disk"] = (disk.used / disk.total, f"{disk.used / 2**30:.1f} / {disk.total / 2**30:.1f} GiB")
    except (OSError, ValueError, IndexError):
        pass
    return data, current


def read_proton_summary() -> str:
    probe = (["closure-proton", "--probe"] if shutil.which("closure-proton")
             else [sys.executable, str(Path(__file__).resolve().parent / "closure_proton_runner.py"), "--probe"])
    try:
        info = json.loads(subprocess.check_output(probe, text=True, timeout=8))
    except Exception as exc:
        return f"Proton status unavailable: {exc}"
    return (f"Engine: {info.get('runtime_engine')} ({info.get('runtime_source')}), version {info.get('version')}\n"
            f"Double-click .exe: {'on' if info.get('binfmt_native_exe_enabled') else 'off'}.  "
            f"Synchronisation: {info.get('sync_mode')}")


def describe_reply(resp: Dict[str, Any]) -> str:
    """One readable line for any Cardinal answer."""
    if resp.get("status") == "OFFLINE" and resp.get("error"):
        return "Cardinal is not running (start cardinal-sao.service on the Task page)"
    if "healthy" in resp:
        problems = len(resp.get("corrupted", [])) + len(resp.get("missing", []))
        return f"{resp.get('checked', 0)} files checked, " + ("all intact" if resp["healthy"] else f"{problems} problems")
    if "succeeded" in resp:
        if resp["succeeded"]:
            return "done"
        return f"failed: {str(resp.get('message') or resp.get('action'))[:120]}"
    if "applied" in resp:
        return "done" if resp["applied"] else str(resp.get("reason", "not applied"))
    if "gaming_mode" in resp:
        return f"game freeze {'on' if resp['gaming_mode'] else 'off'}"
    return str(resp.get("error", "sent"))


def describe_event(event: Dict[str, Any]) -> Tuple[str, str, str, str]:
    """(kind, time, target, what happened) for one entry of the daemon's event log."""
    stamp = event.get("ts", "")
    if isinstance(stamp, (int, float)):
        stamp = time.strftime("%H:%M:%S", time.localtime(stamp))
    if "integrity_heal" in event:
        kind, target, action = "Core file", event["integrity_heal"], "restored"
    elif event.get("kind") == "GAVE_UP":
        kind, target, action = "Repair", event.get("target", ""), "gave up after 3 tries, needs attention"
    elif "gaming_mode" in event:
        kind, target, action = "Game freeze", "", "on" if event["gaming_mode"] else "off"
    else:
        kind = str(event.get("classification") or event.get("kind") or ("Repair" if "action" in event else "Memory"))
        target = event.get("target", "")
        action = event.get("action") or event.get("containment") or event.get("detail", "")
    if event.get("succeeded") is False:
        action = f"{action} (failed)"
    return kind.replace("_", " ").title(), str(stamp), str(target)[-60:], str(action)[:90]


def run_async_argv(
    argv: List[str],
    on_line: Callable[[str], None],
    on_done: Callable[[int], None],
) -> None:
    """Runs an argv list asynchronously on a daemon worker thread without blocking GTK."""

    def _worker() -> None:
        try:
            proc = subprocess.Popen(
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                shell=False,
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                on_line(line.rstrip("\n"))
            rc = proc.wait()
            on_done(rc)
        except Exception as exc:
            on_line(f"[ERROR] {exc}")
            on_done(1)

    threading.Thread(target=_worker, daemon=True).start()


def launch_gui(initial_tab: str = "monitor", initial_search: str = "") -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk  # type: ignore

    for p in (str(Path(__file__).resolve().parent.parent / "ui"), "/usr/lib/closure-os/ui"):
        if p not in sys.path:
            sys.path.append(p)
    from closure_gtk import apply_theme, emblem_image  # type: ignore

    apply_theme()

    win = Gtk.Window(title="Closure OS — Control Hub")
    win.set_wmclass("ClosureControlHub", "ClosureControlHub")
    GLib.set_prgname("closure-control-hub")  # app id the dock matches for its running marker
    win.set_default_size(1040, 640)
    win.connect("destroy", Gtk.main_quit)

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    win.add(outer)

    # ------------------------------------------------------------------ widgets
    def label(text: str = "", cls: str = "", wrap: bool = False) -> Gtk.Label:
        lb = Gtk.Label(label=text, xalign=0)
        if cls:
            lb.get_style_context().add_class(cls)
        if wrap:
            lb.set_line_wrap(True)
            lb.set_max_width_chars(70)
        return lb

    def button(text: str, on_click: Callable[[], None], cls: str = "", tip: str = "") -> Gtk.Button:
        b = Gtk.Button(label=text)
        if cls:
            b.get_style_context().add_class(cls)
        if tip:
            b.set_tooltip_text(tip)
        b.connect("clicked", lambda *_: on_click())
        return b

    def hbox(*children: Gtk.Widget, expand: bool = False, spacing: int = 8) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing)
        for child in children:
            box.pack_start(child, expand, expand, 0)
        return box

    def card(title: str, *children: Gtk.Widget) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.get_style_context().add_class("cl-card")
        box.pack_start(label(title.upper(), "cl-section"), False, False, 0)
        for child in children:
            box.pack_start(child, False, False, 0)
        return box

    def page() -> Gtk.Box:
        return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=16)

    def table(columns: Tuple[str, ...], height: int, expand: int = 0) -> Tuple[Gtk.ListStore, Gtk.TreeView, Gtk.ScrolledWindow]:
        store = Gtk.ListStore(*([str] * len(columns)))
        view = Gtk.TreeView(model=store)
        for i, title in enumerate(columns):
            col = Gtk.TreeViewColumn(title, Gtk.CellRendererText(ypad=5, xpad=8), text=i)
            col.set_resizable(True)
            col.set_expand(i == expand)
            view.append_column(col)
        scroll = Gtk.ScrolledWindow()
        scroll.set_min_content_height(height)
        scroll.add(view)
        return store, view, scroll

    def console(height: int = 110) -> Tuple[Gtk.TextBuffer, Gtk.ScrolledWindow]:
        view = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=8, top_margin=6)
        scroll = Gtk.ScrolledWindow()
        scroll.set_min_content_height(height)
        scroll.add(view)
        # the log stays out of the way until something has been written to it
        view.show()
        scroll.set_no_show_all(True)
        view.get_buffer().connect("changed", lambda buf: scroll.show() if buf.get_char_count() else scroll.hide())
        return view.get_buffer(), scroll

    def spawn(argv: List[str]) -> None:
        try:
            subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as exc:
            set_status(f"Could not start {argv[0]}: {exc.strerror}")

    # ------------------------------------------------------------------ header, sidebar, status toast
    header = Gtk.Box(spacing=12)
    header.get_style_context().add_class("cl-header")
    header.pack_start(emblem_image(36), False, False, 0)
    titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    titles.pack_start(label("CLOSURE OS // CONTROL HUB", "cl-title"), False, False, 0)
    titles.pack_start(label("Settings, apps, Windows programs and self-repair in one place", "cl-sub"), False, False, 0)
    header.pack_start(titles, True, True, 0)
    terminal_btn = button("Terminal", lambda: spawn(["alacritty"]), tip="Open the admin terminal")
    terminal_btn.set_valign(Gtk.Align.CENTER)
    header.pack_end(terminal_btn, False, False, 0)
    outer.pack_start(header, False, False, 0)

    stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_UP_DOWN, transition_duration=240)
    sidebar = Gtk.StackSidebar(stack=stack)
    sidebar.set_size_request(210, -1)
    body = Gtk.Box()
    body.pack_start(sidebar, False, False, 0)
    body.pack_start(stack, True, True, 0)
    outer.pack_start(body, True, True, 0)

    toast = label("Ready.", "cl-toast")
    toast.set_ellipsize(3)
    toast_row = Gtk.Box(margin=8)
    toast_row.pack_start(toast, True, True, 0)
    outer.pack_start(toast_row, False, False, 0)

    def set_status(msg: str) -> None:
        def _apply() -> bool:
            toast.set_text(msg)
            ctx = toast.get_style_context()
            ctx.remove_class("flash")
            GLib.timeout_add(30, lambda: (ctx.add_class("flash"), False)[1])
            return False

        GLib.idle_add(_apply)

    def append_console(buf: Gtk.TextBuffer, line: str) -> None:
        def _do() -> bool:
            buf.insert(buf.get_end_iter(), line + "\n")
            return False

        GLib.idle_add(_do)

    def run_logged(argv: List[str], buf: Gtk.TextBuffer, title: str, done: Optional[Callable[[], None]] = None) -> None:
        append_console(buf, "$ " + " ".join(argv))
        set_status(f"{title}...")

        def _finished(rc: int) -> None:
            set_status(f"{title}: {'done' if rc == 0 else f'failed (exit {rc})'}")
            if done:
                GLib.idle_add(lambda: (done(), False)[1])

        run_async_argv(argv, lambda line: append_console(buf, line), _finished)

    def in_thread(work: Callable[[], Any], apply: Callable[[Any], None]) -> None:
        def _run() -> None:
            try:
                result = work()
            except Exception as exc:  # surfaced in the status bar
                set_status(str(exc))
                return
            GLib.idle_add(lambda: (apply(result), False)[1])

        threading.Thread(target=_run, daemon=True).start()

    def add_page(index: int, widget: Gtk.Widget) -> None:
        scroll = Gtk.ScrolledWindow()
        # AUTOMATIC in both directions: a long value on one page must never widen the window off-screen
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(widget)
        stack.add_titled(scroll, TABS[index][0], TABS[index][1])

    # =========================================================================
    # 1: Monitor, work mode, display
    # =========================================================================
    p1 = page()
    meters: Dict[str, Tuple[Gtk.ProgressBar, Gtk.Label]] = {}
    meter_rows = []
    for key, title in (("cpu", "Processor"), ("ram", "Memory"), ("swap", "zram swap"), ("disk", "System disk")):
        bar = Gtk.ProgressBar(valign=Gtk.Align.CENTER)
        value = label("--", "cl-sub")
        value.set_width_chars(22)
        name = label(title)
        name.set_width_chars(12)
        row = Gtk.Box(spacing=10)
        row.pack_start(name, False, False, 0)
        row.pack_start(bar, True, True, 0)
        row.pack_start(value, False, False, 0)
        meters[key] = (bar, value)
        meter_rows.append(row)
    zram_lbl = label(read_zram_summary(), "cl-sub", wrap=True)
    p1.pack_start(card("Live resources", *meter_rows, zram_lbl), False, False, 0)

    group_lbl = label("Measuring memory per application group...", "cl-sub", wrap=True)

    mode_file = Path.home() / ".config" / "closure-os" / "work-mode.json"
    mode_buttons: Dict[str, Gtk.ToggleButton] = {}
    mode_lbl = label("", "cl-sub", wrap=True)
    syncing = {"on": False}

    def show_mode(mode: str) -> None:
        syncing["on"] = True
        for key, btn in mode_buttons.items():
            btn.set_active(key == mode)
        syncing["on"] = False
        mode_lbl.set_text(mode_detail(mode, read_governor(), on_ac_power()))

    def sync_mode() -> None:
        gaming = bool(query_cardinal({"cmd": "status"}).get("gaming_mode"))
        show_mode(active_work_mode(load_saved_mode(mode_file), gaming, on_ac_power(), current_boot_id()))

    def choose_mode(key: str, btn: Gtk.ToggleButton) -> None:
        if syncing["on"]:
            return
        title = next(t for k, t, _ in WORK_MODES if k == key)
        set_status(f"Switching to {title}...")

        def _done(rc: int) -> None:
            def _apply() -> bool:
                if rc != 0:
                    set_status(f"{title} not applied (authorization cancelled or TLP failed).")
                    sync_mode()
                    return False
                reply = query_cardinal({"cmd": "gaming_mode", "enabled": key == "gaming"})
                if key == "gaming" and not reply.get("gaming_mode"):
                    set_status("Power mode applied, but Cardinal could not freeze background apps.")
                else:
                    set_status(f"Mode applied: {title}")
                if key == "battery" and read_brightness() > 50:
                    spawn(["brightnessctl", "set", "50%"])
                    bright.set_value(50)
                save_work_mode(mode_file, key, current_boot_id())
                sync_mode()
                return False

            GLib.idle_add(_apply)

        show_mode(key)
        run_async_argv(["pkexec", "/usr/bin/tlp", "bat" if key == "battery" else "ac"], lambda _line: None, _done)

    modes = Gtk.Box(homogeneous=True)
    modes.get_style_context().add_class("linked")
    modes.get_style_context().add_class("cl-modes")
    for key, title, effect in WORK_MODES:
        btn = Gtk.ToggleButton(label=title)
        btn.set_tooltip_text(effect[0].upper() + effect[1:])
        btn.connect("toggled", lambda b, k=key: choose_mode(k, b))
        mode_buttons[key] = btn
        modes.pack_start(btn, True, True, 0)

    def switch_to_server() -> None:
        md = Gtk.MessageDialog(transient_for=win, modal=True, message_type=Gtk.MessageType.QUESTION,
                               buttons=Gtk.ButtonsType.OK_CANCEL, text="Switch to headless server mode?")
        md.format_secondary_text("The desktop closes and only SSH and the firewall keep running.\n"
                                 "To come back, log in on the text console and run: sudo closure-mode desktop")
        answer = md.run()
        md.destroy()
        if answer == Gtk.ResponseType.OK:
            spawn(["pkexec", "/usr/local/bin/closure-mode", "server"])

    server_btn = button("Switch to server mode...", switch_to_server, tip="Headless server profile (no desktop)")
    server_btn.set_halign(Gtk.Align.START)
    p1.pack_start(card("Work mode", modes, mode_lbl, server_btn, group_lbl), False, False, 0)

    bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 10, 100, 5)
    bright.set_value(read_brightness())
    bright.connect("value-changed", lambda w: spawn(["brightnessctl", "set", f"{int(w.get_value())}%"]))
    p1.pack_start(card("Display", bright, hbox(
        button("Resolution and monitors", lambda: spawn(
            ["alacritty", "--title", "Monitor", "-e", "sh", "-c",
             "wlr-randr; echo; echo 'Change: wlr-randr --output NAME --mode 1366x768'; exec $SHELL"])),
        button("9-profile browser", lambda: spawn(
            ["python3", "/usr/lib/closure-os/ui/chrome_profile_manager.py", "--launch", "profile-1"])),
        button("Files", lambda: spawn(["pcmanfm"])),
    )), False, False, 0)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ui"))
    from closure_installer_gui import default_timezone, list_timezones  # type: ignore

    zone_combo = Gtk.ComboBoxText()
    for zone in list_timezones():
        zone_combo.append(zone, zone.replace("_", " "))
    zone_combo.set_active_id(default_timezone())
    clock_lbl = label("", "cl-sub", wrap=True)
    local_rtc = Gtk.CheckButton(label="Windows is on this computer (keep the hardware clock in local time)")

    def show_clock(*_a) -> bool:
        clock_lbl.set_text(time.strftime("Now: %A %d %B %Y, %H:%M (UTC%z)"))
        return True

    def read_rtc_mode() -> None:
        try:
            local_rtc.set_active(Path("/etc/adjtime").read_text(encoding="utf-8").split()[-1] == "LOCAL")
        except (OSError, IndexError):
            local_rtc.set_active(False)

    def apply_clock(*_a) -> None:
        zone = zone_combo.get_active_id() or default_timezone()
        rtc = "1" if local_rtc.get_active() else "0"
        set_status("Setting the time zone...")

        def _done(rc: int) -> None:
            def _apply() -> bool:
                time.tzset()
                show_clock()
                set_status(f"Time zone set to {zone}." if rc == 0 else "Time zone not changed (cancelled or failed).")
                return False

            GLib.idle_add(_apply)

        # systemd asks for the password itself (polkit); both values are fixed words or names from the tz table
        run_async_argv(["sh", "-c", 'timedatectl set-timezone "$1" && timedatectl set-local-rtc "$2"', "sh",
                        zone, rtc], lambda _line: None, _done)

    read_rtc_mode()
    show_clock()
    GLib.timeout_add_seconds(30, show_clock)
    p1.pack_start(card("Date and time", clock_lbl, hbox(zone_combo, button("Apply", apply_clock)), local_rtc),
                  False, False, 0)
    add_page(0, p1)

    # =========================================================================
    # 2: Network, Bluetooth, audio
    # =========================================================================
    p2 = page()
    wifi_store, wifi_view, wifi_scroll = table(("Network", "Signal", "Security", "Status"), 180)
    wifi_state = label("Press Scan to search for networks.", "cl-sub", wrap=True)

    def scan_wifi() -> None:
        wifi_state.set_text("Scanning...")

        def _work() -> Tuple[List[WifiNetwork], str]:
            subprocess.run(["nmcli", "radio", "wifi", "on"], capture_output=True, timeout=10, check=False)
            res = subprocess.run(
                ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY,ACTIVE", "dev", "wifi", "list", "--rescan", "yes"],
                capture_output=True, text=True, timeout=25, check=False,
            )
            return parse_nmcli_wifi(res.stdout), res.stderr.strip()

        def _apply(result: Tuple[List[WifiNetwork], str]) -> None:
            rows, err = result
            wifi_store.clear()
            for net in rows:
                wifi_store.append([net.ssid, f"{net.signal}%", net.security, "Connected" if net.active else ""])
            if rows:
                wifi_state.set_text(f"{len(rows)} networks found. Double-click one to connect.")
            else:
                wifi_state.set_text(err or "No networks found. Check that airplane mode is off, then press "
                                           "'Repair Wi-Fi' so Cardinal can reload the driver.")

        in_thread(_work, _apply)

    def connect_wifi(*_a) -> None:
        model, it = wifi_view.get_selection().get_selected()
        if it is None:
            set_status("Select a network first.")
            return
        ssid, security = model[it][0], model[it][2]
        password = ""
        if security != "Open":
            dlg = Gtk.Dialog(title=f"Connect to {ssid}", transient_for=win, modal=True)
            dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
            ok = dlg.add_button("Connect", Gtk.ResponseType.OK)
            ok.get_style_context().add_class("suggested-action")
            dlg.set_default_response(Gtk.ResponseType.OK)
            entry = Gtk.Entry(visibility=False, activates_default=True, placeholder_text="Wi-Fi password")
            show = Gtk.CheckButton(label="Show password")
            show.connect("toggled", lambda w: entry.set_visibility(w.get_active()))
            content = dlg.get_content_area()
            content.set_spacing(8)
            content.set_property("margin", 14)
            content.add(label(f"Password for {ssid}"))
            content.add(entry)
            content.add(show)
            dlg.show_all()
            response = dlg.run()
            password = entry.get_text()
            dlg.destroy()
            if response != Gtk.ResponseType.OK:
                return
        set_status(f"Connecting to {ssid}...")
        lines: List[str] = []

        def _done(rc: int) -> None:
            reason = lines[-1] if lines else f"exit {rc}"
            set_status(f"Connected to {ssid}." if rc == 0 else f"Could not connect to {ssid}: {reason}")
            GLib.idle_add(lambda: (scan_wifi(), False)[1])

        run_async_argv(wifi_connect_argv(ssid, password), lines.append, _done)

    def repair_wifi() -> None:
        resp = query_cardinal({"cmd": "heal", "fault_type": "driver", "target": "rtw88_8821ce"})
        set_status(f"Repair Wi-Fi: {describe_reply(resp)}")

    wifi_view.connect("row-activated", connect_wifi)
    p2.pack_start(card("Wi-Fi", wifi_scroll, wifi_state, hbox(
        button("Scan", scan_wifi, "suggested-action"),
        button("Connect", connect_wifi),
        button("Turn off", lambda: spawn(["nmcli", "radio", "wifi", "off"])),
        button("Repair Wi-Fi", repair_wifi, tip="Reload the wireless driver through Cardinal SAO"),
        button("Advanced (VPN, IP)", lambda: spawn(["nm-connection-editor"])),
    )), False, False, 0)

    p2.pack_start(card("Bluetooth", hbox(
        button("Turn on", lambda: (spawn(["bluetoothctl", "power", "on"]), set_status("Bluetooth on."))),
        button("Turn off", lambda: (spawn(["bluetoothctl", "power", "off"]), set_status("Bluetooth off."))),
        button("Pair and manage devices", lambda: spawn(["blueman-manager"])),
    )), False, False, 0)

    def volume_row(title: str, target: str) -> Gtk.Box:
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        scale.set_value(read_volume(target))
        scale.connect("value-changed", lambda w: spawn(["wpctl", "set-volume", target, f"{int(w.get_value())}%"]))
        name = label(title)
        name.set_width_chars(11)
        row = Gtk.Box(spacing=8)
        row.pack_start(name, False, False, 0)
        row.pack_start(scale, True, True, 0)
        row.pack_start(button("Mute", lambda: spawn(["wpctl", "set-mute", target, "toggle"])), False, False, 0)
        return row

    p2.pack_start(card("Audio", volume_row("Speaker", "@DEFAULT_AUDIO_SINK@"),
                       volume_row("Microphone", "@DEFAULT_AUDIO_SOURCE@"),
                       hbox(button("Per-application mixer", lambda: spawn(["pavucontrol"])))), False, False, 0)
    add_page(1, p2)

    # =========================================================================
    # 3: Tasks and services
    # =========================================================================
    p3 = page()
    proc_store, proc_view, proc_scroll = table(("Process", "PID", "CPU", "Memory"), 240)

    def refresh_tasks() -> None:
        def _apply(rows: List[Tuple[int, str, float, float]]) -> None:
            proc_store.clear()
            for pid, name, cpu, ram_mb in rows:
                proc_store.append([name, str(pid), f"{cpu:.1f}%", f"{ram_mb:.1f} MB"])

        in_thread(lambda: list_top_processes(30), _apply)

    def signal_selected(sig: int) -> None:
        model, it = proc_view.get_selection().get_selected()
        if it is None:
            set_status("Select a process first.")
            return
        name, pid = model[it][0], int(model[it][1])
        if name.lower() in UNSAVED_DATA_EDITORS:
            md = Gtk.MessageDialog(transient_for=win, modal=True, message_type=Gtk.MessageType.WARNING,
                                   buttons=Gtk.ButtonsType.YES_NO, text=f"'{name}' may have unsaved work")
            md.format_secondary_text("Stop it anyway? Unsaved changes will be lost.")
            answer = md.run()
            md.destroy()
            if answer != Gtk.ResponseType.YES:
                return
        try:
            os.kill(pid, sig)
            set_status(f"Stopped {name} (PID {pid}).")
        except PermissionError:
            set_status(f"Permission denied for {name} (PID {pid}).")
        except ProcessLookupError:
            set_status(f"{name} has already exited.")
        GLib.timeout_add(400, lambda: (refresh_tasks(), False)[1])

    def freeze(cmd: str) -> None:
        resp = query_cardinal({"cmd": cmd, "slice": "closure-background.slice"})
        set_status(f"Background apps {cmd}: {describe_reply(resp)}")

    p3.pack_start(card("Processes", proc_scroll, hbox(
        button("Refresh", refresh_tasks),
        button("End task", lambda: signal_selected(signal.SIGTERM)),
        button("Force stop", lambda: signal_selected(signal.SIGKILL), "destructive-action"),
        button("Freeze background", lambda: freeze("freeze")),
        button("Unfreeze", lambda: freeze("unfreeze")),
    )), False, False, 0)

    svc_combo = Gtk.ComboBoxText()
    for unit_name in MANAGED_SERVICES:
        svc_combo.append_text(unit_name)
    svc_combo.set_active(0)
    svc_buf, svc_log = console(90)

    def control_svc(action: str) -> None:
        unit = svc_combo.get_active_text()
        if unit:
            run_logged(["pkexec", "/usr/bin/systemctl", action, unit], svc_buf, f"{action} {unit}")

    svc_row = Gtk.Box(spacing=8)
    svc_row.pack_start(svc_combo, True, True, 0)
    for title, action in (("Start", "start"), ("Stop", "stop"), ("Restart", "restart")):
        svc_row.pack_start(button(title, lambda a=action: control_svc(a)), False, False, 0)
    p3.pack_start(card("System services", svc_row, svc_log), False, False, 0)
    add_page(2, p3)

    # =========================================================================
    # 4: Windows programs (Proton)
    # =========================================================================
    p4 = page()
    proton_info_lbl = label("Reading the Proton subsystem...", "cl-sub", wrap=True)
    proton_buf, proton_log = console(120)
    pfx_entry = Gtk.Entry(text="default", placeholder_text="Prefix name, one per app (e.g. my-game)")

    def open_program() -> None:
        dlg = Gtk.FileChooserNative(title="Choose a program to install or run", transient_for=win,
                                    action=Gtk.FileChooserAction.OPEN)
        filt = Gtk.FileFilter()
        filt.set_name("Programs (Windows, Arch package, AppImage, Flatpak)")
        for pattern in ("*.exe", "*.EXE", "*.msi", "*.MSI", "*.bat", "*.pkg.tar.zst", "*.pkg.tar.xz",
                        "*.AppImage", "*.appimage", "*.flatpak", "*.flatpakref", "*.deb", "*.rpm"):
            filt.add_pattern(pattern)
        dlg.add_filter(filt)
        everything = Gtk.FileFilter()
        everything.set_name("All files")
        everything.add_pattern("*")
        dlg.add_filter(everything)
        if dlg.run() == Gtk.ResponseType.ACCEPT:
            spawn(["closure-install", dlg.get_filename()])
        dlg.destroy()

    checks = {
        "dxvk": Gtk.CheckButton(label="DXVK (Direct3D 9-11 on Vulkan)"),
        "vkd3d_proton": Gtk.CheckButton(label="VKD3D-Proton (Direct3D 12)"),
        "ntsync": Gtk.CheckButton(label="NTSYNC"),
    }
    for chk in checks.values():
        chk.set_active(True)

    def save_prefix() -> None:
        name = pfx_entry.get_text().strip() or "default"
        for p in ("/usr/lib/closure-os", str(Path(__file__).resolve().parent.parent)):
            if p not in sys.path:
                sys.path.insert(0, p)
        try:
            from compat.closure_proton_runner import save_prefix_config

            save_prefix_config(name, {key: chk.get_active() for key, chk in checks.items()})
            set_status(f"Prefix '{name}' saved.")
        except Exception as exc:
            set_status(f"Could not save the prefix: {exc}")

    def heal_prefix() -> None:
        name = pfx_entry.get_text().strip() or "default"
        target = str(Path.home() / ".local/share/closure/proton-prefixes" / name)
        resp = query_cardinal({"cmd": "heal", "fault_type": "proton_prefix", "target": target})
        append_console(proton_buf, json.dumps(resp))
        set_status(f"Repair '{name}': {describe_reply(resp)}")

    p4.pack_start(card("Install or run a program",
                       label("Pick a downloaded .exe or .msi (or a Linux package). Double-clicking such a file "
                             "in the file manager does the same.", wrap=True),
                       hbox(button("Open program...", open_program, "suggested-action"))), False, False, 0)
    p4.pack_start(card("Proton runtime", proton_info_lbl, hbox(
        button("Check for updates", lambda: run_logged(
            ["/usr/local/bin/closure-proton-update", "check"], proton_buf, "Proton update check")),
        button("Download latest GE-Proton", lambda: run_logged(
            ["pkexec", "/usr/local/bin/closure-proton-update", "update"], proton_buf, "Proton update")),
        button("Roll back", lambda: run_logged(
            ["pkexec", "/usr/local/bin/closure-proton-update", "rollback"], proton_buf, "Proton rollback")),
    )), False, False, 0)
    p4.pack_start(card("Isolated prefix", pfx_entry, hbox(*checks.values()), hbox(
        button("Save prefix", save_prefix), button("Repair prefix", heal_prefix)), proton_log), False, False, 0)
    add_page(3, p4)

    # =========================================================================
    # 5: Applications
    # =========================================================================
    p5 = page()
    pkg_buf, pkg_log = console(130)
    search_entry = Gtk.SearchEntry(placeholder_text="Search all sources, e.g. vlc, gimp, epic, obs")
    results = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
    results.get_style_context().add_class("cl-store")
    results_scroll = Gtk.ScrolledWindow()
    results_scroll.set_min_content_height(300)
    results_scroll.add(results)
    store_note = label("", "cl-sub", wrap=True)

    for p in (str(Path(__file__).resolve().parent),):
        if p not in sys.path:
            sys.path.append(p)
    import closure_store  # type: ignore

    catalogue: Dict[str, List[Any]] = {"windows": [], "arch": [], "flathub": []}
    state = {"filter": "all", "run": 0, "filling": False}

    def pacman(args: List[str], title: str) -> None:
        run_logged(["pkexec", "/usr/bin/pacman", *args], pkg_buf, title, done=lambda: search())

    def flatpak(action: str, app: Any) -> None:
        commands = closure_store.flatpak_commands(action, app.id)
        verb = "Remove" if action == "remove" else "Install"

        def _next(index: int) -> None:
            after = (lambda: _next(index + 1)) if index + 1 < len(commands) else (lambda: search())
            run_logged(commands[index], pkg_buf, f"{verb} {app.name}", done=after)

        _next(0)

    def windows(action: str, app: Any) -> None:
        run_logged([sys.executable, "-u", str(Path(closure_store.__file__)), action, app.id], pkg_buf,
                   f"{action.title()} {app.name}", done=lambda: search())

    def confirm(question: str, detail: str) -> bool:
        md = Gtk.MessageDialog(transient_for=win, modal=True, message_type=Gtk.MessageType.QUESTION,
                               buttons=Gtk.ButtonsType.OK_CANCEL, text=question)
        md.format_secondary_text(detail)
        answer = md.run()
        md.destroy()
        return answer == Gtk.ResponseType.OK

    def install(app: Any) -> None:
        if app.source == "arch" and validate_package_name(app.id):
            # full sync + upgrade: a partial upgrade is what breaks Arch
            pacman(["-Syu", "--noconfirm", "--needed", app.id], f"Install {app.name}")
        elif app.source == "flathub":
            flatpak("install", app)
        elif app.source == "windows":
            windows("install", app)

    def remove(app: Any) -> None:
        if app.source == "arch" and validate_package_name(app.id):
            pacman(["-Rns", "--noconfirm", app.id], f"Remove {app.name}")
        elif app.source == "flathub":
            flatpak("remove", app)
        elif app.source == "windows" and confirm(
                f"Remove {app.name}?", "Its Windows prefix is deleted too, with the settings and saved games inside."):
            windows("remove", app)

    def open_app(app: Any) -> None:
        if app.source == "flathub":
            spawn(["flatpak", "run", app.id])
        elif app.source == "windows":
            recipe = closure_store.recipe_by_id(app.id)
            target = closure_store.launch_path(recipe)
            if target:
                spawn(["closure-proton", "--prefix", closure_store.recipe_prefix(recipe), str(target)])

    def result_row(app: Any) -> Gtk.ListBoxRow:
        box = Gtk.Box(spacing=10, margin=6)
        badge = label(app.platform, "cl-badge")
        badge.get_style_context().add_class(app.platform.lower())
        badge.set_xalign(0.5)
        badge.set_width_chars(8)
        badge.set_valign(Gtk.Align.CENTER)
        box.pack_start(badge, False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        title = label(app.name)
        title.set_ellipsize(3)
        sub = label(app.summary, "cl-sub")
        sub.set_ellipsize(3)
        text.pack_start(title, False, False, 0)
        text.pack_start(sub, False, False, 0)
        box.pack_start(text, True, True, 0)
        origin = label(app.meta, "cl-sub")
        origin.set_valign(Gtk.Align.CENTER)
        box.pack_start(origin, False, False, 0)
        buttons = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        # packed from the right edge, so single buttons line up with each other down the list
        if app.installed:
            buttons.pack_end(button("Remove", lambda: remove(app), "destructive-action"), False, False, 0)
            if app.source != "arch":
                buttons.pack_end(button("Open", lambda: open_app(app), "suggested-action"), False, False, 0)
        else:
            buttons.pack_end(button("Install", lambda: install(app), "suggested-action"), False, False, 0)
        buttons.set_size_request(150, -1)
        box.pack_end(buttons, False, False, 0)
        row = Gtk.ListBoxRow(activatable=False)
        row.add(box)
        return row

    def render() -> None:
        for child in results.get_children():
            results.remove(child)
        query = search_entry.get_text().strip()
        wanted = ("arch", "windows", "flathub") if state["filter"] == "all" else (state["filter"],)
        apps = [app for source in wanted for app in catalogue[source]]
        for app in closure_store.rank(apps, query)[:90]:
            results.add(result_row(app))
        if not apps:
            results.add(Gtk.ListBoxRow(activatable=False))
            results.get_children()[0].add(label("Nothing to show here yet.", "cl-sub"))
        results.show_all()

    def search(*_a) -> None:
        query = search_entry.get_text().strip()
        state["run"] += 1
        run = state["run"]
        store_note.set_text("Searching..." if query else "")

        def _local() -> Any:
            if not shutil.which("pacman"):
                raise RuntimeError("The package manager is not available on this system.")
            recipes = closure_store.windows_apps()
            if query:
                out = subprocess.run(["pacman", "-Ss", "--", query], capture_output=True, text=True, timeout=30,
                                     check=False).stdout
                hits = parse_pacman_search(out)[:60]
                recipes = [app for app in recipes if closure_store.matches(app, query)]
            else:
                have = set(subprocess.run(["pacman", "-Qq"], capture_output=True, text=True, timeout=10,
                                          check=False).stdout.split())
                hits = [PackageHit("", pkg, "", desc, pkg in have) for _t, pkg, desc in CURATED_APP_CATALOG]
            titles = {pkg: title for title, pkg, _d in CURATED_APP_CATALOG}
            arch = [closure_store.StoreApp("arch", h.name, titles.get(h.name, h.name), h.description, h.installed,
                                           f"Arch {h.repo}".strip()) for h in hits]
            return recipes, arch

        def _apply_local(found: Any) -> None:
            if run != state["run"]:
                return
            catalogue["windows"], catalogue["arch"] = found
            render()

        def _flathub() -> Any:
            have = closure_store.flatpak_installed()
            try:
                if query:
                    return closure_store.flathub_search(query, have), ""
                return closure_store.flathub_popular(have), ""
            except (OSError, ValueError):
                return [], "Flathub is not reachable (offline?). Arch and Windows programs are still listed."

        def _apply_flathub(found: Any) -> None:
            if run != state["run"]:
                return
            catalogue["flathub"], note = found
            render()
            store_note.set_text(note)
            if query:
                total = sum(len(v) for v in catalogue.values())
                set_status(f"{total} {'program matches' if total == 1 else 'programs match'} '{query}'." if total else f"Nothing matches '{query}'.")

        catalogue["flathub"] = []
        in_thread(_local, _apply_local)
        in_thread(_flathub, _apply_flathub)

    def choose_filter(key: str, btn: Gtk.RadioButton) -> None:
        if btn.get_active():
            state["filter"] = key
            render()

    filters = Gtk.Box()
    filters.get_style_context().add_class("linked")
    filters.get_style_context().add_class("cl-modes")
    group: Optional[Gtk.RadioButton] = None
    for key, title in (("all", "All"), ("arch", "Arch"), ("flathub", "Flathub"), ("windows", "Windows")):
        radio = Gtk.RadioButton.new_with_label_from_widget(group, title)
        radio.set_mode(False)  # drawn as a toggle button
        group = group or radio
        radio.connect("toggled", lambda b, k=key: choose_filter(k, b))
        filters.pack_start(radio, False, False, 0)

    def update_all() -> None:
        def _flatpaks() -> None:
            if shutil.which("flatpak"):
                run_logged(["flatpak", "update", "--user", "-y", "--noninteractive"], pkg_buf, "Flatpak update",
                           done=lambda: search())
            else:
                search()

        run_logged(["pkexec", "/usr/bin/pacman", "-Syu", "--noconfirm"], pkg_buf, "System update", done=_flatpaks)

    search_entry.connect("activate", search)
    search_entry.connect("search-changed", lambda w: None if w.get_text().strip() else search())
    search_row = Gtk.Box(spacing=8)
    search_row.pack_start(search_entry, True, True, 0)
    search_row.pack_start(button("Search", search, "suggested-action"), False, False, 0)
    p5.pack_start(card("App store", search_row, filters, store_note, results_scroll, hbox(
        button("Install from a file...", open_program),
        button("Update the whole system", update_all, tip="System packages first, then Flathub apps"),
    ), pkg_log), False, False, 0)
    add_page(4, p5)

    # =========================================================================
    # 6: Storage and server
    # =========================================================================
    p6 = page()
    disk_store, disk_view, disk_scroll = table(("Device", "Size", "Filesystem", "Mounted at", "Type"), 150)

    def refresh_disks() -> None:
        def _apply(devices: List[Dict[str, str]]) -> None:
            disk_store.clear()
            for d in devices:
                disk_store.append([d["dev"], d["size"], d["fstype"], d["mount"], d["removable"]])

        in_thread(list_block_devices, _apply)

    def disk_action(verb: str) -> None:
        model, it = disk_view.get_selection().get_selected()
        if it is None:
            set_status("Select a partition first.")
            return
        run_async_argv(["udisksctl", verb, "-b", model[it][0]], set_status,
                       lambda _rc: GLib.idle_add(lambda: (refresh_disks(), False)[1]))

    p6.pack_start(card("Disks and USB", disk_scroll, hbox(
        button("Refresh", refresh_disks),
        button("Mount", lambda: disk_action("mount")),
        button("Safely remove", lambda: disk_action("unmount")),
        button("Install Closure OS to a disk", lambda: spawn(["closure-installer-gui"]), "suggested-action"),
    )), False, False, 0)

    port_entry = Gtk.Entry(placeholder_text="TCP port, e.g. 8080 (7878 is reserved)")
    srv_buf, srv_log = console(110)

    def run_fw(action: str) -> None:
        argv = ["pkexec", "/usr/libexec/closure-os/closure-firewall-helper"]
        if action == "list":
            run_logged(argv + ["list"], srv_buf, "Firewall rules")
            return
        port = validate_firewall_port(port_entry.get_text())
        if port is None:
            set_status("Invalid or blocked port (7878 must never be public).")
            return
        run_logged(argv + [action, "tcp", str(port)], srv_buf, f"Firewall {action} {port}")

    def add_key() -> None:
        dlg = Gtk.Dialog(title="Add SSH public key", transient_for=win, modal=True)
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dlg.add_button("Add key", Gtk.ResponseType.OK).get_style_context().add_class("suggested-action")
        entry = Gtk.Entry(width_chars=64, placeholder_text="ssh-ed25519 AAAA... user@host")
        content = dlg.get_content_area()
        content.set_property("margin", 14)
        content.add(label("Paste the public key for ~/.ssh/authorized_keys"))
        content.add(entry)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            _ok, msg = add_ssh_authorized_key(entry.get_text())
            set_status(msg)
            append_console(srv_buf, f"[SSH] {msg}")
        dlg.destroy()

    def load_audit() -> None:
        if MCP_AUDIT_LOG.exists():
            lines = MCP_AUDIT_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()[-25:]
            srv_buf.set_text("\n".join(lines) or "The MCP audit log is empty.")
        else:
            srv_buf.set_text(f"{MCP_AUDIT_LOG} does not exist yet.")

    p6.pack_start(card("Server: firewall, SSH keys, MCP audit", port_entry, hbox(
        button("Open port", lambda: run_fw("allow")),
        button("Close port", lambda: run_fw("deny")),
        button("Show rules", lambda: run_fw("list")),
        button("Add SSH key", add_key),
        button("MCP audit log", load_audit),
    ), srv_log), False, False, 0)
    add_page(5, p6)

    # =========================================================================
    # 7: Cardinal SAO
    # =========================================================================
    p7 = page()
    cardinal_state = label("Contacting Cardinal...", "cl-big")
    cardinal_counts = label("", "cl-sub")
    events_store, _events_view, events_scroll = table(("Event", "Time", "Target", "Action"), 250, expand=3)

    def cardinal(title: str, payload: Dict[str, Any]) -> None:
        set_status(f"Cardinal: {title}...")
        in_thread(lambda: query_cardinal(payload),
                  lambda resp: set_status(f"{title}: {describe_reply(resp)}"))

    p7.pack_start(card("Live state", cardinal_state, cardinal_counts, events_scroll), False, False, 0)
    heal_grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)
    heals = (
        ("Repair desktop shell", {"cmd": "heal", "fault_type": "ui", "target": "quickshell"}),
        ("Repair Wi-Fi driver", {"cmd": "heal", "fault_type": "driver", "target": "rtw88_8821ce"}),
        ("Clear broken caches", {"cmd": "heal", "fault_type": "cache", "target": "core"}),
        ("Verify core files", {"cmd": "verify_integrity"}),
        ("Verify all packages", {"cmd": "heal", "fault_type": "package", "target": "verify"}),
        ("Repair Proton prefix", {"cmd": "heal", "fault_type": "proton_prefix",
                                  "target": str(Path.home() / ".local/share/closure/proton-prefixes/default")}),
    )
    for i, (title, payload) in enumerate(heals):
        heal_grid.attach(button(title, lambda t=title, pl=payload: cardinal(t, pl)), i % 3, i // 3, 1, 1)
    p7.pack_start(card("One-click repair", heal_grid), False, False, 0)

    rollback_buf, rollback_log = console(70)

    def roll_back() -> None:
        md = Gtk.MessageDialog(transient_for=win, modal=True, message_type=Gtk.MessageType.WARNING,
                               buttons=Gtk.ButtonsType.YES_NO, text="Roll back to before the last update?")
        md.format_secondary_text("System files and installed programs go back to the previous snapshot. "
                                 "Your files in /home are not touched. A restart is needed afterwards.")
        answer = md.run()
        md.destroy()
        if answer == Gtk.ResponseType.YES:
            run_logged(["pkexec", "/usr/local/bin/closure-rollback"], rollback_buf, "Rollback")

    p7.pack_start(card("Update safety",
                       label("A snapshot is taken before every update. If an update broke something, go back "
                             "here, or pick a snapshot from the boot menu.", wrap=True),
                       hbox(button("Roll back the last update", roll_back, "destructive-action"),
                            button("Restart now", lambda: spawn(["systemctl", "reboot"]))),
                       rollback_log), False, False, 0)
    add_page(6, p7)

    # ------------------------------------------------------------------ periodic refresh
    busy = {"active": False, "proton": False, "cpu": None, "groups_at": 0.0}

    def refresh_dashboard() -> bool:
        """Collect telemetry off the GTK thread; only the visible page is updated."""
        if busy["active"]:
            return True
        busy["active"] = True
        current = stack.get_visible_child_name()

        def _collect() -> None:
            try:
                data: Dict[str, Any] = {}
                if current == "monitor":
                    data["sys"], busy["cpu"] = read_system_load(busy["cpu"])
                    data["zram"] = read_zram_summary()
                    if time.monotonic() - busy["groups_at"] >= 10:
                        busy["groups_at"] = time.monotonic()
                        data["groups"] = read_group_stats()
                if current == "proton" and not busy["proton"]:
                    data["proton"] = read_proton_summary()
                    busy["proton"] = True  # the runtime only changes after an update
                if current == "cardinal":
                    data["cardinal"] = query_cardinal({"cmd": "status"})
                GLib.idle_add(lambda: (_apply(data), False)[1])
            finally:
                busy["active"] = False

        def _apply(data: Dict[str, Any]) -> None:
            for key, (fraction, text) in data.get("sys", {}).items():
                meters[key][0].set_fraction(min(1.0, max(0.0, fraction)))
                meters[key][1].set_text(text)
            if "zram" in data:
                zram_lbl.set_text(data["zram"])
            if data.get("groups"):
                group_lbl.set_text("   ".join(f"{k}: {v:.0f} MB" for k, v in data["groups"].items()))
            if data.get("proton"):
                proton_info_lbl.set_text(data["proton"])
            if "cardinal" in data:
                st = data["cardinal"]
                state = str(st.get("status", "OFFLINE"))
                cardinal_state.set_text(f"Cardinal SAO: {state}")
                ctx = cardinal_state.get_style_context()
                for cls in ("cl-ok", "cl-warn", "cl-bad"):
                    ctx.remove_class(cls)
                ctx.add_class({"NOMINAL": "cl-ok", "OFFLINE": "cl-bad"}.get(state, "cl-warn"))
                cnt = st.get("counters", {})
                cardinal_counts.set_text(
                    f"Repairs since boot: {cnt.get('total_recoveries', 0)}  (core {cnt.get('core_recoveries', 0)}, "
                    f"shell {cnt.get('ui_recoveries', 0)}, apps {cnt.get('app_recoveries', 0)}). "
                    f"Game freeze: {'on' if st.get('gaming_mode') else 'off'}.")
                events_store.clear()
                for event in reversed(st.get("recent_events", [])):
                    events_store.append(list(describe_event(event)))

        threading.Thread(target=_collect, daemon=True).start()
        return True

    # each tab is filled the first time it is opened, so opening the Hub stays cheap
    loaders: Dict[str, Callable[[], None]] = {"tasks": refresh_tasks, "server": refresh_disks, "packages": search}

    def on_tab(*_a) -> None:
        load = loaders.pop(stack.get_visible_child_name() or "", None)
        if load:
            load()
        refresh_dashboard()

    stack.connect("notify::visible-child-name", on_tab)
    sync_mode()
    refresh_dashboard()
    GLib.timeout_add(2500, refresh_dashboard)

    win.show_all()
    tab_keys = [k for k, _ in TABS]
    if initial_tab in tab_keys:
        stack.set_visible_child_name(initial_tab)
    on_tab()
    if initial_search:
        loaders.pop("packages", None)
        stack.set_visible_child_name("packages")
        search_entry.set_text(initial_search)
        search()
    Gtk.main()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS Control Hub")
    parser.add_argument("--tab", choices=[k for k, _ in TABS], default="monitor", help="Open directly on a specific tab")
    parser.add_argument("--search", default="", help="Open the app store searching for this name")
    parser.add_argument("--gaming-mode", choices=("on", "off"), default=None, help="Toggle Gaming Mode via Cardinal CLI")
    parser.add_argument("--list-tabs", action="store_true", help="Print available GUI tabs & catalog metadata as JSON")
    args = parser.parse_args()

    if args.list_tabs:
        print(
            json.dumps(
                {
                    "ok": True,
                    "tab_count": len(TABS),
                    "tabs": [{"id": k, "label": lbl} for k, lbl in TABS],
                    "catalog_count": len(CURATED_APP_CATALOG),
                    "managed_services": list(MANAGED_SERVICES),
                },
                indent=2,
            )
        )
        return 0

    if args.gaming_mode is not None:
        resp = query_cardinal({"cmd": "gaming_mode", "enabled": args.gaming_mode == "on"})
        print(json.dumps(resp, indent=2))
        return 0 if resp.get("ok", False) else 1

    return launch_gui(initial_tab=args.tab, initial_search=args.search)


if __name__ == "__main__":
    sys.exit(main())
