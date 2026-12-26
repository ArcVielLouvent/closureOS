#!/usr/bin/env python3
"""Pure helpers behind the Control Hub's Wi-Fi list and app store."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

from compat.closure_app_hub import (  # noqa: E402
    describe_event,
    describe_reply,
    parse_nmcli_wifi,
    parse_pacman_search,
    wifi_connect_argv,
)


class TestWifiList(unittest.TestCase):
    def test_colons_in_ssid_duplicates_and_order(self) -> None:
        out = "Cafe\\: Lantai 2:40:WPA2:no\nHome:55:WPA2:no\nHome:80:WPA2:yes\n:90:WPA2:no\nOpenNet:70::no\n"
        rows = parse_nmcli_wifi(out)
        self.assertEqual([r.ssid for r in rows], ["Home", "OpenNet", "Cafe: Lantai 2"])
        self.assertTrue(rows[0].active)
        self.assertEqual(rows[0].signal, 80)
        self.assertEqual(rows[1].security, "Open")

    def test_connect_argv(self) -> None:
        self.assertEqual(wifi_connect_argv("A B", ""), ["nmcli", "--wait", "20", "dev", "wifi", "connect", "A B"])
        self.assertEqual(wifi_connect_argv("x", "p w")[-2:], ["password", "p w"])


class TestPacmanSearch(unittest.TestCase):
    def test_parse(self) -> None:
        out = ("extra/vlc 3.0.21-3 [installed]\n    Multi-platform media player\n"
               "extra/vlc-plugin-x 1.0-1 (grp)\n    Plugin\n")
        rows = parse_pacman_search(out)
        self.assertEqual([(r.name, r.installed) for r in rows], [("vlc", True), ("vlc-plugin-x", False)])
        self.assertEqual(rows[0].description, "Multi-platform media player")
        self.assertEqual(rows[0].repo, "extra")


if __name__ == "__main__":
    unittest.main()


class TestCardinalText(unittest.TestCase):
    def test_replies(self) -> None:
        self.assertEqual(describe_reply({"succeeded": True, "action": "HEAL_UI"}), "done")
        self.assertIn("failed", describe_reply({"succeeded": False, "message": "boom"}))
        self.assertEqual(describe_reply({"applied": True, "action": "freeze"}), "done")
        self.assertIn("all intact", describe_reply({"healthy": True, "checked": 3}))
        self.assertIn("not running", describe_reply({"status": "OFFLINE", "error": "x"}))

    def test_events(self) -> None:
        self.assertEqual(describe_event({"ts": 0, "gaming_mode": True})[0], "Game Freeze")
        kind, _t, target, action = describe_event({"action": "HEAL_UI", "target": "qs", "succeeded": False})
        self.assertEqual((kind, target), ("Repair", "qs"))
        self.assertIn("failed", action)
