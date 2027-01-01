#!/usr/bin/env python3
"""
Closure OS — stability checks that run INSIDE an installed system (root).

    guest_checks.py health            state after boot
    guest_checks.py desktop           state after a graphical login
    guest_checks.py stress SECONDS    CPU/RAM/IO load, then the system must still answer
    guest_checks.py oom               exhaust memory
    guest_checks.py diskfull          fill the root filesystem
    guest_checks.py concurrency       hammer the Cardinal socket in parallel
    guest_checks.py fuzz SECONDS      broken input to the daemon and random syscalls
    guest_checks.py network           flood the virtual network
    guest_checks.py scrub             verify every checksum on the root filesystem

Prints one line `CLXRESULT {json}`; exit status 1 when a check failed.
"""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

SOCK = os.environ.get("CARDINAL_SOCKET", "/run/cardinal/cardinal.sock")
KERNEL_BAD = re.compile(r"Kernel panic|\bOops\b|BUG: |soft lockup|hard LOCKUP|blocked for more than|general protection fault")
results: List[Dict[str, Any]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append({"name": name, "ok": bool(ok), "detail": detail[-600:]})


def run(cmd: str, timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", "timeout")


def cardinal(payload: bytes, timeout: float = 10.0) -> bytes:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(SOCK)
        s.sendall(payload)
        s.shutdown(socket.SHUT_WR)
        buf = b""
        while chunk := s.recv(65536):
            buf += chunk
        return buf


def cardinal_alive() -> bool:
    try:
        return b"status" in cardinal(b'{"cmd":"status"}\n')
    except OSError:
        return False


def kernel_clean() -> None:
    if not shutil.which("journalctl"):
        return
    log = run("journalctl -k -b --no-pager -o cat").stdout
    bad = [ln for ln in log.splitlines() if KERNEL_BAD.search(ln)]
    check("kernel has no panic/oops/lockup", not bad, "\n".join(bad[:5]))


def health() -> None:
    state = run("timeout 180 systemctl is-system-running --wait", 200).stdout.strip()
    failed = run("systemctl --failed --no-legend --plain | awk '{print $1}'").stdout.split()
    check("systemd finished booting", state in ("running", "degraded"), state)
    check("no failed units", not failed, " ".join(failed))
    check("display manager active", run("systemctl is-active sddm").stdout.strip() == "active")
    check("NetworkManager active", run("systemctl is-active NetworkManager").stdout.strip() == "active")
    nic = run("nmcli -t -f DEVICE,TYPE,STATE device | grep ':ethernet:'").stdout.strip()
    check("network card detected", bool(nic), nic)
    check("Cardinal daemon answers", cardinal_alive())
    gpu = run("closure-gpu --json", 60)
    try:
        info = json.loads(gpu.stdout)
        check("GPU probe runs", True, f"{info['gpus']} -> {info['renderer']}: {info['reason']}")
        check("no firmware load failures", not info["missing_firmware"], " ".join(info["missing_firmware"]))
    except (json.JSONDecodeError, KeyError):
        check("GPU probe runs", False, gpu.stdout + gpu.stderr)
    fw = run("ls /usr/lib/firmware/amdgpu/ | grep -c . ; ls /usr/lib/firmware/radeon/ | grep -c .").stdout.split()
    check("AMD Radeon firmware installed", len(fw) == 2 and all(int(n) > 50 for n in fw), " ".join(fw))
    icds = run("ls /usr/share/vulkan/icd.d/").stdout
    for drv in ("radeon", "intel", "nouveau", "lvp"):
        check(f"Vulkan driver present: {drv}", drv in icds, icds)
    check("fallback UEFI loader on disk", Path("/boot/efi/EFI/BOOT/BOOTX64.EFI").exists())
    check("live-session passwordless sudo removed", "NOPASSWD" not in run("cat /etc/sudoers.d/* /etc/sudoers | grep -v '^[[:space:]]*#'").stdout)
    check("root is btrfs with rollback snapshots", run("snapper -c root list").returncode == 0)
    keys = run("pacman-key --list-keys 2>/dev/null | grep -c '^pub'").stdout.strip()
    check("pacman keyring can verify packages", keys.isdigit() and int(keys) > 0, keys)
    check("only NetworkManager configures the network",
          run("systemctl is-active systemd-networkd").stdout.strip() != "active")
    check("boot does not wait for a network time server",
          run("systemctl is-enabled systemd-time-wait-sync.service").stdout.strip() != "enabled")
    logind = run("systemd-analyze cat-config systemd/logind.conf | grep -v '^[[:space:]]*#'").stdout
    check("closing the lid suspends", "HandleLidSwitch=ignore" not in logind, logind)
    kernel_clean()


def desktop() -> None:
    for _ in range(60):
        if run("pgrep -x labwc").returncode == 0 and run("pgrep -x 'qs|quickshell'").returncode == 0:
            break
        time.sleep(2)
    check("labwc session running", run("pgrep -x labwc").returncode == 0)
    check("shell running", run("pgrep -x 'qs|quickshell'").returncode == 0)
    check("wallpaper process running", run("pgrep -x swaybg").returncode == 0)
    time.sleep(20)
    check("shell still running after 20 s", run("pgrep -x 'qs|quickshell'").returncode == 0)
    used = run("free -m | awk '/^Mem:/{print $3}'").stdout.strip()
    check("idle desktop RAM below 1800 MB", used.isdigit() and int(used) < 1800, f"{used} MB")
    run("pkill -9 -x 'qs|quickshell'")
    time.sleep(8)
    check("shell restarts after being killed", run("pgrep -x 'qs|quickshell'").returncode == 0)
    kernel_clean()


def diag() -> None:
    """Why is there no desktop: printed to the console, collected by the host."""
    for title, cmd in (
            ("cmdline", "cat /proc/cmdline"),
            ("kernel display options",
             "zcat /proc/config.gz | grep -E 'SIMPLEDRM|SYSFB|EFIDRM|VESADRM|CONFIG_FB_(EFI|VESA)|VMWGFX'"),
            ("drm devices", "ls -l /dev/dri /sys/class/drm"),
            ("framebuffers", "cat /proc/fb"),
            ("display hardware", "lspci -nnk | grep -A3 -E 'VGA|Display'"),
            ("graphics modules", "lsmod | grep -E 'drm|vmwgfx|bochs|qxl|virtio_gpu|cirrus'"),
            ("kernel messages", "dmesg | grep -iE 'drm|vmwgfx|framebuffer|fbcon|simple-framebuffer' | tail -30"),
            ("login service", "journalctl -b --no-pager -u sddm | tail -30"),
            ("session log", "tail -30 /home/closure/.local/share/sddm/wayland-session.log"),
            ("X server log", "grep -E '\\(EE\\)|\\(WW\\)' /var/log/Xorg.0.log | tail -20"),
            ("processes", "ps -eo user,comm | grep -E 'sddm|Xorg|labwc|qs|quickshell|swaybg'")):
        print(f"--- {title}\n{run(cmd).stdout.strip()}")


def stress(seconds: int) -> None:
    res = run(f"stress-ng --cpu 0 --vm 2 --vm-bytes 60% --hdd 1 --hdd-bytes 1G --fork 4 --timeout {seconds}s "
              "--temp-path /var/tmp --metrics-brief", seconds + 120)
    check(f"stress-ng {seconds}s completes", res.returncode == 0, res.stderr)
    check("Cardinal alive after load", cardinal_alive())
    check("display manager alive after load", run("systemctl is-active sddm").stdout.strip() == "active")
    kernel_clean()


def oom() -> None:
    res = run("stress-ng --vm 6 --vm-bytes 110% --vm-keep --timeout 45s --oomable", 180)
    check("memory exhaustion returns control", res.returncode != 124, str(res.returncode))
    time.sleep(10)
    check("Cardinal alive after out-of-memory", cardinal_alive())
    check("display manager alive after out-of-memory", run("systemctl is-active sddm").stdout.strip() == "active")
    kernel_clean()


def fill_disk(directory: Path) -> List[Path]:
    """Take all free space by reserving it, which compression cannot shrink; a refused request is halved."""
    files: List[Path] = []
    size = shutil.disk_usage(directory).free
    while size >= 1024 * 1024 and len(files) < 200:
        files.append(directory / f"closure-fill.{len(files)}")
        fd = os.open(files[-1], os.O_CREAT | os.O_WRONLY, 0o600)
        try:
            os.posix_fallocate(fd, 0, size)
        except OSError:
            size //= 2
        finally:
            os.close(fd)
        size = min(size, shutil.disk_usage(directory).free)
    return files


def diskfull() -> None:
    files: List[Path] = []
    try:
        files = fill_disk(Path("/var/tmp"))
        free = shutil.disk_usage("/var/tmp").free
        check("filesystem is full", free < 64 * 1024 * 1024, f"{free >> 20} MiB still free")
        check("Cardinal answers on a full disk", cardinal_alive())
    finally:
        for path in files:
            path.unlink(missing_ok=True)
    os.sync()  # freed space is counted again after the next commit
    check("space recovered", shutil.disk_usage("/var/tmp").free > 1024 ** 3)
    check("writes work again", run("echo ok > /var/tmp/clx && cat /var/tmp/clx").stdout.strip() == "ok")


def concurrency() -> None:
    errors: List[str] = []

    def worker() -> None:
        for _ in range(40):
            try:
                if b"status" not in cardinal(b'{"cmd":"status"}\n', 20):
                    errors.append("bad reply")
            except OSError as exc:
                errors.append(str(exc))

    threads = [threading.Thread(target=worker) for _ in range(50)]
    start = time.time()
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=300)
    check("2000 parallel requests, no deadlock", not any(t.is_alive() for t in threads), f"{time.time() - start:.1f}s")
    check("2000 parallel requests, no errors", not errors, f"{len(errors)} errors: {errors[:3]}")
    check("Cardinal alive afterwards", cardinal_alive())


def fuzz(seconds: int) -> None:
    rng = random.Random(1122)
    seeds = [b'{"cmd":"status"}\n', b'{"cmd":"heal","fault_type":"ui","target":"x"}\n',
             b'{"cmd":"gaming_mode","enable":true}\n', b'{"cmd":"report","kind":"DRIVER","target":"drm"}\n']
    end, sent = time.time() + seconds, 0
    while time.time() < end:
        data = bytearray(rng.choice(seeds))
        for _ in range(rng.randint(1, 12)):
            pos = rng.randrange(len(data))
            data[pos:pos + rng.randint(0, 3)] = os.urandom(rng.randint(0, 4))
            if not data:
                data = bytearray(b"{")
        if rng.random() < 0.02:
            data *= 3000
        try:
            cardinal(bytes(data), 5)
        except OSError:
            pass
        sent += 1
    check(f"daemon survives {sent} malformed requests", cardinal_alive())
    cardinal(b'{"cmd":"gaming_mode","enable":false}\n')
    if not shutil.which("stress-ng"):
        return
    res = run(f"cd /tmp && runuser -u nobody -- stress-ng --sysinval 2 --timeout {seconds}s", seconds + 120)
    check("random invalid syscalls do not harm the system", res.returncode != 124 and cardinal_alive(), res.stderr)
    kernel_clean()


def network() -> None:
    res = run("ping -f -s 1400 -w 30 10.0.2.2", 60)
    check("network flood completes", " 100% packet loss" not in res.stdout, res.stdout[-200:])
    check("NetworkManager alive after flood", run("systemctl is-active NetworkManager").stdout.strip() == "active")
    kernel_clean()


def scrub() -> None:
    res = run("btrfs scrub start -B / ", 1800)
    check("btrfs scrub finds no errors", res.returncode == 0 and "no errors found" in res.stdout, res.stdout + res.stderr)
    stats = run("btrfs device stats /").stdout
    check("btrfs device error counters are zero", all(line.split()[-1] == "0" for line in stats.splitlines() if line), stats)
    kernel_clean()


def main() -> int:
    what = sys.argv[1]
    arg = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    table = {"health": health, "desktop": desktop, "diag": diag, "oom": oom, "diskfull": diskfull,
             "concurrency": concurrency, "network": network, "scrub": scrub}
    try:
        if what == "stress":
            stress(arg)
        elif what == "fuzz":
            fuzz(arg)
        else:
            table[what]()
    except Exception as exc:  # a crashing check is a failed check, not a silent one
        check(f"{what} crashed", False, repr(exc))
    print("CLXRESULT " + json.dumps(results))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
