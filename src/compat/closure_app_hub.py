#!/usr/bin/env python3
"""
Closure OS — One-Stop Control Hub (7-Tab Zero-Terminal Workstation & Server GUI — Arch Linux Minimal)
Daily tasks via responsive non-blocking GTK3 GUI, while Terminal (Alacritty / wheel sudo) remains
the unrestricted supreme admin console:
  1. Monitor & Mode       : Live CPU/RAM/zram/Disk, per-group app RAM, Productivity/Gaming/Battery/Server modes, Brightness
  2. Wi-Fi, BT & Audio    : Scan & connect Wi-Fi (nmcli), Bluetooth (BlueZ/Blueman), PipeWire Speaker & Mic sliders, ARandR/Pavucontrol
  3. Task & Service Mgr   : Interactive process Terminate/Kill (unsaved-data guard) + cgroup freeze + systemd Start/Stop/Restart
  4. Proton Terintegrasi  : Active OS-level Proton status, independent Check/Update/Rollback, Prefix Manager & .exe runner
  5. Applications & Pkgs  : Curated Arch app catalog, `pacman -Ss`, Install (`pacman -Syu --needed`)/Remove/OS Upgrade with live log
  6. Storage & Server     : USB/Disk auto-mount/eject (udisksctl), GUI OS Installer, SSH key adder, nftables port toggle, MCP audit
  7. Cardinal SAO         : Live full-spectrum health, counters, readable event stream, and One-Click Recovery (`pacman -Qkk`)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

CARDINAL_SOCK = Path(os.environ.get("CARDINAL_SOCKET", "/run/cardinal/cardinal.sock"))
LOGO_PATH = Path("/usr/share/closure-os/icons/closure-logo-taskbar-64.png")
MCP_AUDIT_LOG = Path("/var/log/closure-agentd-audit.jsonl")

ARCH_PKG_RE = re.compile(r"^[a-z0-9][a-z0-9@._+-]*$")
SSH_PUBKEY_RE = re.compile(r"^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521)\s+[A-Za-z0-9+/=]+(\s+.*)?$")

UNSAVED_DATA_EDITORS = frozenset(
    {"code", "code-oss", "vscodium", "vim", "nvim", "nano", "soffice.bin", "libreoffice", "gimp", "blender", "inkscape"}
)

TABS: List[Tuple[str, str]] = [
    ("monitor", "Monitor & Mode"),
    ("connectivity", "Wi-Fi, BT & Audio"),
    ("tasks", "Task & Service"),
    ("proton", "Proton OS"),
    ("packages", "Applications & Packages"),
    ("server", "Storage & Server"),
    ("cardinal", "Cardinal SAO"),
]

# Official Arch Linux [extra] / [core] curated packages
CURATED_APP_CATALOG: List[Tuple[str, str, str]] = [
    ("Git (Version Control)", "git", "Kontrol versi kode sumber"),
    ("Docker Engine", "docker", "Container runtime for dev & server"),
    ("LibreOffice Fresh", "libreoffice-fresh", "Pengolah dokumen, spreadsheet, presentasi"),
    ("VLC Media Player", "vlc", "Pemutar video & audio multi-format"),
    ("GIMP Image Editor", "gimp", "Editor gambar raster"),
    ("htop System Monitor", "htop", "Interactive process monitor"),
    ("Python Pip", "python-pip", "Python package manager"),
    ("Node.js & npm", "npm", "Runtime JavaScript modern + npm"),
    ("Tmux Multiplexer", "tmux", "Terminal session multiplexer"),
    ("Rsync Backup Tool", "rsync", "Fast file sync & backup"),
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
            data = s.recv(65536).decode("utf-8", errors="ignore")
            return json.loads(data)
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


def read_group_stats() -> Dict[str, float]:
    script = Path("/usr/lib/closure-os/ui/chrome_profile_manager.py")
    if not script.exists():
        script = Path(__file__).resolve().parent.parent / "ui" / "chrome_profile_manager.py"
    try:
        out = subprocess.check_output([sys.executable, str(script), "--stats"], text=True, timeout=2)
        return json.loads(out).get("group_ram_mb", {})
    except Exception:
        return {}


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


def launch_gui(initial_tab: str = "monitor") -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # type: ignore

    css = b"""
    window { background-color: #0b0b0b; color: #ffffff; font-family: "JetBrains Mono", monospace; }
    notebook tab { background-color: #141418; color: #a0a0a0; padding: 6px 10px; font-size: 11px; }
    notebook tab:checked { background-color: #e60026; color: #ffffff; }
    .hdr { font-size: 15px; font-weight: bold; color: #ffffff; }
    .sub { font-size: 11px; color: #a0a0a0; }
    .sec { font-size: 12px; font-weight: bold; color: #ff1a3c; }
    button { background-color: #141418; color: #ffffff; border: 1px solid #e60026; padding: 6px 10px; font-size: 11px; }
    button:hover { background-color: #e60026; }
    entry { background-color: #000000; color: #ffffff; border: 1px solid #e60026; padding: 5px; }
    textview, textview text { background-color: #060608; color: #e4e4e7; font-size: 11px; }
    treeview { background-color: #0e0e12; color: #ffffff; }
    treeview:selected { background-color: #e60026; color: #ffffff; }
    """
    prov = Gtk.CssProvider()
    prov.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    win = Gtk.Window(title="Closure OS — One-Stop Control Hub (Arch Minimal)")
    win.set_wmclass("ClosureControlHub", "ClosureControlHub")
    win.set_default_size(940, 620)
    win.connect("destroy", Gtk.main_quit)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
    win.add(root)

    hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    if LOGO_PATH.exists():
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(LOGO_PATH), 34, 34, True)
        hdr.pack_start(Gtk.Image.new_from_pixbuf(pix), False, False, 0)
    t_lbl = Gtk.Label(label="CLOSURE OS // ONE-STOP CONTROL HUB (ARCH MINIMAL)")
    t_lbl.get_style_context().add_class("hdr")
    hdr.pack_start(t_lbl, True, True, 0)
    btn_admin_term = Gtk.Button(label=">_ Admin Terminal (Root/Wheel)")
    btn_admin_term.set_tooltip_text("Unrestricted full terminal access (highest OS authority)")
    btn_admin_term.connect("clicked", lambda *_: subprocess.Popen(["alacritty"]))
    hdr.pack_end(btn_admin_term, False, False, 0)
    root.pack_start(hdr, False, False, 0)

    status_banner = Gtk.Label(label="Siap.")
    status_banner.get_style_context().add_class("sub")
    status_banner.set_xalign(0)

    tabs = Gtk.Notebook()
    tabs.set_scrollable(True)
    root.pack_start(tabs, True, True, 0)
    root.pack_start(status_banner, False, False, 2)

    def set_status(msg: str) -> None:
        GLib.idle_add(lambda: (status_banner.set_text(msg), False)[1])

    def append_console(buf: Gtk.TextBuffer, line: str) -> None:
        def _do() -> bool:
            end = buf.get_end_iter()
            buf.insert(end, line + "\n")
            return False

        GLib.idle_add(_do)

    # =========================================================================
    # TAB 1: Monitor, Mode Kerja & Brightness
    # =========================================================================
    tab1 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=10)
    zram_lbl = Gtk.Label(label=read_zram_summary())
    zram_lbl.set_xalign(0)
    tab1.pack_start(zram_lbl, False, False, 0)

    group_lbl = Gtk.Label(label="Loading resource statistics per application group...")
    group_lbl.set_xalign(0)
    tab1.pack_start(group_lbl, False, False, 4)

    mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    for label, action in (
        ("Productivity (AC)", lambda: (subprocess.Popen(["pkexec", "/usr/bin/tlp", "ac"]), query_cardinal({"cmd": "gaming_mode", "enabled": False}))),
        ("Gaming Mode (Freeze BG)", lambda: (subprocess.Popen(["pkexec", "/usr/bin/tlp", "ac"]), query_cardinal({"cmd": "gaming_mode", "enabled": True}))),
        ("Battery Saver (BAT)", lambda: (subprocess.Popen(["pkexec", "/usr/bin/tlp", "bat"]), query_cardinal({"cmd": "gaming_mode", "enabled": False}))),
        ("Server Mode (Headless)", lambda: subprocess.Popen(["pkexec", "/usr/local/bin/closure-mode", "server"])),
    ):
        b = Gtk.Button(label=label)
        b.connect("clicked", lambda _w, fn=action, lbl=label: (fn(), set_status(f"Mode diterapkan: {lbl}")))
        mode_row.pack_start(b, True, True, 0)
    tab1.pack_start(mode_row, False, False, 4)

    bright_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    bright_row.pack_start(Gtk.Label(label="Screen Brightness:"), False, False, 0)
    bright_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 10, 100, 5)
    bright_scale.set_value(75)
    bright_scale.connect(
        "value-changed",
        lambda w: subprocess.Popen(["brightnessctl", "set", f"{int(w.get_value())}%"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
    )
    bright_row.pack_start(bright_scale, True, True, 0)
    btn_arandr = Gtk.Button(label="Display Resolution / Monitor (wlr-randr)")
    btn_arandr.connect(
        "clicked",
        lambda *_: subprocess.Popen(["alacritty", "--title", "Monitor", "-e", "sh", "-c", "wlr-randr; echo; echo 'Change: wlr-randr --output NAME --mode 1366x768'; exec $SHELL"]),
    )
    bright_row.pack_start(btn_arandr, False, False, 0)
    tab1.pack_start(bright_row, False, False, 4)

    quick_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    for label, cmd in (
        ("9-Profile Browser", ["python3", "/usr/lib/closure-os/ui/chrome_profile_manager.py", "--launch", "profile-1"]),
        ("File Manager", ["pcmanfm"]),
        ("Terminal", ["alacritty"]),
        ("Companion", ["python3", "/usr/lib/closure-os/ui/closure_companion.py"]),
    ):
        b = Gtk.Button(label=label)
        b.connect("clicked", lambda _w, c=cmd: subprocess.Popen(c))
        quick_row.pack_start(b, True, True, 0)
    tab1.pack_start(quick_row, False, False, 4)
    tabs.append_page(tab1, Gtk.Label(label=TABS[0][1]))

    # =========================================================================
    # TAB 2: Wi-Fi, Bluetooth & Audio (PipeWire)
    # =========================================================================
    tab2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=10)

    w_hdr = Gtk.Label(label="WI-FI & NETWORK (NetworkManager)")
    w_hdr.get_style_context().add_class("sec")
    w_hdr.set_xalign(0)
    tab2.pack_start(w_hdr, False, False, 0)

    wifi_store = Gtk.ListStore(str, str, str, str)
    wifi_view = Gtk.TreeView(model=wifi_store)
    for i, col_title in enumerate(("SSID", "Sinyal", "Keamanan", "Status")):
        wifi_view.append_column(Gtk.TreeViewColumn(col_title, Gtk.CellRendererText(), text=i))
    wifi_scroll = Gtk.ScrolledWindow()
    wifi_scroll.set_min_content_height(110)
    wifi_scroll.add(wifi_view)
    tab2.pack_start(wifi_scroll, False, True, 0)

    def scan_wifi(*_a) -> None:
        set_status("Scanning Wi-Fi networks...")

        def _work() -> None:
            rows: List[Tuple[str, str, str, str]] = []
            try:
                out = subprocess.check_output(
                    ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY,ACTIVE", "dev", "wifi", "list", "--rescan", "yes"],
                    text=True,
                    timeout=10,
                )
                for line in out.splitlines():
                    parts = line.split(":")
                    if len(parts) >= 4 and parts[0]:
                        rows.append((parts[0], f"{parts[1]}%", parts[2] or "Open", "Active" if parts[3] == "yes" else "-"))
            except Exception:
                pass

            def _apply() -> bool:
                wifi_store.clear()
                for r in rows[:20]:
                    wifi_store.append(list(r))
                status_banner.set_text(f"Ditemukan {len(rows)} Wi-Fi networks.")
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_work, daemon=True).start()

    def connect_selected_wifi(*_a) -> None:
        sel = wifi_view.get_selection().get_selected()
        if not sel or sel[1] is None:
            set_status("Select a Wi-Fi SSID first.")
            return
        ssid = wifi_store[sel[1]][0]
        dlg = Gtk.Dialog(title=f"Connect to {ssid}", transient_for=win, flags=0)
        dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OK, Gtk.ResponseType.OK)
        box = dlg.get_content_area()
        pwd = Gtk.Entry()
        pwd.set_visibility(False)
        pwd.set_placeholder_text("Wi-Fi password (leave empty if open)...")
        box.add(Gtk.Label(label=f"SSID: {ssid}"))
        box.add(pwd)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            pw_val = pwd.get_text()
            argv = ["nmcli", "dev", "wifi", "connect", ssid]
            if pw_val:
                argv.extend(["password", pw_val])
            set_status(f"Connecting to {ssid}...")
            run_async_argv(
                argv,
                lambda line: set_status(f"Wi-Fi: {line}"),
                lambda rc: set_status(f"Wi-Fi {ssid}: {'Connected' if rc == 0 else 'Connection failed'}"),
            )
        dlg.destroy()

    wifi_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    for lbl, fn in (
        ("Scan Wi-Fi", scan_wifi),
        ("Connect SSID", connect_selected_wifi),
        ("Wi-Fi ON", lambda *_: subprocess.Popen(["nmcli", "radio", "wifi", "on"])),
        ("Wi-Fi OFF", lambda *_: subprocess.Popen(["nmcli", "radio", "wifi", "off"])),
        ("VPN / IP Lanjutan", lambda *_: subprocess.Popen(["nm-connection-editor"])),
    ):
        b = Gtk.Button(label=lbl)
        b.connect("clicked", fn)
        wifi_btns.pack_start(b, True, True, 0)
    tab2.pack_start(wifi_btns, False, False, 2)

    bt_hdr = Gtk.Label(label="BLUETOOTH (BlueZ + WirePlumber A2DP/LDAC/HFP)")
    bt_hdr.get_style_context().add_class("sec")
    bt_hdr.set_xalign(0)
    tab2.pack_start(bt_hdr, False, False, 4)

    bt_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    for lbl, cmd in (
        ("Bluetooth ON", ["bluetoothctl", "power", "on"]),
        ("Bluetooth OFF", ["bluetoothctl", "power", "off"]),
        ("Open Bluetooth Manager (Blueman)", ["blueman-manager"]),
    ):
        b = Gtk.Button(label=lbl)
        b.connect("clicked", lambda _w, c=cmd, l=lbl: (subprocess.Popen(c), set_status(f"Bluetooth: {l}")))
        bt_btns.pack_start(b, True, True, 0)
    tab2.pack_start(bt_btns, False, False, 2)

    au_hdr = Gtk.Label(label="AUDIO SPEAKER & MIKROFON (PipeWire 48kHz / Quantum 512)")
    au_hdr.get_style_context().add_class("sec")
    au_hdr.set_xalign(0)
    tab2.pack_start(au_hdr, False, False, 4)

    spk_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    spk_row.pack_start(Gtk.Label(label="Speaker:"), False, False, 0)
    spk_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
    spk_scale.set_value(70)
    spk_scale.connect("value-changed", lambda w: subprocess.Popen(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{int(w.get_value())}%"]))
    spk_row.pack_start(spk_scale, True, True, 0)
    btn_mute_spk = Gtk.Button(label="Mute Speaker")
    btn_mute_spk.connect("clicked", lambda *_: subprocess.Popen(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"]))
    spk_row.pack_start(btn_mute_spk, False, False, 0)
    tab2.pack_start(spk_row, False, False, 2)

    mic_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    mic_row.pack_start(Gtk.Label(label="Mikrofon:"), False, False, 0)
    mic_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
    mic_scale.set_value(70)
    mic_scale.connect("value-changed", lambda w: subprocess.Popen(["wpctl", "set-volume", "@DEFAULT_AUDIO_SOURCE@", f"{int(w.get_value())}%"]))
    mic_row.pack_start(mic_scale, True, True, 0)
    btn_mute_mic = Gtk.Button(label="Mute Mic")
    btn_mute_mic.connect("clicked", lambda *_: subprocess.Popen(["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"]))
    btn_pavu = Gtk.Button(label="Per-Application Mixer (pavucontrol)")
    btn_pavu.connect("clicked", lambda *_: subprocess.Popen(["pavucontrol"]))
    mic_row.pack_start(btn_mute_mic, False, False, 0)
    mic_row.pack_start(btn_pavu, False, False, 0)
    tab2.pack_start(mic_row, False, False, 2)
    tabs.append_page(tab2, Gtk.Label(label=TABS[1][1]))

    # =========================================================================
    # TAB 3: Interactive Task Manager & Systemd Service Manager
    # =========================================================================
    tab3 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=10)

    proc_store = Gtk.ListStore(int, str, str, str)
    proc_view = Gtk.TreeView(model=proc_store)
    for i, col_title in enumerate(("PID", "Process", "CPU%", "RAM (MB)")):
        proc_view.append_column(Gtk.TreeViewColumn(col_title, Gtk.CellRendererText(), text=i))
    proc_scroll = Gtk.ScrolledWindow()
    proc_scroll.set_min_content_height(170)
    proc_scroll.add(proc_view)
    tab3.pack_start(proc_scroll, True, True, 0)

    def refresh_tasks(*_a) -> None:
        proc_store.clear()
        for pid, name, cpu, ram_mb in list_top_processes(25):
            proc_store.append([pid, name, f"{cpu:.1f}%", f"{ram_mb:.1f}"])

    def signal_selected_proc(sig: int) -> None:
        sel = proc_view.get_selection().get_selected()
        if not sel or sel[1] is None:
            set_status("Select a process in the table first.")
            return
        pid, name = proc_store[sel[1]][0], proc_store[sel[1]][1]
        if name.lower() in UNSAVED_DATA_EDITORS:
            md = Gtk.MessageDialog(
                transient_for=win,
                flags=0,
                message_type=Gtk.MessageType.WARNING,
                buttons=Gtk.ButtonsType.YES_NO,
                text=f"Peringatan Unsaved-Data Whitelist: '{name}' (PID {pid})",
            )
            md.format_secondary_text("This application may have unsaved documents. Stop it anyway?")
            ans = md.run()
            md.destroy()
            if ans != Gtk.ResponseType.YES:
                return
        try:
            os.kill(pid, sig)
            set_status(f"Signal {sig} sent to {name} (PID {pid}).")
            refresh_tasks()
        except PermissionError:
            set_status(f"Permission denied stopping PID {pid} ({name}).")
        except ProcessLookupError:
            refresh_tasks()

    proc_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    for lbl, fn in (
        ("Refresh Processes", refresh_tasks),
        ("Akhiri Halus (SIGTERM)", lambda *_: signal_selected_proc(signal.SIGTERM)),
        ("Paksa Henti (SIGKILL)", lambda *_: signal_selected_proc(signal.SIGKILL)),
        ("Freeze Background Slice", lambda *_: set_status(str(query_cardinal({"cmd": "freeze", "slice": "closure-background.slice"})))),
        ("Unfreeze Background Slice", lambda *_: set_status(str(query_cardinal({"cmd": "unfreeze", "slice": "closure-background.slice"})))),
    ):
        b = Gtk.Button(label=lbl)
        b.connect("clicked", fn)
        proc_btns.pack_start(b, True, True, 0)
    tab3.pack_start(proc_btns, False, False, 2)

    svc_hdr = Gtk.Label(label="SYSTEMD SERVICE MANAGER")
    svc_hdr.get_style_context().add_class("sec")
    svc_hdr.set_xalign(0)
    tab3.pack_start(svc_hdr, False, False, 4)

    svc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    svc_combo = Gtk.ComboBoxText()
    for u in MANAGED_SERVICES:
        svc_combo.append_text(u)
    svc_combo.set_active(0)
    svc_row.pack_start(svc_combo, True, True, 0)

    def control_svc(action: str) -> None:
        unit = svc_combo.get_active_text()
        if not unit:
            return
        set_status(f"Running systemctl {action} {unit}...")
        run_async_argv(
            ["pkexec", "/usr/bin/systemctl", action, unit],
            lambda line: set_status(f"{unit}: {line}"),
            lambda rc: set_status(f"systemctl {action} {unit}: {'SUCCEEDED' if rc == 0 else f'FAILED ({rc})'}"),
        )

    for lbl, act in (("Start", "start"), ("Stop", "stop"), ("Restart", "restart")):
        b = Gtk.Button(label=lbl)
        b.connect("clicked", lambda _w, a=act: control_svc(a))
        svc_row.pack_start(b, False, False, 0)
    tab3.pack_start(svc_row, False, False, 2)
    tabs.append_page(tab3, Gtk.Label(label=TABS[2][1]))

    # =========================================================================
    # TAB 4: Integrated Proton subsystem (updated separately from the OS)
    # =========================================================================
    tab4 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=10)
    proton_info_lbl = Gtk.Label(label="Membaca status subsistem Proton terintegrasi...")
    proton_info_lbl.set_xalign(0)
    tab4.pack_start(proton_info_lbl, False, False, 0)

    proton_log_buf = Gtk.TextBuffer()
    upd_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    for label, subcmd in (
        ("Cek Update Proton", ["/usr/local/bin/closure-proton-update", "check"]),
        ("Update Proton (independent)", ["pkexec", "/usr/local/bin/closure-proton-update", "update"]),
        ("Rollback Proton", ["pkexec", "/usr/local/bin/closure-proton-update", "rollback"]),
    ):
        b = Gtk.Button(label=label)
        b.connect(
            "clicked",
            lambda _w, c=subcmd, lbl=label: (
                set_status(f"Proton: {lbl}..."),
                run_async_argv(c, lambda l: append_console(proton_log_buf, l), lambda rc: set_status(f"{lbl} selesai (rc={rc})")),
            ),
        )
        upd_row.pack_start(b, True, True, 0)
    tab4.pack_start(upd_row, False, False, 2)

    pfx_entry = Gtk.Entry()
    pfx_entry.set_text("default")
    pfx_entry.set_placeholder_text("Nama prefix Proton terisolasi (mis. game-1)")
    tab4.pack_start(pfx_entry, False, False, 2)

    chk_dxvk = Gtk.CheckButton(label="DXVK (D3D9/10/11 -> Vulkan)")
    chk_dxvk.set_active(True)
    chk_vkd3d = Gtk.CheckButton(label="VKD3D-Proton (D3D12 -> Vulkan)")
    chk_vkd3d.set_active(True)
    chk_ntsync = Gtk.CheckButton(label="Kernel NTSYNC (/dev/ntsync)")
    chk_ntsync.set_active(True)
    chk_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    for c in (chk_dxvk, chk_vkd3d, chk_ntsync):
        chk_row.pack_start(c, False, False, 0)
    tab4.pack_start(chk_row, False, False, 2)

    def save_prefix_opts(*_a) -> None:
        name = pfx_entry.get_text().strip() or "default"
        for p in ("/usr/lib/closure-os", str(Path(__file__).resolve().parent.parent)):
            if p not in sys.path:
                sys.path.insert(0, p)
        try:
            from compat.closure_proton_runner import save_prefix_config

            save_prefix_config(
                name,
                {"dxvk": chk_dxvk.get_active(), "vkd3d_proton": chk_vkd3d.get_active(), "ntsync": chk_ntsync.get_active()},
            )
            set_status(f"Prefix Proton '{name}' tersimpan.")
        except Exception as exc:
            set_status(f"Failed to save prefix: {exc}")

    def launch_exe_dialog(*_a) -> None:
        dlg = Gtk.FileChooserDialog(title="Choose a Windows Application (.exe)", parent=win, action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        if dlg.run() == Gtk.ResponseType.OK:
            exe = dlg.get_filename()
            name = pfx_entry.get_text().strip() or "default"
            subprocess.Popen(["closure-proton", "--prefix", name, exe])
            set_status(f"Running {Path(exe).name} in Proton prefix '{name}'")
        dlg.destroy()

    def heal_selected_prefix(*_a) -> None:
        name = pfx_entry.get_text().strip() or "default"
        target = str(Path.home() / ".local/share/closure/proton-prefixes" / name)
        resp = query_cardinal({"cmd": "heal", "fault_type": "proton_prefix", "target": target})
        append_console(proton_log_buf, json.dumps(resp))
        set_status(f"Cardinal Heal Prefix '{name}': {resp.get('action', resp.get('error'))}")

    pfx_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    for lbl, fn in (
        ("Save / Create Prefix", save_prefix_opts),
        ("Run .exe in Prefix", launch_exe_dialog),
        ("One-Click Heal Prefix", heal_selected_prefix),
    ):
        b = Gtk.Button(label=lbl)
        b.connect("clicked", fn)
        pfx_btns.pack_start(b, True, True, 0)
    tab4.pack_start(pfx_btns, False, False, 2)

    p_log_tv = Gtk.TextView(buffer=proton_log_buf)
    p_log_tv.set_editable(False)
    p_scroll = Gtk.ScrolledWindow()
    p_scroll.add(p_log_tv)
    tab4.pack_start(p_scroll, True, True, 2)
    tabs.append_page(tab4, Gtk.Label(label=TABS[3][1]))

    # =========================================================================
    # TAB 5: Applications & Arch Packages (pacman GUI + Streaming Output)
    # =========================================================================
    tab5 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=10)
    pkg_console_buf = Gtk.TextBuffer()

    top_pkg = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    pkg_entry = Gtk.Entry()
    pkg_entry.set_placeholder_text("Search or enter an Arch package name (e.g. git, vlc, docker, libreoffice-fresh)...")
    top_pkg.pack_start(pkg_entry, True, True, 0)

    def run_pacman_action(verb: str, pkg_name: str = "") -> None:
        if verb == "install":
            if not validate_package_name(pkg_name):
                set_status(f"Invalid Arch package name: '{pkg_name}'.")
                return
            # Full sync + upgrade prevents partial-upgrade breakage on Arch and works on fresh Live ISO
            argv = ["pkexec", "/usr/bin/pacman", "-Syu", "--noconfirm", "--needed", pkg_name]
        elif verb == "remove":
            if not validate_package_name(pkg_name):
                set_status(f"Invalid Arch package name: '{pkg_name}'.")
                return
            argv = ["pkexec", "/usr/bin/pacman", "-Rns", "--noconfirm", pkg_name]
        elif verb == "search":
            q = pkg_name.strip()
            if not q:
                return
            argv = ["pacman", "-Ss", q]
        elif verb == "update_os":
            argv = ["pkexec", "/usr/bin/pacman", "-Syu", "--noconfirm"]
        else:
            return
        append_console(pkg_console_buf, f"$ {' '.join(argv)}")
        set_status(f"pacman {verb} {pkg_name}...")
        run_async_argv(
            argv,
            lambda line: append_console(pkg_console_buf, line),
            lambda rc: set_status(f"Selesai pacman {verb} {pkg_name} (rc={rc})"),
        )

    for lbl, verb in (("Search", "search"), ("Pasang", "install"), ("Remove", "remove")):
        b = Gtk.Button(label=lbl)
        b.connect("clicked", lambda _w, v=verb: run_pacman_action(v, pkg_entry.get_text().strip()))
        top_pkg.pack_start(b, False, False, 0)
    btn_upd_os = Gtk.Button(label="Update OS pacman -Syu (separate from Proton)")
    btn_upd_os.connect("clicked", lambda *_: run_pacman_action("update_os"))
    top_pkg.pack_start(btn_upd_os, False, False, 0)
    tab5.pack_start(top_pkg, False, False, 0)

    cat_grid = Gtk.Grid(column_spacing=6, row_spacing=6)
    for idx, (title, pkg, tip) in enumerate(CURATED_APP_CATALOG):
        b = Gtk.Button(label=f"+ {title}")
        b.set_tooltip_text(f"{tip} (Arch package: {pkg})")
        b.connect("clicked", lambda _w, p=pkg: run_pacman_action("install", p))
        cat_grid.attach(b, idx % 2, idx // 2, 1, 1)
    tab5.pack_start(cat_grid, False, False, 4)

    pkg_tv = Gtk.TextView(buffer=pkg_console_buf)
    pkg_tv.set_editable(False)
    pkg_tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    pkg_scroll = Gtk.ScrolledWindow()
    pkg_scroll.add(pkg_tv)
    tab5.pack_start(pkg_scroll, True, True, 2)
    tabs.append_page(tab5, Gtk.Label(label=TABS[4][1]))

    # =========================================================================
    # TAB 6: Storage (USB Auto-Mount), GUI OS Installer, Server Firewall & MCP Audit
    # =========================================================================
    tab6 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=10)

    disk_store = Gtk.ListStore(str, str, str, str, str)
    disk_view = Gtk.TreeView(model=disk_store)
    for i, col_title in enumerate(("Device", "Ukuran", "FS", "Mountpoint", "Tipe")):
        disk_view.append_column(Gtk.TreeViewColumn(col_title, Gtk.CellRendererText(), text=i))
    disk_scroll = Gtk.ScrolledWindow()
    disk_scroll.set_min_content_height(105)
    disk_scroll.add(disk_view)
    tab6.pack_start(disk_scroll, False, True, 0)

    def refresh_disks(*_a) -> None:
        disk_store.clear()
        for d in list_block_devices():
            disk_store.append([d["dev"], d["size"], d["fstype"], d["mount"], d["removable"]])

    def disk_action(verb: str) -> None:
        sel = disk_view.get_selection().get_selected()
        if not sel or sel[1] is None:
            set_status("Select a partition/USB first.")
            return
        dev = disk_store[sel[1]][0]
        argv = ["udisksctl", verb, "-b", dev]
        run_async_argv(argv, lambda l: set_status(l), lambda _rc: refresh_disks())

    dsk_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    for lbl, fn in (
        ("Refresh Storage/USB", refresh_disks),
        ("Mount Partisi/USB", lambda *_: disk_action("mount")),
        ("Safe Eject / Unmount", lambda *_: disk_action("unmount")),
        ("Install Closure OS to SSD (GUI)", lambda *_: subprocess.Popen(["closure-installer-gui"])),
    ):
        b = Gtk.Button(label=lbl)
        b.connect("clicked", fn)
        dsk_btns.pack_start(b, True, True, 0)
    tab6.pack_start(dsk_btns, False, False, 2)

    srv_hdr = Gtk.Label(label="SERVER FIREWALL (nftables), SSH KEY & MCP AUDIT")
    srv_hdr.get_style_context().add_class("sec")
    srv_hdr.set_xalign(0)
    tab6.pack_start(srv_hdr, False, False, 4)

    fw_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    port_entry = Gtk.Entry()
    port_entry.set_placeholder_text("Port TCP (mis. 80, 443, 8080 — 7878 dilarang)")
    fw_row.pack_start(port_entry, True, True, 0)
    srv_log_buf = Gtk.TextBuffer()

    def run_fw(action: str) -> None:
        if action == "list":
            argv = ["pkexec", "/usr/libexec/closure-os/closure-firewall-helper", "list"]
        else:
            p = validate_firewall_port(port_entry.get_text())
            if p is None:
                set_status("Invalid or blocked port (MCP port 7878 must not be public).")
                return
            argv = ["pkexec", "/usr/libexec/closure-os/closure-firewall-helper", action, "tcp", str(p)]
        run_async_argv(argv, lambda l: append_console(srv_log_buf, l), lambda rc: set_status(f"Firewall {action} selesai (rc={rc})"))

    def open_ssh_key_dialog(*_a) -> None:
        dlg = Gtk.Dialog(title="Add SSH Public Key", transient_for=win, flags=0)
        dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OK, Gtk.ResponseType.OK)
        box = dlg.get_content_area()
        key_entry = Gtk.Entry()
        key_entry.set_width_chars(64)
        key_entry.set_placeholder_text("ssh-ed25519 AAAA... user@host")
        box.add(Gtk.Label(label="Tempel SSH Public Key (~/.ssh/authorized_keys):"))
        box.add(key_entry)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            ok, msg = add_ssh_authorized_key(key_entry.get_text())
            set_status(msg)
            append_console(srv_log_buf, f"[SSH] {msg}")
        dlg.destroy()

    def load_mcp_audit(*_a) -> None:
        if MCP_AUDIT_LOG.exists():
            lines = MCP_AUDIT_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()[-25:]
            srv_log_buf.set_text("\n".join(lines) or "MCP audit log is empty.")
        else:
            srv_log_buf.set_text("Log audit /var/log/closure-agentd-audit.jsonl does not exist yet.")

    for lbl, fn in (
        ("Open Port", lambda *_: run_fw("allow")),
        ("Close Port", lambda *_: run_fw("deny")),
        ("Lihat Ruleset", lambda *_: run_fw("list")),
        ("+ SSH Key", open_ssh_key_dialog),
        ("Audit Log MCP", load_mcp_audit),
    ):
        b = Gtk.Button(label=lbl)
        b.connect("clicked", fn)
        fw_row.pack_start(b, False, False, 0)
    tab6.pack_start(fw_row, False, False, 2)

    srv_tv = Gtk.TextView(buffer=srv_log_buf)
    srv_tv.set_editable(False)
    srv_scroll = Gtk.ScrolledWindow()
    srv_scroll.add(srv_tv)
    tab6.pack_start(srv_scroll, True, True, 2)
    tabs.append_page(tab6, Gtk.Label(label=TABS[5][1]))

    # =========================================================================
    # TAB 7: Cardinal SAO Live Log & One-Click Full-Spectrum Recovery
    # =========================================================================
    tab7 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=10)
    cardinal_hdr = Gtk.Label(label="Cardinal SAO: Memeriksa...")
    cardinal_hdr.set_xalign(0)
    tab7.pack_start(cardinal_hdr, False, False, 0)

    heal_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    for label, payload in (
        ("Heal Cache OS/App", {"cmd": "heal", "fault_type": "cache", "target": "core"}),
        ("Verifikasi Core SHA-256", {"cmd": "verify_integrity"}),
        ("Verify Packages (pacman -Qkk)", {"cmd": "heal", "fault_type": "package", "target": "verify"}),
        ("Recover Shell UI (Dock/HUD)", {"cmd": "heal", "fault_type": "ui", "target": "quickshell"}),
    ):
        b = Gtk.Button(label=label)
        b.connect("clicked", lambda _w, p=payload, l=label: set_status(f"{l} -> {json.dumps(query_cardinal(p))[:120]}"))
        heal_row.pack_start(b, True, True, 0)
    tab7.pack_start(heal_row, False, False, 4)

    log_view = Gtk.TextView()
    log_view.set_editable(False)
    log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    c_scroll = Gtk.ScrolledWindow()
    c_scroll.add(log_view)
    tab7.pack_start(c_scroll, True, True, 4)
    tabs.append_page(tab7, Gtk.Label(label=TABS[6][1]))

    refresh_busy = {"active": False}

    def refresh_dashboard() -> bool:
        """Collects dashboard telemetry on a background thread so GTK never stutters on Dual-Core hardware."""
        if refresh_busy["active"]:
            return True
        refresh_busy["active"] = True

        def _collect() -> None:
            try:
                z_txt = read_zram_summary()
                groups = read_group_stats()
                p_txt: Optional[str] = None
                try:
                    probe_cmd = (
                        ["closure-proton", "--probe"]
                        if shutil.which("closure-proton")
                        else [sys.executable, str(Path(__file__).resolve().parent / "closure_proton_runner.py"), "--probe"]
                    )
                    p_out = subprocess.check_output(probe_cmd, text=True, timeout=2)
                    p_data = json.loads(p_out)
                    p_txt = (
                        f"Engine: {p_data.get('runtime_engine')} ({p_data.get('runtime_source')})\n"
                        f"Native .exe (binfmt_misc): {p_data.get('binfmt_native_exe_enabled')} | "
                        f"Sync: {p_data.get('sync_mode')} | Updater Independen: {p_data.get('decoupled_updater_available')}"
                    )
                except Exception:
                    pass
                st = query_cardinal({"cmd": "status"})

                def _apply() -> bool:
                    zram_lbl.set_text(z_txt)
                    if groups:
                        lines = [f"  • {k}: {v:.1f} MB" for k, v in groups.items()]
                        group_lbl.set_text("RAM Usage per Application Group:\n" + "\n".join(lines))
                    if p_txt:
                        proton_info_lbl.set_text(p_txt)
                    cnt = st.get("counters", {})
                    cardinal_hdr.set_text(
                        f"Status: {st.get('status')} | Gaming Freeze: {st.get('gaming_mode', False)} | "
                        f"Total Heal: {cnt.get('total_recoveries', 0)} (Core:{cnt.get('core_recoveries', 0)} "
                        f"UI:{cnt.get('ui_recoveries', 0)} App:{cnt.get('app_recoveries', 0)})"
                    )
                    events = st.get("recent_events", [])
                    log_text = "\n".join(json.dumps(e) for e in reversed(events)) or "No anomalies yet — all subsystems nominal."
                    log_view.get_buffer().set_text(log_text)
                    return False

                GLib.idle_add(_apply)
            finally:
                refresh_busy["active"] = False

        threading.Thread(target=_collect, daemon=True).start()
        return True

    refresh_tasks()
    refresh_disks()
    refresh_dashboard()
    GLib.timeout_add(3500, refresh_dashboard)

    tab_keys = [k for k, _ in TABS]
    if initial_tab in tab_keys:
        tabs.set_current_page(tab_keys.index(initial_tab))

    win.show_all()
    Gtk.main()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS One-Stop Control Hub (7-Tab Arch Minimal GUI)")
    parser.add_argument("--tab", choices=[k for k, _ in TABS], default="monitor", help="Open directly on a specific tab")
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

    return launch_gui(initial_tab=args.tab)


if __name__ == "__main__":
    sys.exit(main())
