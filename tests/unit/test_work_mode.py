"""The Control Hub must show which work mode is active (field report 2026-12-28: changing it looked like nothing)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from compat.closure_app_hub import (  # noqa: E402
    active_work_mode,
    load_saved_mode,
    mode_detail,
    on_ac_power,
    save_work_mode,
)


class ActiveMode(unittest.TestCase):
    def test_game_freeze_wins_over_what_was_saved(self) -> None:
        self.assertEqual(active_work_mode({"mode": "battery", "boot": "a"}, True, True, "a"), "gaming")

    def test_saved_choice_of_this_boot_is_shown(self) -> None:
        self.assertEqual(active_work_mode({"mode": "battery", "boot": "a"}, False, True, "a"), "battery")

    def test_after_a_reboot_the_power_source_decides(self) -> None:
        saved = {"mode": "battery", "boot": "old"}
        self.assertEqual(active_work_mode(saved, False, True, "new"), "productivity")
        self.assertEqual(active_work_mode({}, False, False, "new"), "battery")

    def test_saved_gaming_without_freeze_is_not_shown_as_gaming(self) -> None:
        self.assertEqual(active_work_mode({"mode": "gaming", "boot": "a"}, False, True, "a"), "productivity")

    def test_save_and_load(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sub" / "work-mode.json"
            save_work_mode(path, "battery", "boot-1")
            self.assertEqual(load_saved_mode(path), {"mode": "battery", "boot": "boot-1"})
            path.write_text("garbage", encoding="utf-8")
            self.assertEqual(load_saved_mode(path), {})

    def test_power_source(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            self.assertTrue(on_ac_power(base))  # a desktop PC has no battery
            (base / "ADP0").mkdir()
            (base / "ADP0" / "type").write_text("Mains\n", encoding="utf-8")
            (base / "ADP0" / "online").write_text("0\n", encoding="utf-8")
            self.assertFalse(on_ac_power(base))
            (base / "ADP0" / "online").write_text("1\n", encoding="utf-8")
            self.assertTrue(on_ac_power(base))

    def test_detail_names_the_real_governor(self) -> None:
        text = mode_detail("gaming", "performance", True)
        self.assertIn("frozen", text)
        self.assertIn("performance", text)
        self.assertIn("charger", text)


if __name__ == "__main__":
    unittest.main()
