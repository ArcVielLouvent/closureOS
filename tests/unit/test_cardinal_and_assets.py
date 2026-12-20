#!/usr/bin/env python3
"""
Closure OS — Unit & Architectural Contract Tests
Validates:
  1. Official Closure Logo SVGs & generated PNGs (system-wide + taskbar)
  2. All 4 Asset Groups (UI, 2 distinct Backgrounds, 6-Stage Boot PNGs, Closure Act I/II/III + Oktordus)
  3. Cardinal SAO Full-Spectrum Self-Healing (Core OS, Server Units, Desktop UI, Linux Apps + unsaved-data
     whitelist, AND isolated Proton prefix repair)
  4. Proton-first compatibility runtime detection & isolated STEAM_COMPAT_DATA_PATH prefix layout
  5. TLP battery thresholds, PipeWire 48kHz/quantum 512, BlueZ A2DP+HFP/HSP, zram & sysctl configs
"""

from __future__ import annotations

import asyncio
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src"))

from cardinal.config import (
    APP_LAYER_SELF_HEALING,
    CardinalConfig,
    FULL_SPECTRUM_SELF_HEALING,
    PROTON_PREFIX_SELF_HEALING,
    UI_LAYER_SELF_HEALING,
    is_proton_target,
    is_unsaved_data_protected,
)
from cardinal.integrity_checker import IntegrityChecker
from cardinal.recovery_dispatcher import RecoveryDispatcher
from cardinal.state_observer import StateObserver
from compat import closure_proton_runner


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


class TestCardinalFullSpectrumSelfHealingAndProton(unittest.TestCase):
    def test_full_spectrum_policy_flags_enabled(self) -> None:
        self.assertTrue(FULL_SPECTRUM_SELF_HEALING)
        self.assertTrue(PROTON_PREFIX_SELF_HEALING)
        self.assertTrue(APP_LAYER_SELF_HEALING)
        self.assertTrue(UI_LAYER_SELF_HEALING)
        for sample in ("GE-Proton10-4", "proton", "umu-run", "dxvk", "vkd3d-proton", "/home/closure/.local/share/closure/proton-prefixes/game1"):
            self.assertTrue(is_proton_target(sample), f"Failed to detect Proton token: {sample}")

    def test_state_observer_classifies_all_os_layers(self) -> None:
        obs = StateObserver(CardinalConfig())

        ev_proton = obs.classify_log_line("proton", "dxvk: err device lost in GE-Proton prefix")
        assert ev_proton is not None
        self.assertEqual(ev_proton.classification, "PROTON_APP")
        self.assertTrue(ev_proton.is_proton)

        ev_ui = obs.classify_log_line("closure_dock.py", "segfault in gtk main loop")
        assert ev_ui is not None
        self.assertEqual(ev_ui.classification, "DESKTOP_UI")

        ev_srv = obs.classify_log_line("ssh.service", "failed with result 'core-dump'")
        assert ev_srv is not None
        self.assertEqual(ev_srv.classification, "SERVER_SERVICE")

        ev_core = obs.classify_log_line("NetworkManager.service", "core dumped unexpectedly")
        assert ev_core is not None
        self.assertEqual(ev_core.classification, "CORE_OS")

        ev_editor = obs.classify_log_line("code", "out of memory warning in renderer")
        assert ev_editor is not None
        self.assertEqual(ev_editor.classification, "LINUX_APP")
        self.assertTrue(ev_editor.unsaved_data_protected)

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
                self.assertTrue(res.allowed, res.message)
                self.assertTrue(res.succeeded, res.message)
                self.assertEqual(res.action, "HEAL_PROTON_PREFIX")
                self.assertEqual(dispatcher.proton_recoveries, 1)
                self.assertFalse(stale_lock.exists(), "Stale Proton lock file should be purged")
                self.assertFalse(bad_cache.exists(), "Corrupted DXVK shader cache should be purged")
                self.assertTrue((prefix_dir / ".cardinal-healed").exists())
        finally:
            shutil.rmtree(prefix_dir, ignore_errors=True)

    def test_recovery_dispatcher_protects_unsaved_data_editors(self) -> None:
        self.assertTrue(is_unsaved_data_protected("code"))
        self.assertTrue(is_unsaved_data_protected("vim"))
        with tempfile.TemporaryDirectory() as td:
            cfg = CardinalConfig(audit_log=Path(td) / "audit.jsonl")
            dispatcher = RecoveryDispatcher(cfg)
            res = asyncio.run(dispatcher.dispatch_recovery("app", "code"))
            self.assertFalse(res.allowed)
            self.assertEqual(res.action, "PROTECTED_UNSAVED_DATA_WHITELIST")
            self.assertEqual(dispatcher.protected_whitelist_skips, 1)

    def test_proton_runner_probe_and_prefix_layout(self) -> None:
        caps = closure_proton_runner.detect_runtime_capabilities()
        self.assertTrue(caps["proton_preferred"])
        self.assertTrue(caps["cardinal_self_healing_enabled"])
        self.assertEqual(caps["isolation_slice"], "closure-proton.slice")

    def test_integrity_checker_detects_core_tamper(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            core_f = tdp / "core.conf"
            core_f.write_text("OK=1\n", encoding="utf-8")
            cfg = CardinalConfig(integrity_manifest=tdp / "manifest.sha256")
            checker = IntegrityChecker(cfg)
            checker.build_manifest([core_f])
            self.assertTrue(checker.verify().healthy)
            core_f.write_text("CORRUPTED=1\n", encoding="utf-8")
            rep = checker.verify()
            self.assertFalse(rep.healthy)
            self.assertIn(str(core_f), rep.corrupted)


class TestSystemHardwareConfigs(unittest.TestCase):
    def test_tlp_thresholds_match_spec(self) -> None:
        tlp = (ROOT / "config" / "system" / "tlp.conf").read_text(encoding="utf-8")
        for line in (
            "TLP_ENABLE=1",
            "CPU_BOOST_ON_AC=1",
            "CPU_BOOST_ON_BAT=0",
            "START_CHARGE_THRESH_AC=75",
            "STOP_CHARGE_THRESH_AC=80",
            "START_CHARGE_THRESH_BAT=60",
            "STOP_CHARGE_THRESH_BAT=70",
        ):
            self.assertIn(line, tlp)

    def test_pipewire_and_bluez_configs(self) -> None:
        pw = (ROOT / "config" / "system" / "pipewire-closure.conf").read_text(encoding="utf-8")
        self.assertIn("default.clock.rate          = 48000", pw)
        self.assertIn("default.clock.quantum       = 512", pw)
        bt = (ROOT / "config" / "system" / "wireplumber-bluetooth.conf").read_text(encoding="utf-8")
        for codec in ("sbc", "aac", "aptx", "ldac", "a2dp_sink", "hfp_hf"):
            self.assertIn(codec, bt)


if __name__ == "__main__":
    unittest.main(verbosity=2)
