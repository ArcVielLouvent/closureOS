#!/usr/bin/env python3
"""
Closure OS — Unit & Architectural Contract Tests
Validates:
  1. Official Closure Logo SVGs & generated PNGs (system-wide + taskbar)
  2. All 4 Asset Groups (UI, 2 distinct Backgrounds, 6-Stage Boot PNGs, Closure Act I/II/III + Oktordus)
  3. Cardinal SAO Full-Spectrum Self-Healing (Core OS, Debian package, Server Units, Desktop UI,
     Linux Apps + unsaved-data whitelist, cgroup.freeze Gaming Mode, AND isolated Proton prefix repair)
  4. Integrated OS-Level Proton Subsystem (`binfmt_misc`, MIME handler, AND decoupled independent
     atomic Proton updater with version slots & rollback separate from OS updates)
  5. Complete UI & Multitasking configs (TopBar 0-4, 4-Category Rofi, Dunst, 9-Profile Chrome Memory Saver, TLP, PipeWire, BlueZ)
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src"))

from cardinal.config import (
    APP_LAYER_SELF_HEALING,
    CardinalConfig,
    FULL_SPECTRUM_SELF_HEALING,
    PACKAGE_SELF_HEALING,
    PROTON_PREFIX_SELF_HEALING,
    UI_LAYER_SELF_HEALING,
    is_proton_target,
    is_unsaved_data_protected,
)
from cardinal.containment_controller import ContainmentController
from cardinal.integrity_checker import IntegrityChecker
from cardinal.recovery_dispatcher import RecoveryDispatcher
from cardinal.state_observer import StateObserver
from compat import closure_proton_runner, proton_updater


class TestClosureAssetsAndBranding(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_assets.py")], check=True)

    def test_official_logo_svgs_and_pngs(self) -> None:
        self.assertTrue((ROOT / "assets" / "logo" / "closure-logo.svg").exists())
        self.assertTrue((ROOT / "assets" / "logo" / "closure-logo-taskbar.svg").exists())
        icons_dir = ROOT / "build" / "generated_assets" / "icons"
        for sz in (16, 32, 48, 64, 128, 256, 512):
            self.assertTrue((icons_dir / f"closure-logo-{sz}.png").exists())
            self.assertTrue((icons_dir / f"closure-logo-taskbar-{sz}.png").exists())

    def test_separate_desktop_and_auth_backgrounds(self) -> None:
        bg_dir = ROOT / "build" / "generated_assets" / "bg"
        desk = bg_dir / "desktop-default.png"
        auth = bg_dir / "auth-geometric-red.png"
        self.assertTrue(desk.exists())
        self.assertTrue(auth.exists())
        self.assertNotEqual(desk.read_bytes(), auth.read_bytes())

    def test_six_boot_stages_and_plymouth_script(self) -> None:
        ply_dir = ROOT / "build" / "generated_assets" / "plymouth"
        expected = [
            "stage-01-init-slash.png",
            "stage-02-init-emblem.png",
            "stage-03-loading.png",
            "stage-04-reveal-starburst.png",
            "stage-05-reveal-wide.png",
            "stage-06-handoff-desktop.png",
        ]
        for fname in expected:
            self.assertTrue((ply_dir / fname).exists(), f"Missing boot stage: {fname}")
        script = (ROOT / "plymouth" / "closure-boot" / "closure-boot.script").read_text(encoding="utf-8")
        for fname in expected:
            self.assertIn(fname, script)

    def test_characters_and_oktordus_assets(self) -> None:
        cdir = ROOT / "build" / "generated_assets" / "characters"
        for fname in ("closure-act1.png", "closure-act2.png", "closure-act3.png", "oktordus.png"):
            self.assertTrue((cdir / fname).exists(), f"Missing character/drone asset: {fname}")


class TestCardinalFullSpectrumSelfHealingAndIntegratedProton(unittest.TestCase):
    def test_full_spectrum_policy_flags_enabled(self) -> None:
        self.assertTrue(FULL_SPECTRUM_SELF_HEALING)
        self.assertTrue(PROTON_PREFIX_SELF_HEALING)
        self.assertTrue(APP_LAYER_SELF_HEALING)
        self.assertTrue(UI_LAYER_SELF_HEALING)
        self.assertTrue(PACKAGE_SELF_HEALING)
        for sample in ("GE-Proton10-4", "proton", "umu-run", "dxvk", "vkd3d-proton", "/home/closure/.local/share/closure/proton-prefixes/game1"):
            self.assertTrue(is_proton_target(sample))

    def test_state_observer_classifies_all_os_layers(self) -> None:
        obs = StateObserver(CardinalConfig())
        self.assertEqual(obs.classify_log_line("proton", "dxvk: err device lost").classification, "PROTON_APP")  # type: ignore[union-attr]
        self.assertEqual(obs.classify_log_line("closure_topbar.py", "segfault in gtk").classification, "DESKTOP_UI")  # type: ignore[union-attr]
        self.assertEqual(obs.classify_log_line("ssh.service", "failed with result 'core-dump'").classification, "SERVER_SERVICE")  # type: ignore[union-attr]
        self.assertEqual(obs.classify_log_line("NetworkManager.service", "core dumped").classification, "CORE_OS")  # type: ignore[union-attr]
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
            # Core slice must NEVER be frozen
            refused = ctrl.freeze_slice("system.slice")
            self.assertFalse(refused.applied)
            self.assertEqual(refused.action, "REJECTED_CORE_FREEZE")

            # Gaming mode freezes closure-background.slice and boosts Proton CPUWeight
            on = ctrl.set_gaming_mode(True)
            self.assertTrue(on["gaming_mode"])
            self.assertEqual((cg / "closure-background.slice" / "cgroup.freeze").read_text().strip(), "1")
            self.assertEqual((cg / "closure-proton.slice" / "cpu.weight").read_text().strip(), "160")

            off = ctrl.set_gaming_mode(False)
            self.assertFalse(off["gaming_mode"])
            self.assertEqual((cg / "closure-background.slice" / "cgroup.freeze").read_text().strip(), "0")

    def test_recovery_dispatcher_heals_isolated_proton_prefix(self) -> None:
        helper = ROOT / "src" / "cardinal" / "recovery" / "heal_core.sh"
        os.chmod(helper, os.stat(helper).st_mode | stat.S_IXUSR)

        prefix_dir = Path("/tmp/closure-proton-unit-test")
        if prefix_dir.exists():
            shutil.rmtree(prefix_dir)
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
                self.assertFalse(stale_lock.exists())
                self.assertFalse(bad_cache.exists())
                self.assertTrue((prefix_dir / ".cardinal-healed").exists())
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
        # Verify OS-level binfmt_misc & MIME integration configs exist
        binfmt = (ROOT / "config" / "system" / "binfmt-closure-proton.conf").read_text(encoding="utf-8")
        self.assertIn(":closure-proton-pe:M::MZ::/usr/libexec/closure-os/proton-binfmt-exec:OC", binfmt)
        desktop = (ROOT / "config" / "system" / "closure-proton-handler.desktop").read_text(encoding="utf-8")
        self.assertIn("application/x-ms-dos-executable", desktop)

        # Test atomic tarball install, active symlink switch, and rollback completely decoupled from OS
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            state_root = tdp / "state"
            builtin_dir = tdp / "builtin"
            builtin_dir.mkdir(parents=True)
            (builtin_dir / "proton").write_text("#!/bin/sh\necho builtin\n", encoding="utf-8")

            # Build a synthetic GE-Proton tarball
            src_rel = tdp / "stage" / "GE-Proton10-99"
            src_rel.mkdir(parents=True)
            (src_rel / "proton").write_text("#!/bin/sh\necho ge-proton-10-99\n", encoding="utf-8")
            (src_rel / "version").write_text("GE-Proton10-99\n", encoding="utf-8")
            tar_path = tdp / "GE-Proton10-99.tar.gz"
            with tarfile.open(tar_path, "w:gz") as tf:
                tf.add(src_rel, arcname="GE-Proton10-99")

            orig_root, orig_rt, orig_act, orig_prev, orig_st, orig_bi = (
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

                sw_init = proton_updater.switch_runtime("builtin")
                self.assertTrue(sw_init["ok"])
                inst = proton_updater.install_from_tarball(tar_path)
                self.assertTrue(inst["ok"], inst)
                self.assertEqual(inst["active_version"], "GE-Proton10-99")
                self.assertEqual(proton_updater.ACTIVE_LINK.resolve().name, "GE-Proton10-99")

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
                ) = (orig_root, orig_rt, orig_act, orig_prev, orig_st, orig_bi)

    def test_proton_runner_capabilities_and_prefix_config(self) -> None:
        caps = closure_proton_runner.detect_runtime_capabilities()
        self.assertTrue(caps["integrated_os_subsystem"])
        self.assertTrue(caps["decoupled_updater_available"])
        self.assertTrue(caps["cardinal_self_healing_enabled"])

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


class TestUIAndSystemHardwareConfigs(unittest.TestCase):
    def test_4_category_rofi_launcher_and_dunst(self) -> None:
        rasi = (ROOT / "config" / "rofi" / "closure.rasi").read_text(encoding="utf-8")
        for cat in ("Aplikasi", "Desktop", "Pengaturan", "Program", ">_"):
            self.assertIn(cat, rasi)
        dunst = (ROOT / "config" / "dunst" / "dunstrc").read_text(encoding="utf-8")
        self.assertIn("#e60026", dunst)
        self.assertIn("#0b0b0b", dunst)

    def test_chrome_9_profile_memory_saver_policy(self) -> None:
        pol = json.loads((ROOT / "config" / "browser" / "closure-memory-saver.json").read_text(encoding="utf-8"))
        self.assertTrue(pol["HighEfficiencyModeEnabled"])
        self.assertFalse(pol["BackgroundModeEnabled"])

    def test_tlp_pipewire_and_bluez_configs(self) -> None:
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
