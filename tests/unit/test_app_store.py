#!/usr/bin/env python3
"""App store: one catalogue over Arch, Flathub and Windows recipes; one isolated prefix per program."""

from __future__ import annotations

import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src" / "compat"))

import closure_proton_runner as runner  # noqa: E402
import closure_store as store  # noqa: E402


class TestOnePrefixPerProgram(unittest.TestCase):
    def test_a_distinct_name_is_the_prefix(self) -> None:
        self.assertEqual(runner.prefix_for("/home/u/Downloads/Zap_2.1.exe"), "zap_2.1")

    def test_two_installers_called_setup_never_share_a_prefix(self) -> None:
        first = runner.prefix_for("/home/u/Downloads/setup.exe")
        second = runner.prefix_for("/run/media/u/disk/Downloads/setup.exe")
        self.assertNotEqual(first, second)
        self.assertTrue(first.startswith("setup-"))

    def test_a_generic_name_takes_the_folder_of_the_program(self) -> None:
        self.assertEqual(runner.prefix_for("/home/u/Games/Stardew Valley/launcher.exe"), "stardew-valley")

    def test_a_program_already_inside_a_prefix_stays_in_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runner, "PREFIX_ROOT", Path(tmp)):
            exe = Path(tmp) / "win-steam" / "pfx" / "drive_c" / "Program Files (x86)" / "Steam" / "steam.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"MZ")
            self.assertEqual(runner.prefix_for(str(exe)), "win-steam")


class TestComponents(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.compat = Path(self.tmp.name)
        self.calls: list = []
        self.failing: set = set()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _run(self, argv, **kwargs):
        self.calls.append(argv[-1])
        return SimpleNamespace(returncode=1 if argv[-1] in self.failing else 0)

    def _ensure(self, engine="proton-integrated-wow64", verbs=(), dxvk=False):
        with mock.patch.object(runner.shutil, "which", return_value="/usr/bin/winetricks"):
            runner.ensure_components(self.compat, {}, engine, "/usr/bin/wine", verbs, dxvk, run=self._run)

    def test_installed_once_when_the_prefix_is_first_used(self) -> None:
        self._ensure()
        self._ensure()
        self.assertEqual(self.calls, ["corefonts", "vcrun2022"])

    def test_dxvk_only_when_the_graphics_card_can(self) -> None:
        self._ensure(dxvk=True)
        self.assertIn("dxvk", self.calls)

    def test_a_download_that_fails_is_retried_but_not_forever(self) -> None:
        self.failing = {"vcrun2022"}
        for _ in range(6):
            self._ensure()
        self.assertEqual(self.calls.count("vcrun2022"), runner.MAX_COMPONENT_ATTEMPTS)
        self.assertEqual(self.calls.count("corefonts"), 1)

    def test_recipe_components_are_added_to_an_existing_prefix(self) -> None:
        self._ensure()
        self._ensure(verbs=["d3dcompiler_43"])
        self.assertEqual(self.calls, ["corefonts", "vcrun2022", "d3dcompiler_43"])

    def test_proton_ships_its_own_components(self) -> None:
        self._ensure(engine="proton")
        self.assertEqual(self.calls, [])

    def test_dxvk_dlls_are_switched_off_on_a_pc_without_vulkan(self) -> None:
        (self.compat / "components.json").write_text(json.dumps({"installed": ["dxvk"]}))
        env = {"WINEDLLOVERRIDES": "mscoree,mshtml=", "PROTON_USE_WINED3D": "1"}
        runner.apply_dxvk_override(self.compat, env)
        self.assertIn("d3d11", env["WINEDLLOVERRIDES"])
        self.assertTrue(env["WINEDLLOVERRIDES"].startswith("mscoree,mshtml="))


class TestFlathub(unittest.TestCase):
    PAYLOAD = {"hits": [
        {"app_id": "org.gimp.GIMP", "name": "GIMP", "summary": "Images", "arches": ["x86_64", "aarch64"]},
        {"app_id": "org.arm.Only", "name": "Arm only", "summary": "", "arches": ["aarch64"]},
        {"app_id": "not an id; rm -rf", "name": "Bad", "summary": ""},
    ]}

    def test_only_installable_apps_with_a_real_id(self) -> None:
        apps = store.flathub_apps(self.PAYLOAD, installed={"org.gimp.GIMP"})
        self.assertEqual([a.id for a in apps], ["org.gimp.GIMP"])
        self.assertTrue(apps[0].installed)
        self.assertEqual(apps[0].platform, "LINUX")

    def test_search_posts_the_query(self) -> None:
        seen = {}

        def opener(url, data=None, timeout=0):
            seen.update(url=url, body=json.loads(data))
            return io.BytesIO(json.dumps(self.PAYLOAD).encode())

        store.flathub_search("gimp", set(), opener=opener)
        self.assertEqual(seen["url"], "https://flathub.org/api/v2/search")
        self.assertEqual(seen["body"]["query"], "gimp")


class TestRecipes(unittest.TestCase):
    def test_every_shipped_recipe_is_complete_and_safe(self) -> None:
        recipes = store.load_recipes()
        ids = [r["id"] for r in recipes]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(recipes), 8)
        self.assertEqual(len(recipes), len(json.loads(store.RECIPES_FILE.read_text())["recipes"]))
        for recipe in recipes:
            self.assertTrue(recipe["url"].startswith("https://"), recipe["id"])
            self.assertTrue(all(re.fullmatch(r"[a-z0-9_]+", v) for v in recipe.get("verbs", [])), recipe["id"])
            for pattern in recipe["launch"]:
                self.assertFalse(pattern.startswith("/") or ".." in pattern, recipe["id"])

    def test_latest_release_is_used_with_a_pinned_fallback(self) -> None:
        recipe = {"id": "x", "url": "https://example.org/old.exe",
                  "github": "owner/repo", "asset": r"-x64\.exe$"}
        latest = {"assets": [{"name": "a-arm64.exe", "browser_download_url": "https://github.com/o/a-arm64.exe"},
                             {"name": "a-x64.exe", "browser_download_url": "https://github.com/o/a-x64.exe"}]}
        opener = lambda url, data=None, timeout=0: io.BytesIO(json.dumps(latest).encode())  # noqa: E731
        self.assertEqual(store.resolve_url(recipe, opener=opener), "https://github.com/o/a-x64.exe")

        def offline(url, data=None, timeout=0):
            raise OSError("offline")

        self.assertEqual(store.resolve_url(recipe, opener=offline), "https://example.org/old.exe")

    def test_an_error_page_is_never_run_as_an_installer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            page = lambda url, data=None, timeout=0: io.BytesIO(b"<html>Not found</html>")  # noqa: E731
            with self.assertRaises(ValueError):
                store.download("https://example.org/a.exe", Path(tmp) / "a.exe", opener=page)
            self.assertEqual(list(Path(tmp).iterdir()), [])


class TestInstallAndRemoveWindows(unittest.TestCase):
    RECIPE = {"id": "demo", "name": "Demo Tool", "summary": "s", "url": "https://example.org/demo.exe",
              "verbs": [], "launch": ["Program Files/Demo*/demo.exe"]}

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.patches = [
            mock.patch.object(runner, "PREFIX_ROOT", self.home / "prefixes"),
            mock.patch.object(store, "CACHE_DIR", self.home / "cache"),
            mock.patch.object(store, "load_recipes", return_value=[self.RECIPE]),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self) -> None:
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def _installer(self, prefix, exe, args, verbs=()):
        target = runner.PREFIX_ROOT / prefix / "pfx" / "drive_c" / "Program Files" / "Demo 1.0" / "demo.exe"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"MZ")
        return 0

    def test_installed_program_gets_a_launcher_entry_and_can_be_removed(self) -> None:
        opener = lambda url, data=None, timeout=0: io.BytesIO(b"MZ" + b"\0" * 100)  # noqa: E731
        rc = store.install_windows("demo", home=self.home, run=self._installer, opener=opener, wait=0)
        self.assertEqual(rc, 0)
        entry = self.home / ".local/share/applications/closure-demo-tool-windows.desktop"
        self.assertIn("closure-proton --prefix win-demo ", entry.read_text())
        self.assertTrue(store.windows_apps([self.RECIPE])[0].installed)

        store.remove_windows("demo", home=self.home)
        self.assertFalse(entry.exists())
        self.assertFalse((runner.PREFIX_ROOT / "win-demo").exists())

    def test_a_cancelled_installer_is_not_reported_as_installed(self) -> None:
        opener = lambda url, data=None, timeout=0: io.BytesIO(b"MZ" + b"\0" * 100)  # noqa: E731
        rc = store.install_windows("demo", home=self.home, run=lambda *a, **k: 1, opener=opener, wait=0)
        self.assertNotEqual(rc, 0)
        self.assertFalse((self.home / ".local/share/applications/closure-demo-tool-windows.desktop").exists())

    def test_an_unknown_id_never_deletes_anything(self) -> None:
        with self.assertRaises(KeyError):
            store.remove_windows("../..", home=self.home)


class TestMergedResults(unittest.TestCase):
    def test_the_exact_name_comes_first_whatever_the_source(self) -> None:
        apps = [store.StoreApp("arch", "vlc-plugin-x", "vlc-plugin-x", "codec"),
                store.StoreApp("flathub", "org.videolan.VLC", "VLC", "player"),
                store.StoreApp("arch", "vlc", "vlc", "player")]
        ordered = [a.id for a in store.rank(apps, "vlc")]
        self.assertEqual(ordered[:2], ["org.videolan.VLC", "vlc"])


if __name__ == "__main__":
    unittest.main()
