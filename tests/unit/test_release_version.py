"""Releases are numbered MAJOR.MINOR.PATCH, never twice, and pacman sees each one as newer."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from release_version import next_version  # noqa: E402

OLD = ["refs/tags/v1.0.0-20261228-b0a5213", "refs/tags/repo"]


class ReleaseVersionTest(unittest.TestCase):
    def test_uses_the_version_file_when_that_tag_is_free(self):
        self.assertEqual(next_version("1.1.0\n", OLD), "1.1.0")

    def test_takes_the_next_patch_when_it_is_taken(self):
        tags = OLD + ["abc\trefs/tags/v1.1.0", "abd\trefs/tags/v1.1.1^{}", "refs/tags/v1.2.0"]
        self.assertEqual(next_version("1.1.0", tags), "1.1.2")
        self.assertEqual(next_version("1.3.0", tags), "1.3.0")

    def test_rejects_anything_else(self):
        with self.assertRaises(ValueError):
            next_version("1.0.0-abc1234", [])

    def test_version_file_has_a_changelog_entry(self):
        version = (ROOT / "VERSION").read_text().strip()
        self.assertIn(f"\n## {version}\n", (ROOT / "CHANGELOG.md").read_text())

    def test_packages_compare_newer_than_the_date_numbered_ones(self):
        # installed systems carry packages numbered like 20261228.1200: only an epoch lets 1.x replace them
        pkgbuild = (ROOT / "packaging" / "PKGBUILD").read_text()
        self.assertRegex(pkgbuild, r"(?m)^epoch=1$")
        repo = (ROOT / "packaging" / "build-repo.sh").read_text()
        # GitHub renames release files that contain ':', so the epoch must not stay in the file name
        self.assertTrue(re.search(r"\$\{pkg//:/\.\}|\$\{file//:/\.\}", repo))


if __name__ == "__main__":
    unittest.main()
