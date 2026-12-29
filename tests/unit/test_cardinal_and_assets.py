#!/usr/bin/env python3
"""
Closure OS — Unit, Static Syntax & Architectural Contract Tests (Arch Linux Minimal)
Validates:
  1. Zero Python/Bash/JSON/XML syntax bugs across the ENTIRE repository
  2. Arch Linux Minimal foundation (`os-release` ID_LIKE=arch, `pacman.conf` multilib, Arch `packages.x86_64`,
     `firstboot_init.sh`, SDDM PRTS-Crimson config, Polkit-GNOME agent, `org.closureos.power.tlp`,
     Python 3.13+ native libpam auth import, ArchISO `linux-zen.preset` & `archiso_sys.cfg`)
  3. Committed PRTS-Crimson assets, themes (GRUB, Plymouth, SDDM, labwc), Quickshell modules, & locked repo layout
  4. Cardinal SAO Full-Spectrum Self-Healing (Core OS, Arch `pacman -Qkk`, Kernel Drivers, Server Units `sshd.service`,
     Desktop UI, Linux Apps + unsaved-data whitelist, cgroup.freeze Gaming Mode, AND isolated Proton prefix repair)
  5. Integrated OS-Level Proton Subsystem (`binfmt_misc`, MIME handler, `WINEDLLOVERRIDES`, AND decoupled independent
     atomic Proton updater with version slots & rollback separate from OS updates)
  6. Zero-Terminal GUIs: 7-tab Control Hub (`pacman` catalog + Admin Terminal), GTK3 SSD Installer
     (ArchISO `/run/archiso/bootmnt` filter + direct Polkit argv), 4-Category Launcher, Dunst, 9-Profile Chrome, TLP, PipeWire, BlueZ
"""

from __future__ import annotations

import asyncio
import json
import os
import py_compile
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src"))

from auth import closure_auth_check
from cardinal.config import (
    APP_LAYER_SELF_HEALING,
    CardinalConfig,
    DRIVER_SELF_HEALING,
    FULL_SPECTRUM_SELF_HEALING,
    PACKAGE_SELF_HEALING,
    PROTON_PREFIX_SELF_HEALING,
    UI_LAYER_SELF_HEALING,
    is_driver_target,
    is_proton_target,
    is_unsaved_data_protected,
)
from cardinal.containment_controller import ContainmentController
from cardinal.integrity_checker import IntegrityChecker
from cardinal.recovery_dispatcher import RecoveryDispatcher
from cardinal.state_observer import StateObserver
from compat import closure_app_hub, closure_proton_runner, closure_wine_runner, proton_updater
from ui import closure_installer_gui


class TestRepositoryStaticIntegrityAndArchFoundation(unittest.TestCase):
    """Static bug gate & Arch Linux Minimal migration contract verification."""

    def test_all_python_files_compile_cleanly(self) -> None:
        py_files = [p for p in ROOT.rglob("*.py") if ".git" not in p.parts]
        self.assertGreaterEqual(len(py_files), 15)
        for p in py_files:
            py_compile.compile(str(p), doraise=True)

    def test_all_shell_scripts_pass_bash_syntax_check(self) -> None:
        sh_files = list(ROOT.rglob("*.sh"))
        self.assertGreaterEqual(len(sh_files), 6)
        for p in sh_files:
            res = subprocess.run(["bash", "-n", str(p)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"Bash syntax error in {p}: {res.stderr}")

    def test_all_config_json_and_polkit_xml_are_valid(self) -> None:
        for j in (ROOT / "config").rglob("*.json"):
            json.loads(j.read_text(encoding="utf-8"))
        polkit_xml = ROOT / "config" / "polkit" / "org.closureos.policy"
        self.assertTrue(polkit_xml.exists())
        tree = ET.parse(polkit_xml)
        actions = [el.attrib.get("id") for el in tree.getroot().findall("action")]
        for expected in (
            "org.closureos.mode.switch",
            "org.closureos.power.tlp",
            "org.closureos.proton.update",
            "org.closureos.packages.manage",
            "org.closureos.firewall.manage",
            "org.closureos.installer.run",
        ):
            self.assertIn(expected, actions)

    def test_arch_foundation_manifest_firstboot_archiso_and_python313_auth(self) -> None:
        self.assertFalse((ROOT / "config" / "systemd" / "closure-wine-proton.slice").exists())
        self.assertTrue((ROOT / "config" / "systemd" / "closure-firstboot-init.service").exists())

        fb_script = (ROOT / "src" / "system" / "firstboot_init.sh").read_text(encoding="utf-8")
        self.assertIn("wheel", fb_script)
        self.assertIn("closure.autologin=1", fb_script)  # autologin only for E2E orchestration

        build_sh = (ROOT / "build" / "build-iso.sh").read_text(encoding="utf-8")
        for token in (
            "linux.preset",
            "archiso/profiledef.sh",
            "archiso/airootfs",
            "firstboot-init.sh",
            "CLOSURE_BUNDLE_GE_PROTON",
        ):
            self.assertIn(token, build_sh)

        self.assertTrue((ROOT / "archiso" / "airootfs" / "etc" / "mkinitcpio.d" / "linux-zen.preset").exists())
        self.assertTrue((ROOT / "archiso" / "syslinux" / "archiso_sys.cfg").exists())
        profiledef = (ROOT / "archiso" / "profiledef.sh").read_text(encoding="utf-8")
        self.assertIn("bootmodes=('bios.syslinux' 'uefi.grub')", profiledef)

        os_rel = (ROOT / "os-release" / "closure-os.conf").read_text(encoding="utf-8")
        self.assertIn("ID_LIKE=arch", os_rel)

        pacman_conf = (ROOT / "build" / "pacman.conf").read_text(encoding="utf-8")
        for sec in ("[core]", "[extra]", "[multilib]"):
            self.assertIn(sec, pacman_conf)

        sddm = (ROOT / "archiso" / "airootfs" / "etc" / "sddm.conf.d" / "10-closure.conf").read_text(encoding="utf-8")
        self.assertIn("Current=prts-crimson", sddm)
        self.assertIn("QT_QUICK_BACKEND=software", sddm)
        self.assertNotIn("Autologin", sddm)  # the login screen must be shown
        self.assertFalse((ROOT / "config" / "lightdm").exists())
        self.assertFalse((ROOT / "config" / "i3").exists())

        auth_src = (ROOT / "src" / "auth" / "closure_auth_check.py").read_text(encoding="utf-8")
        self.assertNotIn("import spwd", auth_src)
        self.assertNotIn("import crypt", auth_src)
        self.assertTrue(callable(closure_auth_check.verify_unix_credentials))
        self.assertTrue(callable(closure_wine_runner.detect_runtime_capabilities))

        pkgs = {
            line.strip()
            for line in (ROOT / "archiso" / "packages.x86_64").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        for obsolete_debian_pkg in ("zram-tools", "linux-image-amd64", "lxpolkit", "firefox-esr", "openssh-server", "lightdm", "i3-wm", "picom", "rofi", "arandr", "xdotool"):
            self.assertNotIn(obsolete_debian_pkg, pkgs)
        for required_arch_pkg in (
            "base",
            "linux-zen",
            "amd-ucode",
            "mkinitcpio-archiso",
            "arch-install-scripts",
            "zram-generator",
            "xorg-xauth",
            "xf86-video-vesa",
            "polkit",
            "polkit-gnome",
            "network-manager-applet",
            "blueman",
            "pavucontrol",
            "labwc",
            "quickshell",
            "sddm",
            "swaybg",
            "swaylock",
            "wtype",
            "xorg-xwayland",
            "plymouth",
            "os-prober",
            "code",
            "brightnessctl",
            "udisks2",
            "gvfs",
            "dunst",
            "openssh",
            "nftables",
            "fail2ban",
            "wine",
            "vulkan-radeon",
            "lib32-vulkan-radeon",
        ):
            self.assertIn(required_arch_pkg, pkgs, f"Missing required Arch package: {required_arch_pkg}")


class TestClosureAssetsAndBranding(unittest.TestCase):
    """PRTS-Crimson assets from scripts/prepare-assets.py (committed) plus the locked repo layout."""

    def test_repo_layout_matches_locked_structure(self) -> None:
        for rel in (
            "assets/wallpapers/prts-wireframe-red.png",
            "assets/wallpapers/prts-obsidian-emblem.png",
            "assets/sprites/act1_launch.png",
            "assets/sprites/act2_victoria.png",
            "assets/sprites/act3_prts.png",
            "assets/icons",
            "assets/plymouth",
            "themes/grub-closure/veil/theme.txt",
            "themes/plymouth-prts-crimson/prts-crimson.plymouth",
            "themes/plymouth-prts-crimson/prts-crimson.script",
            "themes/sddm-prts-crimson/Main.qml",
            "themes/sddm-prts-crimson/metadata.desktop",
            "themes/sddm-prts-crimson/theme.conf",
            "themes/labwc-prts-crimson/rc.xml",
            "themes/labwc-prts-crimson/autostart",
            "themes/labwc-prts-crimson/themerc",
            "shell/shell.qml",
            "shell/Theme.qml",
            "shell/modules/Dock.qml",
            "shell/modules/Hud.qml",
            "shell/modules/Companion.qml",
            "shell/modules/Launcher.qml",
            "shell/scripts/sysinfo.sh",
            "installer/install-closure-os.sh",
            "archiso/profiledef.sh",
            "archiso/packages.x86_64",
            "archiso/grub/grub.cfg",
            "archiso/airootfs",
            "scripts/prepare-assets.py",
            "scripts/test-vm.sh",
        ):
            self.assertTrue((ROOT / rel).exists(), f"Locked repo layout: {rel} is missing")

    def test_sprites_are_transparent_cutouts_about_450px(self) -> None:
        from PIL import Image

        for name in ("act1_launch", "act2_victoria", "act3_prts"):
            im = Image.open(ROOT / "assets" / "sprites" / f"{name}.png")
            self.assertEqual(im.mode, "RGBA")
            self.assertEqual(im.height, 450)
            alpha = im.getchannel("A")
            self.assertEqual(alpha.getpixel((0, 0)), 0, f"{name}: corner must be transparent")
            lo, hi = alpha.getextrema()
            self.assertEqual((lo, hi), (0, 255))

    def test_wallpapers_resolutions_and_distinct_content(self) -> None:
        from PIL import Image

        wdir = ROOT / "assets" / "wallpapers"
        for stem in ("prts-wireframe-red", "prts-obsidian-emblem"):
            self.assertEqual(Image.open(wdir / f"{stem}.png").size, (1920, 1080))
            self.assertEqual(Image.open(wdir / f"{stem}-1366x768.png").size, (1366, 768))
        self.assertNotEqual((wdir / "prts-wireframe-red.png").read_bytes(), (wdir / "prts-obsidian-emblem.png").read_bytes())

    def test_icons_dock_six_plus_emblem_svgs_are_valid(self) -> None:
        idir = ROOT / "assets" / "icons"
        for name in ("terminal", "browser", "files", "code", "settings", "power", "closure-emblem", "closure-mark"):
            ET.parse(idir / f"{name}.svg")
        for sz in (48, 128, 256):
            self.assertTrue((idir / f"closure-emblem-{sz}.png").exists())

    def test_plymouth_script_plays_the_boot_video_in_three_phases(self) -> None:
        import re

        script = (ROOT / "themes" / "plymouth-prts-crimson" / "prts-crimson.script").read_text(encoding="utf-8")
        frames = ROOT / "assets" / "plymouth"
        count = int(re.search(r"frame_count = (\d+);", script).group(1))
        self.assertEqual(count, 240)  # 10 seconds at 24 frames per second
        for n in range(1, count + 1):
            self.assertTrue((frames / f"frame-{n}.png").exists(), f"frame-{n}.png is missing")
            self.assertIn(f"fx[{n}] = ", script)
        for fname in set(re.findall(r'"([\w-]+\.png)"', script)):
            self.assertTrue((frames / fname).exists(), f"Plymouth image is missing: {fname}")
        self.assertTrue((ROOT / "assets" / "video" / "boot.mp4").exists())
        # the initramfs carries every frame: keep the animation light
        self.assertLess(sum(p.stat().st_size for p in frames.glob("*.png")), 14_000_000)
        for marker in ("01 Init", "02 Loading", "03 Reveal", "closure-reveal", "SetRefreshFunction",
                       "SetBootProgressFunction", "SetQuitFunction"):
            self.assertIn(marker, script)
        self.assertEqual(script.count("{"), script.count("}"))
        self.assertEqual(script.count("("), script.count(")"))
        # plymouth-quit waits long enough for the last part to finish before it closes the splash
        dropin = (ROOT / "archiso/airootfs/etc/systemd/system/plymouth-quit.service.d/10-closure-reveal.conf").read_text()
        wait = float(re.search(r"sleep ([\d.]+)", dropin).group(1))
        load_end = int(re.search(r"LOAD_END = (\d+);", script).group(1))
        self.assertGreaterEqual(wait, (count - load_end) / 24)
        ply = (ROOT / "themes" / "plymouth-prts-crimson" / "prts-crimson.plymouth").read_text(encoding="utf-8")
        self.assertIn("ModuleName=script", ply)
        self.assertIn("prts-crimson.script", ply)
        conf = (ROOT / "archiso" / "airootfs" / "etc" / "plymouth" / "plymouthd.conf").read_text(encoding="utf-8")
        self.assertIn("Theme=prts-crimson", conf)

    def test_grub_themes_fonts_and_backgrounds(self) -> None:
        import re

        root = ROOT / "themes" / "grub-closure"
        pf2_names = set()
        for f in (root / "fonts").glob("*.pf2"):
            raw = f.read_bytes()
            idx = raw.index(b"NAME")
            ln = int.from_bytes(raw[idx + 4 : idx + 8], "big")
            pf2_names.add(raw[idx + 8 : idx + 8 + ln].decode("latin-1").rstrip("\x00"))
        for name in ("amiya", "ember", "veil"):
            theme = (root / name / "theme.txt").read_text(encoding="utf-8")
            self.assertIn('desktop-image: "background.png"', theme)
            # GRUB rejects the whole theme on a percentage with a decimal point
            self.assertNotRegex(theme, r"\d\.\d+%")
            fonts = set(re.findall(r'font = "([^"]+)"', theme)) | set(re.findall(r'terminal-font: "([^"]+)"', theme))
            self.assertTrue(fonts)
            self.assertLessEqual(fonts, pf2_names, f"{name}: font missing from themes/grub-closure/fonts")
            for pix in ("select_c.png", "select_w.png", "select_e.png", "background.png"):
                self.assertTrue((root / name / pix).exists(), f"{name}: {pix}")

    def test_live_menu_waits_for_a_choice(self) -> None:
        for rel in ("grub/grub.cfg", "grub/loopback.cfg"):
            cfg = (ROOT / "archiso" / rel).read_text(encoding="utf-8")
            self.assertIn("set timeout=-1", cfg, rel)
            self.assertIn("/boot/grub/themes/closure/", cfg, rel)
            self.assertIn("loadfont", cfg, rel)
        for cfg_file in (ROOT / "archiso" / "syslinux").glob("*.cfg"):
            lines = cfg_file.read_text(encoding="utf-8").splitlines()
            self.assertFalse([line for line in lines if line.startswith("TIMEOUT ")], cfg_file.name)
        # the only countdown left is the one the automated tests ask for with their SMBIOS product name
        cfg = (ROOT / "archiso" / "grub" / "grub.cfg").read_text(encoding="utf-8")
        self.assertEqual(
            [line for line in cfg.splitlines() if "set timeout=" in line and "-1" not in line],
            ['if [ "$closure_product" = closure-autoboot ]; then set timeout=3; fi'],
        )

class TestLabwcQuickshellSddmStack(unittest.TestCase):
    """Wayland UI stack contract: labwc rc.xml, themerc, Quickshell QML, SDDM theme, sysinfo & closure-ws."""

    def test_labwc_rc_xml_workspaces_gaps_and_keybinds(self) -> None:
        tree = ET.parse(ROOT / "themes" / "labwc-prts-crimson" / "rc.xml")
        root = tree.getroot()
        self.assertEqual(root.find("desktops").attrib["number"], "5")
        names = [n.text for n in root.findall("desktops/names/name")]
        self.assertEqual(names, ["0", "1", "2", "3", "4"])
        self.assertEqual(root.find("core/gap").text, "10")
        self.assertEqual(root.find("theme/name").text, "prts-crimson")
        keys = {kb.attrib["key"] for kb in root.findall("keyboard/keybind")}
        for k in ("W-Return", "W-space", "W-l", "W-0", "W-4", "W-Left", "XF86AudioRaiseVolume", "XF86MonBrightnessUp"):
            self.assertIn(k, keys)
        cmds = " ".join(a.attrib.get("command", "") for a in root.iter("action"))
        self.assertIn("closure-ws set 0", cmds)
        self.assertIn("qs -c prts ipc call launcher toggle", cmds)
        ET.parse(ROOT / "themes" / "labwc-prts-crimson" / "menu.xml")

    def test_labwc_theme_palette_and_autostart(self) -> None:
        themerc = (ROOT / "themes" / "labwc-prts-crimson" / "themerc").read_text(encoding="utf-8")
        self.assertIn("window.active.border.color: #e60026", themerc)
        self.assertIn("border.width: 2", themerc)
        autostart = (ROOT / "themes" / "labwc-prts-crimson" / "autostart").read_text(encoding="utf-8")
        for token in ("swaybg", "qs -c prts", "polkit-gnome-authentication-agent-1", "nm-applet"):
            self.assertIn(token, autostart)
        self.assertNotIn("i3", autostart.split())
        # notifications: the shell draws them, dunst is the fallback when the shell stops
        self.assertIn("NotificationServer", (ROOT / "shell" / "modules" / "Notifications.qml").read_text(encoding="utf-8"))
        self.assertIn("dunstrc", (ROOT / "shell" / "scripts" / "closure-shell-guard").read_text(encoding="utf-8"))

    def test_quickshell_entrypoint_loads_four_modules_and_tokens(self) -> None:
        shell = (ROOT / "shell" / "shell.qml").read_text(encoding="utf-8")
        for module in ("Dock {}", "Hud {}", "Companion {}", "Launcher {}"):
            self.assertIn(module, shell)
        theme = (ROOT / "shell" / "Theme.qml").read_text(encoding="utf-8")
        for token in ("pragma Singleton", "#e60026", "#ff1a3c", "#0b0b0b", "#a0a0a0", "#ffffff"):
            self.assertIn(token, theme)
        launcher = (ROOT / "shell" / "modules" / "Launcher.qml").read_text(encoding="utf-8")
        for cat in ("Applications", "Desktop", "Settings", "Programs"):
            self.assertIn(cat, launcher)
        self.assertIn('target: "launcher"', launcher)
        dock = (ROOT / "shell" / "modules" / "Dock.qml").read_text(encoding="utf-8")
        for icon in ("terminal.svg", "browser.svg", "files.svg", "code.svg", "settings.svg", "power.svg"):
            self.assertIn(icon, dock)
        hud = (ROOT / "shell" / "modules" / "Hud.qml").read_text(encoding="utf-8")
        for token in ("SysInfo.cpu", "SysInfo.ram", "SysInfo.bat", "SysInfo.workspace", "model: 5"):
            self.assertIn(token, hud)
        for icon in ("terminal", "browser", "files", "code", "settings", "power"):
            self.assertTrue((ROOT / "assets" / "icons" / f"{icon}.svg").exists())

    def test_qml_files_have_balanced_braces(self) -> None:
        for qml in list((ROOT / "shell").rglob("*.qml")) + list((ROOT / "themes").rglob("*.qml")):
            text = qml.read_text(encoding="utf-8")
            self.assertEqual(text.count("{"), text.count("}"), f"Unbalanced braces: {qml}")
            self.assertEqual(text.count("["), text.count("]"), f"Unbalanced brackets: {qml}")

    def test_sddm_theme_contract(self) -> None:
        d = ROOT / "themes" / "sddm-prts-crimson"
        meta = (d / "metadata.desktop").read_text(encoding="utf-8")
        for token in ("MainScript=Main.qml", "ConfigFile=theme.conf", "QtVersion=6", "Theme-Id=prts-crimson"):
            self.assertIn(token, meta)
        main = (d / "Main.qml").read_text(encoding="utf-8")
        for token in ("sddm.login(", "onLoginFailed", "userModel", "sessionModel", "sddm.powerOff()", "echoMode: TextInput.Password"):
            self.assertIn(token, main)
        self.assertNotIn("SddmComponents", main)  # not available in Qt6
        conf = (d / "theme.conf").read_text(encoding="utf-8")
        self.assertIn("accent=#e60026", conf)

    def test_sysinfo_script_emits_valid_json_line(self) -> None:
        script = ROOT / "shell" / "scripts" / "sysinfo.sh"
        proc = subprocess.Popen(["sh", str(script), "1"], stdout=subprocess.PIPE, text=True)
        try:
            line = proc.stdout.readline()  # type: ignore[union-attr]
        finally:
            proc.kill()
            proc.wait()
        data = json.loads(line)
        for key in ("cpu", "ram", "net", "sig", "bat", "vol", "bt", "psi", "zram", "cardinal", "gaming", "rec"):
            self.assertIn(key, data)
        self.assertTrue(0 <= data["ram"] <= 100)

    def test_closure_ws_state_tracking(self) -> None:
        script = str(ROOT / "shell" / "scripts" / "closure-ws")
        with tempfile.TemporaryDirectory() as td:
            env = {**os.environ, "XDG_RUNTIME_DIR": td}

            def run(*args: str) -> str:
                return subprocess.run(["sh", script, *args], env=env, capture_output=True, text=True).stdout.strip()

            self.assertEqual(run("get"), "0")
            run("set", "3")
            self.assertEqual(run("get"), "3")
            run("next")
            self.assertEqual(run("get"), "4")
            run("next")
            self.assertEqual(run("get"), "0")  # wrap
            run("prev")
            self.assertEqual(run("get"), "4")
            bad = subprocess.run(["sh", script, "set", "9"], env=env, capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)
            run("focus", "chromium")
            self.assertEqual((Path(td) / "closure" / "focus").read_text().strip(), "chromium")

    def test_launcher_json_single_source_of_truth(self) -> None:
        out = subprocess.run([sys.executable, str(ROOT / "src" / "ui" / "closure_launcher.py"), "--dump-json"], capture_output=True, text=True, check=True)
        data = json.loads(out.stdout)
        self.assertEqual(data["categories"], ["Applications", "Desktop", "Settings", "Programs"])
        self.assertEqual(sum(1 for e in data["desktop"] if e["cmd"][:2] == ["closure-ws", "goto"]), 5)
        self.assertTrue(all(isinstance(e["cmd"], list) and e["cmd"] for e in data["desktop"] + data["settings"]))

    def test_installer_dual_mode_and_theme(self) -> None:
        inst = (ROOT / "installer" / "install-closure-os.sh").read_text(encoding="utf-8")
        for token in ("--mode", "full-disk", "partition", "--efi", "bios_grub", "closure-boot-apply --installer"):
            self.assertIn(token, inst)
        res = subprocess.run(["bash", "-n", str(ROOT / "installer" / "install-closure-os.sh")], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)


class TestCardinalFullSpectrumSelfHealingAndIntegratedProton(unittest.TestCase):
    def test_full_spectrum_policy_flags_enabled(self) -> None:
        self.assertTrue(FULL_SPECTRUM_SELF_HEALING)
        self.assertTrue(PROTON_PREFIX_SELF_HEALING)
        self.assertTrue(DRIVER_SELF_HEALING)
        self.assertTrue(APP_LAYER_SELF_HEALING)
        self.assertTrue(UI_LAYER_SELF_HEALING)
        self.assertTrue(PACKAGE_SELF_HEALING)
        for sample in ("GE-Proton10-4", "proton", "umu-run", "dxvk", "vkd3d-proton", "/home/closure/.local/share/closure/proton-prefixes/game1"):
            self.assertTrue(is_proton_target(sample))
        for drv in ("amdgpu", "iwlwifi", "btusb", "snd_hda_intel"):
            self.assertTrue(is_driver_target(drv))

    def test_state_observer_classifies_all_os_layers(self) -> None:
        obs = StateObserver(CardinalConfig())
        self.assertEqual(obs.classify_log_line("proton", "dxvk: err device lost").classification, "PROTON_APP")  # type: ignore[union-attr]
        self.assertEqual(obs.classify_log_line("swaybg", "segfault in wlroots").classification, "DESKTOP_UI")  # type: ignore[union-attr]
        self.assertEqual(obs.classify_log_line("sshd.service", "failed with result 'core-dump'").classification, "SERVER_SERVICE")  # type: ignore[union-attr]
        self.assertEqual(obs.classify_log_line("NetworkManager.service", "core dumped").classification, "CORE_OS")  # type: ignore[union-attr]
        ev_drv = obs.classify_log_line("kernel", "iwlwifi firmware: failed to load")
        assert ev_drv is not None
        self.assertEqual(ev_drv.classification, "DRIVER")
        self.assertEqual(ev_drv.target, "iwlwifi")
        ev_gpu = obs.classify_log_line("amdgpu", "gpu reset ring gfx timeout")
        assert ev_gpu is not None
        self.assertEqual(ev_gpu.classification, "DRIVER")
        ev_ed = obs.classify_log_line("code", "out of memory warning")
        assert ev_ed is not None
        self.assertTrue(ev_ed.unsaved_data_protected)

    def test_cgroup_freeze_and_gaming_mode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cg = Path(td)
            (cg / "cgroup.controllers").write_text("cpu memory io\n", encoding="utf-8")
            for sl in ("system.slice", "closure-background.slice", "closure-proton.slice"):
                (cg / sl).mkdir()
                (cg / sl / "cgroup.freeze").write_text("0\n", encoding="utf-8")
                (cg / sl / "cpu.weight").write_text("100\n", encoding="utf-8")

            ctrl = ContainmentController(CardinalConfig(cgroup_root=cg))
            refused = ctrl.freeze_slice("system.slice")
            self.assertFalse(refused.applied)
            self.assertEqual(refused.action, "REJECTED_CORE_FREEZE")

            on = ctrl.set_gaming_mode(True)
            self.assertTrue(on["gaming_mode"])
            self.assertEqual((cg / "closure-background.slice" / "cgroup.freeze").read_text().strip(), "1")
            self.assertEqual((cg / "closure-proton.slice" / "cpu.weight").read_text().strip(), "160")

            off = ctrl.set_gaming_mode(False)
            self.assertFalse(off["gaming_mode"])
            self.assertEqual((cg / "closure-background.slice" / "cgroup.freeze").read_text().strip(), "0")

    def test_recovery_dispatcher_heals_isolated_proton_prefix_and_drivers(self) -> None:
        helper = ROOT / "src" / "cardinal" / "recovery" / "heal_core.sh"
        os.chmod(helper, os.stat(helper).st_mode | stat.S_IXUSR)

        prefix_dir = Path("/tmp/closure-proton-unit-test")
        shutil.rmtree(prefix_dir, ignore_errors=True)
        (prefix_dir / "pfx").mkdir(parents=True, exist_ok=True)
        stale_lock = prefix_dir / "game.lock"
        bad_cache = prefix_dir / "pfx" / "broken.dxvk-cache"
        stale_lock.write_text("LOCK", encoding="utf-8")
        bad_cache.write_text("CORRUPT", encoding="utf-8")
        try:
            with tempfile.TemporaryDirectory() as td:
                cfg = CardinalConfig(audit_log=Path(td) / "audit.jsonl", recovery_script=helper)
                dispatcher = RecoveryDispatcher(cfg)

                res = asyncio.run(dispatcher.dispatch_recovery("proton_prefix", str(prefix_dir)))
                self.assertTrue(res.allowed and res.succeeded, res.message)
                self.assertEqual(dispatcher.proton_recoveries, 1)
                self.assertFalse(stale_lock.exists())
                self.assertFalse(bad_cache.exists())
                self.assertTrue((prefix_dir / ".cardinal-healed").exists())

                drv_res = asyncio.run(dispatcher.dispatch_recovery("driver", "verify"))
                self.assertTrue(drv_res.allowed and drv_res.succeeded, drv_res.message)
                self.assertEqual(dispatcher.driver_recoveries, 1)

                bad_drv = asyncio.run(dispatcher.dispatch_recovery("driver", "bad driver!"))
                self.assertFalse(bad_drv.allowed)
                self.assertEqual(bad_drv.action, "INVALID_DRIVER_TARGET")
        finally:
            shutil.rmtree(prefix_dir, ignore_errors=True)

    def test_recovery_dispatcher_protects_unsaved_data_editors(self) -> None:
        self.assertTrue(is_unsaved_data_protected("code"))
        with tempfile.TemporaryDirectory() as td:
            dispatcher = RecoveryDispatcher(CardinalConfig(audit_log=Path(td) / "audit.jsonl"))
            res = asyncio.run(dispatcher.dispatch_recovery("app", "code"))
            self.assertFalse(res.allowed)
            self.assertEqual(res.action, "PROTECTED_UNSAVED_DATA_WHITELIST")

    def test_integrated_proton_binfmt_and_decoupled_atomic_updater_rollback(self) -> None:
        binfmt = (ROOT / "config" / "system" / "binfmt-closure-proton.conf").read_text(encoding="utf-8")
        self.assertIn(":closure-proton-pe:M::MZ::/usr/libexec/closure-os/proton-binfmt-exec:OC", binfmt)
        desktop = (ROOT / "config" / "system" / "closure-proton-handler.desktop").read_text(encoding="utf-8")
        self.assertIn("application/x-ms-dos-executable", desktop)

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            state_root = tdp / "state"
            builtin_dir = tdp / "builtin"
            builtin_dir.mkdir(parents=True)
            (builtin_dir / "proton").write_text("#!/bin/sh\necho builtin\n", encoding="utf-8")

            src_rel = tdp / "stage" / "GE-Proton10-99"
            src_rel.mkdir(parents=True)
            (src_rel / "proton").write_text("#!/bin/sh\necho ge-proton-10-99\n", encoding="utf-8")
            (src_rel / "version").write_text("GE-Proton10-99\n", encoding="utf-8")
            tar_path = tdp / "GE-Proton10-99.tar.gz"
            with tarfile.open(tar_path, "w:gz") as tf:
                tf.add(src_rel, arcname="GE-Proton10-99")

            orig = (
                proton_updater.PROTON_STATE_ROOT,
                proton_updater.RUNTIMES_DIR,
                proton_updater.ACTIVE_LINK,
                proton_updater.PREVIOUS_LINK,
                proton_updater.STATE_FILE,
                proton_updater.BUILTIN_DIR,
            )
            try:
                proton_updater.PROTON_STATE_ROOT = state_root
                proton_updater.RUNTIMES_DIR = state_root / "runtimes"
                proton_updater.ACTIVE_LINK = state_root / "active"
                proton_updater.PREVIOUS_LINK = state_root / "previous"
                proton_updater.STATE_FILE = state_root / "state.json"
                proton_updater.BUILTIN_DIR = builtin_dir

                self.assertTrue(proton_updater.switch_runtime("builtin")["ok"])
                inst = proton_updater.install_from_tarball(tar_path)
                self.assertTrue(inst["ok"], inst)
                self.assertEqual(inst["active_version"], "GE-Proton10-99")
                rb = proton_updater.rollback_runtime()
                self.assertTrue(rb["ok"], rb)
                self.assertEqual(rb["active_version"], "builtin")
            finally:
                (
                    proton_updater.PROTON_STATE_ROOT,
                    proton_updater.RUNTIMES_DIR,
                    proton_updater.ACTIVE_LINK,
                    proton_updater.PREVIOUS_LINK,
                    proton_updater.STATE_FILE,
                    proton_updater.BUILTIN_DIR,
                ) = orig

    def test_proton_runner_capabilities_and_headless_env(self) -> None:
        caps = closure_proton_runner.detect_runtime_capabilities()
        self.assertTrue(caps["integrated_os_subsystem"])
        self.assertTrue(caps["decoupled_updater_available"])
        self.assertTrue(caps["cardinal_self_healing_enabled"])
        with tempfile.TemporaryDirectory() as td:
            orig_root = closure_proton_runner.PREFIX_ROOT
            try:
                closure_proton_runner.PREFIX_ROOT = Path(td)
                _, env = closure_proton_runner.build_proton_env("unit-check")
                self.assertEqual(env.get("WINEDLLOVERRIDES"), "mscoree,mshtml=")
            finally:
                closure_proton_runner.PREFIX_ROOT = orig_root

    def test_integrity_checker_detects_core_tamper(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            core_f = tdp / "core.conf"
            core_f.write_text("OK=1\n", encoding="utf-8")
            checker = IntegrityChecker(CardinalConfig(integrity_manifest=tdp / "manifest.sha256"))
            checker.build_manifest([core_f])
            self.assertTrue(checker.verify().healthy)
            core_f.write_text("CORRUPTED=1\n", encoding="utf-8")
            self.assertFalse(checker.verify().healthy)


class TestZeroTerminalGUIAndHardwareConfigs(unittest.TestCase):
    def test_control_hub_7_tabs_and_arch_validators(self) -> None:
        self.assertEqual(len(closure_app_hub.TABS), 7)
        self.assertGreaterEqual(len(closure_app_hub.CURATED_APP_CATALOG), 8)
        self.assertIn("sshd.service", closure_app_hub.MANAGED_SERVICES)
        self.assertTrue(closure_app_hub.validate_package_name("docker"))
        self.assertTrue(closure_app_hub.validate_package_name("wpa_supplicant"))
        self.assertTrue(closure_app_hub.validate_package_name("lib32-vulkan-radeon"))
        self.assertFalse(closure_app_hub.validate_package_name("git; rm -rf /"))
        self.assertEqual(closure_app_hub.validate_firewall_port("443"), 443)
        self.assertIsNone(closure_app_hub.validate_firewall_port("7878"))
        self.assertIsNone(closure_app_hub.validate_firewall_port("99999"))

        with tempfile.TemporaryDirectory() as td:
            ok, _ = closure_app_hub.add_ssh_authorized_key("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKey user@closure", Path(td))
            self.assertTrue(ok)
            bad, _ = closure_app_hub.add_ssh_authorized_key("not-a-valid-key", Path(td))
            self.assertFalse(bad)

    def test_graphical_installer_archiso_disk_filter_and_polkit_argv(self) -> None:
        fake_lsblk = {
            "blockdevices": [
                {"name": "loop0", "type": "loop", "size": "1G"},
                {"name": "zram0", "type": "disk", "size": "8G"},
                {"name": "sr0", "type": "rom", "size": "2G"},
                {"name": "sdb", "type": "disk", "size": "16G", "children": [{"name": "sdb1", "mountpoint": "/run/archiso/bootmnt"}]},
                {"name": "sda", "type": "disk", "size": "256G", "model": "SATA SSD", "tran": "sata", "children": []},
            ]
        }
        disks = closure_installer_gui.filter_installable_disks(fake_lsblk)
        self.assertEqual([d["path"] for d in disks], ["/dev/sda"])
        self.assertEqual(closure_installer_gui.validate_install_params("/dev/sda", "closure-os", "closure", "pass123", "pass123"), [])
        self.assertTrue(closure_installer_gui.validate_install_params("sda", "bad host!", "ROOT", "12", "34"))

        argv = closure_installer_gui.build_install_argv("/dev/sda", "closure-os", "closure", "desktop")
        self.assertEqual(argv[0], "pkexec")
        self.assertEqual(argv[1], "/usr/local/bin/install-closure-os")
        self.assertIn("--yes", argv)
        self.assertIn("--password-stdin", argv)

    def test_4_category_launcher_polkit_dunst_chrome_and_hardware(self) -> None:
        cats = json.loads(subprocess.run([sys.executable, str(ROOT / "src" / "ui" / "closure_launcher.py"), "--list-categories"], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(cats["categories"], ["Applications", "Desktop", "Settings", "Programs"])
        self.assertEqual(cats["prompt"], ">_")
        dunst = (ROOT / "config" / "dunst" / "dunstrc").read_text(encoding="utf-8")
        self.assertIn("#e60026", dunst)
        pol = json.loads((ROOT / "config" / "browser" / "closure-memory-saver.json").read_text(encoding="utf-8"))
        self.assertTrue(pol["HighEfficiencyModeEnabled"])
        tlp = (ROOT / "config" / "system" / "tlp.conf").read_text(encoding="utf-8")
        for line in ("TLP_ENABLE=1", "CPU_BOOST_ON_AC=1", "CPU_BOOST_ON_BAT=0", "START_CHARGE_THRESH_AC=75", "STOP_CHARGE_THRESH_AC=80"):
            self.assertIn(line, tlp)
        pw = (ROOT / "config" / "system" / "pipewire-closure.conf").read_text(encoding="utf-8")
        self.assertIn("default.clock.rate          = 48000", pw)
        self.assertIn("default.clock.quantum       = 512", pw)
        bt = (ROOT / "config" / "system" / "wireplumber-bluetooth.conf").read_text(encoding="utf-8")
        for codec in ("sbc", "aac", "aptx", "ldac", "a2dp_sink", "hfp_hf"):
            self.assertIn(codec, bt)


if __name__ == "__main__":
    unittest.main(verbosity=2)
