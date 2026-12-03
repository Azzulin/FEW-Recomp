"""tools/pipeline_catalog/catalog.py: reading, merging and writing pipeline catalogs. Synthetic catalogs only (no game
data): python -m unittest tools/tests/test_pipeline_catalog.py"""
import hashlib
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline_catalog"))
import catalog  # noqa: E402

TITLE = 0x0100F15003E64000


def stage(resource, offset):
    name = resource.encode()
    return (struct.pack("<I", 1) + struct.pack("<I", len(name)) + name + struct.pack("<QI", offset, 0x100) +
            hashlib.sha256(name + struct.pack("<Q", offset)).digest() + struct.pack("<QII", 0, 0, 2) +
            struct.pack("<III", 0, 0, 0) + struct.pack("<II", 0, 0))


def program(key, resource, offset):
    absent = struct.pack("<I", 0)
    return {"key": key, "raw": struct.pack("<QQ", key, key ^ 0xFFFF) + stage(resource, offset) + absent * 4,
            "resources": [resource]}


def pipeline_key(program_key, state):
    return struct.pack("<Q", program_key) + struct.pack("<I", state) + bytes(4 * (catalog.KEY_WORDS - 3))


def compute(key, offset, resource="exefs/main", size=0x80, local=(64, 1, 1), shared=0x400):
    name = resource.encode()
    raw = (struct.pack("<QQ", key, key ^ 0xFFFF) + struct.pack("<I", len(name)) + name +
           struct.pack("<QI", offset, size) + hashlib.sha256(name + struct.pack("<Q", offset)).digest() +
           struct.pack("<4I", *local, shared))
    return {"key": key, "raw": raw, "resource": resource}


def make(scope, programs, pipelines, build=0x1234, computes=()):
    return {"build": build, "title": TITLE, "version": 327680, "scope": scope, "programs": programs,
            "pipelines": pipelines, "compute": list(computes)}


class CatalogTest(unittest.TestCase):
    def test_roundtrip(self):
        p = program(0xA, "nx/shader/Effect.spkg", 0x40)
        cat = make("menus", [p], [(0, pipeline_key(0xA, 1)), (0, pipeline_key(0xA, 2))])
        data = catalog.encode(cat)
        back = catalog.parse(data)
        self.assertEqual((back["scope"], len(back["programs"]), len(back["pipelines"])), ("menus", 1, 2))
        self.assertEqual(catalog.encode(back), data)

    def test_merge_is_a_union_with_remapped_programs(self):
        a, b, c = (program(k, "nx/shader/SM.spkg", k * 0x100) for k in (1, 2, 3))
        one = make("menus", [a, b], [(0, pipeline_key(1, 1)), (1, pipeline_key(2, 1))])
        two = make("prologue", [c, b], [(1, pipeline_key(2, 1)), (1, pipeline_key(2, 7)), (0, pipeline_key(3, 1))])
        merged = catalog.parse(catalog.encode(catalog.merge([one, two])))
        self.assertEqual(merged["scope"], "menus+prologue")
        self.assertEqual([p["key"] for p in merged["programs"]], [1, 2, 3])
        self.assertEqual(len(merged["pipelines"]), 4)  # the shared (2, state 1) once
        for index, key in merged["pipelines"]:
            self.assertEqual(struct.unpack_from("<Q", key)[0], merged["programs"][index]["key"])

    def test_different_builds_do_not_merge(self):
        p = program(1, "nx/shader/SM.spkg", 0)
        with self.assertRaises(catalog.CatalogError):
            catalog.merge([make("a", [p], []), make("b", [p], [], build=0x99)])

    def test_damaged_file_is_refused(self):
        data = bytearray(catalog.encode(make("a", [program(1, "nx/shader/SM.spkg", 0)], [])))
        data[20] ^= 1
        with self.assertRaises(catalog.CatalogError):
            catalog.parse(bytes(data))

    def test_too_many_programs_is_refused_on_write(self):
        programs = [program(k, "nx/shader/SM.spkg", k) for k in range(catalog.MAX_PROGRAMS + 1)]
        with self.assertRaises(catalog.CatalogError):
            catalog.encode(make("a", programs, []))

    def test_without_compute_stays_schema_1(self):
        data = catalog.encode(make("a", [program(1, "nx/shader/SM.spkg", 0)], []))
        self.assertEqual(struct.unpack_from("<I", data, 8)[0], 1)
        self.assertEqual(catalog.parse(data)["compute"], [])

    def test_compute_roundtrip_is_schema_2(self):
        cat = make("battle", [program(1, "nx/shader/SM.spkg", 0)], [(0, pipeline_key(1, 1))],
                   computes=[compute(0xC1, 0xdbdef4), compute(0xC2, 0x40, "nx/shader/CLC.spkg")])
        data = catalog.encode(cat)
        self.assertEqual(struct.unpack_from("<I", data, 8)[0], 2)
        back = catalog.parse(data)
        self.assertEqual([(c["key"], c["resource"]) for c in back["compute"]],
                         [(0xC1, "exefs/main"), (0xC2, "nx/shader/CLC.spkg")])
        self.assertEqual(catalog.encode(back), data)

    def test_merge_adds_compute_once(self):
        p = program(1, "nx/shader/SM.spkg", 0)
        one = make("prologue", [p], [])  # schema 1, as the catalog published before compute programs
        two = make("battle", [p], [], computes=[compute(0xC1, 0x100), compute(0xC2, 0x200)])
        three = make("chapter2", [p], [], computes=[compute(0xC2, 0x200), compute(0xC3, 0x300)])
        merged = catalog.parse(catalog.encode(catalog.merge([one, two, three])))
        self.assertEqual([c["key"] for c in merged["compute"]], [0xC1, 0xC2, 0xC3])
        self.assertEqual(len(merged["programs"]), 1)

    def test_bad_compute_is_refused(self):
        for bad in (compute(1, 0, "exefs/unknown"), compute(1, 0, size=12), compute(1, 0, size=0),
                    compute(1, 0, local=(0, 1, 1)), compute(1, 0, local=(64, 32, 1)), compute(1, 0, shared=0x40001),
                    compute(1, 0x40000001)):
            with self.subTest(raw=bad["raw"].hex()):
                with self.assertRaises(catalog.CatalogError):
                    catalog.parse(catalog.encode(make("a", [], [], computes=[bad])))

    def test_graphics_stage_in_executable_module(self):
        cat = make("menus", [program(1, "nx/shader/SM.spkg", 0), program(2, "exefs/main", 0x12f1330)],
                   [(1, pipeline_key(2, 1))])
        data = catalog.encode(cat)
        self.assertEqual(struct.unpack_from("<I", data, 8)[0], 1)  # no format change for old runtimes
        back = catalog.parse(data)
        self.assertEqual([p["resources"] for p in back["programs"]], [["nx/shader/SM.spkg"], ["exefs/main"]])
        self.assertRegex(catalog.describe(back), r" 1 programs from exefs/main\n")
        with self.assertRaises(catalog.CatalogError):
            catalog.parse(catalog.encode(make("a", [program(1, "exefs/unknown", 0)], [])))

    def test_amd_recording_gets_portable_depth(self):
        def with_depth(state, depth):
            key = bytearray(pipeline_key(1, state))
            struct.pack_into("<I", key, catalog.DEPTH_WORD * 4, depth)
            return bytes(key)
        pipes = [(0, with_depth(1, catalog.D32S8)), (0, with_depth(1, catalog.D24S8)), (0, with_depth(2, 126)),
                 (0, with_depth(3, catalog.D32S8))]
        deck = make("deck", [program(1, "nx/shader/SM.spkg", 0)], pipes)
        portable, changed = catalog.from_amd(catalog.parse(catalog.encode(deck)))
        self.assertEqual(changed, 2)
        self.assertEqual([k for _, k in portable["pipelines"]],  # the first two became the same pipeline
                         [with_depth(1, catalog.D24S8), with_depth(2, 126), with_depth(3, catalog.D24S8)])
        catalog.parse(catalog.encode(portable))

    def test_shipped_catalog_is_valid_when_present(self):
        if catalog.CATALOG.is_file():
            cat = catalog.parse(catalog.CATALOG.read_bytes())
            self.assertEqual(cat["title"], TITLE)
            self.assertGreater(len(cat["pipelines"]), 0)


if __name__ == "__main__":
    unittest.main()
