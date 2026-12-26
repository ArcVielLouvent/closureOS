"""In-place update: package split must not touch foreign files; downloads are verified."""
import hashlib
import io
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "system"))
sys.path.insert(0, str(ROOT / "packaging"))

import closure_update  # noqa: E402
import split  # noqa: E402


def fake_release(root: Path, content: bytes, listed_sha: str) -> None:
    (root / "a-1-1-any.pkg.tar.zst").write_bytes(content)
    desc = f"%FILENAME%\na-1-1-any.pkg.tar.zst\n\n%SHA256SUM%\n{listed_sha}\n".encode()
    with tarfile.open(root / "closure-os.db", "w:gz") as tar:
        info = tarfile.TarInfo("a-1-1/desc")
        info.size = len(desc)
        tar.addfile(info, io.BytesIO(desc))


class Repo(unittest.TestCase):
    def run_refresh(self, content: bytes, sha: str):
        with tempfile.TemporaryDirectory() as td:
            release, cache = Path(td) / "release", Path(td) / "cache/repo"
            release.mkdir()
            cache.mkdir(parents=True)
            (cache / "keep").write_text("previous good state")
            fake_release(release, content, sha)
            fetch = lambda name, target: target.write_bytes((release / name).read_bytes())
            try:
                closure_update.refresh_repo(fetch, cache)
                return None, sorted(p.name for p in cache.iterdir())
            except closure_update.UpdateError as exc:
                return exc, sorted(p.name for p in cache.iterdir())

    def test_verified_release_replaces_the_cache(self):
        err, files = self.run_refresh(b"pkg", hashlib.sha256(b"pkg").hexdigest())
        self.assertIsNone(err)
        self.assertEqual(files, ["a-1-1-any.pkg.tar.zst", "closure-os.db"])

    def test_corrupt_download_keeps_the_previous_repo(self):
        err, files = self.run_refresh(b"tampered", hashlib.sha256(b"pkg").hexdigest())
        self.assertIsNotNone(err)
        self.assertEqual(files, ["keep"])


class Split(unittest.TestCase):
    def test_foreign_and_state_files_are_never_packaged(self):
        for rel in ("etc/os-release", "etc/pacman.conf", "etc/tlp.conf", "etc/sudoers.d/closure",
                    "etc/plymouth/plymouthd.conf", "etc/closure-os/active-mode.json", "etc/mkinitcpio.d/linux-zen.preset",
                    "var/lib/closure-os/proton/state.json"):
            self.assertIsNone(split.owner(rel), rel)

    def test_pinned_mirrorlist_keeps_versions_from_the_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage, out = Path(tmp) / "stage", Path(tmp) / "out"
            for rel in ("usr/local/bin/closure-x", "etc/xdg/labwc/rc.xml", "usr/share/themes/x/themerc"):
                (stage / rel).parent.mkdir(parents=True, exist_ok=True)
                (stage / rel).write_text("x")
            subprocess.run([sys.executable, str(ROOT / "packaging/split.py"), str(stage), str(out), "2026/12/23"],
                           check=True, capture_output=True)
            lines = (out / "mirrorlist/etc/pacman.d/closure-mirrorlist").read_text().splitlines()
        servers = [line for line in lines if line.startswith("Server")]
        self.assertEqual(servers, ["Server = https://archive.archlinux.org/repos/2026/12/23/$repo/os/$arch"])
        caches = [line for line in lines if line.startswith("CacheServer")]
        self.assertEqual(caches, ["CacheServer = https://geo.mirror.pkgbuild.com/$repo/os/$arch"])

    def test_closure_files_have_an_owner(self):
        self.assertEqual(split.owner("usr/lib/closure-os/compat/closure_gpu.py"), "core")
        self.assertEqual(split.owner("etc/xdg/quickshell/prts/shell.qml"), "shell")
        self.assertEqual(split.owner("usr/share/plymouth/themes/prts-crimson/x.script"), "themes")


if __name__ == "__main__":
    unittest.main()
