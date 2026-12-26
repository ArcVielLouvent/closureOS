#!/usr/bin/env python3
"""
Closure OS — GPU capability probe.

The same SSD has to boot on many PCs, so nothing here is baked in at install time:
every Windows launch asks what the GPU in *this* machine can do and picks
DXVK (Vulkan) or WineD3D (OpenGL) accordingly.

    closure-gpu            human readable report
    closure-gpu --json     the same as JSON

CLOSURE_GPU_MODE=dxvk|wined3d overrides the automatic choice.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PCI_VENDORS = {"0x1002": "AMD", "0x8086": "Intel", "0x10de": "NVIDIA", "0x1af4": "virtio",
               "0x1234": "QEMU", "0x15ad": "VMware", "0x80ee": "VirtualBox", "0x1b36": "QXL"}
FIRMWARE_FAIL_RE = re.compile(
    r"(?:Direct firmware load for (\S+) failed|failed to load (?:firmware )?['\"]?([\w./-]+\.(?:bin|fw|ucode))|"
    r"firmware: failed to load (\S+))", re.IGNORECASE)
DXVK_DLL_DIRS = ("files/lib/wine/dxvk/x86_64-windows", "files/lib64/wine/dxvk",
                 "files/lib/wine/x86_64-windows", "lib/wine/dxvk/x86_64-windows")


def list_gpus(sys_root: Path = Path("/sys")) -> List[Dict[str, str]]:
    gpus = []
    for card in sorted((sys_root / "class/drm").glob("card[0-9]*")):
        if "-" in card.name:  # connectors such as card0-HDMI-A-1
            continue
        dev = card / "device"
        vendor = _read(dev / "vendor")
        driver = os.path.basename(os.path.realpath(dev / "driver")) if (dev / "driver").exists() else ""
        gpus.append({"card": card.name, "vendor": PCI_VENDORS.get(vendor, vendor or "platform"),
                     "device": _read(dev / "device"), "driver": driver or "none"})
    return gpus


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def parse_vulkaninfo(text: str) -> List[Dict[str, Any]]:
    """Parses `vulkaninfo --summary`; software devices are marked, not dropped."""
    devices: List[Dict[str, Any]] = []
    current: Optional[Dict[str, str]] = None
    for line in text.splitlines():
        if re.match(r"^GPU\d+:", line):
            current = {}
            devices.append(current)
            continue
        m = re.match(r"^\s+(\w+)\s*=\s*(.*?)\s*$", line)
        if m and current is not None:
            current[m.group(1)] = m.group(2)
    out = []
    for d in devices:
        ver = re.match(r"(\d+)\.(\d+)", d.get("apiVersion", ""))
        if not ver:
            continue
        out.append({"name": d.get("deviceName", "unknown"), "api": (int(ver.group(1)), int(ver.group(2))),
                    "driver": d.get("driverName", ""), "software": "CPU" in d.get("deviceType", "")})
    return out


def vulkan_devices() -> List[Dict[str, Any]]:
    try:
        res = subprocess.run(["vulkaninfo", "--summary"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_vulkaninfo(res.stdout)


def dxvk_baseline(runtime_dir: Optional[Path]) -> Tuple[int, int]:
    """DXVK 3.x needs Vulkan 1.4, 2.x needs 1.3. Only 3.x knows descriptor heaps, so the
    extension name inside d3d11.dll tells them apart without trusting a version file."""
    if runtime_dir:
        for sub in DXVK_DLL_DIRS:
            dll = runtime_dir / sub / "d3d11.dll"
            try:
                if dll.is_file():
                    return (1, 4) if b"VK_EXT_descriptor_heap" in dll.read_bytes() else (1, 3)
            except OSError:
                continue
    return (1, 3)


def choose_renderer(devices: List[Dict[str, Any]], baseline: Tuple[int, int],
                    override: str = "") -> Tuple[str, str]:
    """Returns ("dxvk" | "wined3d", reason)."""
    if override in ("dxvk", "wined3d"):
        return override, "forced by CLOSURE_GPU_MODE"
    hardware = [d for d in devices if not d["software"]]
    if not hardware:
        return "wined3d", "no hardware Vulkan device; using OpenGL"
    best = max(hardware, key=lambda d: d["api"])
    if best["api"] >= baseline:
        return "dxvk", f"{best['name']} supports Vulkan {best['api'][0]}.{best['api'][1]}"
    # DXVK 3 keeps GCN 1.0/1.1 working although RADV reports 1.3 for them
    if best["driver"] == "radv" and best["api"] >= (1, 3):
        return "dxvk", f"{best['name']}: RADV exception for early GCN"
    return "wined3d", (f"{best['name']} only offers Vulkan {best['api'][0]}.{best['api'][1]}, "
                       f"DXVK here needs {baseline[0]}.{baseline[1]}; using OpenGL")


def firmware_failures(kernel_log: str) -> List[str]:
    seen: List[str] = []
    for m in FIRMWARE_FAIL_RE.finditer(kernel_log):
        name = next(g for g in m.groups() if g)
        if name not in seen:
            seen.append(name)
    return seen


def kernel_log() -> str:
    try:
        return subprocess.run(["journalctl", "-k", "-b", "--no-pager", "-o", "cat"],
                              capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def report(runtime_dir: Optional[Path] = None) -> Dict[str, Any]:
    devices = vulkan_devices()
    renderer, reason = choose_renderer(devices, dxvk_baseline(runtime_dir),
                                       os.environ.get("CLOSURE_GPU_MODE", ""))
    gpus = list_gpus()
    return {
        "gpus": gpus,
        "vulkan": [{**d, "api": "%d.%d" % d["api"]} for d in devices],
        "renderer": renderer,
        "reason": reason,
        "missing_firmware": firmware_failures(kernel_log()),
        # GCN 1.0/1.1 on a pre-6.19 kernel still binds "radeon", which has no Vulkan
        "legacy_radeon": any(g["driver"] == "radeon" for g in gpus),
    }


def main() -> int:
    active = Path("/var/lib/closure-os/proton/active")
    data = report(active if active.exists() else None)
    if "--json" in sys.argv[1:]:
        print(json.dumps(data, indent=2))
        return 0
    for g in data["gpus"] or [{"vendor": "none", "driver": "none", "card": "-"}]:
        print(f"GPU        {g['card']}: {g['vendor']} (driver {g['driver']})")
    for d in data["vulkan"]:
        print(f"Vulkan     {d['name']}  {d['api']}{'  [software]' if d['software'] else ''}")
    print(f"Windows 3D {data['renderer'].upper()} - {data['reason']}")
    if data["missing_firmware"]:
        print("Firmware   missing: " + ", ".join(data["missing_firmware"]))
    else:
        print("Firmware   no load failures since boot")
    if data["legacy_radeon"]:
        print("Hint       choose 'Closure OS (old Radeon Vulkan)' in the boot menu for Vulkan support")
    return 0


if __name__ == "__main__":
    sys.exit(main())
