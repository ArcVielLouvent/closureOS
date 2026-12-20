#!/usr/bin/env python3
"""
Closure OS — Control Center & Application Hub (GUI)
Minimizes terminal usage for everyday laptop tasks:
  - Native Linux & Windows (Proton-first) app launching
  - Work mode switcher (Productivity / Battery Saver / Server Mode)
  - Live Cardinal SAO full-spectrum status & One-Click OS + Proton Prefix Self-Healing
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
from pathlib import Path

CARDINAL_SOCK = Path("/run/cardinal/cardinal.sock")
LOGO_PATH = Path("/usr/share/closure-os/icons/closure-logo-taskbar-64.png")


def query_cardinal(payload: dict) -> dict:
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(2.0)
            s.connect(str(CARDINAL_SOCK))
            s.sendall((json.dumps(payload) + "\n").encode("utf-8"))
            data = s.recv(65536).decode("utf-8", errors="ignore")
            return json.loads(data)
    except Exception as exc:
        return {"status": "OFFLINE", "error": str(exc)}


def main() -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, Gtk  # type: ignore

    css = b"""
    window { background-color: #0b0b0b; color: #ffffff; font-family: "JetBrains Mono", monospace; }
    .hdr { font-size: 18px; font-weight: bold; color: #ffffff; }
    .accent { color: #e60026; font-weight: bold; }
    button { background-color: #141418; color: #ffffff; border: 1px solid #e60026; padding: 8px 14px; }
    button:hover { background-color: #e60026; }
    """
    prov = Gtk.CssProvider()
    prov.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    win = Gtk.Window(title="Closure OS — Control Hub")
    win.set_default_size(700, 460)
    win.connect("destroy", Gtk.main_quit)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=18)
    win.add(root)

    top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    if LOGO_PATH.exists():
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(LOGO_PATH), 42, 42, True)
        top.pack_start(Gtk.Image.new_from_pixbuf(pix), False, False, 0)
    title = Gtk.Label(label="CLOSURE OS // CONTROL HUB & PROTON LAUNCHER")
    title.get_style_context().add_class("hdr")
    top.pack_start(title, False, False, 0)
    root.pack_start(top, False, False, 0)

    state = query_cardinal({"cmd": "status"})
    cardinal_lbl = Gtk.Label(
        label=(
            f"Cardinal SAO: {state.get('status', 'UNKNOWN')} | cgroups v2: {state.get('cgroup_v2', False)} "
            f"| Full Self-Heal: OS + UI + Apps + Proton"
        )
    )
    cardinal_lbl.set_xalign(0)
    root.pack_start(cardinal_lbl, False, False, 4)

    mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    for label, cmd in (
        ("Productivity Mode (AC)", ["pkexec", "tlp", "ac"]),
        ("Battery Saver (BAT)", ["pkexec", "tlp", "bat"]),
        ("Heal OS & App Cache", "heal_cache"),
        ("Heal Default Proton Prefix", "heal_proton"),
    ):
        btn = Gtk.Button(label=label)
        if cmd == "heal_cache":
            btn.connect("clicked", lambda _w: query_cardinal({"cmd": "heal", "fault_type": "cache", "target": "core"}))
        elif cmd == "heal_proton":
            pfx = str(Path.home() / ".local/share/closure/proton-prefixes/default")
            btn.connect("clicked", lambda _w, p=pfx: query_cardinal({"cmd": "heal", "fault_type": "proton_prefix", "target": p}))
        else:
            btn.connect("clicked", lambda _w, c=cmd: subprocess.Popen(c))
        mode_box.pack_start(btn, True, True, 0)
    root.pack_start(mode_box, False, False, 4)

    app_grid = Gtk.Grid(column_spacing=10, row_spacing=10)
    apps = [
        ("Terminal (Alacritty)", ["alacritty"]),
        ("Web Browser", ["firefox-esr"]),
        ("File Manager", ["pcmanfm"]),
        ("System Monitor", ["python3", "/usr/lib/closure-os/ui/closure_sysmon.py"]),
        ("Windows CMD (Proton Isolated)", ["python3", "/usr/lib/closure-os/compat/closure_proton_runner.py", "--prefix", "default", "cmd", "/c", "ver"]),
        ("Closure Companion", ["python3", "/usr/lib/closure-os/ui/closure_companion.py"]),
    ]
    for idx, (name, cmd) in enumerate(apps):
        b = Gtk.Button(label=name)
        b.connect("clicked", lambda _w, c=cmd: subprocess.Popen(c))
        app_grid.attach(b, idx % 2, idx // 2, 1, 1)
    root.pack_start(app_grid, True, True, 8)

    win.show_all()
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
