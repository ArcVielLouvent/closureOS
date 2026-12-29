#!/usr/bin/env python3
"""Boots the live USB menu (archiso/grub/grub.cfg) under UEFI in QEMU and drives it.

    python3 tests/boot/grub_live_vm_test.py OUT_DIR [--kernel /boot/vmlinuz-...]

The menu goes on a small ISO the way build/build-iso.sh assembles it, next to the two disks of
grub_vm_test.py (an installed Closure OS and a Windows ESP). Also needs grub-mkrescue and xorriso.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

from grub_vm_test import ROOT, VM, build, sh


def live_iso(work: Path, kernel: Path) -> Path:
    tree = work / "iso"
    boot = tree / "arch/boot/x86_64"
    boot.mkdir(parents=True)
    shutil.copy(kernel, boot / "vmlinuz-linux-zen")
    shutil.copy(work / "initramfs.img", boot / "initramfs-linux-zen.img")
    shutil.copytree(ROOT / "themes/grub-closure", tree / "boot/grub/themes/closure")
    env = dict(os.environ, CLOSURE_ROOT_UUID="live", CLOSURE_FS="iso9660", CLOSURE_BOOTDIR="/boot",
               CLOSURE_ROOTFLAGS="")
    extra = "".join(sh("bash", str(ROOT / "src/boot/grub-menu.sh"), part, env=env) for part in ("systems", "power"))
    cfg = (ROOT / "archiso/grub/grub.cfg").read_text(encoding="utf-8")
    cfg = cfg.replace("# @closure-systems@\n", extra).replace("%INSTALL_DIR%", "arch").replace("%ARCHISO_UUID%", "x")
    cfg = cfg.replace("set gfxmode=1366x768,1280x720,auto", "set gfxmode=1280x720,auto")
    (tree / "boot/grub/grub.cfg").write_text(cfg, encoding="utf-8")
    iso = work / "live.iso"
    sh("grub-mkrescue", "-o", str(iso), str(tree))
    return iso


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--kernel", type=Path, default=None)
    opts = parser.parse_args()
    kernel = opts.kernel or sorted(Path("/boot").glob("vmlinuz-*"))[-1]
    out = opts.out.resolve()
    work = out / "work"
    work.mkdir(parents=True, exist_ok=False)
    disk, windisk, _esp = build(work, kernel)
    iso = live_iso(work, kernel)
    cd = ("-drive", f"if=none,id=cd,format=raw,readonly=on,media=cdrom,file={iso}",
          "-device", "ide-cd,drive=cd,bus=ide.3,bootindex=0")
    wait = float(os.environ.get("GRUB_VM_BOOT_WAIT", "25"))
    results = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append(ok)
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)

    vm = VM(work, disk, windisk, "live", extra=cd)
    try:
        time.sleep(wait)
        vm.shot(out / "live-menu.png")
        time.sleep(15)
        check("the live menu still waits after 40 s", "CLOSURE-TEST" not in vm.log.read_text(errors="replace"))
        vm.key("down", "down", "down", "down", "down")  # past the four live entries and Windows
        vm.shot(out / "live-selection.png")
        vm.key("ret")
        time.sleep(8)
        vm.shot(out / "live-to-installed.png")
        vm.key("ret")
        log = vm.wait_serial("CLOSURE-TEST-END", 150)
        check("the installed Closure OS can be started from the live menu",
              "CLOSURE-TEST-END" in log and "rootflags=subvol=@" in log, log[-400:])
    finally:
        vm.close()
    vm = VM(work, disk, windisk, "live-windows", extra=cd)
    try:
        time.sleep(wait)
        vm.key("down", "down", "down", "down", "ret")
        log = vm.wait_serial("WINDOWS-BOOT-MANAGER-STARTED", 90)
        check("Windows is detected by the live menu", "WINDOWS-BOOT-MANAGER-STARTED" in log, log[-400:])
    finally:
        vm.close()
    vm = VM(work, disk, windisk, "live-auto", extra=cd + ("-smbios", "type=1,product=closure-autoboot"))
    try:
        log = vm.wait_serial("CLOSURE-TEST-END", wait + 120)
        check("only the automated-test machine boots by itself",
              "CLOSURE-TEST-END" in log and "archisobasedir=arch" in log, log[-400:])
    finally:
        vm.close()
    print(f"{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
