#!/usr/bin/env python3
"""
Closure OS — Host-Side QEMU E2E Orchestrator for GitHub Actions (Arch Linux Minimal)
Boots the actual built Closure OS ISO inside QEMU with virtual hardware:
  - Virtual Network (virtio-net), Audio (intel-hda + hda-duplex), Display (std VGA),
    QMP control socket (real framebuffer screenshots), and Serial console (ttyS0).
Lifecycle validated end-to-end:
  1. Power On & Syslinux/GRUB -> linux-zen Kernel -> Plymouth 6-stage boot (captures boot screenshot)
  2. Reaches systemd + firstboot-init + SDDM auth + labwc/Quickshell Desktop UI (captures UI screenshots)
  3. Performs OSC-3008 & echo-safe serial shell handshake (`CLOSURE_SHELL_READY`) and runs
     `/opt/closure-os/tests/guest_e2e_suite.py` INSIDE Closure OS over serial console
  4. Streams live `[CLOSURE-E2E]` progress, captures screenshots, & extracts full guest E2E JSON report
  5. Issues clean shutdown (`sync; systemctl poweroff`), continuously drains serial log, and verifies
     VM powers off cleanly (exit 0)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import select
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from boot_frames import BootRecorder

# Strip ANSI CSI, systemd 257+ OSC 3008 shell integration (\x1b]3008;...\x1b\\), and single ESC codes
_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_ESC_RE = re.compile(r"\x1b[@-Z\\-_]")


def strip_terminal_escapes(text: str) -> str:
    text = _OSC_RE.sub("", text)
    text = _CSI_RE.sub("", text)
    text = _ESC_RE.sub("", text)
    return text.replace("\r", "")


class QmpClient:
    """Line-buffered QMP client that safely ignores asynchronous QEMU events."""

    def __init__(self, sock_path: Path) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(8.0)
        self.sock.connect(str(sock_path))
        self.rfile = self.sock.makefile("r", encoding="utf-8", errors="ignore")
        self._read_message()  # greeting banner
        self.execute("qmp_capabilities")

    def _read_message(self) -> dict:
        while True:
            line = self.rfile.readline()
            if not line:
                return {}
            line = line.strip()
            if not line:
                continue
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue

    def execute(self, cmd: str, arguments: Optional[dict] = None) -> dict:
        payload: dict = {"execute": cmd}
        if arguments:
            payload["arguments"] = arguments
        self.sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        # Skip async QEMU events (e.g., RTC_CHANGE, SHUTDOWN) until we get command return/error
        deadline = time.time() + 8.0
        while time.time() < deadline:
            msg = self._read_message()
            if not msg:
                return {}
            if "return" in msg or "error" in msg:
                return msg
        return {}

    def screendump(self, ppm_path: Path, png_path: Path, quiet_if_closed: bool = False) -> bool:
        try:
            resp = self.execute("screendump", {"filename": str(ppm_path)})
            if "error" in resp:
                print(f"[QMP] screendump error: {resp['error']}", flush=True)
                return False
            for _ in range(10):
                if ppm_path.exists() and ppm_path.stat().st_size > 0:
                    break
                time.sleep(0.1)
            if ppm_path.exists():
                from PIL import Image

                Image.open(ppm_path).save(png_path, "PNG")
                ppm_path.unlink(missing_ok=True)
                return True
        except (BrokenPipeError, ConnectionResetError, OSError) as exc:
            if not quiet_if_closed:
                print(f"[QMP] screendump warning: {exc}", flush=True)
        except Exception as exc:
            print(f"[QMP] screendump warning: {exc}", flush=True)
        return False

    def close(self) -> None:
        try:
            self.rfile.close()
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


def _stream_progress_lines(text: str, line_buf: list[str]) -> None:
    """Echoes key guest E2E progress lines (stripped of OSC/ANSI codes) to CI stdout in real time."""
    combined = line_buf[0] + text
    lines = combined.splitlines(keepends=True)
    if lines and not lines[-1].endswith(("\n", "\r")):
        line_buf[0] = lines.pop()
    else:
        line_buf[0] = ""
    for ln in lines:
        s = strip_terminal_escapes(ln).strip()
        if "[CLOSURE-E2E]" in s or "CLOSURE_E2E_DONE_RC=" in s:
            print(f"  {s}", flush=True)


def drain_serial(sock: socket.socket, duration_s: float, log_file, line_buf: list[str]) -> str:
    """Continuously drains ttyS0 for `duration_s` seconds so serial buffers never stall."""
    deadline = time.time() + duration_s
    captured = ""
    while time.time() < deadline:
        rem = max(0.05, min(0.5, deadline - time.time()))
        r, _, _ = select.select([sock], [], [], rem)
        if r:
            try:
                chunk = sock.recv(8192)
            except BlockingIOError:
                continue
            if not chunk:
                break
            text = chunk.decode("utf-8", errors="ignore")
            captured += text
            log_file.write(text)
            log_file.flush()
            _stream_progress_lines(text, line_buf)
    return captured


def wait_for_serial_regex(
    sock: socket.socket,
    pattern: re.Pattern[str],
    timeout_s: float,
    log_file,
    line_buf: list[str],
    mid_callback=None,
    mid_delay_s: float = 0.0,
    tick=None,
    tick_s: float = 1.0,
) -> tuple[Optional[re.Match[str]], str]:
    """Waits until regex matches ANSI/OSC-stripped serial output, continuously draining & logging."""
    start = time.time()
    deadline = start + timeout_s
    captured = ""
    mid_fired = False
    next_tick = start
    while time.time() < deadline:
        if tick and time.time() >= next_tick:
            tick()
            next_tick = time.time() + tick_s
        if mid_callback and not mid_fired and (time.time() - start) >= mid_delay_s:
            mid_fired = True
            mid_callback()
        r, _, _ = select.select([sock], [], [], 0.5)
        if r:
            try:
                chunk = sock.recv(8192)
            except BlockingIOError:
                continue
            if not chunk:
                break
            text = chunk.decode("utf-8", errors="ignore")
            captured += text
            log_file.write(text)
            log_file.flush()
            _stream_progress_lines(text, line_buf)
            m = pattern.search(strip_terminal_escapes(captured))
            if m:
                return m, captured
    return None, captured


def menu_keys(qmp: QmpClient, capture, has_kvm: bool):
    """A tick that records the screen and presses Enter a few times while the boot menu can be up.

    The live menu has no countdown, so nothing boots until a key is pressed.
    """
    started = time.time()
    due = [5.0, 10.0, 20.0, 35.0] if has_kvm else [10.0, 25.0, 45.0, 70.0, 100.0]

    def tick() -> None:
        capture()
        if due and time.time() - started >= due[0]:
            due.pop(0)
            qmp.execute("send-key", {"keys": [{"type": "qcode", "data": "ret"}]})

    return tick


def main() -> int:
    parser = argparse.ArgumentParser(description="Run full Closure OS E2E suite inside QEMU")
    parser.add_argument("--iso", required=True, help="Path to built closure-os-*.iso")
    parser.add_argument("--artifacts-dir", required=True, help="Directory for E2E reports, logs, & screenshots")
    parser.add_argument("--ram-mb", type=int, default=4096)
    parser.add_argument("--cpus", type=int, default=2)
    parser.add_argument("--boot-timeout", type=int, default=420)
    args = parser.parse_args()

    iso_path = Path(args.iso).resolve()
    art_dir = Path(args.artifacts_dir).resolve()
    shots_dir = art_dir / "screenshots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    qmp_sock = art_dir / "qmp.sock"
    serial_sock_path = art_dir / "serial.sock"
    for sp in (qmp_sock, serial_sock_path):
        sp.unlink(missing_ok=True)

    has_kvm = os.path.exists("/dev/kvm") and os.access("/dev/kvm", os.R_OK | os.W_OK)
    accel = ["-enable-kvm", "-cpu", "host"] if has_kvm else ["-accel", "tcg", "-cpu", "qemu64"]

    qemu_cmd = [
        "qemu-system-x86_64",
        *accel,
        "-m", str(args.ram_mb),
        "-smp", str(args.cpus),
        "-cdrom", str(iso_path),
        "-boot", "d",
        "-vga", "std",
        "-display", "none",
        "-device", "intel-hda",
        "-device", "hda-duplex",
        "-netdev", "user,id=net0",
        "-device", "virtio-net-pci,netdev=net0",
        "-qmp", f"unix:{qmp_sock},server,nowait",
        "-serial", f"unix:{serial_sock_path},server,nowait",
        "-no-reboot",
    ]
    print(f"[QEMU-E2E] Launching Closure OS ISO ({'KVM' if has_kvm else 'TCG'}): {' '.join(qemu_cmd)}", flush=True)

    qemu_host_log = (art_dir / "qemu-host.log").open("wb")
    qemu_proc = subprocess.Popen(qemu_cmd, stdout=qemu_host_log, stderr=subprocess.STDOUT)
    serial_log_path = art_dir / "serial-console.log"
    qmp: Optional[QmpClient] = None
    ser: Optional[socket.socket] = None
    line_buf = [""]

    try:
        for _ in range(40):
            if qmp_sock.exists() and serial_sock_path.exists():
                break
            time.sleep(0.5)

        qmp = QmpClient(qmp_sock)
        ser = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        ser.connect(str(serial_sock_path))
        ser.setblocking(False)

        with serial_log_path.open("w", encoding="utf-8") as slog:
            print("[QEMU-E2E] Waiting for Closure OS root shell prompt on ttyS0, recording the screen...", flush=True)
            recorder = BootRecorder(qmp, shots_dir)
            boot_re = re.compile(r"root@closure-os")
            m_boot, _ = wait_for_serial_regex(
                ser, boot_re, timeout_s=args.boot_timeout, log_file=slog, line_buf=line_buf,
                tick=menu_keys(qmp, recorder.capture, has_kvm)
            )
            # the Reveal plays after the console is up, while plymouth-quit hands over to the login screen
            for _ in range(12):
                recorder.capture()
                drain_serial(ser, 0.7, slog, line_buf)
            boot_report = recorder.finish()
            print(f"[QEMU-E2E] Boot recording: {boot_report}", flush=True)
            if not m_boot:
                qmp.screendump(shots_dir / "timeout_state.ppm", shots_dir / "timeout_state.png")
                raise RuntimeError("Closure OS did not reach root console prompt within boot timeout!")

            # Echo-safe & OSC-3008-safe handshake: echoed command has quotes ("") so literal CLOSURE_SHELL_READY only appears in real output
            drain_serial(ser, 1.5, slog, line_buf)
            ser.sendall(b"\nexport TERM=xterm\necho CLOSURE_SHELL_\"\"READY\n")
            ready_re = re.compile(r"CLOSURE_SHELL_READY")
            m_ready, _ = wait_for_serial_regex(ser, ready_re, timeout_s=30.0, log_file=slog, line_buf=line_buf)
            if not m_ready:
                raise RuntimeError("Serial root shell did not acknowledge CLOSURE_SHELL_READY handshake!")

            qmp.screendump(shots_dir / "02_desktop_ready.ppm", shots_dir / "02_desktop_ready.png")

            # Echo-safe E2E invocation: printf format %s cannot match digits (\d+) in echoed command line!
            ser.sendall(b"python3 /opt/closure-os/tests/guest_e2e_suite.py; printf '\\nCLOSURE_E2E_DONE_RC=%s\\n' \"$?\"\n")
            print("[QEMU-E2E] Running full 10-phase in-guest E2E test suite inside Closure OS...", flush=True)

            done_re = re.compile(r"CLOSURE_E2E_DONE_RC=(\d+)")
            m_done, out_buf = wait_for_serial_regex(
                ser,
                done_re,
                timeout_s=600.0,
                log_file=slog,
                line_buf=line_buf,
                mid_callback=lambda: qmp.screendump(shots_dir / "03_e2e_active.ppm", shots_dir / "03_e2e_active.png"),
                mid_delay_s=25.0,
            )
            qmp.screendump(shots_dir / "04_post_stress.ppm", shots_dir / "04_post_stress.png")
            if not m_done:
                raise RuntimeError("In-guest E2E suite timed out before printing CLOSURE_E2E_DONE_RC!")

            e2e_rc = int(m_done.group(1))
            print(f"[QEMU-E2E] In-guest E2E suite finished with rc={e2e_rc}.", flush=True)

            clean_out = strip_terminal_escapes(out_buf)
            begin_tag = "===CLOSURE_E2E_JSON_BEGIN==="
            end_tag = "===CLOSURE_E2E_JSON_END==="
            guest_report = {}
            if begin_tag in clean_out and end_tag in clean_out:
                raw_json = clean_out.split(begin_tag, 1)[1].split(end_tag, 1)[0].strip()
                guest_report = json.loads(raw_json)
                (art_dir / "guest_e2e_report.json").write_text(json.dumps(guest_report, indent=2), encoding="utf-8")
            else:
                print("[QEMU-E2E] WARNING: JSON markers not found in serial output!", flush=True)

            print("[QEMU-E2E] Initiating clean Closure OS shutdown (sync; systemctl poweroff)...", flush=True)
            ser.sendall(b"\nsync; systemctl poweroff\n")
            drain_serial(ser, 0.8, slog, line_buf)
            if qemu_proc.poll() is None:
                qmp.screendump(shots_dir / "05_shutdown.ppm", shots_dir / "05_shutdown.png", quiet_if_closed=True)

            # Continuously drain serial console while waiting for QEMU to power off cleanly
            shutdown_deadline = time.time() + 120.0
            while qemu_proc.poll() is None and time.time() < shutdown_deadline:
                drain_serial(ser, 1.0, slog, line_buf)

            if qemu_proc.poll() is None:
                qemu_proc.terminate()
                raise RuntimeError("Closure OS failed to power off cleanly within 120s!")

            qemu_rc = qemu_proc.returncode
            shutdown_ok = qemu_rc == 0
            summary = {
                "iso": iso_path.name,
                "kvm_accelerated": has_kvm,
                "clean_shutdown_ok": shutdown_ok,
                "qemu_exit_code": qemu_rc,
                "guest_e2e_rc": e2e_rc,
                "guest_suite_passed": bool(guest_report.get("passed", False)),
                "screenshots": sorted(p.name for p in shots_dir.glob("*.png")),
                "boot_splash": boot_report,
            }
            (art_dir / "e2e_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
            print("[QEMU-E2E] Summary:", json.dumps(summary, indent=2), flush=True)

            if not boot_report["splash_seen"]:
                print("[QEMU-E2E] FAIL: the Plymouth splash never appeared on screen during boot.", flush=True)
            if not (summary["guest_suite_passed"] and summary["clean_shutdown_ok"] and boot_report["splash_seen"]):
                return 1
            return 0
    except Exception:
        if serial_log_path.exists():
            tail = serial_log_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-60:]
            print("\n--- SERIAL CONSOLE TAIL (last 60 lines) ---", flush=True)
            print("\n".join(tail), flush=True)
            print("--- END SERIAL CONSOLE TAIL ---\n", flush=True)
        raise
    finally:
        if qmp:
            qmp.close()
        if ser:
            ser.close()
        if qemu_proc.poll() is None:
            qemu_proc.kill()
        qemu_host_log.close()
        # Remove UNIX domain sockets so upload-artifact zips cleanly with zero ENTRYNOTSUPPORTED warnings
        for sp in (qmp_sock, serial_sock_path):
            sp.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
