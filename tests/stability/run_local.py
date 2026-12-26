#!/usr/bin/env python3
"""Stress, fuzz, concurrency and crash-recovery tests of the Cardinal daemon on any Linux PC (no VM needed).

    python3 tests/stability/run_local.py [--fuzz-seconds 60] [--rounds 5]
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def rss_mb(pid: int) -> float:
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024
    return 0.0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fuzz-seconds", type=int, default=60)
    ap.add_argument("--rounds", type=int, default=5)
    args = ap.parse_args()
    failures = []

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), CARDINAL_SOCKET=str(tmp_path / "c.sock"),
                   CARDINAL_STATE_FILE=str(tmp_path / "state.json"), CARDINAL_AUDIT_LOG=str(tmp_path / "audit.jsonl"),
                   CARDINAL_RECOVERY_SCRIPT="/bin/true", CARDINAL_UPDATE_MARKER=str(tmp_path / "marker.json"),
                   CARDINAL_INTEGRITY_MANIFEST=str(tmp_path / "none"), CARDINAL_CGROUP_ROOT=str(tmp_path / "cg"))
        log = (tmp_path / "daemon.log").open("wb")

        def start() -> subprocess.Popen:
            (tmp_path / "c.sock").unlink(missing_ok=True)
            proc = subprocess.Popen([sys.executable, "-m", "cardinal.cardinal_daemon"], env=env,
                                    stdout=log, stderr=subprocess.STDOUT)
            for _ in range(100):
                if (tmp_path / "c.sock").exists():
                    return proc
                time.sleep(0.1)
            raise RuntimeError("daemon did not start: " + (tmp_path / "daemon.log").read_text()[-800:])

        def checks(*what: str) -> None:
            res = subprocess.run([sys.executable, str(ROOT / "tests/stability/guest_checks.py"), *what],
                                 env=env, capture_output=True, text=True, timeout=1200)
            line = next((ln for ln in res.stdout.splitlines() if ln.startswith("CLXRESULT ")), "")
            if not line:
                failures.append(f"{what}: {res.stderr[-400:]}")
                return
            for item in json.loads(line[10:]):
                print(f"[{'PASS' if item['ok'] else 'FAIL'}] {item['name']} {item['detail'][:100]}", flush=True)
                if not item["ok"]:
                    failures.append(item["name"])

        daemon = start()
        time.sleep(1)
        base = rss_mb(daemon.pid)
        for round_no in range(args.rounds):
            checks("concurrency")
        checks("fuzz", str(args.fuzz_seconds))
        time.sleep(2)
        grown = rss_mb(daemon.pid) - base
        fds = len(list(Path(f"/proc/{daemon.pid}/fd").iterdir()))
        print(f"daemon memory {base:.1f} -> {base + grown:.1f} MB, open descriptors {fds}")
        if grown > 60:
            failures.append(f"memory grew by {grown:.0f} MB")
        if fds > 64:
            failures.append(f"descriptor leak: {fds}")

        for cycle in range(5):  # crash recovery: the next start must work with whatever was left behind
            daemon.send_signal(signal.SIGKILL)
            daemon.wait()
            (tmp_path / "state.json").write_bytes(b'{"status": "HEAL' if cycle % 2 else os.urandom(64))
            daemon = start()
        checks("concurrency")
        daemon.send_signal(signal.SIGTERM)
        if daemon.wait(timeout=20) != 0:
            failures.append(f"daemon exit status {daemon.returncode} on SIGTERM")
        log.close()
        text = (tmp_path / "daemon.log").read_text(errors="ignore")
        if "Traceback" in text:
            failures.append("traceback in daemon log: " + text[text.index("Traceback"):][:1500])

    print("\n" + ("ALL LOCAL STABILITY TESTS PASSED" if not failures else "FAILED:\n" + "\n".join(failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
