#!/usr/bin/env python3
"""Closure OS — PAM authentication check (CLI, no GUI).

The login screen is handled by SDDM (themes/sddm-prts-crimson). This script only verifies
credentials through libpam (ctypes, no third-party dependency) for E2E tests and diagnostics:

    closure_auth_check.py --user closure --verify-auth closure     # exit 0 = valid
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import subprocess
import sys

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


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS PAM credential check")
    parser.add_argument("--user", default="closure")
    parser.add_argument("--verify-auth", metavar="PASSWORD", required=True)
    args = parser.parse_args()
    return 0 if verify_unix_credentials(args.user, args.verify_auth) else 1


if __name__ == "__main__":
    sys.exit(main())
