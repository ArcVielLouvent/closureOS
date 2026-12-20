#!/usr/bin/env python3
"""
Closure OS — Stage 7 Authentication / Lock Screen Greeter (Arch Linux Minimal, Python 3.13+ Safe)
Features:
  - Dedicated crimson low-poly wireframe background (auth-geometric-red.png)
  - Official Closure t-shirt emblem logo
  - Minimalist Pitch Black (#0b0b0b) & Deep Crimson (#e60026) PAM authentication card
  - Native C-ABI libpam.so.0 authentication via ctypes (zero AUR/third-party Python deps,
    fully compatible with Python 3.13+ where stdlib `spwd`/`crypt` were removed) + su fallback
  - Deterministic headless/E2E verification flag (--verify-auth) for automated QEMU CI
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ASSET_BG = Path("/usr/share/closure-os/bg/auth-geometric-red.png")
ASSET_LOGO = Path("/usr/share/closure-os/icons/closure-logo-128.png")
AUTH_STATE_FILE = Path("/run/closure-auth-state.json")

PAM_PROMPT_ECHO_OFF = 1
PAM_PROMPT_ECHO_ON = 2
PAM_SUCCESS = 0


class _PamMessage(ctypes.Structure):
    _fields_ = [("msg_style", ctypes.c_int), ("msg", ctypes.c_char_p)]


class _PamResponse(ctypes.Structure):
    _fields_ = [("resp", ctypes.c_void_p), ("resp_retcode", ctypes.c_int)]


_PAM_CONV_FUNC = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_int,
    ctypes.POINTER(ctypes.POINTER(_PamMessage)),
    ctypes.POINTER(ctypes.POINTER(_PamResponse)),
    ctypes.c_void_p,
)


class _PamConv(ctypes.Structure):
    _fields_ = [("conv", _PAM_CONV_FUNC), ("appdata_ptr", ctypes.c_void_p)]


def _pam_authenticate_ctypes(username: str, password: str, service: str = "login") -> bool | None:
    """Authenticates directly against system libpam.so.0 using memory-safe libc allocation."""
    libpam_name = ctypes.util.find_library("pam") or "libpam.so.0"
    libc_name = ctypes.util.find_library("c") or "libc.so.6"
    try:
        libpam = ctypes.CDLL(libpam_name)
        libc = ctypes.CDLL(libc_name)
    except OSError:
        return None

    libc.calloc.argtypes = [ctypes.c_size_t, ctypes.c_size_t]
    libc.calloc.restype = ctypes.c_void_p
    libc.strdup.argtypes = [ctypes.c_char_p]
    libc.strdup.restype = ctypes.c_void_p

    libpam.pam_start.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(_PamConv),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    libpam.pam_start.restype = ctypes.c_int
    libpam.pam_authenticate.argtypes = [ctypes.c_void_p, ctypes.c_int]
    libpam.pam_authenticate.restype = ctypes.c_int
    libpam.pam_acct_mgmt.argtypes = [ctypes.c_void_p, ctypes.c_int]
    libpam.pam_acct_mgmt.restype = ctypes.c_int
    libpam.pam_end.argtypes = [ctypes.c_void_p, ctypes.c_int]
    libpam.pam_end.restype = ctypes.c_int

    pw_bytes = password.encode("utf-8")

    @_PAM_CONV_FUNC
    def _conv(n_msg: int, msg_ptr, resp_ptr, _appdata) -> int:
        if n_msg <= 0:
            return 19  # PAM_CONV_ERR
        raw = libc.calloc(n_msg, ctypes.sizeof(_PamResponse))
        if not raw:
            return 19
        arr = ctypes.cast(raw, ctypes.POINTER(_PamResponse))
        for i in range(n_msg):
            style = msg_ptr[i].contents.msg_style
            arr[i].resp_retcode = 0
            if style in (PAM_PROMPT_ECHO_OFF, PAM_PROMPT_ECHO_ON):
                arr[i].resp = libc.strdup(pw_bytes)
            else:
                arr[i].resp = None
        resp_ptr[0] = arr
        return PAM_SUCCESS

    conv = _PamConv(_conv, None)
    handle = ctypes.c_void_p()
    rc = libpam.pam_start(service.encode("utf-8"), username.encode("utf-8"), ctypes.byref(conv), ctypes.byref(handle))
    if rc != PAM_SUCCESS:
        return None
    try:
        auth_rc = libpam.pam_authenticate(handle, 0)
        if auth_rc != PAM_SUCCESS:
            return False
        acct_rc = libpam.pam_acct_mgmt(handle, 0)
        return acct_rc == PAM_SUCCESS
    finally:
        libpam.pam_end(handle, rc)


def verify_unix_credentials(username: str, password: str) -> bool:
    """Authenticates user via native libpam.so.0 (Python 3.13+ safe), optional python-pam, or su fallback."""
    if not username or not password:
        return False

    # Method 1: Native libpam.so.0 via ctypes (zero external deps, Python 3.13+ safe)
    pam_res = _pam_authenticate_ctypes(username, password, service="login")
    if pam_res is not None:
        return pam_res

    # Method 2: Optional python-pam module if installed
    try:
        import pam  # type: ignore

        p = pam.pam()
        if p.authenticate(username, password, service="login"):
            return True
    except Exception:
        pass

    # Method 3: su non-interactive fallback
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
