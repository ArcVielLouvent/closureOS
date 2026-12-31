"""Every file the desktop shell loads from /usr/share/closure-os must be put there by the build."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packaging"))
import split  # noqa: E402

THEME = (ROOT / "shell/Theme.qml").read_text()
BUILD = (ROOT / "build/build-iso.sh").read_text()


class PackagedAssets(unittest.TestCase):
    def test_every_share_folder_of_the_shell_is_built(self):
        folders = re.findall(r'shareDir \+ "/([a-z]+)/"', THEME)
        self.assertIn("companion", folders)
        for folder in folders:
            self.assertRegex(BUILD, rf'"\$\{{SHARE\}}/{folder}/"', f"build-iso.sh never fills {folder}/")
            self.assertEqual(split.owner(f"usr/share/closure-os/{folder}/x.png"), "themes", folder)

    def test_companion_manifest_matches_the_acts_and_the_files(self):
        manifest = json.loads((ROOT / "assets/companion/companion.json").read_text())
        for key in re.findall(r'key: "(act\w+)"', THEME):
            self.assertIn(key, manifest)
            entry = manifest[key]
            for name in [entry["body"], *(d["file"] for d in entry["drones"])]:
                self.assertTrue((ROOT / "assets/companion" / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
