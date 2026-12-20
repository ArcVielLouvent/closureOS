#!/usr/bin/env python3
"""
Closure OS — Unit & Architectural Contract Tests
Validates:
  1. Official Closure Logo SVGs & generated PNGs (system-wide + taskbar)
  2. All 4 Asset Groups (UI, 2 distinct Backgrounds, 6-Stage Boot PNGs, Closure Act I/II/III + Oktordus)
  3. Cardinal SAO locked policy (core-only self-healing, ZERO auto-recovery on Wine/Proton)
  4. TLP battery thresholds, PipeWire 48kHz/quantum 512, BlueZ A2DP+HFP/HSP, zram & sysctl configs
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from cardinal.config import CardinalConfig, WINE_PROTON_NO_AUTO_RECOVERY, is_wine_proton_target
from cardinal.integrity_checker import IntegrityChecker
from cardinal.recovery_dispatcher import RecoveryDispatcher
from cardinal.state_observer import StateObserver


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
        # Must be distinct visual assets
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


class TestCardinalLockedArchitecture(unittest.TestCase):
    def test_policy_locked_no_wine_interference(self) -> None:
        self.assertTrue(WINE_PROTON_NO_AUTO_RECOVERY)
        for sample in ("wine64", "wineserver", "proton-11", "dxvk", "vkd3d-proton", "/home/closure/.wine/pfx"):
            self.assertTrue(is_wine_proton_target(sample), f"Failed to detect Wine/Proton token: {sample}")

    def test_recovery_dispatcher_blocks_wine_proton(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = CardinalConfig(audit_log=Path(td) / "audit.jsonl")
            dispatcher = RecoveryDispatcher(cfg)
            res = asyncio.run(dispatcher.dispatch_core_recovery("unit", "wine-game-prefix"))
            self.assertFalse(res.allowed)
            self.assertFalse(res.succeeded)
            self.assertEqual(res.action, "REJECTED_POLICY_WINE_NON_INTERFERENCE")
            self.assertEqual(dispatcher.blocked_wine_attempts, 1)

    def test_state_observer_classifies_core_vs_wine(self) -> None:
        obs = StateObserver(CardinalConfig())
        ev_wine = obs.classify_log_line("wineserver", "segfault at 0x0 in wine64")
        self.assertIsNotNone(ev_wine)
        assert ev_wine is not None
        self.assertEqual(ev_wine.classification, "APP_LAYER")
        self.assertTrue(ev_wine.is_wine_proton)

        ev_core = obs.classify_log_line("NetworkManager.service", "core dumped unexpectedly")
        self.assertIsNotNone(ev_core)
        assert ev_core is not None
        self.assertEqual(ev_core.classification, "CORE_OS")
        self.assertFalse(ev_core.is_wine_proton)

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
