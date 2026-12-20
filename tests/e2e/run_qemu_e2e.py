#!/usr/bin/env python3
"""
Closure OS — Host-Side QEMU E2E Orchestrator for GitHub Actions (Arch Linux Minimal)
Boots the actual built Closure OS ISO inside QEMU with virtual hardware:
  - Virtual Network (virtio-net), Audio (intel-hda + hda-duplex), Display (std VGA),
    QMP control socket (real framebuffer screenshots), and Serial console (ttyS0).
Lifecycle validated end-to-end:
  1. Power On & Syslinux/GRUB -> linux-zen Kernel -> Plymouth 6-stage boot (captures boot screenshot)
  2. Reaches systemd + firstboot-init + LightDM/i3 + Stage 7 Auth & Desktop UI (captures UI screenshots)
  3. Performs deterministic serial shell handshake (`CLOSURE_SHELL_READY`) and runs
     `/opt/closure-os/tests/guest_e2e_suite.py` INSIDE Closure OS over serial console
  4. Captures stress-test screenshot & extracts full guest E2E JSON report
  5. Issues clean shutdown (`systemctl poweroff`) and verifies VM powers off cleanly (exit 0)
"""

from __future__ import annotations

import argparse
import json
import os
import select
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional


class QmpClient:
    def __init__(self, sock_path: Path) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(5.0)
        self.sock.connect(str(sock_path))
        self._recv_line()
        self.execute("qmp_capabilities")

    def _recv_line(self) -> str:
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = self.sock.recv(4096)
            if not chunk:
                break
            buf += chunk
        return buf.decode("utf-8", errors="ignore")

    def execute(self, cmd: str, arguments: Optional[dict] = None) -> dict:
        payload = {"execute": cmd}
        if arguments:
            payload["arguments"] = arguments
        self.sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        return json.loads(self._recv_line() or "{}")

    def screendump(self, ppm_path: Path, png_path: Path) -> bool:
        try:
            self.execute("screendump", {"filename": str(ppm_path)})
            time.sleep(0.4)
            if ppm_path.exists():
                from PIL import Image

                Image.open(ppm_path).save(png_path, "PNG")
                ppm_path.unlink(missing_ok=True)
                return True
        except Exception as exc:
            print(f"[QMP] screendump warning: {exc}", flush=True)
        return False

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


def wait_for_serial_marker(sock: socket.socket, markers: list[str], timeout_s: float, log_file) -> tuple[bool, str]:
    deadline = time.time() + timeout_s
    captured = ""
    while time.time() < deadline:
        r, _, _ = select.select([sock], [], [], 1.0)
        if r:
            chunk = sock.recv(4096)
            if not chunk:
                break
            text = chunk.decode("utf-8", errors="ignore")
            captured += text
            log_file.write(text)
            log_file.flush()
            for m in markers:
                if m in captured:
                    return True, captured
    return False, captured


def main() -> int:
    parser = argparse.ArgumentParser(description="Run full Closure OS E2E suite inside QEMU")
    parser.add_argument("--iso", required=True, help="Path to built closure-os-*.iso")
    parser.add_argument("--artifacts-dir", required=True, help="Directory for E2E reports, logs, & screenshots")
    parser.add_argument("--ram-mb", type=int, default=3072)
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

    qemu_proc = subprocess.Popen(qemu_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    serial_log_path = art_dir / "serial-console.log"
    qmp: Optional[QmpClient] = None
    ser: Optional[socket.socket] = None

    try:
        for _ in range(30):
            if qmp_sock.exists() and serial_sock_path.exists():
                break
            time.sleep(0.5)

        qmp = QmpClient(qmp_sock)
        ser = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        ser.connect(str(serial_sock_path))
        ser.setblocking(False)

        with serial_log_path.open("w", encoding="utf-8") as slog:
            time.sleep(8)
            qmp.screendump(shots_dir / "01_boot.ppm", shots_dir / "01_boot_plymouth.png")

            print("[QEMU-E2E] Waiting for Closure OS root shell prompt on ttyS0...", flush=True)
            ok, _ = wait_for_serial_marker(
                ser,
                ["root@closure-os", "closure-os login:"],
                timeout_s=args.boot_timeout,
                log_file=slog,
            )
            if not ok:
                qmp.screendump(shots_dir / "timeout_state.ppm", shots_dir / "timeout_state.png")
                raise RuntimeError("Closure OS did not reach root console prompt within boot timeout!")

            # Deterministic shell handshake before starting E2E
            time.sleep(2)
            ser.sendall(b"\nexport TERM=xterm\necho CLOSURE_SHELL_READY\n")
            ready, _ = wait_for_serial_marker(ser, ["CLOSURE_SHELL_READY"], timeout_s=30, log_file=slog)
            if not ready:
                raise RuntimeError("Serial root shell did not acknowledge CLOSURE_SHELL_READY handshake!")

            qmp.screendump(shots_dir / "02_desktop_ready.ppm", shots_dir / "02_desktop_ready.png")

            ser.sendall(b"python3 /opt/closure-os/tests/guest_e2e_suite.py; echo E2E_EXIT_CODE=$?\n")
            print("[QEMU-E2E] Running full 10-phase in-guest E2E test suite inside Closure OS...", flush=True)

            time.sleep(25)
            qmp.screendump(shots_dir / "03_e2e_active.ppm", shots_dir / "03_e2e_active.png")

            done, out_buf = wait_for_serial_marker(
                ser,
                ["E2E_EXIT_CODE="],
                timeout_s=600,
                log_file=slog,
            )
            qmp.screendump(shots_dir / "04_post_stress.ppm", shots_dir / "04_post_stress.png")
            if not done:
                raise RuntimeError("In-guest E2E suite timed out before completion!")

            begin_tag = "===CLOSURE_E2E_JSON_BEGIN==="
            end_tag = "===CLOSURE_E2E_JSON_END==="
            guest_report = {}
            if begin_tag in out_buf and end_tag in out_buf:
                raw_json = out_buf.split(begin_tag, 1)[1].split(end_tag, 1)[0].strip()
                guest_report = json.loads(raw_json)
                (art_dir / "guest_e2e_report.json").write_text(json.dumps(guest_report, indent=2), encoding="utf-8")

            print("[QEMU-E2E] Initiating clean Closure OS shutdown...", flush=True)
            ser.sendall(b"systemctl poweroff\n")
            time.sleep(3)
            qmp.screendump(shots_dir / "05_shutdown.ppm", shots_dir / "05_shutdown.png")

            try:
                qemu_rc = qemu_proc.wait(timeout=120)
            except subprocess.TimeoutExpired:
                qemu_proc.terminate()
                raise RuntimeError("Closure OS failed to power off cleanly within 120s!")

            shutdown_ok = qemu_rc == 0
            summary = {
                "iso": iso_path.name,
                "kvm_accelerated": has_kvm,
                "clean_shutdown_ok": shutdown_ok,
                "qemu_exit_code": qemu_rc,
                "guest_suite_passed": bool(guest_report.get("passed", False)),
                "screenshots": sorted(p.name for p in shots_dir.glob("*.png")),
            }
            (art_dir / "e2e_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
            print("[QEMU-E2E] Summary:", json.dumps(summary, indent=2), flush=True)

            if not summary["guest_suite_passed"] or not summary["clean_shutdown_ok"]:
                return 1
            return 0
    finally:
        if qmp:
            qmp.close()
        if ser:
            ser.close()
        if qemu_proc.poll() is None:
            qemu_proc.kill()


if __name__ == "__main__":
    sys.exit(main())
