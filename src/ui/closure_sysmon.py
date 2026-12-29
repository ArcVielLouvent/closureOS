#!/usr/bin/env python3
"""
Closure OS — Split Terminal & System Monitor Window (Arch Linux Minimal)
Visual match for desktop mockup (left interactive status + right live System Monitor).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def installed_version() -> str:
    try:
        return Path("/usr/lib/closure-os/VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def collect_top_processes(limit: int = 8) -> list[tuple[str, str]]:
    try:
        out = subprocess.check_output(
            ["ps", "-eo", "comm,rss", "--sort=-rss", "--no-headers"],
            text=True,
            timeout=2,
        )
        rows = []
        for line in out.splitlines()[:limit]:
            parts = line.split()
            if len(parts) >= 2:
                mb = int(parts[1]) / 1024.0
                rows.append((parts[0][:16], f"{mb:.1f}M"))
        return rows
    except Exception:
        return [("cardinal", "12.0M"), ("closure-ui", "18.4M")]


def main() -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk  # type: ignore

    css = b"""
    window { background-color: #0b0b0b; color: #ffffff; font-family: "JetBrains Mono", monospace; }
    .pane-term { background-color: #060608; border-right: 1px solid #33333a; padding: 12px; }
    .pane-mon  { background-color: #0b0b0b; padding: 12px; }
    .title-mon { font-size: 13px; font-weight: bold; color: #ffffff; }
    .metric    { font-size: 12px; color: #d4d4d8; }
    .prompt    { color: #ff1a3c; font-size: 13px; }
    """
    prov = Gtk.CssProvider()
    prov.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    # shared PRTS-Crimson widgets on top of the two-pane layout above
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from closure_gtk import apply_theme

    GLib.set_prgname("closure-sysmon")
    apply_theme()

    win = Gtk.Window(title="Closure OS — Terminal & System Monitor")
    win.set_default_size(680, 320)
    win.connect("destroy", Gtk.main_quit)

    paned = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
    win.add(paned)

    left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    left.get_style_context().add_class("pane-term")
    left.set_size_request(420, -1)
    p_lbl = Gtk.Label(label=f"> > _\nClosure OS {installed_version()} (PRTS-Crimson // Arch Minimal)\nCardinal SAO: ACTIVE (Full-Spectrum)")
    p_lbl.get_style_context().add_class("prompt")
    p_lbl.set_xalign(0)
    p_lbl.set_yalign(0)
    left.pack_start(p_lbl, True, True, 0)
    paned.pack_start(left, True, True, 0)

    right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    right.get_style_context().add_class("pane-mon")
    right.set_size_request(240, -1)
    mon_title = Gtk.Label(label="System Monitor")
    mon_title.get_style_context().add_class("title-mon")
    mon_title.set_xalign(0)
    right.pack_start(mon_title, False, False, 0)

    mon_body = Gtk.Label(label="")
    mon_body.get_style_context().add_class("metric")
    mon_body.set_xalign(0)
    mon_body.set_yalign(0)
    right.pack_start(mon_body, True, True, 0)
    paned.pack_start(right, False, True, 0)

    def tick() -> bool:
        meminfo = {}
        try:
            for line in Path("/proc/meminfo").read_text().splitlines():
                k, v = line.split(":", 1)
                meminfo[k] = int(v.strip().split()[0])
            ram_pct = 100.0 * (1.0 - meminfo.get("MemAvailable", 1) / max(1, meminfo.get("MemTotal", 1)))
        except Exception:
            ram_pct = 0.0
        load1 = os.getloadavg()[0] if hasattr(os, "getloadavg") else 0.0
        procs = "\n".join(f"{name:<15} {mem:>6}" for name, mem in collect_top_processes(6))
        cardinal_state = "NOMINAL"
        sf = Path("/run/cardinal/state.json")
        if sf.exists():
            try:
                cardinal_state = json.loads(sf.read_text()).get("status", "NOMINAL")
            except Exception:
                pass
        mon_body.set_text(f"LOAD  {load1:.2f}\nRAM   {ram_pct:.1f}%\nSAO   {cardinal_state}\n\n{procs}")
        return True

    tick()
    GLib.timeout_add(2000, tick)
    win.show_all()
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
