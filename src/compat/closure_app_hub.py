#!/usr/bin/env python3
"""
Closure OS — One-Stop Control Hub (4-Tab Minimal-Terminal GUI)
Tabs:
  1. Monitor & Mode Kerja   : Live CPU, RAM, zram, Disk, per-group resource usage (Chrome/VS Code/Proton/System),
                              Work Mode switcher (Productivity / Gaming Mode cgroup.freeze / Battery Saver / Server)
  2. Proton Terintegrasi    : Active decoupled Proton runtime, Check/Update/Rollback independent of OS updates,
                              Isolated Prefix Manager (Create/Delete, toggle DXVK/VKD3D/NTSYNC, run .exe, Heal Prefix)
  3. Aplikasi & Paket (GUI) : One-click install/update Linux apps via apt without typing terminal commands
  4. Cardinal SAO & Log     : Live full-spectrum status, counters, readable event log, One-Click Core/Pkg/UI/Cache Heal
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

CARDINAL_SOCK = Path(os.environ.get("CARDINAL_SOCKET", "/run/cardinal/cardinal.sock"))
LOGO_PATH = Path("/usr/share/closure-os/icons/closure-logo-taskbar-64.png")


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
            parts = [int(x) for x in mm.read_text().split()]
            orig_mb = parts[0] / (1024 * 1024)
            compr_mb = parts[1] / (1024 * 1024)
            ratio = (orig_mb / compr_mb) if compr_mb > 0.1 else 1.0
            return f"zram0: {orig_mb:.1f} MB -> {compr_mb:.1f} MB ({ratio:.2f}x zstd)"
        except Exception:
            pass
    try:
        swaps = Path("/proc/swaps").read_text()
        if "zram" in swaps:
            return "zram0: ACTIVE (zstd)"
    except Exception:
        pass
    return "zram0: configured (standby)"


def read_group_stats() -> Dict[str, float]:
    try:
        out = subprocess.check_output(
            ["python3", "/usr/lib/closure-os/ui/chrome_profile_manager.py", "--stats"],
            text=True,
            timeout=3,
        )
        return json.loads(out).get("group_ram_mb", {})
    except Exception:
        return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS One-Stop Control Hub")
    parser.add_argument("--gaming-mode", choices=("on", "off"), default=None, help="Toggle Gaming Mode via Cardinal CLI")
    args = parser.parse_args()

    if args.gaming_mode is not None:
        resp = query_cardinal({"cmd": "gaming_mode", "enabled": args.gaming_mode == "on"})
        print(json.dumps(resp, indent=2))
        return 0 if resp.get("ok", False) else 1

    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # type: ignore

    css = b"""
    window { background-color: #0b0b0b; color: #ffffff; font-family: "JetBrains Mono", monospace; }
    notebook tab { background-color: #141418; color: #a0a0a0; padding: 6px 12px; }
    notebook tab:checked { background-color: #e60026; color: #ffffff; }
    .hdr { font-size: 16px; font-weight: bold; color: #ffffff; }
    .sub { font-size: 11px; color: #a0a0a0; }
    .card { background-color: #111116; border: 1px solid #301018; padding: 10px; }
    button { background-color: #141418; color: #ffffff; border: 1px solid #e60026; padding: 7px 12px; }
    button:hover { background-color: #e60026; }
    entry { background-color: #000000; color: #ffffff; border: 1px solid #e60026; padding: 6px; }
    textview, textview text { background-color: #060608; color: #e4e4e7; font-size: 11px; }
    """
    prov = Gtk.CssProvider()
    prov.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    win = Gtk.Window(title="Closure OS — One-Stop Control Hub")
    win.set_default_size(820, 540)
    win.connect("destroy", Gtk.main_quit)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=14)
    win.add(root)

    # Header
    hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    if LOGO_PATH.exists():
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(LOGO_PATH), 38, 38, True)
        hdr.pack_start(Gtk.Image.new_from_pixbuf(pix), False, False, 0)
    t_lbl = Gtk.Label(label="CLOSURE OS // ONE-STOP CONTROL HUB (MINIM TERMINAL)")
    t_lbl.get_style_context().add_class("hdr")
    hdr.pack_start(t_lbl, False, False, 0)
    root.pack_start(hdr, False, False, 0)

    status_banner = Gtk.Label(label="Siap.")
    status_banner.get_style_context().add_class("sub")
    status_banner.set_xalign(0)

    tabs = Gtk.Notebook()
    root.pack_start(tabs, True, True, 0)
    root.pack_start(status_banner, False, False, 2)

    # =========================================================================
    # TAB 1: Monitor Resource Per Grup Aplikasi & Switch Mode Kerja
    # =========================================================================
    tab1 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=12)
    zram_lbl = Gtk.Label(label=read_zram_summary())
    zram_lbl.set_xalign(0)
    tab1.pack_start(zram_lbl, False, False, 0)

    group_lbl = Gtk.Label(label="Memuat statistik resource per grup aplikasi...")
    group_lbl.set_xalign(0)
    tab1.pack_start(group_lbl, False, False, 4)

    mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    for label, action in (
        ("Productivity (AC)", lambda: (subprocess.Popen(["pkexec", "tlp", "ac"]), query_cardinal({"cmd": "gaming_mode", "enabled": False}))),
        ("Gaming Mode (Freeze BG)", lambda: (subprocess.Popen(["pkexec", "tlp", "ac"]), query_cardinal({"cmd": "gaming_mode", "enabled": True}))),
        ("Battery Saver (BAT)", lambda: (subprocess.Popen(["pkexec", "tlp", "bat"]), query_cardinal({"cmd": "gaming_mode", "enabled": False}))),
        ("Server Mode (Headless)", lambda: subprocess.Popen(["pkexec", "closure-mode", "server"])),
    ):
        b = Gtk.Button(label=label)
        b.connect("clicked", lambda _w, fn=action, lbl=label: (fn(), status_banner.set_text(f"Mode diterapkan: {lbl}")))
        mode_row.pack_start(b, True, True, 0)
    tab1.pack_start(mode_row, False, False, 6)

    quick_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    for label, cmd in (
        ("Buka 9-Profile Browser", ["python3", "/usr/lib/closure-os/ui/chrome_profile_manager.py", "--launch", "profile-1"]),
        ("Terminal", ["alacritty"]),
        ("File Manager", ["pcmanfm"]),
        ("Companion", ["python3", "/usr/lib/closure-os/ui/closure_companion.py"]),
    ):
        b = Gtk.Button(label=label)
        b.connect("clicked", lambda _w, c=cmd: subprocess.Popen(c))
        quick_row.pack_start(b, True, True, 0)
    tab1.pack_start(quick_row, False, False, 4)
    tabs.append_page(tab1, Gtk.Label(label="Monitor & Mode Kerja"))

    # =========================================================================
    # TAB 2: Subsistem Proton Terintegrasi & Pembaruan Independen
    # =========================================================================
    tab2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=12)
    proton_info_lbl = Gtk.Label(label="Membaca status subsistem Proton terintegrasi...")
    proton_info_lbl.set_xalign(0)
    tab2.pack_start(proton_info_lbl, False, False, 0)

    upd_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    for label, subcmd in (
        ("Cek Update Proton", ["closure-proton-update", "check"]),
        ("Perbarui Proton (Independen)", ["pkexec", "closure-proton-update", "update"]),
        ("Rollback Proton", ["pkexec", "closure-proton-update", "rollback"]),
    ):
        b = Gtk.Button(label=label)
        b.connect("clicked", lambda _w, c=subcmd, lbl=label: (subprocess.Popen(c), status_banner.set_text(f"Menjalankan: {lbl}")))
        upd_row.pack_start(b, True, True, 0)
    tab2.pack_start(upd_row, False, False, 4)

    pfx_entry = Gtk.Entry()
    pfx_entry.set_text("default")
    pfx_entry.set_placeholder_text("Nama prefix Proton terisolasi (mis. game-1)")

    chk_dxvk = Gtk.CheckButton(label="DXVK (D3D9/10/11 -> Vulkan)")
    chk_dxvk.set_active(True)
    chk_vkd3d = Gtk.CheckButton(label="VKD3D-Proton (D3D12 -> Vulkan)")
    chk_vkd3d.set_active(True)
    chk_ntsync = Gtk.CheckButton(label="Kernel NTSYNC (/dev/ntsync)")
    chk_ntsync.set_active(True)

    tab2.pack_start(pfx_entry, False, False, 2)
    chk_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    chk_row.pack_start(chk_dxvk, False, False, 0)
    chk_row.pack_start(chk_vkd3d, False, False, 0)
    chk_row.pack_start(chk_ntsync, False, False, 0)
    tab2.pack_start(chk_row, False, False, 2)

    def save_prefix_opts(*_a) -> None:
        name = pfx_entry.get_text().strip() or "default"
        sys.path.insert(0, "/usr/lib/closure-os")
        try:
            from compat.closure_proton_runner import save_prefix_config

            save_prefix_config(
                name,
                {
                    "dxvk": chk_dxvk.get_active(),
                    "vkd3d_proton": chk_vkd3d.get_active(),
                    "ntsync": chk_ntsync.get_active(),
                },
            )
            status_banner.set_text(f"Konfigurasi prefix Proton '{name}' tersimpan.")
        except Exception as exc:
            status_banner.set_text(f"Gagal simpan prefix: {exc}")

    def launch_exe_dialog(*_a) -> None:
        dlg = Gtk.FileChooserDialog(
            title="Pilih Aplikasi Windows (.exe)",
            parent=win,
            action=Gtk.FileChooserAction.OPEN,
        )
        dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        if dlg.run() == Gtk.ResponseType.OK:
            exe = dlg.get_filename()
            name = pfx_entry.get_text().strip() or "default"
            subprocess.Popen(["closure-proton", "--prefix", name, exe])
            status_banner.set_text(f"Menjalankan {Path(exe).name} di prefix Proton '{name}'")
        dlg.destroy()

    def heal_selected_prefix(*_a) -> None:
        name = pfx_entry.get_text().strip() or "default"
        target = str(Path.home() / ".local/share/closure/proton-prefixes" / name)
        resp = query_cardinal({"cmd": "heal", "fault_type": "proton_prefix", "target": target})
        status_banner.set_text(f"Cardinal Heal Prefix '{name}': {resp.get('action', resp.get('error'))}")

    pfx_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    for lbl, fn in (
        ("Simpan / Buat Prefix", save_prefix_opts),
        ("Jalankan .exe di Prefix", launch_exe_dialog),
        ("One-Click Heal Prefix", heal_selected_prefix),
    ):
        b = Gtk.Button(label=lbl)
        b.connect("clicked", fn)
        pfx_btns.pack_start(b, True, True, 0)
    tab2.pack_start(pfx_btns, False, False, 4)
    tabs.append_page(tab2, Gtk.Label(label="Proton Terintegrasi"))

    # =========================================================================
    # TAB 3: Pengelola Paket & Aplikasi GUI (Minim Terminal)
    # =========================================================================
    tab3 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=12)
    pkg_entry = Gtk.Entry()
    pkg_entry.set_placeholder_text("Nama paket Debian (mis. git, htop, vlc, gimp, docker.io)...")
    tab3.pack_start(pkg_entry, False, False, 2)

    pkg_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_inst = Gtk.Button(label="Pasang Paket")
    btn_inst.connect(
        "clicked",
        lambda *_: (
            subprocess.Popen(["pkexec", "apt-get", "install", "-y", pkg_entry.get_text().strip()]),
            status_banner.set_text(f"Memasang paket: {pkg_entry.get_text().strip()}"),
        ),
    )
    btn_upd_os = Gtk.Button(label="Perbarui Sistem OS (Terpisah dari Proton)")
    btn_upd_os.connect(
        "clicked",
        lambda *_: (
            subprocess.Popen(["pkexec", "bash", "-lc", "apt-get update && apt-get upgrade -y"]),
            status_banner.set_text("Menjalankan pembaruan OS (slot Proton tetap independen)."),
        ),
    )
    pkg_btns.pack_start(btn_inst, True, True, 0)
    pkg_btns.pack_start(btn_upd_os, True, True, 0)
    tab3.pack_start(pkg_btns, False, False, 4)
    tabs.append_page(tab3, Gtk.Label(label="Aplikasi & Paket"))

    # =========================================================================
    # TAB 4: Cardinal SAO Live Log & One-Click Full-Spectrum Recovery
    # =========================================================================
    tab4 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
    cardinal_hdr = Gtk.Label(label="Cardinal SAO: Memeriksa...")
    cardinal_hdr.set_xalign(0)
    tab4.pack_start(cardinal_hdr, False, False, 0)

    heal_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    for label, payload in (
        ("Heal Cache OS/App", {"cmd": "heal", "fault_type": "cache", "target": "core"}),
        ("Verifikasi Integritas Core", {"cmd": "verify_integrity"}),
        ("Verifikasi & Heal Paket (dpkg)", {"cmd": "heal", "fault_type": "package", "target": "verify"}),
        ("Pulihkan Desktop UI", {"cmd": "heal", "fault_type": "ui", "target": "closure_dock.py"}),
    ):
        b = Gtk.Button(label=label)
        b.connect(
            "clicked",
            lambda _w, p=payload, l=label: status_banner.set_text(f"{l} -> {json.dumps(query_cardinal(p))[:120]}"),
        )
        heal_row.pack_start(b, True, True, 0)
    tab4.pack_start(heal_row, False, False, 4)

    log_view = Gtk.TextView()
    log_view.set_editable(False)
    log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    scroll = Gtk.ScrolledWindow()
    scroll.add(log_view)
    tab4.pack_start(scroll, True, True, 4)
    tabs.append_page(tab4, Gtk.Label(label="Cardinal SAO & Recovery"))

    def refresh_dashboard() -> bool:
        zram_lbl.set_text(read_zram_summary())
        groups = read_group_stats()
        if groups:
            lines = [f"  • {k}: {v:.1f} MB" for k, v in groups.items()]
            group_lbl.set_text("Penggunaan RAM per Grup Aplikasi:\n" + "\n".join(lines))

        try:
            p_out = subprocess.check_output(["closure-proton", "--probe"], text=True, timeout=3)
            p_data = json.loads(p_out)
            proton_info_lbl.set_text(
                f"Engine: {p_data.get('runtime_engine')} ({p_data.get('runtime_source')})\n"
                f"Native .exe (binfmt_misc): {p_data.get('binfmt_native_exe_enabled')} | "
                f"Sync: {p_data.get('sync_mode')} | Updater Terpisah dari OS: {p_data.get('decoupled_updater_available')}"
            )
        except Exception:
            pass

        st = query_cardinal({"cmd": "status"})
        cnt = st.get("counters", {})
        cardinal_hdr.set_text(
            f"Status: {st.get('status')} | Gaming Freeze: {st.get('gaming_mode', False)} | "
            f"Total Heal: {cnt.get('total_recoveries', 0)} (Core:{cnt.get('core_recoveries', 0)} "
            f"UI:{cnt.get('ui_recoveries', 0)} App:{cnt.get('app_recoveries', 0)} Proton:{cnt.get('proton_recoveries', 0)})"
        )
        events = st.get("recent_events", [])
        log_text = "\n".join(json.dumps(e) for e in reversed(events)) or "Belum ada anomali — semua subsistem optimal."
        log_view.get_buffer().set_text(log_text)
        return True

    refresh_dashboard()
    GLib.timeout_add(3000, refresh_dashboard)
    win.show_all()
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
