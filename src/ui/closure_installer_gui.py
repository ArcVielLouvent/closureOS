#!/usr/bin/env python3
"""
Closure OS — Graphical Disk Installer (GTK3 Frontend for /usr/local/bin/install-closure-os — Arch Linux Minimal)
Eliminates terminal usage when installing Closure OS from Live ArchISO USB onto an external or internal disk:
  - Safely enumerates block disks via `lsblk -J` and excludes loop, zram, optical, and live-mounted disks
    (including ArchISO `/run/archiso/bootmnt` and `/run/archiso/airootfs`)
  - Validates hostname, username, and target disk before execution
  - Shows explicit destructive-wipe confirmation dialog before invoking `pkexec /usr/local/bin/install-closure-os`
    with `--yes --password-stdin` (matches Polkit `org.closureos.installer.run` directly and never exposes password in argv)
  - Streams live installer progress inside an embedded console view
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VALID_HOST_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9-]{0,62}$")
VALID_USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
LOGO_PATH = Path("/usr/share/closure-os/icons/closure-logo-64.png")
ZONEINFO = Path("/usr/share/zoneinfo")
DEFAULT_TIMEZONE = "Asia/Jakarta"

PROTECTED_MOUNTPOINTS = (
    "/",
    "/run/archiso/bootmnt",
    "/run/archiso/airootfs",
    "/run/live/medium",
    "/lib/live/mount/medium",
)


sys.path.insert(0, str(Path(__file__).resolve().parent))  # closure_gtk sits next to this file


def filter_installable_disks(lsblk_data: Dict[str, Any]) -> List[Dict[str, str]]:
    """Filters `lsblk -J` output to real physical disks safe as installation targets."""
    results: List[Dict[str, str]] = []
    for dev in lsblk_data.get("blockdevices", []):
        dtype = str(dev.get("type", ""))
        name = str(dev.get("name", ""))
        if dtype != "disk":
            continue
        if name.startswith(("loop", "zram", "ram", "sr", "fd")):
            continue

        mounts: List[str] = []
        if dev.get("mountpoint"):
            mounts.append(str(dev["mountpoint"]))
        for ch in dev.get("children", []) or []:
            if ch.get("mountpoint"):
                mounts.append(str(ch["mountpoint"]))
        if any(m in PROTECTED_MOUNTPOINTS for m in mounts):
            continue

        results.append(
            {
                "path": f"/dev/{name}",
                "size": str(dev.get("size") or "Unknown"),
                "model": str(dev.get("model") or "Generic Disk").strip(),
                "tran": str(dev.get("tran") or "disk"),
            }
        )
    return results


def probe_installable_disks() -> List[Dict[str, str]]:
    try:
        out = subprocess.check_output(
            ["lsblk", "-J", "-o", "NAME,TYPE,SIZE,MODEL,TRAN,MOUNTPOINT"],
            text=True,
            timeout=5,
        )
        return filter_installable_disks(json.loads(out))
    except Exception:
        return []


def validate_install_params(disk_path: str, hostname: str, username: str, password: str, confirm: str) -> List[str]:
    errors: List[str] = []
    if not disk_path.startswith("/dev/"):
        errors.append("Select a valid target disk (e.g. /dev/sda or /dev/nvme0n1).")
    if not VALID_HOST_RE.match(hostname.strip()):
        errors.append("Hostname may only contain letters, digits and hyphens (-).")
    if not VALID_USER_RE.match(username.strip()):
        errors.append("User name: lowercase letters, digits, - or _, starting with a letter.")
    if len(password) < 4:
        errors.append("Password must be at least 4 characters.")
    if password != confirm:
        errors.append("Password confirmation does not match.")
    return errors


def list_timezones(table: Optional[Path] = None) -> List[str]:
    """Zone names from the tz database table, sorted; a short list if the table is missing."""
    for candidate in [table] if table else [ZONEINFO / "zone1970.tab", ZONEINFO / "zone.tab"]:
        try:
            lines = candidate.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        zones = {cols[2] for cols in (ln.split("\t") for ln in lines if not ln.startswith("#")) if len(cols) > 2}
        if zones:
            return sorted(zones | {"UTC"})
    return [DEFAULT_TIMEZONE, "Asia/Makassar", "Asia/Jayapura", "UTC"]


def default_timezone(localtime: Path = Path("/etc/localtime")) -> str:
    """The zone of the running system, unless that is the live image's plain UTC."""
    target = str(localtime.resolve()) if localtime.exists() else ""
    name = target.split("zoneinfo/", 1)[1] if "zoneinfo/" in target else ""
    return name if name and name not in ("UTC", "Etc/UTC") else DEFAULT_TIMEZONE


def build_install_argv(disk: str, hostname: str, username: str, profile: str,
                       timezone: str = DEFAULT_TIMEZONE) -> List[str]:
    """Builds Polkit-aligned argv invoking /usr/local/bin/install-closure-os directly (no env wrapper)."""
    return [
        "pkexec",
        "/usr/local/bin/install-closure-os",
        "--yes",
        "--hostname",
        hostname,
        "--username",
        username,
        "--profile",
        profile,
        "--timezone",
        timezone,
        "--password-stdin",
        disk,
    ]


PHASE_RE = re.compile(r"^\[([1-6])/6\]\s*(.*)")
PHASE_TITLES = {1: "Partitioning the disk", 2: "Copying Closure OS", 3: "Creating backup swap",
                4: "Creating your account", 5: "Setting up boot and drivers", 6: "Done"}


def firmware_notices(log: str) -> int:
    """How many mkinitcpio "Possibly missing firmware" warnings the installer log holds."""
    return log.count("Possibly missing firmware for module")


def disk_label(disk: Dict[str, str]) -> str:
    external = disk.get("tran") == "usb"
    kind = "EXTERNAL USB" if external else "INTERNAL"
    return f"{disk['path']}   {disk['size']}   {disk['model']}   [{kind}]"


def install_progress(line: str) -> Optional[Tuple[float, str]]:
    """(fraction, caption) for an installer "[n/6] ..." line, otherwise None."""
    m = PHASE_RE.match(line.strip())
    if not m:
        return None
    step = int(m.group(1))
    return (1.0 if step == 6 else (step - 1) / 6 + 0.04), f"Step {step} of 6 - {PHASE_TITLES[step]}"


def launch_installer_gui() -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import GLib, Gtk  # type: ignore

    from closure_gtk import apply_theme, emblem_image

    GLib.set_prgname("closure-installer")
    apply_theme()

    win = Gtk.Window(title="Install Closure OS")
    win.set_default_size(760, 620)
    win.connect("destroy", Gtk.main_quit)
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=18)
    win.add(root)

    header = Gtk.Box(spacing=12)
    header.pack_start(emblem_image(52), False, False, 0)
    titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    title = Gtk.Label(xalign=0)
    title.set_markup('<span size="x-large" weight="bold">INSTALL CLOSURE OS</span>')
    subtitle = Gtk.Label(label="Portable install: the disk you pick will boot on UEFI and legacy BIOS PCs.", xalign=0)
    subtitle.set_line_wrap(True)
    titles.pack_start(title, False, False, 0)
    titles.pack_start(subtitle, False, False, 0)
    header.pack_start(titles, True, True, 0)
    root.pack_start(header, False, False, 0)

    grid = Gtk.Grid(column_spacing=12, row_spacing=8)
    disk_combo = Gtk.ComboBoxText()
    host_entry = Gtk.Entry(text="closure-os")
    user_entry = Gtk.Entry(text="closure")
    pass_entry = Gtk.Entry(visibility=False, placeholder_text="At least 4 characters")
    conf_entry = Gtk.Entry(visibility=False, placeholder_text="Type the password again")
    profile_combo = Gtk.ComboBoxText()
    profile_combo.append("desktop", "Desktop (recommended)")
    profile_combo.append("server", "Headless server (no graphical desktop)")
    profile_combo.set_active(0)
    zone_combo = Gtk.ComboBoxText()
    for zone in list_timezones():
        zone_combo.append(zone, zone.replace("_", " "))
    if not zone_combo.set_active_id(default_timezone()):
        zone_combo.set_active(0)
    refresh = Gtk.Button(label="Rescan")
    disk_row = Gtk.Box(spacing=8)
    disk_row.pack_start(disk_combo, True, True, 0)
    disk_row.pack_start(refresh, False, False, 0)
    for row, (text, widget) in enumerate((("Target disk", disk_row), ("Computer name", host_entry),
                                          ("User name", user_entry), ("Password", pass_entry),
                                          ("Confirm password", conf_entry), ("Time zone", zone_combo),
                                          ("Profile", profile_combo))):
        grid.attach(Gtk.Label(label=text, xalign=0), 0, row, 1, 1)
        widget.set_hexpand(True)
        grid.attach(widget, 1, row, 1, 1)
    root.pack_start(grid, False, False, 4)

    notice = Gtk.Label(xalign=0)
    notice.set_line_wrap(True)
    root.pack_start(notice, False, False, 0)
    disks: Dict[str, Dict[str, str]] = {}

    def on_disk_changed(*_a) -> None:
        disk = disks.get(disk_combo.get_active_id() or "")
        if not disk:
            notice.set_text("No target disk found. Plug in the external SSD, then press Rescan.")
        elif disk.get("tran") == "usb":
            notice.set_markup("Everything on this external disk will be erased.")
        else:
            notice.set_markup('<span foreground="#ff1a3c" weight="bold">This is an INTERNAL disk. It may hold '
                              'Windows or your files, and all of it will be erased.</span>')

    def rescan(*_a) -> None:
        disks.clear()
        disk_combo.remove_all()
        found = sorted(probe_installable_disks(), key=lambda d: d.get("tran") != "usb")  # external first
        for disk in found:
            disks[disk["path"]] = disk
            disk_combo.append(disk["path"], disk_label(disk))
        if found:
            disk_combo.set_active(0)
        on_disk_changed()

    disk_combo.connect("changed", on_disk_changed)
    refresh.connect("clicked", rescan)
    rescan()

    bar = Gtk.ProgressBar(show_text=True, text="Ready")
    root.pack_start(bar, False, False, 2)
    log_buf = Gtk.TextBuffer()
    log_view = Gtk.TextView(buffer=log_buf, editable=False, monospace=True, left_margin=8, top_margin=6)
    scroll = Gtk.ScrolledWindow()
    scroll.set_min_content_height(120)
    scroll.add(log_view)
    details = Gtk.Expander(label="Details")
    details.add(scroll)
    root.pack_start(details, True, True, 0)

    button = Gtk.Button(label="Install Closure OS")
    button.get_style_context().add_class("suggested-action")
    root.pack_end(button, False, False, 0)

    def append_log(line: str) -> bool:
        log_buf.insert(log_buf.get_end_iter(), line + "\n")
        log_view.scroll_to_iter(log_buf.get_end_iter(), 0.0, False, 0.0, 0.0)
        step = install_progress(line)
        if step:
            bar.set_fraction(step[0])
            bar.set_text(step[1])
        return False

    def explain_firmware() -> None:
        count = firmware_notices(log_buf.get_text(log_buf.get_start_iter(), log_buf.get_end_iter(), False))
        if count:
            append_log(f"Note: the {count} \"missing firmware\" warnings above are normal. They name drivers for "
                       "hardware this PC does not have, kept in the backup boot image so the disk can move to "
                       "another computer.")

    def finished(code: int) -> bool:
        explain_firmware()
        if code == 0:
            bar.set_fraction(1.0)
            bar.set_text("Installed. Restart and pick this disk in the boot menu.")
        else:
            bar.set_text(f"Installation failed (code {code}). See Details.")
            details.set_expanded(True)
        button.set_sensitive(True)
        return False

    def ask(kind, buttons, text: str, secondary: str):
        dialog = Gtk.MessageDialog(transient_for=win, modal=True, message_type=kind, buttons=buttons, text=text)
        dialog.format_secondary_text(secondary)
        answer = dialog.run()
        dialog.destroy()
        return answer

    def on_install(*_a) -> None:
        disk = disk_combo.get_active_id() or ""
        hostname, username = host_entry.get_text().strip(), user_entry.get_text().strip()
        password, profile = pass_entry.get_text(), profile_combo.get_active_id() or "desktop"
        timezone = zone_combo.get_active_id() or DEFAULT_TIMEZONE
        errors = validate_install_params(disk, hostname, username, password, conf_entry.get_text())
        if errors:
            ask(Gtk.MessageType.ERROR, Gtk.ButtonsType.OK, "Please check the form", "\n".join(errors))
            return
        chosen = disks.get(disk, {"path": disk, "size": "?", "model": "?"})
        if ask(Gtk.MessageType.WARNING, Gtk.ButtonsType.YES_NO, "Erase this disk and install?",
               disk_label(chosen) + f"\nUser: {username}   Computer: {hostname}") != Gtk.ResponseType.YES:
            return
        button.set_sensitive(False)
        log_buf.set_text("")
        bar.set_fraction(0.02)
        bar.set_text("Starting...")

        def worker() -> None:
            try:
                proc = subprocess.Popen(build_install_argv(disk, hostname, username, profile, timezone), stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write(password + "\n")
                proc.stdin.close()
                for line in proc.stdout:
                    GLib.idle_add(append_log, line.rstrip("\n"))
                GLib.idle_add(finished, proc.wait())
            except OSError as exc:
                GLib.idle_add(append_log, f"[ERROR] {exc}")
                GLib.idle_add(finished, 1)

        threading.Thread(target=worker, daemon=True).start()

    button.connect("clicked", on_install)
    win.show_all()
    Gtk.main()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS Graphical Disk Installer (Arch Minimal)")
    parser.add_argument("--list-disks", action="store_true", help="Print safe installable disks as JSON")
    args = parser.parse_args()

    if args.list_disks:
        print(json.dumps({"ok": True, "disks": probe_installable_disks()}, indent=2))
        return 0
    return launch_installer_gui()


if __name__ == "__main__":
    sys.exit(main())
