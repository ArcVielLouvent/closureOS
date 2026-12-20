#!/usr/bin/env python3
"""
Closure OS — Minimalist Top Status Bar with Workspaces 0-4
Matches Closure OS UI specification:
  - Pitch Black (#0b0b0b) bar with bottom Deep Crimson (#e60026) border
  - Official Closure taskbar emblem + clickable Workspace indicators (0 1 2 3 4, active highlighted in Crimson)
  - Clickable Network (Nt), Mode (DESKTOP/SERVER), and Cardinal SAO badges jumping directly to Control Hub tabs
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


def open_hub_tab(tab: str) -> None:
    subprocess.Popen(["python3", "/usr/lib/closure-os/compat/closure_app_hub.py", "--tab", tab])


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
    button.bar-pill {
        background-color: transparent;
        border: none;
        font-size: 11px;
        color: #d4d4d8;
        padding: 2px 6px;
    }
    button.bar-pill:hover {
        background-color: #240810;
        color: #ffffff;
    }
    button.bar-accent {
        background-color: transparent;
        border: none;
        font-size: 11px;
        font-weight: bold;
        color: #ff1a3c;
        padding: 2px 6px;
    }
    button.bar-accent:hover {
        background-color: #e60026;
        color: #ffffff;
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

    title_btn = Gtk.Button(label="CLOSURE OS")
    title_btn.get_style_context().add_class("bar-accent")
    title_btn.connect("clicked", lambda *_: open_hub_tab("monitor"))
    hbox.pack_start(title_btn, False, False, 2)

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

    btn_net = Gtk.Button(label="Nt:UP")
    btn_net.get_style_context().add_class("bar-pill")
    btn_net.set_tooltip_text("Buka Pengaturan Wi-Fi, Bluetooth & Audio")
    btn_net.connect("clicked", lambda *_: open_hub_tab("connectivity"))
    hbox.pack_start(btn_net, False, False, 2)

    btn_mode = Gtk.Button(label="MODE:DESKTOP")
    btn_mode.get_style_context().add_class("bar-pill")
    btn_mode.set_tooltip_text("Buka Monitor & Switch Mode Kerja")
    btn_mode.connect("clicked", lambda *_: open_hub_tab("monitor"))
    hbox.pack_start(btn_mode, False, False, 2)

    btn_sao = Gtk.Button(label="SAO:NOMINAL")
    btn_sao.get_style_context().add_class("bar-accent")
    btn_sao.set_tooltip_text("Buka Cardinal SAO Self-Healing Dashboard")
    btn_sao.connect("clicked", lambda *_: open_hub_tab("cardinal"))
    hbox.pack_start(btn_sao, False, False, 2)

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
        btn_net.set_label(read_net_status())
        btn_mode.set_label(f"MODE:{read_os_mode()}")
        btn_sao.set_label(read_cardinal_badge())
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
