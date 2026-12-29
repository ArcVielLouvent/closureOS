#!/usr/bin/env python3
"""Boots the real boot menu (src/boot/grub-menu.sh) under UEFI firmware in QEMU and drives it.

    python3 tests/boot/grub_vm_test.py OUT_DIR [--kernel /boot/vmlinuz-...]

Disk 1 is laid out like an installed Closure OS (ESP + btrfs with /@/boot); disk 2 carries an ESP with a
stand-in for the Windows boot manager. The test waits far longer than the old countdown, checks that the
menu is still there, then chooses entries with the keyboard and reads what actually started.
Needs qemu, OVMF, grub-mkstandalone, mtools, btrfs-progs, gdisk, busybox-static. No root required.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROOT_UUID = "c105e000-0000-4000-8000-00000000c105"
ESP_UUID = "C105-EF10"
CODE = "/usr/share/OVMF/OVMF_CODE_4M.fd"
VARS = "/usr/share/OVMF/OVMF_VARS_4M.fd"


def sh(*argv: str, **kw) -> str:
    return subprocess.run(argv, check=True, capture_output=True, text=True, **kw).stdout


def standalone(out: Path, config: str, work: Path) -> None:
    cfg = work / f"{out.stem}.cfg"
    cfg.write_text(config, encoding="utf-8")
    sh("grub-mkstandalone", "-O", "x86_64-efi", "-o", str(out), f"boot/grub/grub.cfg={cfg}")


def initramfs(work: Path) -> Path:
    """A tiny userspace that reports how it was started, then stays on screen."""
    tree = work / "initramfs"
    (tree / "bin").mkdir(parents=True)
    shutil.copy(shutil.which("busybox") or "/usr/bin/busybox", tree / "bin" / "busybox")
    init = tree / "init"
    init.write_text("#!/bin/busybox sh\n/bin/busybox mkdir -p /proc\n/bin/busybox mount -t proc proc /proc\n"
                    "/bin/busybox mkdir -p /dev\n/bin/busybox mount -t devtmpfs dev /dev\n"
                    "echo; echo CLOSURE-TEST-USERSPACE\necho \"CMDLINE: $(/bin/busybox cat /proc/cmdline)\"\n"
                    "{ echo \"CMDLINE: $(/bin/busybox cat /proc/cmdline)\"; echo CLOSURE-TEST-END; } > /dev/ttyS0\nwhile true; do /bin/busybox sleep 60; done\n")
    init.chmod(0o755)
    image = work / "initramfs.img"
    listing = "\n".join([".", "bin", "bin/busybox", "init"]) + "\n"
    with image.open("wb") as fh:
        subprocess.run(["cpio", "-o", "-H", "newc"], input=listing.encode(), cwd=tree, stdout=fh, check=True,
                       stderr=subprocess.DEVNULL)
    return image


def menu_config(work: Path, version: str) -> str:
    env = dict(os.environ, CLOSURE_ROOT_UUID=ROOT_UUID, CLOSURE_ESP_UUID=ESP_UUID, CLOSURE_BOOTDIR="/@/boot",
               CLOSURE_ROOTFLAGS="rootflags=subvol=@", CLOSURE_FS="btrfs", CLOSURE_BOOT_ROOT=str(work / "root/@/boot"),
               GRUB_CMDLINE_LINUX="rootdelay=30 console=ttyS0,115200 console=tty0",
               GRUB_CMDLINE_LINUX_DEFAULT="quiet splash", CLOSURE_VERSION_FILE=str(work / "VERSION"))
    (work / "VERSION").write_text(version + "\n")
    # 1280 wide: the emulated card cannot show 1366 (its stride must divide by 8)
    parts = ["set gfxmode=1280x720,auto\n"]
    for section in ("theme", "closure", "systems", "power"):
        parts.append(sh("bash", str(ROOT / "src/boot/grub-menu.sh"), section, env=env))
    return "".join(parts)


def esp_image(work: Path, name: str, files: dict, serial: str) -> Path:
    image = work / name
    with image.open("wb") as fh:
        fh.truncate(100 * 1024 * 1024)
    sh("mkfs.vfat", "-F", "32", "-i", serial.replace("-", ""), str(image))
    made: set = set()
    for target, source in files.items():
        parent = ""
        for part in Path(target).parent.parts:
            parent += "/" + part
            if parent not in made:
                sh("mmd", "-i", str(image), "::" + parent)
                made.add(parent)
        sh("mcopy", "-i", str(image), str(source), "::/" + target)
    return image


def gpt_disk(path: Path, parts: list) -> None:
    """parts: (type code, image file). Partitions are laid out back to back from 1 MiB."""
    sizes = [(p.stat().st_size + (1 << 20) - 1) >> 20 for _t, p in parts]
    with path.open("wb") as fh:
        fh.truncate((sum(sizes) + 8) << 20)
    args, start = ["sgdisk", "-Z", "-o"], 1
    for i, ((code, _p), size) in enumerate(zip(parts, sizes), 1):
        args += ["-n", f"{i}:{start * 2048}:{(start + size) * 2048 - 1}", "-t", f"{i}:{code}"]
        start += size
    sh(*args, str(path))
    start = 1
    for (_code, image), size in zip(parts, sizes):
        sh("dd", f"if={image}", f"of={path}", "bs=1M", f"seek={start}", "conv=notrunc", "status=none")
        start += size


def build(work: Path, kernel: Path) -> tuple:
    boot = work / "root/@/boot"
    boot.mkdir(parents=True)
    shutil.copy(kernel, boot / "vmlinuz-linux-zen")
    shutil.copy(kernel, boot / "vmlinuz-linux-lts")
    initrd = initramfs(work)
    for name in ("initramfs-linux-zen.img", "initramfs-linux-zen-fallback.img", "initramfs-linux-lts.img"):
        shutil.copy(initrd, boot / name)
    shutil.copytree(ROOT / "themes/grub-closure", boot / "grub/themes/closure")
    shutil.copytree("/usr/lib/grub/x86_64-efi", boot / "grub/x86_64-efi")  # as grub-install leaves it
    (boot / "grub/grub.cfg").write_text(menu_config(work, "1.1.0"), encoding="utf-8")

    rootfs = work / "root.img"
    with rootfs.open("wb") as fh:
        fh.truncate(512 * 1024 * 1024)
    sh("mkfs.btrfs", "-f", "-U", ROOT_UUID, "-L", "CLOSURE_ROOT", "--rootdir", str(work / "root"), str(rootfs))

    grubx = work / "closure.efi"
    standalone(grubx, f"insmod part_gpt\ninsmod btrfs\nsearch --no-floppy --fs-uuid --set=root {ROOT_UUID}\n"
                      "set prefix=($root)/@/boot/grub\nconfigfile ($root)/@/boot/grub/grub.cfg\n", work)
    env_file = work / "grubenv"
    sh("grub-editenv", str(env_file), "create")
    esp = esp_image(work, "esp.img", {"EFI/BOOT/BOOTX64.EFI": grubx, "EFI/closure/grubenv": env_file}, ESP_UUID)

    windows = work / "windows.efi"
    standalone(windows, "set timeout=-1\nclear\necho WINDOWS-BOOT-MANAGER-STARTED\n"
                        "insmod serial\nserial --unit=0\nterminal_output --append serial\n"
                        "echo WINDOWS-BOOT-MANAGER-STARTED\nsleep 600\n", work)
    win_esp = esp_image(work, "winesp.img", {"EFI/Microsoft/Boot/bootmgfw.efi": windows}, "ABCD-1234")

    disk, windisk = work / "closure.raw", work / "windows.raw"
    gpt_disk(disk, [("ef00", esp), ("8300", rootfs)])
    gpt_disk(windisk, [("ef00", win_esp)])
    return disk, windisk, esp


class VM:
    def __init__(self, work: Path, disk: Path, windisk: Path, tag: str, extra: tuple = ()) -> None:
        shutil.copy(VARS, work / f"vars-{tag}.fd")
        self.qmp_path, self.log = work / f"qmp-{tag}.sock", work / f"serial-{tag}.log"
        accel = ["-enable-kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-cpu", "max"]
        self.proc = subprocess.Popen(
            ["qemu-system-x86_64", "-machine", "q35", "-m", "1024", *accel, "-display", "none", "-vga", "std",
             "-drive", f"if=pflash,format=raw,readonly=on,file={CODE}",
             "-drive", f"if=pflash,format=raw,file={work / f'vars-{tag}.fd'}",
             "-device", "qemu-xhci", "-drive", f"if=none,id=usb,format=raw,file={disk}",
             "-device", "usb-storage,drive=usb,bootindex=1",
             "-drive", f"if=none,id=win,format=raw,file={windisk}", "-device", "ide-hd,drive=win,bootindex=2",  # an internal disk is a boot option too
             "-serial", f"file:{self.log}", "-qmp", f"unix:{self.qmp_path},server,nowait", "-net", "none", *extra],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for _ in range(100):
            if self.qmp_path.exists():
                break
            time.sleep(0.1)
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(str(self.qmp_path))
        self.reader = self.sock.makefile("r")
        self.reader.readline()
        self.command("qmp_capabilities")

    def command(self, name: str, **args) -> dict:
        self.sock.sendall((json.dumps({"execute": name, "arguments": args}) + "\n").encode())
        while True:
            reply = json.loads(self.reader.readline())
            if "return" in reply or "error" in reply:
                return reply

    def key(self, *names: str) -> None:
        for name in names:
            self.command("send-key", keys=[{"type": "qcode", "data": name}])
            time.sleep(1.5)  # emulated graphics redraw slowly; faster keys get swallowed

    def shot(self, path: Path) -> None:
        self.command("screendump", filename=str(path.with_suffix(".ppm")))
        time.sleep(0.5)
        from PIL import Image

        Image.open(path.with_suffix(".ppm")).save(path)
        path.with_suffix(".ppm").unlink()

    def wait_serial(self, marker: str, timeout: float) -> str:
        end = time.time() + timeout
        while time.time() < end:
            text = self.log.read_text(errors="replace") if self.log.exists() else ""
            if marker in text:
                return text
            time.sleep(1)
        return self.log.read_text(errors="replace") if self.log.exists() else ""

    def close(self) -> None:
        self.proc.kill()
        self.proc.wait()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--kernel", type=Path, default=None)
    opts = parser.parse_args()
    kernel = opts.kernel or sorted(Path("/boot").glob("vmlinuz-*"))[-1]
    out = opts.out.resolve()
    work = out / "work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    disk, windisk, esp = build(work, kernel)
    results = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append(ok)
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)

    boot_wait = float(os.environ.get("GRUB_VM_BOOT_WAIT", "25"))

    def saved(key: str) -> str:
        sh("dd", f"if={disk}", f"of={work / 'esp-now.img'}", "bs=1M", "skip=1", "count=100", "status=none")
        sh("mcopy", "-n", "-o", "-i", str(work / "esp-now.img"), "::/EFI/closure/grubenv", str(work / "env-now"))
        for line in sh("grub-editenv", str(work / "env-now"), "list").splitlines():
            if line.startswith(key + "="):
                return line.split("=", 1)[1]
        return ""

    themes = []
    # 1: the menu waits, then the default entry starts Closure OS
    vm = VM(work, disk, windisk, "menu")
    try:
        time.sleep(boot_wait)
        vm.shot(out / "menu-1.png")
        themes.append(saved("closure_theme"))
        time.sleep(15)
        log = vm.log.read_text(errors="replace")
        from PIL import Image

        colours = len(Image.open(out / "menu-1.png").convert("RGB").getcolors(1 << 24))
        check("the themed menu is drawn (artwork on screen, not the plain text box)",
              themes[-1] != "" and "grub>" not in log and colours > 2000, f"{colours} colours")
        check("menu still waits after 40 s (no auto-select)", "CLOSURE-TEST" not in log and "grub>" not in log)
        vm.key("down")
        vm.shot(out / "menu-selection.png")
        vm.key("up", "ret")
        log = vm.wait_serial("CLOSURE-TEST-END", 120)
        check("Closure OS entry starts the kernel from the btrfs /@/boot",
              "CLOSURE-TEST-END" in log and "rootflags=subvol=@" in log, log[-400:])
    finally:
        vm.close()
    # 2..3: the theme changes on every boot
    for i in (2, 3, 4):
        vm = VM(work, disk, windisk, f"theme{i}")
        try:
            time.sleep(boot_wait)
            vm.shot(out / f"menu-{i}.png")
            themes.append(saved("closure_theme"))
        finally:
            vm.close()
    check("theme is remembered and never repeats twice in a row",
          all(t in ("amiya", "ember", "veil") for t in themes) and all(a != b for a, b in zip(themes, themes[1:])),
          str(themes))
    # 4: Windows is detected on the other disk and started
    vm = VM(work, disk, windisk, "windows")
    try:
        time.sleep(boot_wait)
        vm.key("down", "down", "ret")
        log = vm.wait_serial("WINDOWS-BOOT-MANAGER-STARTED", 90)
        time.sleep(3)
        vm.shot(out / "windows.png")
        check("Windows Boot Manager is detected on the other disk and chain-loaded",
              "WINDOWS-BOOT-MANAGER-STARTED" in log, log[-400:])
        check("the chosen entry is recorded on the ESP", saved("closure_last") == "windows", saved("closure_last"))
    finally:
        vm.close()
    # 5: recovery submenu, safe graphics
    vm = VM(work, disk, windisk, "recovery")
    try:
        time.sleep(boot_wait)
        vm.key("down", "ret")
        time.sleep(3)
        vm.key("down")
        time.sleep(3)
        vm.shot(out / "recovery-menu.png")
        vm.key("ret")
        log = vm.wait_serial("CLOSURE-TEST-END", 120)
        time.sleep(2)
        vm.shot(out / "safe-graphics.png")
        check("safe graphics entry boots with nomodeset", "CLOSURE-TEST-END" in log and "nomodeset" in log,
              log[-400:])
        check("a recovery entry is recorded too (exported into the submenu)",
              saved("closure_last") == "closure-safe", saved("closure_last"))
    finally:
        vm.close()
    print(f"{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
