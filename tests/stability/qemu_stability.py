#!/usr/bin/env python3
"""
Closure OS — stability and portability suite on virtual hardware.

1. Boot the ISO and install to an empty "USB SSD" (install is started from a legacy-BIOS
   session on purpose: the result must still boot on UEFI PCs).
2. Boot that one disk in very different machines (firmware, disk bus, GPU, CPU, NIC, RAM),
   log in through the real login screen, check the desktop.
3. Fault injection: power cuts, out of memory, full disk, USB yanked, bad sectors,
   suspend/resume, fuzzing, concurrency, load, rollback.

Every scenario runs on its own copy-on-write overlay of the installed disk.

    qemu_stability.py --iso dist/closure-os.iso --artifacts-dir stability-artifacts
    qemu_stability.py --self-test       only check that QEMU accepts every machine
"""

from __future__ import annotations

import argparse
import json
import os
import re
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "e2e"))
from run_qemu_e2e import QmpClient, strip_terminal_escapes  # noqa: E402

PASSWORD = "closuretest1"
CHECKS = "python3 /opt/closure-os/tests/guest_checks.py"
SERIAL_READY = r"automatic login|login:|\]# "
KVM = os.path.exists("/dev/kvm") and os.access("/dev/kvm", os.R_OK | os.W_OK)
OVMF = [("/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/OVMF_VARS_4M.fd"),
        ("/usr/share/OVMF/OVMF_CODE.fd", "/usr/share/OVMF/OVMF_VARS.fd")]

# firmware, bus, gpu, cpu, nic, ram(MB), sound
MACHINES: Dict[str, Tuple[str, str, str, str, str, int, str]] = {
    "uefi-usb": ("uefi", "usb", "virtio", "host", "e1000e", 4096, "intel-hda"),
    "bios-usb-lowram": ("bios", "usb", "std", "Nehalem", "rtl8139", 2048, "usb-audio"),
    "uefi-sata": ("uefi", "sata", "qxl", "EPYC", "e1000", 4096, "intel-hda"),
    # below 2816 MB: with RAM above 4 GiB SeaBIOS puts the NVMe registers where its own driver cannot reach them
    "bios-nvme-oldcpu": ("bios", "nvme", "vmware", "qemu64", "virtio-net-pci", 2560, "AC97"),
}

report: List[Dict[str, Any]] = []

# A shutdown that hangs after journald has stopped leaves no log. The disk under investigation therefore gets the
# serial port as an extra kernel console (tty0 stays /dev/console), and right before poweroff the log level is
# raised: systemd-shutdown's steps and every driver's shutdown call (initcall_debug) then reach the serial log.
SERIAL_CONSOLE = ("sed -i '/^[[:space:]]*linux[[:space:]]/ s/$/ console=ttyS0,115200 console=tty0/' "
                  "/boot/grub/grub.cfg && sync")
SHUTDOWN_TRACE = ("dmesg -n 8; echo Y > /sys/module/kernel/parameters/initcall_debug; "
                  "echo 1 > /proc/sys/kernel/sysrq; echo on > /proc/sys/kernel/printk_devkmsg; "
                  "systemctl log-target kmsg")

# Waking a QEMU q35 machine from S3 resets the chipset, and SeaBIOS does not set the ACPI registers of the
# ICH9 LPC bridge (PMBASE 0x40, ACPI_CNTL 0x44) up again. Real firmware does. Without them every later
# suspend returns at once and the final poweroff ends in "Attempted to kill init".
LPC_CONFIG = "/sys/bus/pci/devices/0000:00:1f.0/config"
PM_FILE = "/run/closure-pm-registers"
PM_SAVE = f"dd if={LPC_CONFIG} of={PM_FILE} bs=1 skip=64 count=8 2>/dev/null"
PM_KEPT = f'[ "$(od -An -tx1 -j64 -N8 {LPC_CONFIG})" = "$(od -An -tx1 {PM_FILE})" ]'
PM_RESTORE = f"dd if={PM_FILE} of={LPC_CONFIG} bs=1 seek=64 count=8 conv=notrunc 2>/dev/null"
RTC_SECONDS = "cat /sys/class/rtc/rtc0/since_epoch"


# QEMU's "vmware-svga" is only a partial emulation that the vmwgfx driver may not drive. The machine is still
# booted and reported, but its desktop result does not block a release.
OBSERVED_ONLY = {("bios-nvme-oldcpu", name) for name in (
    "labwc session running", "shell running", "wallpaper process running",
    "shell still running after 20 s", "shell restarts after being killed")}
FIRMWARE_CHECK = "firmware restores the power-management registers after resume"
OBSERVED_ONLY.add(("faults", FIRMWARE_CHECK))


def record(scenario: str, name: str, ok: bool, detail: str = "") -> None:
    gating = (scenario, name) not in OBSERVED_ONLY
    report.append({"scenario": scenario, "name": name, "ok": bool(ok), "gating": gating, "detail": detail[-600:]})
    label = "PASS" if ok else ("FAIL" if gating else "WARN")
    print(f"[{label}] {scenario}: {name}" + ("" if ok else f" :: {detail[-300:]}"), flush=True)


class Guest:
    def __init__(self, name: str, work: Path, art: Path, disk: Optional[Path] = None, firmware: str = "bios",
                 bus: str = "usb", gpu: str = "std", cpu: str = "host", nic: str = "virtio-net-pci",
                 ram: int = 4096, sound: str = "intel-hda", iso: Optional[Path] = None,
                 extra: Optional[List[str]] = None, paused: bool = False) -> None:
        self.name, self.art, self.count = name, art, 0
        self.qmp_path, self.ser_path = work / f"{name}.qmp", work / f"{name}.ser"
        for p in (self.qmp_path, self.ser_path):
            p.unlink(missing_ok=True)
        cmd = ["qemu-system-x86_64", "-machine", "q35", "-m", str(ram), "-smp", "2", "-display", "none",
               "-global", "ICH9-LPC.disable_s3=0"]
        if KVM:
            cmd += ["-enable-kvm", "-cpu", "host" if cpu == "host" else cpu]
        else:
            cmd += ["-accel", "tcg", "-cpu", "max" if cpu == "host" else cpu]
        if firmware == "uefi":
            code, vars_tpl = next((c, v) for c, v in OVMF if os.path.exists(c))
            # a fresh variable store every time: the disk must boot without any NVRAM entry
            vars_copy = work / f"{name}.vars.fd"
            shutil.copy(vars_tpl, vars_copy)
            cmd += ["-drive", f"if=pflash,format=raw,readonly=on,file={code}",
                    "-drive", f"if=pflash,format=raw,file={vars_copy}"]
        cmd += ["-vga", gpu, "-device", "qemu-xhci,id=xhci"]
        cmd += ["-netdev", "user,id=net0", "-device", f"{nic},netdev=net0"]
        if sound == "intel-hda":
            cmd += ["-device", "intel-hda", "-device", "hda-duplex"]
        elif sound == "usb-audio":
            cmd += ["-device", "usb-audio,bus=xhci.0"]
        else:
            cmd += ["-device", sound]
        if disk:
            cmd += ["-drive", f"if=none,id=system,file={disk},format=qcow2"]
            boot = "" if iso else ",bootindex=1"
            if bus == "usb":
                cmd += ["-device", f"usb-storage,bus=xhci.0,drive=system,removable=on{boot}"]
            elif bus == "sata":
                cmd += ["-device", "ahci,id=sata", "-device", f"ide-hd,bus=sata.0,drive=system{boot}"]
            else:
                cmd += ["-device", f"nvme,serial=CLOSURE1,drive=system{boot}"]
        if iso:
            cmd += ["-drive", f"if=none,id=cd,file={iso},format=raw,readonly=on,media=cdrom",
                    "-device", "ide-cd,drive=cd,bootindex=1"]
        cmd += ["-qmp", f"unix:{self.qmp_path},server,nowait", "-serial", f"unix:{self.ser_path},server,nowait"]
        self.bios_log = art / f"{name}.seabios.log"
        if firmware == "bios":
            self.bios_log.unlink(missing_ok=True)
            cmd += ["-chardev", f"file,id=seabios,path={self.bios_log}",
                    "-device", "isa-debugcon,iobase=0x402,chardev=seabios"]
        cmd += extra or []
        if paused:
            cmd += ["-S"]
        self.log = (art / f"{name}.serial.log").open("w", encoding="utf-8")
        self.hostlog = (art / f"{name}.qemu.log").open("wb")
        self.proc = subprocess.Popen(cmd, stdout=self.hostlog, stderr=subprocess.STDOUT)
        for _ in range(100):
            if self.qmp_path.exists() and self.ser_path.exists():
                break
            if self.proc.poll() is not None:
                break
            time.sleep(0.2)
        if self.proc.poll() is not None:
            raise RuntimeError("QEMU exited: " + (art / f"{name}.qemu.log").read_text(errors="ignore")[-800:])
        self.qmp = QmpClient(self.qmp_path)
        self.ser = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.ser.connect(str(self.ser_path))
        self.buffer = ""

    def read_until(self, pattern: str, timeout: float) -> Optional[re.Match]:
        deadline = time.time() + timeout
        rx = re.compile(pattern, re.S)
        while time.time() < deadline:
            clean = strip_terminal_escapes(self.buffer)
            m = rx.search(clean)
            if m:
                self.buffer = clean[m.end():]
                return m
            r, _, _ = select.select([self.ser], [], [], 0.5)
            if r:
                chunk = self.ser.recv(65536)
                if not chunk:
                    break
                text = chunk.decode("utf-8", errors="ignore")
                self.log.write(text)
                self.log.flush()
                self.buffer += text
        return None

    def wait_shell(self, timeout: float = 420) -> None:
        deadline = time.time() + timeout
        # Type nothing until the system itself talks on the serial port: UEFI firmware hands serial input to
        # GRUB, where the "e" of an early "echo" opens the entry editor and the machine never boots.
        self.choose_boot_entry(timeout * 0.7)
        while time.time() < deadline:
            self.ser.sendall(b"\necho CLX_\"\"UP\n")
            if self.read_until(r"CLX_UP", 8):
                self.run("stty -echo; export TERM=dumb PS1='# '", 20)
                return
        self.screenshot("boot-timeout")
        raise RuntimeError("no root shell on the serial console (boot failed or hung)")

    def choose_boot_entry(self, timeout: float) -> None:
        """The boot menu never starts anything by itself: press Enter on the real keyboard until the system talks.

        More than once on purpose: the menu may not be up yet, and a default inside a submenu needs two.
        """
        deadline = time.time() + timeout
        for pause in (8, 8, 12, 20, 30):
            if self.read_until(SERIAL_READY, pause * (1 if KVM else 3)):
                return
            self.key("ret")
        self.read_until(SERIAL_READY, max(0.0, deadline - time.time()))

    def run(self, cmd: str, timeout: float = 120) -> Tuple[int, str]:
        self.count += 1
        tag = f"CLX{self.count}"
        self.buffer = ""
        separator = " " if cmd.rstrip().endswith("&") else "; "  # "&;" is a shell syntax error
        self.ser.sendall(f"{cmd}{separator}printf '\\n{tag}:%s:\\n' $?\n".encode())
        m = self.read_until(rf"(.*){tag}:(\d+):", timeout)
        if not m:
            return 124, strip_terminal_escapes(self.buffer)[-2000:]
        return int(m.group(2)), m.group(1)

    def checks(self, what: str, timeout: float = 600, label: str = "") -> None:
        rc, out = self.run(f"{CHECKS} {what}", timeout)
        m = re.search(r"CLXRESULT (\[.*\])", out)
        if not m:
            record(self.name, f"{label or what}: check did not finish", False, f"rc={rc} {out[-500:]}")
            return
        for item in json.loads(m.group(1)):
            record(self.name, item["name"], item["ok"], item["detail"])

    def key(self, *keys: str) -> None:
        self.qmp.execute("send-key", {"keys": [{"type": "qcode", "data": k} for k in keys]})
        time.sleep(0.12)

    def desktop_checks(self) -> None:
        """Desktop checks; on failure the graphics state is saved next to the serial log."""
        before = len(report)
        self.checks("desktop")
        if any(not r["ok"] for r in report[before:]):
            _, out = self.run(f"{CHECKS} diag", 180)
            (self.art / f"{self.name}.diag.log").write_text(out, encoding="utf-8")

    def login(self) -> None:
        """Types the password into the real SDDM greeter."""
        time.sleep(25 if KVM else 90)
        self.screenshot("login-screen")
        for ch in PASSWORD:
            self.key(ch)
        self.key("ret")
        time.sleep(20 if KVM else 90)

    def screenshot(self, label: str) -> None:
        shots = self.art / "screenshots"
        shots.mkdir(exist_ok=True)
        self.qmp.screendump(shots / f"{self.name}-{label}.ppm", shots / f"{self.name}-{label}.png", quiet_if_closed=True)

    def poweroff(self, trace: bool = False) -> bool:
        """Clean means QEMU exited by itself within the limit. It is watched longer to tell slow from hung."""
        limit, started = (120 if KVM else 600), time.time()
        try:
            command = f"{SHUTDOWN_TRACE}; systemctl poweroff" if trace else "systemctl poweroff"
            self.ser.sendall(f"\n{command}\n".encode())
            deadline = started + limit * 2.5
            while self.proc.poll() is None and time.time() < deadline:
                self.read_until(r"(?!x)x", 2)  # keep draining so the guest never blocks on its console
        except OSError:
            pass
        took = time.time() - started
        self.poweroff_note = f"exit={self.proc.poll()} after {took:.0f}s (limit {limit}s)"
        clean = self.proc.poll() == 0 and took <= limit
        if not clean and self.proc.poll() is None:
            self.screenshot("shutdown-hung")
            self.hang_report()
        self.kill()
        return clean

    def hang_report(self) -> None:
        """Where the CPUs are, plus (SysRq) the blocked tasks and a backtrace of every CPU on the serial log."""
        lines = []
        try:
            lines.append(f"query-status: {self.qmp.execute('query-status')}")
            registers = self.qmp.execute("human-monitor-command", {"command-line": "info registers -a"})
            lines.append(str(registers.get("return", registers)))
            for key in ("w", "l"):
                self.key("alt", "sysrq", key)
                self.read_until(r"(?!x)x", 10)
        except (OSError, ValueError) as exc:
            lines.append(f"monitor: {exc}")
        (self.art / f"{self.name}.hang.log").write_text("\n".join(lines), encoding="utf-8")

    def kill(self) -> None:
        """Power cord pulled: no shutdown, guest memory is gone."""
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=30)
        for closable in (self.ser, self.log, self.hostlog):
            closable.close()
        self.qmp.close()


def qimg(*args: str) -> None:
    subprocess.run(["qemu-img", *args], check=True, capture_output=True)


def overlay(base: Path, work: Path, name: str) -> Path:
    disk = work / f"{name}.qcow2"
    qimg("create", "-f", "qcow2", "-b", str(base), "-F", "qcow2", str(disk))
    return disk


def install(iso: Path, work: Path, art: Path) -> Path:
    disk = work / "installed.qcow2"
    qimg("create", "-f", "qcow2", str(disk), "40G")
    g = Guest("install", work, art, disk=disk, iso=iso, firmware="bios", bus="usb", ram=4096)
    try:
        g.wait_shell()
        rc, out = g.run("lsblk -dno NAME,TRAN | awk '$2==\"usb\"{print $1; exit}'", 60)
        target = out.strip().split()[-1] if out.strip() else ""
        record("install", "USB SSD visible to the live system", bool(target), out)
        rc, out = g.run(f"echo {PASSWORD} | install-closure-os --yes --username closure --password-stdin /dev/{target}",
                        2400 if KVM else 7200)
        record("install", "installer finishes (started from a BIOS session)", rc == 0, out[-1500:])
        if rc != 0:
            raise RuntimeError("installation failed")
        # test hook only for this throwaway image: root shell on the serial port of the installed system
        hook = (f"mount -o subvol=@ /dev/{target}3 /mnt && "
                "mkdir -p /mnt/etc/systemd/system/serial-getty@ttyS0.service.d && "
                "cp /etc/systemd/system/serial-getty@ttyS0.service.d/e2e-autologin.conf "
                "/mnt/etc/systemd/system/serial-getty@ttyS0.service.d/ && "
                "ln -sfn /usr/lib/systemd/system/serial-getty@.service "
                "/mnt/etc/systemd/system/multi-user.target.wants/serial-getty@ttyS0.service && sync && umount /mnt")
        rc, out = g.run(hook, 120)
        record("install", "test console added to the installed disk", rc == 0, out)
        g.screenshot("done")
    finally:
        g.poweroff()
    return disk


def boot(name: str, disk: Path, work: Path, art: Path, **hw: Any) -> Guest:
    g = Guest(name, work, art, disk=disk, **hw)
    g.wait_shell()
    return g


def machine_matrix(base: Path, work: Path, art: Path) -> None:
    for name, (fw, bus, gpu, cpu, nic, ram, sound) in MACHINES.items():
        try:
            g = boot(name, overlay(base, work, name), work, art, firmware=fw, bus=bus, gpu=gpu, cpu=cpu,
                     nic=nic, ram=ram, sound=sound)
            record(name, "boots from the installed disk", True)
            try:
                g.checks("health")
                g.login()
                g.screenshot("desktop")
                g.desktop_checks()
                g.screenshot("desktop-after")
                record(name, "clean shutdown", g.poweroff())
            finally:
                g.kill()
        except Exception as exc:
            record(name, "scenario", False, f"{exc}")


def recovery_entries(base: Path, work: Path, art: Path) -> None:
    for name, title, marker in (("safe-graphics", "closure-recovery>closure-safe", "nomodeset"),
                                ("old-radeon-lts", "closure-recovery>closure-radeon", "amdgpu.si_support=1")):
        g = boot(name, overlay(base, work, name), work, art, firmware="bios", bus="usb")
        try:
            # grub.cfg assigns the default in several branches; the last assignment wins
            rc, out = g.run(f"""printf 'set default="%s"\\n' '{title}' >> /boot/grub/grub.cfg && sync""", 60)
            g.poweroff()
            g = boot(name, work / f"{name}.qcow2", work, art, firmware="bios", bus="usb")
            _, cmdline = g.run("cat /proc/cmdline", 60)
            record(name, "recovery boot entry works", marker in cmdline, cmdline)
            g.login()
            g.screenshot("desktop")
            g.desktop_checks()
            g.poweroff()
        finally:
            g.kill()


def power_cuts(base: Path, work: Path, art: Path) -> None:
    disk = overlay(base, work, "powercut")
    g = boot("powercut", disk, work, art, firmware="uefi", bus="usb")
    try:
        for cycle in range(1, 4):
            g.run("echo sealed > /home/closure/sealed && sync", 60)
            g.run("(while :; do dd if=/dev/urandom of=/home/closure/churn bs=1M count=64 conv=fsync; "
                  "cp /home/closure/churn /var/log/churn; done >/dev/null 2>&1 &)", 30)
            time.sleep(5 + cycle * 3)
            g.kill()
            g = boot("powercut", disk, work, art, firmware="uefi", bus="usb")
            rc, out = g.run("cat /home/closure/sealed", 60)
            record("powercut", f"cut #{cycle}: boots again and synced data intact", "sealed" in out, out)
        g.checks("scrub", 2000)
        g.poweroff()
    finally:
        g.kill()


def faults(base: Path, work: Path, art: Path, soak_seconds: int) -> None:
    bad = work / "badsector.img"
    with bad.open("wb") as fh:
        fh.truncate(64 * 1024 * 1024)
    conf = work / "blkdebug.conf"
    conf.write_text('[inject-error]\nevent = "read_aio"\nerrno = "5"\nsector = "2048"\n')
    stick = work / "stick.img"
    with stick.open("wb") as fh:
        fh.truncate(256 * 1024 * 1024)
    extra = ["-drive", f"if=none,id=bad,format=raw,file=blkdebug:{conf}:{bad}",
             "-device", "virtio-blk-pci,drive=bad,serial=BADDISK"]
    disk = overlay(base, work, "faults")
    g = boot("faults", disk, work, art, firmware="bios", bus="usb")
    try:
        g.run(SERIAL_CONSOLE, 60)
        g.poweroff()
        g = boot("faults", disk, work, art, firmware="bios", bus="usb", extra=extra)
        _, cmdline = g.run("cat /proc/cmdline", 60)
        record("faults", "serial console attached for the shutdown trace", "console=ttyS0" in cmdline, cmdline)
        g.run("dmesg -n 1", 30)  # until the poweroff, keep kernel errors out of the test dialogue on that port
        g.login()
        g.checks("concurrency")
        g.checks(f"stress {soak_seconds}", soak_seconds + 300, "load test")
        g.checks("oom", 400)
        g.checks("diskfull", 900)
        g.checks("fuzz 90", 600)
        g.checks("network", 200)

        rc, out = g.run("dd if=/dev/disk/by-id/virtio-BADDISK of=/dev/null bs=512 skip=2048 count=8 iflag=direct", 90)
        record("faults", "bad sector is reported as an I/O error, not a hang", rc != 0 and rc != 124, out)

        for cycle in range(1, 4):
            # a fresh backend every time, and the stick is addressed by its own serial number only:
            # the system disk is a USB disk too and must never be the target
            g.qmp.execute("blockdev-add", {"driver": "raw", "node-name": f"stick{cycle}",
                                           "file": {"driver": "file", "filename": str(stick)}})
            g.qmp.execute("device_add", {"driver": "usb-storage", "id": "hot", "bus": "xhci.0",
                                         "drive": f"stick{cycle}", "serial": "CLOSUREHOT"})
            time.sleep(6)
            find = "ls /dev/disk/by-id/usb-*CLOSUREHOT* | grep -v part | head -1"
            rc, out = g.run(find, 30)
            record("faults", f"USB stick detected when plugged (#{cycle})", "CLOSUREHOT" in out, out)
            g.run(f"(d=$({find}); [ -b \"$d\" ] && dd if=/dev/zero of=\"$d\" bs=1M oflag=direct >/dev/null 2>&1 &)", 30)
            time.sleep(2)
            g.qmp.execute("device_del", {"id": "hot"})
            time.sleep(6)
            rc, out = g.run("systemctl is-active sddm && echo alive", 60)
            record("faults", f"USB stick yanked while writing (#{cycle})", "alive" in out, out)
            g.qmp.execute("blockdev-del", {"node-name": f"stick{cycle}"})

        suspend_cycles(g)
        g.screenshot("after-faults")
        clean = g.poweroff(trace=True)
        record("faults", "clean shutdown after all faults", clean, g.poweroff_note)
        if not clean:
            shutdown_journal(disk, work, art)
    finally:
        g.kill()


def suspend_cycles(g: Guest, count: int = 5, wait: Optional[int] = None) -> None:
    """Suspends to RAM several times. A cycle only passes if the real-time clock shows the machine slept."""
    g.run(PM_SAVE, 30)
    lost = []
    for cycle in range(1, count + 1):
        g.run(f"(sleep 2; a=$({RTC_SECONDS}); rtcwake -m mem -s 8 > /tmp/wake.log 2>&1; rc=$?; "
              f"b=$({RTC_SECONDS}); {PM_KEPT} && pm=kept || pm=lost; {PM_RESTORE}; "
              f"echo wake-rc=$rc slept=$((b-a)) pm=$pm >> /tmp/wake.log) &", 30)
        time.sleep(wait if wait is not None else (30 if KVM else 90))
        for _ in range(3):  # characters typed while the machine still sleeps are lost, so ask again
            _, out = g.run("tail -2 /tmp/wake.log; systemctl is-active sddm", 90)
            if re.search(r"wake-rc=\d", out):  # the shell's job notice repeats the command text
                break
            time.sleep(10 if wait is None else wait)
        m = re.search(r"wake-rc=0 slept=(\d+) pm=(kept|lost)", out)
        ok = bool(m) and int(m.group(1)) >= 5 and bool(re.search(r"(?m)^active\s*$", out))
        record("faults", f"suspend and resume #{cycle}", ok, out)
        if m and m.group(2) == "lost":
            lost.append(cycle)
        g.run("rm -f /tmp/wake.log", 30)
    record("faults", FIRMWARE_CHECK, not lost,
           f"registers lost in cycles {lost}; the harness wrote them back, as real firmware would")


def shutdown_journal(disk: Path, work: Path, art: Path) -> None:
    """Boots the same disk again and saves what the previous boot logged while shutting down."""
    g = boot("faults-after", disk, work, art, firmware="bios", bus="usb")
    try:
        _, out = g.run("journalctl --list-boots --no-pager; journalctl -b -1 -n 300 --no-pager -o short-monotonic", 180)
        (art / "faults-shutdown.diag.log").write_text(out)
    finally:
        g.kill()


def rollback(base: Path, work: Path, art: Path) -> None:
    disk = overlay(base, work, "rollback")
    g = boot("rollback", disk, work, art, firmware="uefi", bus="usb")
    try:
        g.run("snapper -c root create -t pre -c number -d 'before bad update'", 120)
        g.run("rm -f /usr/local/bin/closure-control-hub && sync", 60)
        rc, out = g.run("closure-rollback", 300)
        record("rollback", "rollback command succeeds after a broken update", rc == 0, out)
        g.run("sync", 60)
        g.poweroff()
        g = boot("rollback", disk, work, art, firmware="uefi", bus="usb")
        rc, out = g.run("test -x /usr/local/bin/closure-control-hub && echo restored", 60)
        record("rollback", "reboot brings the removed program back", "restored" in out, out)
        g.checks("health")
        g.poweroff()
    finally:
        g.kill()


def write_report(art: Path) -> int:
    failed = [r for r in report if not r["ok"] and r.get("gating", True)]
    warned = [r for r in report if not r["ok"] and not r.get("gating", True)]
    (art / "stability.json").write_text(json.dumps(report, indent=2))
    lines = ["# Closure OS stability and portability report", "",
             f"{len(report) - len(failed) - len(warned)} passed, {len(failed)} failed, "
             f"{len(warned)} observed only. KVM: {KVM}", "",
             "| Scenario | Check | Result | Detail |", "|---|---|---|---|"]
    for r in report:
        detail = "" if r["ok"] else " ".join(r["detail"].split())[:300].replace("|", "/")
        label = "PASS" if r["ok"] else ("FAIL" if r.get("gating", True) else "WARN")
        lines.append(f"| {r['scenario']} | {r['name']} | {label} | {detail} |")
    (art / "stability.md").write_text("\n".join(lines) + "\n")
    print(f"=== {len(report) - len(failed) - len(warned)} passed, {len(failed)} failed, "
          f"{len(warned)} observed only ===")
    return 1 if failed or not report else 0


def self_test(work: Path, art: Path) -> int:
    disk = work / "blank.qcow2"
    qimg("create", "-f", "qcow2", str(disk), "1G")
    for name, (fw, bus, gpu, cpu, nic, ram, sound) in MACHINES.items():
        try:
            g = Guest(name, work, art, disk=disk, firmware=fw, bus=bus, gpu=gpu, cpu=cpu, nic=nic,
                      ram=512, sound=sound, paused=True)
            g.kill()
            record(name, "QEMU accepts this machine", True)
        except Exception as exc:
            record(name, "QEMU accepts this machine", False, str(exc))
    return write_report(art)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--iso")
    ap.add_argument("--artifacts-dir", default="stability-artifacts")
    ap.add_argument("--soak-seconds", type=int, default=300)
    ap.add_argument("--work-dir", help="scratch space for disk images (needs about 40 GB)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    art = Path(args.artifacts_dir).resolve()
    art.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.work_dir) as tmp:
        work = Path(tmp)
        if args.self_test:
            return self_test(work, art)
        if not args.iso:
            ap.error("--iso is required")
        try:
            base = install(Path(args.iso).resolve(), work, art)
        except Exception as exc:
            record("install", "installation", False, f"{exc}\n{traceback.format_exc()}")
            return write_report(art)
        for stage in (machine_matrix, recovery_entries, power_cuts, rollback):
            try:
                stage(base, work, art)
            except Exception as exc:
                record(stage.__name__, "scenario", False, f"{exc}")
            write_report(art)
        try:
            faults(base, work, art, args.soak_seconds)
        except Exception as exc:
            record("faults", "scenario", False, f"{exc}")
        return write_report(art)


if __name__ == "__main__":
    sys.exit(main())
