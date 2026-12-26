import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build" / "profile-permissions.sh"


class LivePermissionsTest(unittest.TestCase):
    """mkarchiso copies airootfs without file modes: what is not in file_permissions is not executable."""

    def test_every_staged_program_stays_executable_in_the_live_iso(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            subprocess.run(["bash", str(ROOT / "build" / "build-iso.sh"), "--stage", str(stage)],
                           check=True, capture_output=True, timeout=600)
            profiledef = Path(tmp) / "profiledef.sh"
            profiledef.write_text((ROOT / "archiso" / "profiledef.sh").read_text())
            subprocess.run(["bash", str(SCRIPT), str(stage), str(profiledef)], check=True, capture_output=True)
            out = subprocess.run(
                ["bash", "-c", 'declare -A file_permissions; source "$1"; '
                 'for f in "${!file_permissions[@]}"; do echo "$f ${file_permissions[$f]}"; done', "_", str(profiledef)],
                check=True, capture_output=True, text=True).stdout
            modes = dict(line.split(" ", 1) for line in out.splitlines())
            missing = [f"/{p.relative_to(stage)}" for p in stage.rglob("*")
                       if p.is_file() and not p.is_symlink() and os.access(p, os.X_OK)
                       and f"/{p.relative_to(stage)}" not in modes]
            self.assertEqual(missing, [])
            self.assertEqual(modes["/usr/local/bin/closure-shell-guard"], "0:0:755")
            # explicit entries of the profile keep their own mode
            self.assertEqual(modes["/etc/sudoers.d/closure"], "0:0:440")
            text = profiledef.read_text()
            self.assertEqual(len(re.findall(r'\["/usr/local/bin/closure-ws"\]', text)), 1)


if __name__ == "__main__":
    unittest.main()
