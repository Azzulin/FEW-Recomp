"""tools/source_state.py: sources that come back with old dates are still rebuilt."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import source_state  # noqa: E402

ZIP_TIME = 1_767_225_600  # 2026-01-01, the date every file of a release zip carries


def write(path, text, when=ZIP_TIME):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.utime(path, (when, when))


class SourceStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bdir = self.root / "build" / "pc"
        self.bdir.mkdir(parents=True)
        write(self.root / "CMakeLists.txt", "project(x)\n")
        write(self.root / "runtime" / "src" / "core.cpp", "v1\n")
        write(self.root / "runtime" / "src" / "same.cpp", "same\n")
        write(self.root / "runtime" / "include" / "hwder" / "cpu.h", "cpu\n")
        self.lines = []

    def tearDown(self):
        self.tmp.cleanup()

    def mtime(self, rel):
        return (self.root / rel).stat().st_mtime

    def test_extracted_over_with_old_dates(self):
        source_state.finish(self.root, self.bdir)
        write(self.root / "runtime" / "src" / "core.cpp", "v2\n")  # the new release, same old date
        write(self.root / "runtime" / "src" / "same.cpp", "same\n")
        self.assertEqual(source_state.prepare(self.root, self.bdir, self.lines.append), 1)
        self.assertGreater(self.mtime("runtime/src/core.cpp"), ZIP_TIME + 1)
        self.assertEqual(self.mtime("runtime/src/same.cpp"), ZIP_TIME)

    def test_nothing_changed(self):
        source_state.finish(self.root, self.bdir)
        self.assertEqual(source_state.prepare(self.root, self.bdir, self.lines.append), 0)
        self.assertEqual(self.lines, [])

    def test_earlier_build_without_a_record(self):
        write(self.bdir / "build.ninja", "")
        touched = source_state.prepare(self.root, self.bdir, self.lines.append)
        self.assertEqual(touched, 2)  # runtime/src only: the game's code headers keep their dates
        self.assertGreater(self.mtime("runtime/src/same.cpp"), ZIP_TIME + 1)
        self.assertEqual(self.mtime("runtime/include/hwder/cpu.h"), ZIP_TIME)

    def test_update_tool_is_trusted(self):
        write(self.bdir / "build.ninja", "")
        write(self.root / source_state.SYNCED, "v0.6.0 -> v0.6.1\n")
        self.assertEqual(source_state.prepare(self.root, self.bdir, self.lines.append), 0)
        source_state.finish(self.root, self.bdir)
        self.assertFalse((self.root / source_state.SYNCED).exists())

    def test_first_build(self):
        self.assertEqual(source_state.prepare(self.root, self.bdir, self.lines.append), 0)


if __name__ == "__main__":
    unittest.main()
