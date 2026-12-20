#!/usr/bin/env python3
"""
Closure OS — Minimalist Top Status Bar with Workspaces 0-4
Matches Closure OS UI specification:
  - Pitch Black (#0b0b0b) bar with bottom Deep Crimson (#e60026) border
  - Official Closure taskbar emblem + clickable Workspace indicators (0 1 2 3 4, active highlighted in Crimson)
  - Network status (Nt), active OS/Work Mode (DESKTOP / GAMING / SERVER), and Cardinal SAO status badge
  - Designed to leave right-top space unobstructed for the chamfered Top-Right Telemetry HUD
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Dict, Set

LOGO_TASKBAR = Path("/usr/share/closure-os/icons/closure-logo-taskbar-24.png")
CARDINAL_STATE = Path("/run/cardinal/state.json")
MODE_FILE = Path("/etc/closure-os/active-mode.json")


def query_i3_workspaces() -> tuple[str, Set[str]]:
    """Returns (focused_workspace_name, set_of_occupied_workspace_names)."""
    try:
        out = subprocess.check_output(["i3-msg", "-t", "get_workspaces"], text=True, timeout=1.5)
        items = json.loads(out)
        focused = "0"
        occupied: Set[str] = set()
        for ws in items:
            name = str(ws.get("name", ""))
            occupied.add(name)
            if ws.get("focused"):
                focused = name
        return focused, occupied
    except Exception:
        return "0", {"0"}


def read_net_status() -> str:
    try:
        out = subprocess.check_output(["nmcli", "-t", "-f", "STATE", "general"], text=True, timeout=1.5).strip()
        return "Nt:UP" if "connected" in out else "Nt:OFF"
    except Exception:
        return "Nt:RDY"


def read_cardinal_badge() -> str:
    if CARDINAL_STATE.exists():
        try:
            st = json.loads(CARDINAL_STATE.read_text(encoding="utf-8"))
            mode_tag = " [GAMING]" if st.get("gaming_mode") else ""
            return f"SAO:{st.get('status', 'NOMINAL')}{mode_tag}"
        except Exception:
            pass
    return "SAO:NOMINAL"


def read_os_mode() -> str:
    if MODE_FILE.exists():
        try:
            return str(json.loads(MODE_FILE.read_text(encoding="utf-8")).get("mode", "desktop")).upper()
        except Exception:
            pass
    return "DESKTOP"


def main() -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # type: ignore

    css = b"""
    window {
        background-color: #0b0b0b;
        border-bottom: 2px solid #e60026;
        color: #ffffff;
        font-family: "JetBrains Mono", monospace;
    }
    button.ws-btn {
        background-color: #141418;
        color: #a0a0a0;
        border: 1px solid #26262e;
        padding: 2px 10px;
        font-size: 11px;
        font-weight: bold;
    }
    button.ws-occupied {
        color: #ffffff;
        border-color: #5a1220;
    }
    button.ws-active {
        background-color: #e60026;
        color: #ffffff;
        border-color: #ff1a3c;
    }
    .bar-meta {
        font-size: 11px;
        color: #d4d4d8;
        padding: 0 8px;
    }
    .bar-accent {
        font-size: 11px;
        font-weight: bold;
        color: #ff1a3c;
        padding: 0 8px;
    }
    """
    prov = Gtk.CssProvider()
    prov.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    win = Gtk.Window(title="Closure OS Top Bar")
    win.set_wmclass("ClosureTopBar", "ClosureTopBar")
    win.set_type_hint(Gdk.WindowTypeHint.DOCK)
    win.set_decorated(False)
    win.set_keep_above(True)
    win.stick()

    display = Gdk.Display.get_default()
    mon = display.get_primary_monitor() or display.get_monitor(0)
    sw = mon.get_geometry().width if mon else 1280
    # Leave 364px on the top-right for the chamfered Closure Telemetry HUD
    bar_w = max(520, sw - 368)
    win.set_default_size(bar_w, 32)
    win.move(0, 0)

    hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    hbox.set_margin_start(10)
    hbox.set_margin_end(10)
    hbox.set_margin_top(3)
    hbox.set_margin_bottom(3)
    win.add(hbox)

    if LOGO_TASKBAR.exists():
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(LOGO_TASKBAR), 22, 22, True)
        hbox.pack_start(Gtk.Image.new_from_pixbuf(pix), False, False, 4)

    title = Gtk.Label(label="CLOSURE OS")
    title.get_style_context().add_class("bar-accent")
    hbox.pack_start(title, False, False, 2)

    ws_buttons: Dict[str, Gtk.Button] = {}
    for num in ("0", "1", "2", "3", "4"):
        b = Gtk.Button(label=num)
        b.get_style_context().add_class("ws-btn")
        b.connect("clicked", lambda _w, n=num: subprocess.Popen(["i3-msg", "workspace", n]))
        hbox.pack_start(b, False, False, 1)
        ws_buttons[num] = b

    launcher_btn = Gtk.Button(label=">_ Palette")
    launcher_btn.get_style_context().add_class("ws-btn")
    launcher_btn.connect("clicked", lambda *_: subprocess.Popen(["python3", "/usr/lib/closure-os/ui/closure_launcher.py", "--launch"]))
    hbox.pack_start(launcher_btn, False, False, 8)

    spacer = Gtk.Box()
    hbox.pack_start(spacer, True, True, 0)

    lbl_net = Gtk.Label(label="Nt:UP")
    lbl_net.get_style_context().add_class("bar-meta")
    hbox.pack_start(lbl_net, False, False, 2)

    lbl_mode = Gtk.Label(label="MODE:DESKTOP")
    lbl_mode.get_style_context().add_class("bar-meta")
    hbox.pack_start(lbl_mode, False, False, 2)

    lbl_sao = Gtk.Label(label="SAO:NOMINAL")
    lbl_sao.get_style_context().add_class("bar-accent")
    hbox.pack_start(lbl_sao, False, False, 2)

    def refresh() -> bool:
        focused, occupied = query_i3_workspaces()
        for num, btn in ws_buttons.items():
            ctx = btn.get_style_context()
            ctx.remove_class("ws-active")
            ctx.remove_class("ws-occupied")
            if num == focused:
                ctx.add_class("ws-active")
            elif num in occupied:
                ctx.add_class("ws-occupied")
        lbl_net.set_text(read_net_status())
        lbl_mode.set_text(f"MODE:{read_os_mode()}")
        lbl_sao.set_text(read_cardinal_badge())
        try:
            Path("/tmp/closure-topbar-ready.json").write_text(
                json.dumps({"running": True, "focused_ws": focused, "workspaces": ["0", "1", "2", "3", "4"]}),
                encoding="utf-8",
            )
        except OSError:
            pass
        return True

    refresh()
    GLib.timeout_add(1200, refresh)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
