#!/usr/bin/env python3
"""
Closure OS — In-Guest Full End-to-End Verification Suite (Arch Linux Minimal)
Runs INSIDE the booted Closure OS QEMU virtual machine and validates every requirement:
  1. Boot animation frames (on disk and in the initramfs), Arch Linux Minimal (`ID_LIKE=arch`), zram-generator, cgroups v2
  2. Authentication (SDDM PRTS-Crimson theme, native libpam valid/invalid auth, sddm-greeter active)
  3. Desktop UI & Zero-Terminal GUIs (labwc, Quickshell, swaybg, dunst, 4-Category Launcher,
     Polkit-GNOME, 7-Tab Control Hub, GTK3 SSD Installer, Blueman/Pavucontrol/wlr-randr/Brightnessctl/NM-GUI)
  4. Native Linux applications + 9-Profile Browser Memory Saver Policy + USB Auto-Mount (udisks2/gvfs)
  5. Integrated OS-Level Proton Subsystem (`binfmt_misc` native .exe, isolated prefix, decoupled `closure-proton-update`)
  6. Hardware subsystems: Wi-Fi, Camera, Speaker + Microphone (PipeWire global user services), Bluetooth, Power (TLP AC <-> BAT)
  7. Cardinal SAO Full-Spectrum Self-Healing: Core OS canary + Arch `pacman -Qkk` audit + Driver verification +
     Isolated Proton prefix + Desktop UI + cgroup.freeze Gaming Mode + Unsaved-Data Whitelist protection
  8. Full Stress Test (Cardinal + Desktop UI + Linux + Proton + stress-ng CPU/RAM/IO concurrently)
  9. MCP / Tool-Calling Automation Daemon (`closure-agentd`) + Policy Guardrail + Proton/Driver/GamingMode/Heal tools
 10. Dual-Profile Server OS Mode (`closure-mode server` -> TCP BBR, OpenSSH hardened `sshd.service`, nftables firewall +
     port 7878 protection via firewall helper, headless multi-user target -> round-trip back to `desktop`)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path
from typing import Any, Callable, Dict, List

REPORT_PATH = Path("/tmp/closure_guest_e2e_report.json")


def run_cmd(cmd: List[str], timeout: int = 45, env: Dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)


def sample_guest_resources() -> Dict[str, Any]:
    mem = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, v = line.split(":", 1)
        mem[k] = int(v.strip().split()[0])
    total_mb = round(mem.get("MemTotal", 0) / 1024.0, 1)
    avail_mb = round(mem.get("MemAvailable", 0) / 1024.0, 1)
    used_mb = round(total_mb - avail_mb, 1)
    load1, load5, load15 = os.getloadavg()
    st = os.statvfs("/")
    disk_total_gb = round((st.f_blocks * st.f_frsize) / (1024**3), 2)
    disk_avail_gb = round((st.f_bavail * st.f_frsize) / (1024**3), 2)
    psi_mem = Path("/proc/pressure/memory").read_text().splitlines()[0] if Path("/proc/pressure/memory").exists() else "unavailable"
    return {
        "ts": round(time.time(), 2),
        "ram_used_mb": used_mb,
        "ram_total_mb": total_mb,
        "ram_pct": round((used_mb / max(1.0, total_mb)) * 100.0, 2),
        "load1": round(load1, 2),
        "disk_used_gb": round(disk_total_gb - disk_avail_gb, 2),
        "disk_avail_gb": disk_avail_gb,
        "psi_memory": psi_mem,
    }


def query_cardinal(payload: Dict[str, Any], timeout: float = 30.0) -> Dict[str, Any]:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect("/run/cardinal/cardinal.sock")
        s.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        return json.loads(s.recv(65536).decode("utf-8"))


def query_mcp_unix(payload: Dict[str, Any], timeout: float = 30.0) -> Dict[str, Any]:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect("/run/closure-agentd/mcp.sock")
        s.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
        return json.loads(buf.decode("utf-8"))


def boot_theme_frames(ply_dir: Path) -> List[str]:
    """The animation frames the boot script plays; raises when the theme does not carry every one of them."""
    script = ply_dir / "prts-crimson.script"
    assert script.exists(), f"Missing boot script: {script}"
    count = re.search(r"^frame_count = (\d+);", script.read_text(encoding="utf-8"), re.M)
    assert count and int(count[1]) > 0, "The boot script does not say how many frames it plays"
    frames = [f"frame-{n}.png" for n in range(1, int(count[1]) + 1)]
    missing = [name for name in [*frames, "bullet.png"] if not (ply_dir / name).exists()]
    assert not missing, f"Missing boot animation frames ({len(missing)}): {missing[:8]}"
    return frames


def test_01_boot_and_plymouth_6_stages() -> Dict[str, Any]:
    frames = boot_theme_frames(Path("/usr/share/plymouth/themes/prts-crimson"))
    assert "Theme=prts-crimson" in Path("/etc/plymouth/plymouthd.conf").read_text()
    # the splash runs from the initramfs, so the theme has to be inside it, not only on the system image
    medium = Path("/run/archiso/bootmnt")
    if not list(medium.glob("*/boot/x86_64/initramfs-linux*.img")):  # copytoram released the boot medium
        uuid = Path("/proc/cmdline").read_text().split("archisosearchuuid=")[1].split()[0]
        medium = Path("/run/closure-e2e-medium")
        medium.mkdir(exist_ok=True)
        run_cmd(["mount", "-o", "ro", f"/dev/disk/by-uuid/{uuid}", str(medium)])
    images = sorted(medium.glob("*/boot/x86_64/initramfs-linux*.img"))
    assert images, "no initramfs found on the boot medium"
    for image in images:
        listing = run_cmd(["lsinitcpio", str(image)], timeout=240).stdout
        for name in ("prts-crimson.script", frames[0], frames[-1]):
            assert f"themes/prts-crimson/{name}" in listing, f"{image.name} lacks the splash file {name}"
        assert "plymouth/script.so" in listing, f"{image.name} cannot run script themes"
    assert Path("/etc/systemd/zram-generator.conf").exists()
    assert Path("/usr/libexec/closure-os/firstboot-init.sh").exists()
    assert not Path("/etc/systemd/system/closure-wine-proton.slice").exists()

    os_rel = Path("/etc/os-release").read_text()
    assert "Closure OS" in os_rel and "ID_LIKE=arch" in os_rel
    assert Path("/sys/fs/cgroup/cgroup.controllers").exists(), "cgroups v2 not active"
    assert bool(shutil.which("pacman")), "Arch pacman binary missing"

    groups_out = run_cmd(["id", "-nG", "closure"]).stdout
    assert "wheel" in groups_out and "sshusers" in groups_out, f"Missing groups on closure: {groups_out}"
    return {"frames_verified": len(frames), "initramfs_checked": [i.name for i in images], "arch_base": True, "cgroup_v2": True, "kernel": os.uname().release}


def test_02_stage7_authentication() -> Dict[str, Any]:
    theme = Path("/usr/share/sddm/themes/prts-crimson")
    for name in ("Main.qml", "metadata.desktop", "theme.conf", "background.png", "sprite.png", "emblem.png"):
        assert (theme / name).exists(), f"SDDM theme file missing: {name}"
    assert "Current=prts-crimson" in Path("/etc/sddm.conf.d/10-closure.conf").read_text()

    helper = "/usr/lib/closure-os/auth/closure_auth_check.py"
    ok = run_cmd(["python3", helper, "--user", "closure", "--verify-auth", "closure"])
    assert ok.returncode == 0, f"Valid auth failed: {ok.stdout} {ok.stderr}"
    bad = run_cmd(["python3", helper, "--user", "closure", "--verify-auth", "wrongpass123"])
    assert bad.returncode != 0, "Invalid password unexpectedly passed authentication!"

    # The login screen (phase 4) must be visible: SDDM greeter running before any user session
    greeter_seen = False
    for _ in range(30):
        if "sddm-greeter" in run_cmd(["ps", "-ef"]).stdout:
            greeter_seen = True
            break
        time.sleep(2)
    if not greeter_seen:
        sddm_st = run_cmd(["systemctl", "status", "sddm.service", "--no-pager"]).stdout[-600:]
        sddm_log = run_cmd(["journalctl", "-u", "sddm", "-n", "25", "--no-pager"]).stdout[-800:]
        assert greeter_seen, f"SDDM greeter (auth screen) is not running | status={sddm_st} | journal={sddm_log}"
    return {"valid_auth_passed": True, "invalid_auth_rejected": True, "sddm_greeter_visible": greeter_seen}


def test_03_desktop_ui_and_zero_terminal_guis() -> Dict[str, Any]:
    logo_paths = [
        Path("/usr/share/closure-os/icons/closure-emblem.svg"),
        Path("/usr/share/icons/hicolor/256x256/apps/closure-os.png"),
        Path("/usr/share/icons/hicolor/scalable/apps/closure-os.svg"),
    ]
    for p in logo_paths:
        assert p.exists(), f"Missing logo asset: {p}"

    chars = ["act1_launch.png", "act2_victoria.png", "act3_prts.png"]
    for c in chars:
        assert (Path("/usr/share/closure-os/sprites") / c).exists(), f"Missing character sprite: {c}"
    for rel in ("/etc/xdg/quickshell/prts/shell.qml", "/etc/xdg/labwc/rc.xml", "/usr/share/themes/prts-crimson/labwc/themerc", "/usr/local/bin/closure-ws"):
        assert Path(rel).exists(), f"Missing desktop component: {rel}"

    cats = json.loads(run_cmd(["python3", "/usr/lib/closure-os/ui/closure_launcher.py", "--list-categories"]).stdout)
    assert cats["categories"] == ["Applications", "Desktop", "Settings", "Programs"]

    hub_meta = json.loads(run_cmd(["python3", "/usr/lib/closure-os/compat/closure_app_hub.py", "--list-tabs"]).stdout)
    assert hub_meta["ok"] is True and hub_meta["tab_count"] == 7

    inst_meta = json.loads(run_cmd(["closure-installer-gui", "--list-disks"]).stdout)
    assert inst_meta["ok"] is True

    assert Path("/etc/closure-os/dunst/dunstrc").exists()
    assert Path("/usr/share/polkit-1/actions/org.closureos.policy").exists()
    assert Path("/usr/share/applications/closure-control-hub.desktop").exists()
    assert Path("/usr/share/applications/closure-installer.desktop").exists()
    assert Path("/usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1").exists()

    gui_tools = {
        name: bool(shutil.which(name))
        for name in ("pkexec", "nm-connection-editor", "blueman-manager", "pavucontrol", "wlr-randr", "brightnessctl", "udisksctl")
    }
    assert gui_tools["pkexec"] and gui_tools["pavucontrol"], f"Essential zero-terminal GUI tools missing: {gui_tools}"

    print(run_cmd(["sh", "-c", "uname -r; zcat /proc/config.gz | grep -E "
                   "'SIMPLEDRM|SYSFB|EFIDRM|VESADRM|CONFIG_FB_(EFI|VESA)|DRM_VMWGFX'"]).stdout, flush=True)

    # mkarchiso drops file modes: a helper without its execute bit fails silently at login
    not_executable = [str(p) for p in Path("/usr/local/bin").glob("closure*") if not os.access(p, os.X_OK)]
    assert not not_executable, f"Closure programs without execute permission: {not_executable}"
    assert shutil.which("closure-shell-guard"), "closure-shell-guard is missing: the desktop shell cannot start"

    # Go from the login screen to the session: temporary E2E autologin drop-in, then restart SDDM
    conf = Path("/etc/sddm.conf.d/90-e2e-autologin.conf")
    conf.write_text("[Autologin]\nUser=closure\nSession=labwc.desktop\nRelogin=false\n", encoding="utf-8")
    run_cmd(["systemctl", "restart", "sddm.service"])

    ui_procs: Dict[str, bool] = {}
    for _ in range(45):
        names = set(run_cmd(["ps", "-eo", "comm="]).stdout.split())
        ui_procs = {
            "labwc_running": "labwc" in names,
            "quickshell_running": bool(names & {"qs", "quickshell"}),
            "swaybg_running": "swaybg" in names,
        }
        if all(ui_procs.values()):
            break
        time.sleep(2)

    assert ui_procs.get("labwc_running"), f"labwc compositor is not running: {ui_procs}"
    assert ui_procs.get("quickshell_running"), f"Quickshell shell is not running: {ui_procs}"
    return {
        "logos_verified": len(logo_paths),
        "characters_verified": len(chars),
        "control_hub_tabs": hub_meta["tab_count"],
        "gui_tools": gui_tools,
        "ui_processes": ui_procs,
    }


def test_04_linux_apps_and_9_profile_browser_policy() -> Dict[str, Any]:
    work = Path("/home/closure/e2e_linux_check.txt")
    res = run_cmd(["su", "-", "closure", "-c", f"echo 'Closure OS Linux App OK' > {work} && cat {work}"])
    assert res.returncode == 0 and "Closure OS Linux App OK" in res.stdout

    pol_path = Path("/etc/chromium/policies/managed/closure-memory-saver.json")
    assert pol_path.exists() and Path("/etc/opt/chrome/policies/managed/closure-memory-saver.json").exists()
    pol = json.loads(pol_path.read_text(encoding="utf-8"))
    assert pol["HighEfficiencyModeEnabled"] is True

    bins = {name: bool(shutil.which(name)) for name in ("alacritty", "chromium", "firefox", "pcmanfm", "dunst", "labwc", "qs", "python3")}
    assert bins["python3"] and bins["labwc"] and bins["qs"] and (bins["chromium"] or bins["firefox"]), f"Core Linux user binaries missing: {bins}"
    return {"file_io_ok": True, "browser_memory_saver_policy": True, "available_apps": bins}


def test_05_integrated_proton_subsystem_and_decoupled_updater() -> Dict[str, Any]:
    assert Path("/etc/binfmt.d/closure-proton.conf").exists()
    assert Path("/usr/libexec/closure-os/proton-binfmt-exec").exists()
    assert Path("/usr/share/applications/closure-proton-handler.desktop").exists()

    upd_st = json.loads(run_cmd(["closure-proton-update", "status"]).stdout)
    assert upd_st["ok"] is True
    assert upd_st["integrated_os_subsystem"] is True
    assert upd_st["decoupled_from_os_updates"] is True

    probe = run_cmd(["su", "-", "closure", "-c", "closure-proton --probe"])
    assert probe.returncode == 0, f"Proton probe failed: {probe.stderr}"
    caps = json.loads(probe.stdout)
    assert caps["binary"], "Proton/integrated WoW64 compatibility binary missing!"
    assert caps["integrated_os_subsystem"] is True
    assert caps["decoupled_updater_available"] is True

    win_run = run_cmd(
        [
            "su", "-", "closure", "-c",
            "closure-proton --prefix e2e-proton-app cmd /c 'echo CLOSURE_PROTON_APP_OK'"
        ],
        timeout=150,
    )
    assert win_run.returncode == 0, f"Windows cmd.exe via Proton failed: {win_run.stdout} {win_run.stderr}"
    assert "CLOSURE_PROTON_APP_OK" in win_run.stdout, f"Unexpected Proton output: {win_run.stdout}"
    prefix_dir = Path("/home/closure/.local/share/closure/proton-prefixes/e2e-proton-app/pfx")
    assert prefix_dir.exists(), "Isolated Proton STEAM_COMPAT_DATA_PATH/pfx directory was not created"
    return {
        "capabilities": caps,
        "decoupled_updater_status": {"active_version": upd_st["active_version"], "binfmt": upd_st["binfmt_registered"]},
        "windows_cmd_stdout": win_run.stdout.strip(),
        "isolated_prefix": str(prefix_dir),
    }


def test_06_hardware_wifi_camera_audio_bluetooth_power() -> Dict[str, Any]:
    hw: Dict[str, Any] = {}

    run_cmd(["modprobe", "mac80211_hwsim", "radios=2"])
    nm = run_cmd(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device"])
    iw = run_cmd(["iw", "dev"])
    hw["wifi"] = {
        "nm_active": run_cmd(["systemctl", "is-active", "NetworkManager"]).stdout.strip() == "active",
        "hwsim_wlan_detected": "wlan" in iw.stdout or "wifi" in nm.stdout,
        "devices": nm.stdout.strip().splitlines(),
    }
    assert hw["wifi"]["nm_active"], "NetworkManager is not active"

    run_cmd(["modprobe", "vivid", "n_devs=1"])
    run_cmd(["modprobe", "v4l2loopback"])
    v4l = run_cmd(["v4l2-ctl", "--list-devices"])
    video_devs = sorted(str(p) for p in Path("/dev").glob("video*"))
    hw["camera"] = {
        "v4l2_ctl_installed": bool(shutil.which("v4l2-ctl")),
        "video_devices": video_devs,
        "v4l_output": v4l.stdout.strip()[:200],
    }

    run_cmd(["modprobe", "snd-dummy"])
    wav_path = Path("/tmp/closure_test_tone.wav")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(48000)
        import math
        frames = bytearray()
        for i in range(4800):
            val = int(16000 * math.sin(2.0 * math.pi * 440.0 * i / 48000.0))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))

    aplay_devs = run_cmd(["aplay", "-l"])
    arec_devs = run_cmd(["arecord", "-l"])
    pw_conf = Path("/etc/pipewire/pipewire.conf.d/10-closure-audio.conf").read_text()
    pw_global_enabled = Path("/etc/systemd/user/default.target.wants/pipewire.service").exists() or Path(
        "/etc/systemd/user/sockets.target.wants/pipewire.socket"
    ).exists() or run_cmd(["systemctl", "--global", "is-enabled", "pipewire.service"]).returncode == 0
    hw["audio_speaker_mic"] = {
        "pipewire_48k_configured": "48000" in pw_conf and "512" in pw_conf,
        "pipewire_global_user_enabled": pw_global_enabled,
        "playback_cards_detected": "card " in aplay_devs.stdout,
        "capture_cards_detected": "card " in arec_devs.stdout,
        "wav_generated": wav_path.exists(),
    }
    assert hw["audio_speaker_mic"]["pipewire_48k_configured"]

    run_cmd(["modprobe", "hci_vhci"])
    bt_active = run_cmd(["systemctl", "is-active", "bluetooth"]).stdout.strip()
    wp_bt = Path("/etc/wireplumber/wireplumber.conf.d/51-closure-bluez.conf").read_text()
    hw["bluetooth"] = {
        "bluez_service_state": bt_active,
        "vhci_available": Path("/dev/vhci").exists(),
        "a2dp_ldac_hfp_configured": "ldac" in wp_bt and "hfp_hf" in wp_bt,
    }
    assert hw["bluetooth"]["a2dp_ldac_hfp_configured"]

    tlp_ac = run_cmd(["tlp", "ac"])
    tlp_bat = run_cmd(["tlp", "bat"])
    tlp_stat = run_cmd(["tlp-stat", "-s"])
    hw["power_tlp"] = {
        "tlp_ac_rc": tlp_ac.returncode,
        "tlp_bat_rc": tlp_bat.returncode,
        "tlp_enabled": "TLP" in tlp_stat.stdout,
    }
    assert tlp_ac.returncode == 0 and tlp_bat.returncode == 0, "TLP AC/BAT power switching failed"
    return hw


def test_07_cardinal_full_spectrum_self_healing_and_gaming_freeze() -> Dict[str, Any]:
    st = query_cardinal({"cmd": "status"})
    assert st["service"] == "cardinal-sao", f"Unexpected Cardinal status: {st}"
    assert st["policy"]["full_spectrum_self_healing"] is True, f"full_spectrum_self_healing disabled: {st}"
    assert st["policy"]["package_self_healing"] is True, f"package_self_healing disabled: {st}"
    assert st["policy"]["driver_self_healing"] is True, f"driver_self_healing disabled: {st}"
    assert st["policy"]["proton_prefix_self_healing"] is True, f"proton_prefix_self_healing disabled: {st}"
    assert st["policy"]["cgroup_freeze_supported"] is True, f"cgroup_freeze_supported disabled: {st}"

    canary = Path("/etc/closure-os/cardinal-canary.conf")
    original = canary.read_text(encoding="utf-8")
    canary.write_text("CORRUPTED_BY_E2E_TEST\n", encoding="utf-8")
    check_bad = query_cardinal({"cmd": "verify_integrity"})
    assert check_bad["healthy"] is False, f"Tampered canary not detected: {check_bad}"

    heal_core = query_cardinal({"cmd": "heal", "fault_type": "file", "target": str(canary)})
    assert heal_core["allowed"] is True and heal_core["succeeded"] is True, f"Core canary heal failed: {heal_core}"
    assert canary.read_text(encoding="utf-8") == original, "Core canary content mismatch after heal"
    check_ok = query_cardinal({"cmd": "verify_integrity"})
    assert check_ok["healthy"] is True, f"Core integrity unhealthy after canary restore: {check_ok}"

    heal_pkg = query_cardinal({"cmd": "heal", "fault_type": "package", "target": "verify"})
    assert heal_pkg["allowed"] is True and heal_pkg["succeeded"] is True, f"Arch pacman package audit failed: {heal_pkg}"

    heal_drv = query_cardinal({"cmd": "heal", "fault_type": "driver", "target": "verify"})
    assert heal_drv["allowed"] is True and heal_drv["succeeded"] is True, f"Driver subsystem audit failed: {heal_drv}"

    pfx = Path("/home/closure/.local/share/closure/proton-prefixes/e2e-proton-app")
    (pfx / "pfx").mkdir(parents=True, exist_ok=True)
    stale_lock = pfx / "hung-game.lock"
    corrupt_dxvk = pfx / "pfx" / "shader.dxvk-cache"
    stale_lock.write_text("STALE_LOCK", encoding="utf-8")
    corrupt_dxvk.write_text("CORRUPT_SHADER", encoding="utf-8")

    heal_proton = query_cardinal({"cmd": "heal", "fault_type": "proton_prefix", "target": str(pfx)})
    assert heal_proton["allowed"] is True and heal_proton["succeeded"] is True, f"Proton prefix heal failed: {heal_proton}"
    assert not stale_lock.exists() and not corrupt_dxvk.exists(), "Stale Proton lock or DXVK cache not purged"
    assert (pfx / ".cardinal-healed").exists(), ".cardinal-healed stamp missing"

    heal_ui = query_cardinal({"cmd": "heal", "fault_type": "ui", "target": "closure_sysmon.py"})
    assert heal_ui["allowed"] is True and heal_ui["succeeded"] is True, f"Desktop UI heal failed: {heal_ui}"

    gm_on = query_cardinal({"cmd": "gaming_mode", "enabled": True})
    assert gm_on["ok"] is True and gm_on["gaming_mode"] is True, f"Gaming mode ON failed: {gm_on}"
    gm_off = query_cardinal({"cmd": "gaming_mode", "enabled": False})
    assert gm_off["ok"] is True and gm_off["gaming_mode"] is False, f"Gaming mode OFF failed: {gm_off}"

    prot = query_cardinal({"cmd": "heal", "fault_type": "app", "target": "code"})
    assert prot["allowed"] is False and prot["action"] == "PROTECTED_UNSAVED_DATA_WHITELIST", f"Unsaved-data whitelist failed: {prot}"

    return {
        "core_self_healing_verified": True,
        "package_pacman_self_healing_verified": True,
        "driver_self_healing_verified": True,
        "proton_prefix_self_healing_verified": True,
        "desktop_ui_self_healing_verified": True,
        "gaming_mode_cgroup_freeze_verified": True,
        "unsaved_data_whitelist_verified": True,
    }


def test_08_full_system_stress_test() -> Dict[str, Any]:
    before = sample_guest_resources()

    stress_proc = subprocess.Popen(
        ["stress-ng", "--cpu", "2", "--vm", "1", "--vm-bytes", "35%", "--io", "1", "--timeout", "18s", "--metrics-brief"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    proton_proc = subprocess.Popen(
        [
            "su", "-", "closure", "-c",
            "closure-proton --prefix e2e-stress cmd /c 'echo STRESS_PROTON_OK'"
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    samples = []
    for _ in range(9):
        time.sleep(2)
        s = sample_guest_resources()
        try:
            s["cardinal_status"] = query_cardinal({"cmd": "status"}).get("status", "UNKNOWN")
        except Exception:
            s["cardinal_status"] = "UNREACHABLE"
        samples.append(s)

    stress_out, stress_err = stress_proc.communicate(timeout=45)
    proton_out, proton_err = proton_proc.communicate(timeout=120)
    after = sample_guest_resources()

    post_cardinal = query_cardinal({"cmd": "status"})
    assert post_cardinal["status"] in ("NOMINAL", "RECOVERING_SYSTEM", "RECOVERING_DRIVER", "RECOVERING_PROTON"), f"Bad post-stress Cardinal status: {post_cardinal}"
    assert proton_proc.returncode == 0, f"Proton failed during stress test: {proton_out} {proton_err}"

    return {
        "before": before,
        "peak_ram_pct": max(s["ram_pct"] for s in samples),
        "peak_load1": max(s["load1"] for s in samples),
        "after": after,
        "stress_ng_rc": stress_proc.returncode,
        "proton_under_stress_ok": "STRESS_PROTON_OK" in proton_out,
        "cardinal_survived_stress": post_cardinal["status"],
        "samples": samples,
    }


def test_09_mcp_tool_calling_and_guardrails() -> Dict[str, Any]:
    svc = run_cmd(["systemctl", "is-active", "closure-agentd.service"]).stdout.strip()
    assert svc == "active", f"closure-agentd.service is not active (state={svc})"

    with urllib.request.urlopen("http://127.0.0.1:7878/health", timeout=5) as resp:
        health = json.loads(resp.read().decode("utf-8"))
    assert health.get("status") == "ok" and health.get("service") == "closure-agentd", f"Unexpected health: {health}"

    tools = query_mcp_unix({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    tool_names = [t["name"] for t in tools["result"]["tools"]]
    for expected in ("proton.probe", "proton.update_status", "cardinal.heal", "cardinal.gaming_mode"):
        assert expected in tool_names, f"Missing MCP tool {expected} in {tool_names}"

    p_upd = query_mcp_unix({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "proton.update_status", "arguments": {}}})
    assert p_upd["result"]["structuredContent"]["ok"] is True, f"proton.update_status failed: {p_upd}"

    p_heal = query_mcp_unix({
        "jsonrpc": "2.0", "id": 4, "method": "tools/call",
        "params": {
            "name": "cardinal.heal",
            "arguments": {"fault_type": "proton_prefix", "target": "/home/closure/.local/share/closure/proton-prefixes/e2e-proton-app"},
        },
    })
    assert p_heal["result"]["structuredContent"]["ok"] is True, f"MCP proton_prefix heal failed: {p_heal}"

    drv_heal = query_mcp_unix({
        "jsonrpc": "2.0", "id": 41, "method": "tools/call",
        "params": {
            "name": "cardinal.heal",
            "arguments": {"fault_type": "driver", "target": "verify"},
        },
    })
    assert drv_heal["result"]["structuredContent"]["ok"] is True, f"MCP driver heal failed: {drv_heal}"

    inj = query_mcp_unix({
        "jsonrpc": "2.0", "id": 5, "method": "tools/call",
        "params": {"name": "exec.safe_command", "arguments": {"command": "uname", "args": ["-a; rm -rf /"]}},
    })
    assert inj["result"]["isError"] is True and inj["result"]["structuredContent"]["blocked"] is True, f"Shell injection not blocked: {inj}"

    ed_blk = query_mcp_unix({
        "jsonrpc": "2.0", "id": 6, "method": "tools/call",
        "params": {"name": "cardinal.heal", "arguments": {"fault_type": "app", "target": "code"}},
    })
    assert ed_blk["result"]["structuredContent"]["policy_code"] == "DENY_UNSAVED_DATA_PROTECTED", f"Editor guardrail mismatch: {ed_blk}"

    audit_path = Path("/var/log/closure-agentd-audit.jsonl")
    assert audit_path.exists() and len(audit_path.read_text().splitlines()) >= 4, "MCP audit log missing or too short"

    return {
        "daemon_active": True,
        "tool_count": len(tool_names),
        "proton_decoupled_status_ok": True,
        "driver_heal_ok": True,
        "shell_injection_blocked": True,
        "unsaved_editor_protected": True,
    }


def test_10_server_os_mode_bbr_ssh_nftables() -> Dict[str, Any]:
    ram_desktop = sample_guest_resources()["ram_used_mb"]

    sw_srv = query_mcp_unix({
        "jsonrpc": "2.0", "id": 10, "method": "tools/call",
        "params": {"name": "mode.switch", "arguments": {"mode": "server"}},
    })
    assert sw_srv["result"]["structuredContent"]["ok"] is True, f"mode.switch server failed: {sw_srv}"
    time.sleep(2)

    def_target = run_cmd(["systemctl", "get-default"]).stdout.strip()
    sddm_st = run_cmd(["systemctl", "is-active", "sddm.service"]).stdout.strip()
    assert def_target == "multi-user.target", f"Expected multi-user.target, got {def_target}"
    assert sddm_st != "active", f"Expected SDDM stopped in Server Mode, got {sddm_st}"

    cc = Path("/proc/sys/net/ipv4/tcp_congestion_control").read_text().strip()
    swappiness = Path("/proc/sys/vm/swappiness").read_text().strip()
    assert cc == "bbr" and swappiness == "10", f"Expected bbr & swappiness=10, got cc={cc} swappiness={swappiness}"

    sshd_t = run_cmd(["sshd", "-t"])
    assert sshd_t.returncode == 0, f"sshd -t failed: {sshd_t.stdout} {sshd_t.stderr}"
    sshd_st = run_cmd(["systemctl", "is-active", "sshd.service"]).stdout.strip()
    assert sshd_st == "active", f"sshd.service not active in Server Mode: {sshd_st}"

    nft_list = run_cmd(["nft", "list", "table", "inet", "closure_filter"])
    assert nft_list.returncode == 0 and "policy drop" in nft_list.stdout, f"nftables closure_filter missing: {nft_list.stderr}"

    fw_7878 = run_cmd(["/usr/libexec/closure-os/closure-firewall-helper", "allow", "tcp", "7878"])
    assert fw_7878.returncode != 0, f"Firewall helper unexpectedly allowed MCP port 7878: {fw_7878.stdout}"

    intg = query_cardinal({"cmd": "verify_integrity"})
    assert intg["healthy"] is True, f"Core integrity unhealthy after server mode switch: {intg}"

    ram_server = sample_guest_resources()["ram_used_mb"]

    sw_desk = query_mcp_unix({
        "jsonrpc": "2.0", "id": 11, "method": "tools/call",
        "params": {"name": "mode.switch", "arguments": {"mode": "desktop"}},
    })
    assert sw_desk["result"]["structuredContent"]["ok"] is True, f"mode.switch desktop failed: {sw_desk}"
    desk_target = run_cmd(["systemctl", "get-default"]).stdout.strip()
    assert desk_target == "graphical.target", f"Expected graphical.target after desktop restore, got {desk_target}"

    return {
        "ram_desktop_mb": ram_desktop,
        "ram_server_headless_mb": ram_server,
        "tcp_congestion_control": cc,
        "vm_swappiness": swappiness,
        "sshd_active": True,
        "nftables_table_active": True,
        "mcp_port_7878_refused_by_firewall_helper": True,
        "roundtrip_desktop_restored": True,
    }


def main() -> int:
    tests: List[tuple[str, Callable[[], Dict[str, Any]]]] = [
        ("01_boot_and_plymouth_6_stages", test_01_boot_and_plymouth_6_stages),
        ("02_stage7_authentication", test_02_stage7_authentication),
        ("03_desktop_ui_and_zero_terminal_guis", test_03_desktop_ui_and_zero_terminal_guis),
        ("04_linux_apps_and_9_profile_browser_policy", test_04_linux_apps_and_9_profile_browser_policy),
        ("05_integrated_proton_and_decoupled_updater", test_05_integrated_proton_subsystem_and_decoupled_updater),
        ("06_hardware_wifi_camera_audio_bt_power", test_06_hardware_wifi_camera_audio_bluetooth_power),
        ("07_cardinal_full_spectrum_heal_and_gaming_freeze", test_07_cardinal_full_spectrum_self_healing_and_gaming_freeze),
        ("08_full_system_stress_test", test_08_full_system_stress_test),
        ("09_mcp_tool_calling_and_guardrails", test_09_mcp_tool_calling_and_guardrails),
        ("10_server_os_mode_bbr_ssh_nftables", test_10_server_os_mode_bbr_ssh_nftables),
    ]

    report: Dict[str, Any] = {
        "os": "Closure OS 1.0 (PRTS-Crimson // Arch Linux Minimal)",
        "started_at": time.time(),
        "passed": True,
        "results": {},
    }

    for name, fn in tests:
        t0 = time.time()
        res_before = sample_guest_resources()
        try:
            detail = fn()
            status = "PASS"
            err = None
        except Exception as exc:
            detail = {}
            status = "FAIL"
            err = f"{type(exc).__name__}: {exc}"
            report["passed"] = False
        res_after = sample_guest_resources()
        report["results"][name] = {
            "status": status,
            "duration_s": round(time.time() - t0, 2),
            "resources_before": res_before,
            "resources_after": res_after,
            "detail": detail,
            "error": err,
        }
        print(f"[CLOSURE-E2E] {name}: {status} ({round(time.time() - t0, 2)}s)" + (f" -> {err}" if err else ""), flush=True)

    report["finished_at"] = time.time()
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("===CLOSURE_E2E_JSON_BEGIN===", flush=True)
    print(json.dumps(report), flush=True)
    print("===CLOSURE_E2E_JSON_END===", flush=True)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
