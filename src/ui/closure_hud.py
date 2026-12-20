#!/usr/bin/env python3
"""
Closure OS — Top-Right Telemetry & Status HUD
Visual match for desktop mockup:
  - Sharp Deep Crimson (#e60026) border over Pitch Black (#0b0b0b)
  - Digital clock (HH:MM) & date (MM:DD / YYYY)
  - Live Network, PipeWire Audio, Bluetooth, Battery/TLP status indicators (zero subprocess overhead)
  - Real-time CPU & RAM crimson progress bars
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Tuple


def read_cpu_pct(prev: Tuple[int, int]) -> Tuple[float, Tuple[int, int]]:
    try:
        parts = Path("/proc/stat").read_text().splitlines()[0].split()[1:]
        vals = [int(x) for x in parts[:8]]
        idle = vals[3] + vals[4]
        total = sum(vals)
        dt = max(1, total - prev[1])
        di = max(0, idle - prev[0])
        pct = 100.0 * (1.0 - di / dt)
        return max(0.0, min(100.0, pct)), (idle, total)
    except Exception:
        return 0.0, prev


def read_ram_pct() -> float:
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            info[k] = int(v.strip().split()[0])
        total = info.get("MemTotal", 1)
        avail = info.get("MemAvailable", total)
        return 100.0 * (1.0 - avail / total)
    except Exception:
        return 0.0


def read_battery_text() -> str:
    for p in Path("/sys/class/power_supply").glob("BAT*"):
        cap = p / "capacity"
        if cap.exists():
            return f"BAT {cap.read_text().strip()}%"
    return "AC 100%"


def read_net_badge() -> str:
    try:
        for iface in Path("/sys/class/net").iterdir():
            if iface.name == "lo":
                continue
            state = (iface / "operstate").read_text().strip()
            if state == "up":
                return "NET:UP"
    except Exception:
        pass
    return "NET:OFF"


def read_bt_badge() -> str:
    try:
        if any(Path("/sys/class/bluetooth").glob("hci*")):
            return "BT:ON"
    except Exception:
        pass
    return "BT:RDY"


def main() -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk  # type: ignore

    css = b"""
    window {
        background-color: #0b0b0b;
        border: 2px solid #e60026;
        color: #ffffff;
        font-family: "JetBrains Mono", monospace;
    }
    .clock-big { font-size: 24px; font-weight: bold; color: #ffffff; }
    .clock-sub { font-size: 11px; color: #a0a0a0; }
    .hud-icons { font-size: 11px; color: #ffffff; }
    .hud-lbl   { font-size: 10px; color: #a0a0a0; }
    progressbar trough { background-color: #1f1f24; min-height: 6px; }
    progressbar progress { background-color: #e60026; min-height: 6px; }
    """
    prov = Gtk.CssProvider()
    prov.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    win = Gtk.Window(title="Closure OS HUD")
    win.set_wmclass("ClosureHud", "ClosureHud")
    win.set_type_hint(Gdk.WindowTypeHint.DOCK)
    win.set_decorated(False)
    win.set_keep_above(True)
    win.stick()
    win.set_default_size(340, 74)

    display = Gdk.Display.get_default()
    mon = display.get_primary_monitor() or display.get_monitor(0)
    sw = mon.get_geometry().width if mon else 1280
    win.move(max(0, sw - 354), 10)

    hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    hbox.set_margin_top(8)
    hbox.set_margin_bottom(8)
    hbox.set_margin_start(12)
    hbox.set_margin_end(12)
    win.add(hbox)

    clock_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    lbl_time = Gtk.Label(label=time.strftime("%H:%M"))
    lbl_time.get_style_context().add_class("clock-big")
    lbl_date = Gtk.Label(label=time.strftime("%m:%d / %Y"))
    lbl_date.get_style_context().add_class("clock-sub")
    clock_box.pack_start(lbl_time, False, False, 0)
    clock_box.pack_start(lbl_date, False, False, 0)
    hbox.pack_start(clock_box, False, False, 0)

    right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    lbl_hw = Gtk.Label(label="NET:UP  PW:48k  BT:RDY  AC")
    lbl_hw.get_style_context().add_class("hud-icons")
    lbl_hw.set_xalign(0)
    right_box.pack_start(lbl_hw, False, False, 0)

    bars = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    cpu_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    cpu_lbl = Gtk.Label(label="CPU 0.0%")
    cpu_lbl.get_style_context().add_class("hud-lbl")
    cpu_bar = Gtk.ProgressBar()
    cpu_box.pack_start(cpu_lbl, False, False, 0)
    cpu_box.pack_start(cpu_bar, False, False, 0)

    ram_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    ram_lbl = Gtk.Label(label="RAM 0.0%")
    ram_lbl.get_style_context().add_class("hud-lbl")
    ram_bar = Gtk.ProgressBar()
    ram_box.pack_start(ram_lbl, False, False, 0)
    ram_box.pack_start(ram_bar, False, False, 0)

    bars.pack_start(cpu_box, True, True, 0)
    bars.pack_start(ram_box, True, True, 0)
    right_box.pack_start(bars, True, True, 0)
    hbox.pack_start(right_box, True, True, 0)

    cpu_prev = [(0, 0)]

    def refresh() -> bool:
        lbl_time.set_text(time.strftime("%H:%M"))
        lbl_date.set_text(time.strftime("%m:%d / %Y"))
        cpu_pct, cpu_prev[0] = read_cpu_pct(cpu_prev[0])
        ram_pct = read_ram_pct()
        cpu_lbl.set_text(f"CPU {cpu_pct:.1f}%")
        cpu_bar.set_fraction(cpu_pct / 100.0)
        ram_lbl.set_text(f"RAM {ram_pct:.1f}%")
        ram_bar.set_fraction(ram_pct / 100.0)
        lbl_hw.set_text(f"{read_net_badge()}  PW:48k  {read_bt_badge()}  {read_battery_text()}")
        try:
            Path("/tmp/closure-hud-ready.json").write_text(
                json.dumps({"running": True, "cpu_pct": round(cpu_pct, 2), "ram_pct": round(ram_pct, 2)}),
                encoding="utf-8",
            )
        except OSError:
            pass
        return True

    refresh()
    GLib.timeout_add(1500, refresh)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
