"""RecompLauncher manifest and Linux setup step (tools/recomplauncher): offline, no game files, no network.

    python -m unittest tools/tests/test_recomplauncher.py
"""
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "recomplauncher"))
import manifest  # noqa: E402
import prepare  # noqa: E402


class Chunks:
    """A pipe that hands out the given byte chunks one read at a time."""

    def __init__(self, parts):
        self.parts = list(parts)

    def read1(self, n):
        return self.parts.pop(0) if self.parts else b""


class ManifestTest(unittest.TestCase):
    def test_one_setup_program_per_system(self):
        win, lin = manifest.manifest("windows"), manifest.manifest("linux")
        self.assertEqual(win["prepare"]["program"], ["few-prepare.bat"])
        self.assertEqual(lin["prepare"]["program"], ["few-prepare.sh"])
        self.assertEqual(win["format"], 1)

    def test_inputs_and_arguments(self):
        m = manifest.manifest("linux")
        ids = [i["id"] for i in m["inputs"]]
        self.assertEqual(ids[:2], ["game", "update"])
        self.assertEqual(m["inputs"][0]["check"], {"ids": manifest.TITLE_IDS})
        self.assertIn("keys", ids)
        self.assertEqual(sum(i.startswith("dlc") for i in ids), manifest.DLC_COUNT)
        keys = next(i for i in m["inputs"] if i["id"] == "keys")
        self.assertEqual(keys["role"], "key")
        self.assertNotIn("shared", keys)  # picked for this game, not the old shared form
        self.assertEqual(keys["formats"], [{"type": "file", "extensions": ["keys"]}])
        # One argument per file, flag and path together.
        self.assertEqual(m["prepare"]["args"], ["--game={input:game}", "--update={input:update}",
                                                "--keys={input:keys}"])
        self.assertEqual(m["start"]["env"]["HWDER_NSP"], "{input:game}")
        self.assertEqual(m["start"]["env"]["HWDER_AOC_DIR"], "{install}/dlc")
        self.assertTrue(all(i.get("into") == "dlc" for i in m["inputs"] if i["id"].startswith("dlc")))

    def test_root_file_is_the_windows_manifest(self):
        root = json.loads((manifest.ROOT / "recomplauncher.json").read_text(encoding="utf-8"))
        self.assertEqual(root, manifest.manifest("windows"),
                         "run: python tools/recomplauncher/manifest.py --write-root")


class ProgressTest(unittest.TestCase):
    def run_lines(self, parts):
        out = io.StringIO()
        p = prepare.Progress(out)
        prepare.pump(Chunks(parts), p)
        return p, out.getvalue().splitlines()

    def test_steps_compile_and_redraws(self):
        p, lines = self.run_lines([
            b"\n==> Build tools (downloaded once)\n",
            b"\r   zig 0.15.2: 1 of 54 MB\r   zig 0.15.2: 54 of 54 MB\n",
            b"==> Compiling (8 at a time)\r\n[1/100] a.o\r\n[50/100] b.o\r\n[100/100] c.o\r\n",
        ])
        self.assertIn("progress 0.020 Downloading the build tools (once, about 190 MB)", lines)
        self.assertIn("   zig 0.15.2: 54 of 54 MB", lines)  # the last state of a download stays in the log
        self.assertIn("progress 0.610 Compiling (50 of 100)", lines)
        self.assertIn("[50/100] b.o", lines)  # \r\n is an ordinary line end, never a redraw
        self.assertNotIn("zig 0.15.2: 1 of 54 MB", [l.strip() for l in lines if not l.startswith("progress")])

    def test_cr_split_across_reads(self):
        _, lines = self.run_lines([b"first\r", b"\nsecond"])
        self.assertEqual(lines, ["first", "second"])

    def test_error_and_update_reason(self):
        p, _ = self.run_lines([b"update: prod.keys has no 'titlekek_04'.\n",
                               b"ERROR: Could not unpack the update.\n"])
        self.assertEqual(p.update_line, "update: prod.keys has no 'titlekek_04'.")
        self.assertTrue(p.error.startswith("ERROR: Could not unpack"))


class ToolsFolderTest(unittest.TestCase):
    """prepare.ps1 puts the Windows toolchain in {data} only when its longest path fits under Windows' limit."""

    def setUp(self):
        self.text = (manifest.ROOT / "tools" / "recomplauncher" / "prepare.ps1").read_text(encoding="utf-8")

    def value(self, name):
        m = re.search(r"^\$" + name + r" = '?(\w+)'?", self.text, re.M)
        self.assertIsNotNone(m, name)
        return m.group(1)

    def test_budget_was_measured_for_this_toolchain(self):
        sys.path.insert(0, str(manifest.ROOT / "tools"))
        import managed_tools
        key = managed_tools.identity(managed_tools.manifest())[:24]
        self.assertEqual(self.value("toolPathFor"), key,
                         "tools/managed_toolchain.json changed: measure the longest path below the tools folder "
                         "again (docs/recomplauncher.md) and update $toolPathBudget and $toolPathFor in prepare.ps1")

    def test_fits_the_launchers_default_library(self):
        # The launcher installs into %SystemDrive%\Recomp Library\<game id> by default (no user name in it), and
        # {data} is <that>\recompdata: a game id of up to 29 characters fits with {data}\cache\t (35 with {data}\t).
        budget, limit = int(self.value("toolPathBudget")), int(self.value("maxPath"))
        tools = "C:\\Recomp Library\\" + "x" * 29 + "\\recompdata\\cache\\t"
        self.assertLessEqual(len(tools) + 1 + budget, limit)


class LinuxModsTest(unittest.TestCase):
    def test_mods_folder_follows_data_under_the_launcher(self):
        sys.path.insert(0, str(manifest.ROOT / "tools" / "linux"))
        import few_build
        with tempfile.TemporaryDirectory() as tmp:
            game, data = Path(tmp) / "FireEmblemWarriors", Path(tmp) / "recompdata"
            env = {"RECOMPLAUNCHER": "1", "RECOMPLAUNCHER_DATA": str(data)}
            self.assertEqual(Path(few_build.launcher_settings(game, env)["mods_dir"]), Path("..", "recompdata", "mods"))
            self.assertEqual(few_build.launcher_settings(game, {"RECOMPLAUNCHER_DATA": str(data)}), {})
            self.assertEqual(few_build.launcher_settings(game, {}), {})


class SkipTest(unittest.TestCase):
    def test_already_built(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            game = tmp / "FireEmblemWarriors"
            game.mkdir()
            (game / "few").write_text("x")
            files = []
            for name in ("base.nsp", "update.nsp", "prod.keys"):
                (tmp / name).write_text("x")
                files.append(tmp / name)
            with patch.object(prepare, "ROOT", tmp), patch.object(prepare, "GAME_DIR", game), \
                    patch.object(prepare, "STAMP", game / "few-build.json"):
                (game / "few-build.json").write_text(json.dumps(prepare.build_key(files[1])))
                out = io.StringIO()
                with patch.object(sys, "stdout", out), patch.object(prepare.subprocess, "Popen") as popen:
                    code = prepare.main([f"--game={files[0]}", f"--update={files[1]}", f"--keys={files[2]}"])
                self.assertEqual(code, 0)
                popen.assert_not_called()
                self.assertIn("Already built", out.getvalue())


if __name__ == "__main__":
    unittest.main()
