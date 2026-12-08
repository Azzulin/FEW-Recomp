"""tools/update_install.py: an earlier FEW Recomp folder brought up to a new release without rebuilding it all."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import update_install  # noqa: E402

OLD_TIME = 1_700_000_000  # an old date, so a copied file is easy to tell from an untouched one


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.utime(path, (OLD_TIME, OLD_TIME))


def project(folder, release, files):
    write(folder / "RELEASE", release + "\n")
    write(folder / "gerar-few.ps1", "# script\n")
    write(folder / "tools" / "game_profile.py", "NAME = 'x'\n")
    write(folder / "runtime" / "src" / "core.cpp", "// core\n")
    for rel, text in files.items():
        write(folder / rel, text)


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.old, self.new = base / "FEW-Recomp-v0.6.0", base / "FEW-Recomp-v0.6.1"
        project(self.old, "v0.6.0", {
            "runtime/src/gpu/overlay.cpp": "old overlay\n",
            "runtime/src/same.cpp": "same\n",
            "tools/recomp/extra_entries.txt": "100\n2a0\n",
            "third_party/imgui/imgui.cpp": "imgui old\n",
            "third_party/imgui/stale.h": "only in the old commit\n",
            "third_party/vulkan-headers/include/vulkan.h": "vk\n",
            # What the build and the player made: must survive untouched.
            "generated/rc_main_000.c": "generated\n",
            "build/pc/few.exe": "exe\n",
            "data/update/update.json": "{}\n",
            "Jogar no PC/hwder_settings.ini": "fps60=1\n",
            "Jogar no PC/save/system": "save\n",
            "few.log": "player's log\n",
        })
        project(self.new, "v0.6.1", {
            "runtime/src/gpu/overlay.cpp": "new overlay\n",
            "runtime/src/same.cpp": "same\n",
            "runtime/src/added.cpp": "added\n",
            "tools/recomp/extra_entries.txt": "100\n300\n",
            "third_party/imgui/imgui.cpp": "imgui new\n",
            "third_party/vulkan-headers/include/vulkan.h": "vk\n",
        })
        self.lines = []

    def tearDown(self):
        self.tmp.cleanup()

    def run_update(self, **kw):
        return update_install.update(self.new, self.old, log=self.lines.append, **kw)

    def test_copies_only_what_changed(self):
        s = self.run_update()
        self.assertEqual((s["from"], s["to"]), ("v0.6.0", "v0.6.1"))
        self.assertEqual((self.old / "runtime/src/gpu/overlay.cpp").read_text(), "new overlay\n")
        self.assertGreater((self.old / "runtime/src/gpu/overlay.cpp").stat().st_mtime, OLD_TIME + 1)  # rebuilt
        self.assertEqual((self.old / "runtime/src/same.cpp").stat().st_mtime, OLD_TIME)  # keeps its date
        self.assertEqual((self.old / "runtime/src/added.cpp").read_text(), "added\n")
        self.assertEqual((self.old / "RELEASE").read_text().strip(), "v0.6.1")
        self.assertIn("runtime/src/gpu/overlay.cpp", s["changed"])
        self.assertIn("runtime/src/added.cpp", s["added"])
        for rel, text in (("generated/rc_main_000.c", "generated\n"), ("build/pc/few.exe", "exe\n"),
                          ("Jogar no PC/hwder_settings.ini", "fps60=1\n"), ("Jogar no PC/save/system", "save\n"),
                          ("few.log", "player's log\n"), ("data/update/update.json", "{}\n")):
            self.assertEqual((self.old / rel).read_text(), text, rel)

    def test_extra_entries_are_merged(self):
        self.run_update()
        self.assertEqual((self.old / "tools/recomp/extra_entries.txt").read_text().split(), ["100", "2a0", "300"])

    def test_third_party_replaced_as_a_whole(self):
        s = self.run_update()
        self.assertEqual(s["third_party"], ["imgui"])
        self.assertEqual((self.old / "third_party/imgui/imgui.cpp").read_text(), "imgui new\n")
        self.assertFalse((self.old / "third_party/imgui/stale.h").exists())
        self.assertEqual((self.old / "third_party/vulkan-headers/include/vulkan.h").stat().st_mtime, OLD_TIME)

    def test_second_update_removes_files_the_release_dropped(self):
        self.run_update()
        (self.new / "runtime/src/added.cpp").unlink()
        write(self.new / "RELEASE", "v0.6.2\n")
        s = self.run_update()
        self.assertEqual(s["removed"], ["runtime/src/added.cpp"])
        self.assertFalse((self.old / "runtime/src/added.cpp").exists())
        self.assertTrue((self.old / "few.log").exists())  # never in a release list: never removed

    def test_dry_run_writes_nothing(self):
        s = self.run_update(dry=True)
        self.assertIn("runtime/src/gpu/overlay.cpp", s["changed"])
        self.assertEqual((self.old / "runtime/src/gpu/overlay.cpp").read_text(), "old overlay\n")
        self.assertTrue((self.old / "third_party/imgui/stale.h").exists())
        self.assertFalse((self.old / update_install.MANIFEST).exists())

    def test_refusals(self):
        with self.assertRaisesRegex(update_install.UpdateError, "not the one of this version"):
            update_install.update(self.new, self.new, log=self.lines.append)
        write(self.old / "RELEASE", "v0.7.0\n")
        with self.assertRaisesRegex(update_install.UpdateError, "newer than"):
            self.run_update()
        write(self.old / "RELEASE", "v0.6.0\n")
        (self.new / "RELEASE").unlink()
        with self.assertRaisesRegex(update_install.UpdateError, "not a FEW Recomp release"):
            self.run_update()
        write(self.new / "RELEASE", "v0.6.1\n")
        import shutil
        shutil.rmtree(self.old / "generated")
        with self.assertRaisesRegex(update_install.UpdateError, "never built"):
            self.run_update()

    def test_linux_upgrade_builds_in_the_old_folder_with_its_files(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "linux"))
        import few_build
        from unittest import mock
        write(self.old / "build-linux.sh", "#!/bin/sh\n")
        game = self.old / "FireEmblemWarriors"
        write(game / "hwder_settings.ini", "nsp_path=/games/base.nsp\nkeys_path=/games/prod.keys\nfps60=0\n")
        calls = []
        with mock.patch.object(few_build, "ROOT", self.new), \
                mock.patch.object(few_build.subprocess, "call", lambda cmd, cwd: calls.append((cmd, cwd)) or 0):
            argv = ["--upgrade", str(self.old), "--jobs", "2"]
            a = few_build.argparse.Namespace(out="unused", base="", keys="", update="")
            self.assertEqual(few_build.upgrade(str(self.old), a, argv), 0)
        (cmd, cwd), = calls
        self.assertEqual(Path(cwd), self.old.resolve())
        self.assertEqual(Path(cmd[2]), self.old.resolve() / "tools" / "linux" / "few_build.py")
        self.assertEqual(cmd[3:], ["--out", str(game.resolve()), "--base", "/games/base.nsp", "--keys", "/games/prod.keys",
                                   "--reuse-update", "--no-steam", "--jobs", "2"])
        self.assertEqual((self.old / "RELEASE").read_text().strip(), "v0.6.1")

    def test_versions(self):
        self.assertLess(update_install.version_key("v0.6.0"), update_install.version_key("v0.6.1"))
        self.assertLess(update_install.version_key("v0.9.9"), update_install.version_key("v0.10.0"))
        self.assertIsNone(update_install.version_key("v0.0.0-test"))


if __name__ == "__main__":
    unittest.main()
