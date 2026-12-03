#!/usr/bin/env python3
"""The pipeline catalog: what lets the game prepare its graphics before the first frame instead of in the middle of a
battle. A catalog holds, for each shader program the game used, where its code is in the game's own files (RomFS file
name, offset, size, SHA-256) and the pipeline states it was drawn with. No shader code, no game bytes: the game reads
the code from the player's own copy, checks the SHA-256 and translates it again (runtime/src/gpu/vk/pipeline_catalog.*,
docs/pipeline-cache.md). Format "HWDCAT01", written by the runtime; this module reads, merges and writes it. Schema 2
adds the compute programs (the battle effects), whose code is in the game's main executable ("exefs/main", offset in
its memory image); a catalog without them is still schema 1.

    python tools/pipeline_catalog/catalog.py info  <catalog>...
    python tools/pipeline_catalog/catalog.py merge <out> <catalog>...   union of recordings (same build ABI and game)
    python tools/pipeline_catalog/catalog.py check <catalog>            exit 1 if it is not a valid catalog
    python tools/pipeline_catalog/catalog.py from-amd <out> <catalog>   a recording made on an AMD GPU (Steam Deck),
                                                                         with its depth format made portable

Recording: run the game with HWDER_PIPELINE_CATALOG_RECORD=<what this run covers>; it writes pipeline_catalog.bin in
its folder. Each run replaces that file, so merge the runs into the shipped catalog (CATALOG below), which the build
scripts copy next to the game as pipeline_catalog.bin.
"""
import collections
import hashlib
from pathlib import Path
import struct
import sys

CATALOG = Path(__file__).resolve().parent / "few-us-1.5.0.bin"  # the one the builds ship (US update 1.5.0)
MAGIC = b"HWDCAT01"
SCHEMAS = (1, 2)
STAGES = 5
KEY_WORDS = 229            # warmup::key_words: the program key (2 words) and the fixed pipeline state
MAX_PROGRAMS = 512         # warmup::kMaxPrograms
MAX_PIPELINES = 8192       # warmup::kMaxPipelines
MAX_COMPUTE = 512          # catalog::kMaxComputePrograms
MAX_SCOPE = 128
DEPTH_WORD = 10            # PipelineKey: program (2 words), color_formats[8], then depth_format
D24S8, D32S8 = 129, 130    # VK_FORMAT_D24_UNORM_S8_UINT, VK_FORMAT_D32_SFLOAT_S8_UINT
EXEFS_MODULES = ("rtld", "main", "subsdk0", "subsdk1", "subsdk2", "subsdk3", "sdk")  # catalog::exefs_module


class CatalogError(ValueError):
    pass


class Reader:
    def __init__(self, data, pos):
        self.data, self.pos = data, pos

    def take(self, n):
        if self.pos + n > len(self.data):
            raise CatalogError("truncated")
        out = self.data[self.pos:self.pos + n]
        self.pos += n
        return out

    def u32(self):
        return struct.unpack("<I", self.take(4))[0]

    def u64(self):
        return struct.unpack("<Q", self.take(8))[0]

    def string(self, limit):
        n = self.u32()
        if n > limit:
            raise CatalogError("string too long")
        return self.take(n).decode("utf-8", errors="strict")


def _check_resource(resource):
    """"exefs/<module>" names one of the game's executable modules, never a RomFS file of that name."""
    if resource.startswith("exefs/") and resource[6:] not in EXEFS_MODULES:
        raise CatalogError(f"unknown executable module {resource!r}")


def _stage(r):
    """One shader stage, returned as its raw bytes (identity) and its resource name (or None if absent)."""
    start = r.pos
    present = r.u32()
    if present > 1:
        raise CatalogError("bad flag")
    resource = None
    if present:
        resource = r.string(256)
        _check_resource(resource)
        r.take(8 + 4 + 32 + 8 + 4 + 4)   # offset, size, sha256, attributes, render targets, bound buffer
        for _ in range(3):                 # flip_y, convert_depth_mode, picture_controls
            if r.u32() > 1:
                raise CatalogError("bad flag")
        r.take(4 + 4)                      # bloom cbuf, bloom offset
    return r.data[start:r.pos], resource


def _compute(r):
    """One compute program, returned as its raw bytes (identity) and its resource name."""
    start = r.pos
    r.take(8 + 8)                          # key, expected translation
    resource = r.string(256)
    _check_resource(resource)
    offset, size = struct.unpack("<QI", r.take(12))
    if size < 8 or size > 0x100050 or size % 8 or offset > 0x40000000 or r.take(32) == bytes(32):
        raise CatalogError("bad compute program location")
    local = struct.unpack("<3I", r.take(12))
    if any(v < 1 or v > 1024 for v in local) or local[0] * local[1] * local[2] > 1024:
        raise CatalogError("bad workgroup size")
    if r.u32() > 0x40000:
        raise CatalogError("bad shared memory size")
    return r.data[start:r.pos], resource


def parse(data):
    """A catalog file's contents: {build, title, version, scope, programs: [{key, raw, resources}], pipelines:
    [(program index, key bytes)], compute: [{key, raw, resource}]}. Raises CatalogError when the file is not a valid
    catalog."""
    if len(data) < 76 or data[:8] != MAGIC:
        raise CatalogError("not a pipeline catalog")
    body, digest = data[:-32], data[-32:]
    if hashlib.sha256(body).digest() != digest:
        raise CatalogError("checksum mismatch (damaged file)")
    r = Reader(body, 8)
    schema = r.u32()
    if schema not in SCHEMAS:
        raise CatalogError("unknown schema")
    build, title, version = r.u64(), r.u64(), r.u32()
    scope = r.string(MAX_SCOPE)
    n_programs, n_pipelines = r.u32(), r.u32()
    if n_programs > MAX_PROGRAMS or n_pipelines > MAX_PIPELINES:
        raise CatalogError("too many entries")
    programs = []
    for _ in range(n_programs):
        start = r.pos
        key = r.u64()
        r.u64()  # expected translation
        resources = [res for _, res in (_stage(r) for _ in range(STAGES)) if res]
        programs.append({"key": key, "raw": body[start:r.pos], "resources": resources})
    pipelines = []
    for _ in range(n_pipelines):
        index = r.u32()
        key = r.take(KEY_WORDS * 4)
        if index >= n_programs or struct.unpack_from("<Q", key, 0)[0] != programs[index]["key"]:
            raise CatalogError("pipeline names a missing program")
        pipelines.append((index, key))
    compute = []
    if schema >= 2:
        n_compute = r.u32()
        if n_compute > MAX_COMPUTE:
            raise CatalogError("too many compute programs")
        for _ in range(n_compute):
            key = struct.unpack_from("<Q", body, r.pos)[0] if r.pos + 8 <= len(body) else 0
            raw, resource = _compute(r)
            compute.append({"key": key, "raw": raw, "resource": resource})
    if r.pos != len(body):
        raise CatalogError("trailing bytes")
    return {"build": build, "title": title, "version": version, "scope": scope, "programs": programs,
            "pipelines": pipelines, "compute": compute}


def encode(cat):
    compute = cat.get("compute", [])
    if len(compute) > MAX_COMPUTE:
        raise CatalogError(f"too many compute programs ({len(compute)}; the runtime takes {MAX_COMPUTE})")
    out = bytearray(MAGIC)
    out += struct.pack("<IQQI", 2 if compute else 1, cat["build"], cat["title"], cat["version"])
    scope = cat["scope"].encode("utf-8")
    if not scope or len(scope) > MAX_SCOPE:
        raise CatalogError("scope must be 1-128 bytes")
    out += struct.pack("<I", len(scope)) + scope
    if len(cat["programs"]) > MAX_PROGRAMS or len(cat["pipelines"]) > MAX_PIPELINES:
        raise CatalogError(f"too many entries ({len(cat['programs'])} programs, {len(cat['pipelines'])} pipelines; "
                           f"the runtime takes {MAX_PROGRAMS} and {MAX_PIPELINES})")
    out += struct.pack("<II", len(cat["programs"]), len(cat["pipelines"]))
    for p in cat["programs"]:
        out += p["raw"]
    for index, key in cat["pipelines"]:
        out += struct.pack("<I", index) + key
    if compute:
        out += struct.pack("<I", len(compute))
        for c in compute:
            out += c["raw"]
    return bytes(out) + hashlib.sha256(out).digest()


def merge(catalogs):
    """The union of several catalogs of the same build ABI, title and game version, in first-seen order."""
    if not catalogs:
        raise CatalogError("nothing to merge")
    first = catalogs[0]
    for c in catalogs[1:]:
        if (c["build"], c["title"], c["version"]) != (first["build"], first["title"], first["version"]):
            raise CatalogError("catalogs from different builds ABIs, titles or game versions cannot be merged")
    programs, index_of, pipelines, seen, scopes = [], {}, [], set(), []
    compute, compute_seen = [], set()
    for c in catalogs:
        for p in c.get("compute", []):
            if p["raw"] not in compute_seen:
                compute_seen.add(p["raw"])
                compute.append(p)
        remap = []
        for p in c["programs"]:
            if p["raw"] not in index_of:
                index_of[p["raw"]] = len(programs)
                programs.append(p)
            remap.append(index_of[p["raw"]])
        for index, key in c["pipelines"]:
            entry = (remap[index], key)
            if entry not in seen:
                seen.add(entry)
                pipelines.append(entry)
        for s in c["scope"].split("+"):
            if s and s not in scopes:
                scopes.append(s)
    scope = "+".join(scopes)
    if len(scope.encode("utf-8")) > MAX_SCOPE:
        scope = f"{len(scopes)} recordings merged"
    return {"build": first["build"], "title": first["title"], "version": first["version"], "scope": scope,
            "programs": programs, "pipelines": pipelines, "compute": compute}


def from_amd(cat):
    """A recording made on a GPU without D24S8 depth (AMD, the Steam Deck): the runtime drew the game's D24S8 depth
    as D32S8 there (host_depth_format), so its keys say D32S8 and would never match on NVIDIA or Intel. Writes D24S8
    back; the importer turns it into D32S8 again wherever D24S8 is missing, so the result works on every GPU. A
    pipeline whose depth really was D32S8 becomes a D24S8 one: on AMD it is still the same pipeline, elsewhere it is
    prepared for nothing and the game creates the real one when it draws (cost, never a wrong picture). Recordings on
    NVIDIA had no D32S8 depth at all (0 of 248 pipelines, 2026-12-03)."""
    pipelines, seen, changed = [], set(), 0
    for index, key in cat["pipelines"]:
        if struct.unpack_from("<I", key, DEPTH_WORD * 4)[0] == D32S8:
            key = key[:DEPTH_WORD * 4] + struct.pack("<I", D24S8) + key[DEPTH_WORD * 4 + 4:]
            changed += 1
        if (index, key) not in seen:
            seen.add((index, key))
            pipelines.append((index, key))
    return dict(cat, pipelines=pipelines), changed


def describe(cat):
    files = collections.Counter(res for p in cat["programs"] for res in set(p["resources"]))
    lines = [f"scope {cat['scope']!r}, title {cat['title']:016X}, game version {cat['version']}, "
             f"build ABI {cat['build']:016x}",
             f"{len(cat['programs'])} programs, {len(cat['pipelines'])} pipelines "
             f"(the runtime takes up to {MAX_PROGRAMS} / {MAX_PIPELINES})"]
    lines += [f"  {n:4d} programs from {name}" for name, n in files.most_common()]
    compute = collections.Counter(c["resource"] for c in cat.get("compute", []))
    lines.append(f"{len(cat.get('compute', []))} compute programs (the runtime takes up to {MAX_COMPUTE})")
    lines += [f"  {n:4d} compute programs from {name}" for name, n in compute.most_common()]
    return "\n".join(lines)


def main(argv):
    if len(argv) >= 2 and argv[0] == "info":
        for path in argv[1:]:
            print(f"{path}:\n{describe(parse(Path(path).read_bytes()))}")
        return 0
    if len(argv) >= 3 and argv[0] == "merge":
        merged = merge([parse(Path(p).read_bytes()) for p in argv[2:]])
        Path(argv[1]).write_bytes(encode(merged))
        print(describe(merged))
        return 0
    if len(argv) == 3 and argv[0] == "from-amd":
        portable, changed = from_amd(parse(Path(argv[2]).read_bytes()))
        Path(argv[1]).write_bytes(encode(portable))
        print(f"{changed} pipelines moved from D32S8 to D24S8 depth")
        print(describe(portable))
        return 0
    if len(argv) == 2 and argv[0] == "check":
        parse(Path(argv[1]).read_bytes())
        print("ok")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (CatalogError, OSError) as e:
        print(f"catalog: {e}", file=sys.stderr)
        sys.exit(1)
