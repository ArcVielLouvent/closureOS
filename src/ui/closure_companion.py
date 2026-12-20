#!/usr/bin/env python3
"""
Closure OS — Desktop Character & Oktordus Companion Overlay
Displays Closure (Act I / Launch, Act II / Victoria Arc, Act III / PRTS Arc)
together with the floating Oktordus drone sprite and live Cardinal SAO telemetry badge.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

CHAR_DIR = Path("/usr/share/closure-os/characters")
CARDINAL_STATE = Path("/run/cardinal/state.json")

ACTS = [
    ("Act I / Launch", CHAR_DIR / "closure-act1.png"),
    ("Act II / Victoria Arc", CHAR_DIR / "closure-act2.png"),
    ("Act III / PRTS Arc", CHAR_DIR / "closure-act3.png"),
]
OKTORDUS_IMG = CHAR_DIR / "oktordus.png"


def main() -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # type: ignore

    css = b"""
    window {
        background-color: rgba(11, 11, 11, 0.88);
        border: 2px solid #e60026;
        color: #ffffff;
        font-family: "JetBrains Mono", monospace;
    }
    .tag { font-size: 11px; font-weight: bold; color: #ff1a3c; }
    .msg { font-size: 10px; color: #ffffff; }
    button { background-color: #141418; color: #ffffff; border: 1px solid #e60026; padding: 3px 8px; font-size: 10px; }
    """
    prov = Gtk.CssProvider()
    prov.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    win = Gtk.Window(title="Closure Companion & Oktordus")
    win.set_wmclass("ClosureCompanion", "ClosureCompanion")
    win.set_decorated(False)
    win.set_keep_above(True)
    win.stick()
    win.set_default_size(240, 340)

    display = Gdk.Display.get_default()
    mon = display.get_primary_monitor() or display.get_monitor(0)
    geom = mon.get_geometry() if mon else None
    sw, sh = (geom.width, geom.height) if geom else (1280, 720)
    win.move(max(0, sw - 260), max(90, sh - 360))

    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    vbox.set_margin_top(8)
    vbox.set_margin_bottom(8)
    vbox.set_margin_start(8)
    vbox.set_margin_end(8)
    win.add(vbox)

    # Top row: Oktordus drone + active Arc label
    hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    if OKTORDUS_IMG.exists():
        opix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(OKTORDUS_IMG), 48, 38, True)
        hdr.pack_start(Gtk.Image.new_from_pixbuf(opix), False, False, 0)
    arc_lbl = Gtk.Label(label=ACTS[0][0])
    arc_lbl.get_style_context().add_class("tag")
    hdr.pack_start(arc_lbl, True, True, 0)
    vbox.pack_start(hdr, False, False, 0)

    sprite_widget = Gtk.Image()
    vbox.pack_start(sprite_widget, True, True, 0)

    status_lbl = Gtk.Label(label="Oktordus: Cardinal NOMINAL")
    status_lbl.get_style_context().add_class("msg")
    vbox.pack_start(status_lbl, False, False, 0)

    idx_state = {"i": 0}

    def load_act(idx: int) -> None:
        idx_state["i"] = idx % len(ACTS)
        name, path = ACTS[idx_state["i"]]
        arc_lbl.set_text(name)
        if path.exists():
            pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 190, 220, True)
            sprite_widget.set_from_pixbuf(pix)

    switch_btn = Gtk.Button(label="Switch Act (I / II / III)")
    switch_btn.connect("clicked", lambda *_: load_act(idx_state["i"] + 1))
    vbox.pack_start(switch_btn, False, False, 0)

    load_act(0)

    def poll_cardinal() -> bool:
        if CARDINAL_STATE.exists():
            try:
                st = json.loads(CARDINAL_STATE.read_text()).get("status", "NOMINAL")
                status_lbl.set_text(f"Oktordus: Cardinal {st}")
            except Exception:
                pass
        return True

    GLib.timeout_add(3000, poll_cardinal)
    try:
        Path("/tmp/closure-companion-ready.json").write_text(
            json.dumps(
                {
                    "running": True,
                    "oktordus_exists": OKTORDUS_IMG.exists(),
                    "acts_available": [p.exists() for _, p in ACTS],
                }
            ),
            encoding="utf-8",
        )
    except OSError:
        pass

    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
