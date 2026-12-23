#!/usr/bin/env python3
"""
Closure OS — Graphical Disk Installer (GTK3 Frontend for /usr/local/bin/install-closure-os — Arch Linux Minimal)
Eliminates terminal usage when installing Closure OS from Live ArchISO USB onto an internal SSD:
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
from typing import Any, Dict, List

VALID_HOST_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9-]{0,62}$")
VALID_USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
LOGO_PATH = Path("/usr/share/closure-os/icons/closure-logo-64.png")

PROTECTED_MOUNTPOINTS = (
    "/",
    "/run/archiso/bootmnt",
    "/run/archiso/airootfs",
    "/run/live/medium",
    "/lib/live/mount/medium",
)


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
        errors.append("Username harus huruf kecil/angka (diawali huruf kecil).")
    if len(password) < 4:
        errors.append("Password must be at least 4 characters.")
    if password != confirm:
        errors.append("Password confirmation does not match.")
    return errors


def build_install_argv(disk: str, hostname: str, username: str, profile: str) -> List[str]:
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
        "--password-stdin",
        disk,
    ]


def launch_installer_gui() -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # type: ignore

    css = b"""
    window { background-color: #0b0b0b; color: #ffffff; font-family: "JetBrains Mono", monospace; }
    .hdr { font-size: 16px; font-weight: bold; color: #ffffff; }
    .warn { color: #ff1a3c; font-weight: bold; font-size: 11px; }
    button { background-color: #141418; color: #ffffff; border: 1px solid #e60026; padding: 8px 14px; }
    button:hover { background-color: #e60026; }
    entry { background-color: #000000; color: #ffffff; border: 1px solid #e60026; padding: 6px; }
    textview, textview text { background-color: #060608; color: #e4e4e7; font-size: 11px; }
    """
    prov = Gtk.CssProvider()
    prov.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    win = Gtk.Window(title="Install Closure OS 1.0 (PRTS-Crimson // Arch Minimal)")
    win.set_wmclass("ClosureInstaller", "ClosureInstaller")
    win.set_default_size(680, 520)
    win.connect("destroy", Gtk.main_quit)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=16)
    win.add(root)

    hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    if LOGO_PATH.exists():
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(LOGO_PATH), 40, 40, True)
        hdr.pack_start(Gtk.Image.new_from_pixbuf(pix), False, False, 0)
    t_lbl = Gtk.Label(label="CLOSURE OS // GRAPHICAL SSD INSTALLER (ARCH MINIMAL)")
    t_lbl.get_style_context().add_class("hdr")
    hdr.pack_start(t_lbl, False, False, 0)
    root.pack_start(hdr, False, False, 0)

    warn = Gtk.Label(label="WARNING: the selected target disk will be completely formatted (GPT + EFI + ext4).")
    warn.get_style_context().add_class("warn")
    warn.set_xalign(0)
    root.pack_start(warn, False, False, 0)

    grid = Gtk.Grid(column_spacing=10, row_spacing=8)
    disk_combo = Gtk.ComboBoxText()
    disks = probe_installable_disks()
    for d in disks:
        disk_combo.append(d["path"], f"{d['path']} — {d['size']} ({d['model']})")
    if disks:
        disk_combo.set_active(0)

    host_entry = Gtk.Entry()
    host_entry.set_text("closure-os")
    user_entry = Gtk.Entry()
    user_entry.set_text("closure")
    pass_entry = Gtk.Entry()
    pass_entry.set_visibility(False)
    pass_entry.set_text("closure")
    conf_entry = Gtk.Entry()
    conf_entry.set_visibility(False)
    conf_entry.set_text("closure")

    profile_combo = Gtk.ComboBoxText()
    profile_combo.append("desktop", "Workstation Desktop (labwc + Quickshell + Proton + Cardinal)")
    profile_combo.append("server", "Headless Server OS (BBR + Hardened SSH + nftables)")
    profile_combo.set_active(0)

    fields = [
        ("Disk Target:", disk_combo),
        ("Hostname:", host_entry),
        ("Username:", user_entry),
        ("Password:", pass_entry),
        ("Confirm Password:", conf_entry),
        ("Initial Profile:", profile_combo),
    ]
    for r, (lbl, widget) in enumerate(fields):
        l = Gtk.Label(label=lbl)
        l.set_xalign(0)
        grid.attach(l, 0, r, 1, 1)
        grid.attach(widget, 1, r, 1, 1)
        widget.set_hexpand(True)
    root.pack_start(grid, False, False, 4)

    pbar = Gtk.ProgressBar()
    pbar.set_show_text(True)
    pbar.set_text("Waiting for installation confirmation...")
    root.pack_start(pbar, False, False, 2)

    log_buf = Gtk.TextBuffer()
    log_tv = Gtk.TextView(buffer=log_buf)
    log_tv.set_editable(False)
    scroll = Gtk.ScrolledWindow()
    scroll.add(log_tv)
    root.pack_start(scroll, True, True, 2)

    def append_log(text: str) -> None:
        GLib.idle_add(lambda: (log_buf.insert(log_buf.get_end_iter(), text + "\n"), False)[1])

    btn_install = Gtk.Button(label="Pasang Closure OS Sekarang")

    def on_install(*_a) -> None:
        disk = disk_combo.get_active_id() or ""
        hostname = host_entry.get_text().strip()
        username = user_entry.get_text().strip()
        password = pass_entry.get_text()
        confirm = conf_entry.get_text()
        profile = profile_combo.get_active_id() or "desktop"

        errs = validate_install_params(disk, hostname, username, password, confirm)
        if errs:
            md = Gtk.MessageDialog(
                transient_for=win,
                flags=0,
                message_type=Gtk.MessageType.ERROR,
                buttons=Gtk.ButtonsType.OK,
                text="Validation Failed",
            )
            md.format_secondary_text("\n".join(errs))
            md.run()
            md.destroy()
            return

        md = Gtk.MessageDialog(
            transient_for=win,
            flags=0,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.YES_NO,
            text=f"Confirm format & install to {disk}?",
        )
        md.format_secondary_text(
            f"ALL data on {disk} will be permanently erased.\n"
            f"Hostname: {hostname} | User: {username} | Profile: {profile}"
        )
        ans = md.run()
        md.destroy()
        if ans != Gtk.ResponseType.YES:
            return

        btn_install.set_sensitive(False)
        pbar.set_text(f"Installing Closure OS to {disk}...")

        def _worker() -> None:
            argv = build_install_argv(disk, hostname, username, profile)
            try:
                proc = subprocess.Popen(
                    argv,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write(password + "\n")
                proc.stdin.flush()
                proc.stdin.close()
                for line in proc.stdout:
                    append_log(line.rstrip("\n"))
                    GLib.idle_add(lambda: (pbar.pulse(), False)[1])
                rc = proc.wait()
                GLib.idle_add(
                    lambda: (
                        pbar.set_fraction(1.0 if rc == 0 else 0.0),
                        pbar.set_text("Installation COMPLETE! Remove the USB drive and reboot." if rc == 0 else f"Installation failed (rc={rc})."),
                        btn_install.set_sensitive(True),
                        False,
                    )[-1]
                )
            except Exception as exc:
                append_log(f"[ERROR] {exc}")
                GLib.idle_add(lambda: (btn_install.set_sensitive(True), False)[1])

        threading.Thread(target=_worker, daemon=True).start()

    btn_install.connect("clicked", on_install)
    root.pack_start(btn_install, False, False, 2)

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
