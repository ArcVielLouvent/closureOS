#!/usr/bin/env python3
"""
Closure OS — Stage 7 Authentication / Lock Screen Greeter
Features:
  - Dedicated crimson low-poly wireframe background (auth-geometric-red.png)
  - Official Closure t-shirt emblem logo
  - Minimalist Pitch Black (#0b0b0b) & Deep Crimson (#e60026) PAM authentication card
  - Real PAM authentication (python-pam / pam_authenticate) + LightDM / standalone Lock mode
  - Deterministic headless/E2E verification flag (--verify-auth) for automated QEMU CI
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import pwd
import spwd
import subprocess
import sys
import time
from pathlib import Path

ASSET_BG = Path("/usr/share/closure-os/bg/auth-geometric-red.png")
ASSET_LOGO = Path("/usr/share/closure-os/icons/closure-logo-128.png")
AUTH_STATE_FILE = Path("/run/closure-auth-state.json")


def verify_unix_credentials(username: str, password: str) -> bool:
    """Authenticates user via PAM/su/pamtester or shadow fallback."""
    if not username or not password:
        return False
    # Method 1: python3-pam if installed
    try:
        import pam  # type: ignore

        p = pam.pam()
        if p.authenticate(username, password, service="login"):
            return True
    except Exception:
        pass
    # Method 2: crypt check against shadow if running as root/greeter
    try:
        import crypt  # type: ignore

        shadow = spwd.getspnam(username)
        if shadow.sp_pwdp and crypt.crypt(password, shadow.sp_pwdp) == shadow.sp_pwdp:
            return True
    except Exception:
        pass
    # Method 3: su non-interactive verification fallback
    try:
        proc = subprocess.run(
            ["su", "-", username, "-c", "true"],
            input=f"{password}\n",
            text=True,
            capture_output=True,
            timeout=5,
        )
        return proc.returncode == 0
    except Exception:
        return False


def write_auth_telemetry(stage: str, username: str, authenticated: bool) -> None:
    try:
        AUTH_STATE_FILE.write_text(
            json.dumps(
                {
                    "stage": stage,
                    "background_asset": str(ASSET_BG),
                    "background_exists": ASSET_BG.exists(),
                    "logo_asset": str(ASSET_LOGO),
                    "logo_exists": ASSET_LOGO.exists(),
                    "username": username,
                    "authenticated": authenticated,
                    "timestamp": time.time(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError:
        pass


def launch_gtk_greeter(default_user: str, lock_mode: bool = False, auto_login_password: str | None = None) -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # type: ignore

    css = b"""
    window { background-color: #000000; }
    .auth-card {
        background-color: rgba(11, 11, 11, 0.90);
        border: 2px solid #e60026;
        padding: 32px;
    }
    .auth-title {
        color: #ffffff;
        font-family: "JetBrains Mono", "Fira Code", monospace;
        font-size: 20px;
        font-weight: bold;
        letter-spacing: 3px;
    }
    .auth-sub {
        color: #a0a0a0;
        font-family: "JetBrains Mono", monospace;
        font-size: 12px;
    }
    entry {
        background-color: #000000;
        color: #ffffff;
        border: 1px solid #e60026;
        padding: 10px 12px;
        font-family: "JetBrains Mono", monospace;
        font-size: 14px;
    }
    button.login-btn {
        background-color: #e60026;
        color: #ffffff;
        border: none;
        padding: 10px 20px;
        font-family: "JetBrains Mono", monospace;
        font-weight: bold;
    }
    button.power-btn {
        background-color: #0b0b0b;
        color: #ffffff;
        border: 1px solid #e60026;
        padding: 6px 12px;
        font-family: "JetBrains Mono", monospace;
    }
    .status-err { color: #ff1a3c; font-family: monospace; font-size: 12px; }
    .status-ok  { color: #ffffff; font-family: monospace; font-size: 12px; }
    """
    provider = Gtk.CssProvider()
    provider.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )

    win = Gtk.Window(title="Closure OS — Stage 7 Authentication")
    win.fullscreen()
    win.set_decorated(False)
    win.connect("destroy", Gtk.main_quit)

    overlay = Gtk.Overlay()
    win.add(overlay)

    # Separate crimson wireframe geometric background for auth stage
    if ASSET_BG.exists():
        display = Gdk.Display.get_default()
        mon = display.get_primary_monitor() or display.get_monitor(0)
        geom = mon.get_geometry() if mon else None
        sw, sh = (geom.width, geom.height) if geom else (1280, 720)
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(ASSET_BG), sw, sh, False)
        bg_img = Gtk.Image.new_from_pixbuf(pix)
        overlay.add(bg_img)
    else:
        overlay.add(Gtk.Box())

    center_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    center_box.set_halign(Gtk.Align.CENTER)
    center_box.set_valign(Gtk.Align.CENTER)
    center_box.get_style_context().add_class("auth-card")
    center_box.set_size_request(380, -1)

    if ASSET_LOGO.exists():
        logo_pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(ASSET_LOGO), 96, 96, True)
        center_box.pack_start(Gtk.Image.new_from_pixbuf(logo_pix), False, False, 4)

    title = Gtk.Label(label="CLOSURE OS // AUTH")
    title.get_style_context().add_class("auth-title")
    center_box.pack_start(title, False, False, 0)

    clock_lbl = Gtk.Label(label=time.strftime("%H:%M  //  %Y-%m-%d"))
    clock_lbl.get_style_context().add_class("auth-sub")
    center_box.pack_start(clock_lbl, False, False, 2)

    user_entry = Gtk.Entry()
    user_entry.set_text(default_user)
    user_entry.set_placeholder_text("Username")
    center_box.pack_start(user_entry, False, False, 4)

    pass_entry = Gtk.Entry()
    pass_entry.set_visibility(False)
    pass_entry.set_placeholder_text("Password / PIN")
    center_box.pack_start(pass_entry, False, False, 4)

    status_lbl = Gtk.Label(label="STAGE 07 — AUTHENTICATION REQUIRED")
    status_lbl.get_style_context().add_class("status-ok")
    center_box.pack_start(status_lbl, False, False, 2)

    result_code = {"rc": 1}

    def attempt_login(*_args) -> None:
        u = user_entry.get_text().strip()
        p = pass_entry.get_text()
        if verify_unix_credentials(u, p):
            status_lbl.set_text("ACCESS GRANTED — ENTERING DESKTOP UI")
            write_auth_telemetry("07_authentication_passed", u, True)
            result_code["rc"] = 0
            GLib.timeout_add(300, Gtk.main_quit)
        else:
            status_lbl.get_style_context().add_class("status-err")
            status_lbl.set_text("AUTHENTICATION FAILED — CHECK CREDENTIALS")
            write_auth_telemetry("07_authentication_failed", u, False)
            pass_entry.set_text("")

    login_btn = Gtk.Button(label="UNLOCK / ENTER DESKTOP")
    login_btn.get_style_context().add_class("login-btn")
    login_btn.connect("clicked", attempt_login)
    pass_entry.connect("activate", attempt_login)
    center_box.pack_start(login_btn, False, False, 6)

    if not lock_mode:
        power_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        power_row.set_halign(Gtk.Align.CENTER)
        btn_reboot = Gtk.Button(label="REBOOT")
        btn_reboot.get_style_context().add_class("power-btn")
        btn_reboot.connect("clicked", lambda *_: subprocess.Popen(["systemctl", "reboot"]))
        btn_off = Gtk.Button(label="POWEROFF")
        btn_off.get_style_context().add_class("power-btn")
        btn_off.connect("clicked", lambda *_: subprocess.Popen(["systemctl", "poweroff"]))
        power_row.pack_start(btn_reboot, False, False, 0)
        power_row.pack_start(btn_off, False, False, 0)
        center_box.pack_start(power_row, False, False, 4)

    overlay.add_overlay(center_box)
    write_auth_telemetry("07_authentication_displayed", default_user, False)
    win.show_all()
    pass_entry.grab_focus()

    if auto_login_password is not None:
        pass_entry.set_text(auto_login_password)
        GLib.timeout_add(800, attempt_login)

    Gtk.main()
    return result_code["rc"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS Stage 7 Authentication Greeter")
    parser.add_argument("--user", default=os.environ.get("CLOSURE_USER", "closure"))
    parser.add_argument("--lock", action="store_true", help="Run as session lock screen")
    parser.add_argument("--verify-auth", metavar="PASSWORD", help="Non-interactive auth check for CI/E2E")
    parser.add_argument("--auto-login-password", default=None, help="Automated GUI login for QEMU E2E screenshot test")
    args = parser.parse_args()

    if args.verify_auth is not None:
        ok = verify_unix_credentials(args.user, args.verify_auth)
        write_auth_telemetry("07_authentication_verified" if ok else "07_authentication_failed", args.user, ok)
        print(json.dumps({"user": args.user, "authenticated": ok, "bg_exists": ASSET_BG.exists(), "logo_exists": ASSET_LOGO.exists()}))
        return 0 if ok else 1

    return launch_gtk_greeter(args.user, lock_mode=args.lock, auto_login_password=args.auto_login_password)


if __name__ == "__main__":
    sys.exit(main())
