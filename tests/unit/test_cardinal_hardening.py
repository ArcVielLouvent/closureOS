#!/usr/bin/env python3
"""Cardinal runs as root, so what it accepts over its socket is a security boundary."""

from __future__ import annotations

import asyncio
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src"))

from cardinal.cardinal_daemon import CardinalDaemon  # noqa: E402
from cardinal.config import CardinalConfig  # noqa: E402


class TestCardinalHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.ran = base / "ran"
        helper = base / "heal.sh"
        helper.write_text(f"#!/bin/sh\necho \"$@\" >> {self.ran}\n")
        helper.chmod(0o755)
        self.cfg = CardinalConfig(
            socket_path=base / "c.sock",
            state_file=base / "state.json",
            audit_log=base / "audit.jsonl",
            integrity_manifest=base / "none.sha256",
            recovery_script=helper,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_paths_with_traversal_never_reach_the_root_helper(self) -> None:
        daemon = CardinalDaemon(self.cfg)
        bad = [
            ("file", "/../../tmp/x/ld.so.preload"),
            ("file", "relative/path"),
            ("proton_prefix", "/home/a/.local/share/closure/proton-prefixes/../../../../../etc"),
        ]
        for fault, target in bad:
            res = asyncio.run(daemon.recovery.dispatch_recovery(fault, target))
            self.assertFalse(res.allowed, (fault, target))
        self.assertFalse(self.ran.exists())
        ok = asyncio.run(daemon.recovery.dispatch_recovery("file", "/etc/os-release"))
        self.assertTrue(ok.allowed and ok.succeeded)

    def test_socket_is_private_and_accepts_crash_loop_reports(self) -> None:
        async def scenario() -> tuple:
            daemon = CardinalDaemon(self.cfg)
            task = asyncio.create_task(daemon.run())
            for _ in range(100):
                if self.cfg.socket_path.exists():
                    break
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.05)
            mode = stat.S_IMODE(os.stat(self.cfg.socket_path).st_mode)

            async def ask(payload: dict) -> dict:
                reader, writer = await asyncio.open_unix_connection(str(self.cfg.socket_path))
                writer.write((json.dumps(payload) + "\n").encode())
                await writer.drain()
                reply = json.loads(await reader.readline())
                writer.close()
                return reply

            ack = await ask({"cmd": "report", "kind": "UPDATE_REGRESSION", "target": "quickshell"})
            state = await ask({"cmd": "status"})
            bogus = await ask({"cmd": "report", "kind": "rm -rf", "target": "x"})
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            return mode, ack, state, bogus

        mode, ack, state, bogus = asyncio.run(scenario())
        self.assertEqual(mode & 0o007, 0, oct(mode))
        self.assertTrue(ack["ok"])
        self.assertEqual(state["status"], "DEGRADED")
        self.assertEqual(state["recent_events"][-1]["kind"], "UPDATE_REGRESSION")
        self.assertIn("error", bogus)


if __name__ == "__main__":
    unittest.main()
