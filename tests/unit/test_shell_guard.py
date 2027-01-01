#!/usr/bin/env python3
"""The desktop shell must be restarted after a crash, but never in an endless loop."""

from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

GUARD = Path(__file__).resolve().parent.parent.parent / "shell" / "scripts" / "closure-shell-guard"


class TestShellGuard(unittest.TestCase):
    def run_guard(self, shell_body: str) -> tuple:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bindir = base / "bin"
            bindir.mkdir()
            fakes = {
                "shell": f'echo run >> "{base}/runs"\n{shell_body}',
                "notify-send": f'echo "$@" >> "{base}/notes"',
                "alacritty": f'echo open >> "{base}/terminal"',
                "python3": f'echo "$@" >> "{base}/reports"',
                "sleep": ":",
            }
            for name, body in fakes.items():
                path = bindir / name
                path.write_text(f"#!/bin/sh\n{body}\n")
                path.chmod(path.stat().st_mode | stat.S_IEXEC)
            env = {
                "PATH": f"{bindir}:{os.environ['PATH']}",
                "XDG_RUNTIME_DIR": tmp,
                "CLOSURE_SHELL_CMD": "shell",
                "BASE": tmp,
            }
            rc = subprocess.run(["sh", str(GUARD)], env=env, timeout=20).returncode

            def read(name: str) -> str:
                path = base / name
                return path.read_text() if path.exists() else ""

            import time

            for _ in range(100):  # the fallback terminal is started in the background
                if rc == 0 or read("terminal"):
                    break
                time.sleep(0.02)
            return rc, read("runs").count("run"), read("notes"), read("terminal"), read("reports")

    def test_crash_loop_trips_the_breaker(self) -> None:
        rc, runs, notes, terminal, reports = self.run_guard("exit 139")
        self.assertEqual((rc, runs), (1, 4))  # more than 3 crashes inside the window
        self.assertIn("crashed", notes)
        self.assertIn("open", terminal)
        self.assertIn("UPDATE_REGRESSION", reports)

    def test_clean_exit_ends_quietly(self) -> None:
        rc, runs, notes, _terminal, reports = self.run_guard("exit 0")
        self.assertEqual((rc, runs, notes, reports), (0, 1, "", ""))

    def test_requested_restarts_are_not_crashes(self) -> None:
        body = 'n=$(grep -c run "$BASE/runs"); [ "$n" -gt 8 ] && exit 0; : > "$BASE/closure/shell-restart"; exit 143'
        rc, runs, notes, _terminal, _reports = self.run_guard(body)
        self.assertEqual((rc, runs, notes), (0, 9, ""))

    def animations_off_for(self, driver: str = "", preset: str = "") -> str:
        with tempfile.TemporaryDirectory() as tmp:
            drm = Path(tmp) / "drm"
            if driver:
                (drm / "renderD128" / "device").mkdir(parents=True)
                (drm / "renderD128" / "device" / "driver").symlink_to(f"/sys/bus/pci/drivers/{driver}")
            env = {"PATH": os.environ["PATH"], "XDG_RUNTIME_DIR": tmp, "CLOSURE_DRM_DIR": str(drm),
                   "CLOSURE_SHELL_CMD": str(Path(tmp) / "shell")}
            if preset:
                env["CLOSURE_REDUCED_MOTION"] = preset
            Path(tmp, "shell").write_text(f'#!/bin/sh\nprintf %s "$CLOSURE_REDUCED_MOTION" > "{tmp}/value"\n')
            Path(tmp, "shell").chmod(0o755)
            subprocess.run(["sh", str(GUARD)], env=env, timeout=20, check=True)
            return Path(tmp, "value").read_text()

    def test_the_desktop_stands_still_when_the_processor_has_to_draw_everything(self) -> None:
        self.assertEqual(self.animations_off_for(), "1")  # safe graphics: no render node at all
        self.assertEqual(self.animations_off_for("virtio_gpu"), "1")
        self.assertEqual(self.animations_off_for("amdgpu"), "0")
        self.assertEqual(self.animations_off_for("i915"), "0")
        self.assertEqual(self.animations_off_for("amdgpu", preset="1"), "1")

    def shell_environment(self, preset: str = "") -> str:
        with tempfile.TemporaryDirectory() as tmp:
            env = {"PATH": os.environ["PATH"], "XDG_RUNTIME_DIR": tmp, "CLOSURE_SHELL_CMD": str(Path(tmp) / "shell")}
            if preset:
                env["QT_WAYLAND_FRAME_CALLBACK_TIMEOUT"] = preset
            Path(tmp, "shell").write_text(f'#!/bin/sh\nprintf %s "$QT_WAYLAND_FRAME_CALLBACK_TIMEOUT" > "{tmp}/value"\n')
            Path(tmp, "shell").chmod(0o755)
            subprocess.run(["sh", str(GUARD)], env=env, timeout=20, check=True)
            return Path(tmp, "value").read_text()

    def test_a_slow_compositor_does_not_make_the_shell_repaint_forever(self) -> None:
        # Qt treats a window as hidden when a frame takes over 100 ms, then repaints all of it when the frame
        # arrives: on a machine drawing with the processor that never ends
        self.assertEqual(self.shell_environment(), "10000")
        self.assertEqual(self.shell_environment(preset="250"), "250")

    def test_programs_started_from_the_desktop_do_not_inherit_the_shell_settings(self) -> None:
        apps = (GUARD.parent.parent / "Apps.qml").read_text()
        for name in ("MALLOC_ARENA_MAX", "MALLOC_MMAP_THRESHOLD_", "QT_WAYLAND_FRAME_CALLBACK_TIMEOUT"):
            self.assertIn(f'"-u", "{name}"', apps)


if __name__ == "__main__":
    unittest.main()
