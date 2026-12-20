#!/usr/bin/env python3
"""
Closure OS — Left Vertical Crimson Dock (Taskbar)
Visual match for desktop mockup 1001498652.jpg:
  - Pitch Black surface (#0b0b0b) with sharp chamfered Deep Crimson border (#e60026)
  - Official Closure t-shirt emblem logo at top (launches App Hub / Command Palette)
  - Monochrome clean white quick-access buttons:
      >_ Terminal | Browser | Files | Code/Hub | Settings | Companion | Power
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

LOGO_TASKBAR = Path("/usr/share/closure-os/icons/closure-logo-taskbar-48.png")
STATE_OUT = Path("/run/user") / str(subprocess.os.getuid()) / "closure-dock.json" if hasattr(subprocess, "os") else Path("/tmp/closure-dock.json")


def main() -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, Gtk  # type: ignore

    css = b"""
    window {
        background-color: #0b0b0b;
        border-top: 2px solid #e60026;
        border-right: 2px solid #e60026;
        border-bottom: 2px solid #e60026;
    }
    button.dock-btn {
        background-color: transparent;
        color: #ffffff;
        border: none;
        padding: 10px 6px;
        font-family: "JetBrains Mono", monospace;
        font-size: 16px;
        font-weight: bold;
    }
    button.dock-btn:hover {
        background-color: #e60026;
        color: #ffffff;
    }
    """
    prov = Gtk.CssProvider()
    prov.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    win = Gtk.Window(title="Closure OS Dock")
    win.set_wmclass("ClosureDock", "ClosureDock")
    win.set_type_hint(Gdk.WindowTypeHint.DOCK)
    win.set_decorated(False)
    win.set_keep_above(True)
    win.stick()
    win.set_default_size(64, 460)

    display = Gdk.Display.get_default()
    mon = display.get_primary_monitor() or display.get_monitor(0)
    sh = mon.get_geometry().height if mon else 720
    win.move(0, max(20, (sh - 460) // 2))

    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    vbox.set_margin_top(12)
    vbox.set_margin_bottom(12)
    vbox.set_margin_start(6)
    vbox.set_margin_end(6)
    win.add(vbox)

    # Top Button: Official Closure T-Shirt Emblem Logo (Taskbar Start / Hub)
    logo_btn = Gtk.Button()
    logo_btn.get_style_context().add_class("dock-btn")
    logo_btn.set_tooltip_text("Closure OS Hub & Launcher")
    if LOGO_TASKBAR.exists():
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(LOGO_TASKBAR), 38, 38, True)
        logo_btn.set_image(Gtk.Image.new_from_pixbuf(pix))
    else:
        logo_btn.set_label("C")
    logo_btn.connect("clicked", lambda *_: subprocess.Popen(["python3", "/usr/lib/closure-os/compat/closure_app_hub.py"]))
    vbox.pack_start(logo_btn, False, False, 2)

    actions = [
        (">_", "Terminal (Alacritty)", ["alacritty"]),
        ("WEB", "Browser", ["firefox-esr"]),
        ("DIR", "File Manager", ["pcmanfm"]),
        ("WIN", "Wine/Proton Runner Hub", ["python3", "/usr/lib/closure-os/compat/closure_app_hub.py"]),
        ("SYS", "System Monitor", ["python3", "/usr/lib/closure-os/ui/closure_sysmon.py"]),
        ("CHR", "Closure Companion", ["python3", "/usr/lib/closure-os/ui/closure_companion.py"]),
        ("PWR", "Lock / Power", ["python3", "/usr/lib/closure-os/auth/closure_greeter.py", "--lock"]),
    ]

    for sym, tip, cmd in actions:
        btn = Gtk.Button(label=sym)
        btn.get_style_context().add_class("dock-btn")
        btn.set_tooltip_text(tip)
        btn.connect("clicked", lambda _w, c=cmd: subprocess.Popen(c))
        vbox.pack_start(btn, False, False, 0)

    try:
        Path("/tmp/closure-dock-ready.json").write_text(
            json.dumps({"running": True, "logo_loaded": LOGO_TASKBAR.exists(), "buttons": len(actions) + 1}),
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
