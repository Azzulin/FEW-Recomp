"""Keeps an incremental build honest when sources come back with old dates (tools/build.py uses it).

Ninja rebuilds what is newer than its output. A release zip stores every file with one fixed date (2026-01-01,
tools/recomplauncher/package.py), so a new release extracted over a folder where the game was built hands Ninja
changed sources that look older than the objects made from the old ones: they would not be recompiled. After each
build this records size, date and SHA-256 of the runtime's sources (<build dir>/source-state.json); before the next
one, a file whose content changed but whose date did not move forward gets today's date, so it is rebuilt.

A build folder from before this record (v0.6.0 and older) cannot be checked file by file: its runtime is recompiled
once (runtime/src only; the game's own code, the slow part, is left alone), unless tools/update_install.py brought
the sources (it gives a new date to everything it copies, and leaves build/.sources-synced to say so).
"""
import hashlib
import json
import os
from pathlib import Path
import time

STATE = "source-state.json"
SYNCED = os.path.join("build", ".sources-synced")  # written by tools/update_install.py, relative to the folder
TRACKED = ("runtime", "CMakeLists.txt", os.path.join("tools", "version.cmake"))


def scan(root):
    """{relative path: (size, mtime_ns)} of the tracked sources."""
    root = Path(root)
    out = {}
    for item in TRACKED:
        path = root / item
        if path.is_file():
            st = path.stat()
            out[Path(item).as_posix()] = (st.st_size, st.st_mtime_ns)
            continue
        for dirpath, dirnames, names in os.walk(path):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for name in names:
                full = Path(dirpath) / name
                st = full.stat()
                out[full.relative_to(root).as_posix()] = (st.st_size, st.st_mtime_ns)
    return out


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def prepare(root, build_dir, log=print):
    """Before a build: gives today's date to sources that changed without a newer date. Returns how many."""
    root, state_path = Path(root), Path(build_dir) / STATE
    files = scan(root)
    now = time.time()
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = None
    touched = 0
    if state:
        built_ns, recorded = state.get("built_ns", 0), state.get("files", {})
        for rel, (size, mtime) in files.items():
            # Always by content: size and date are no proof, every release zip gives its files the same date.
            rec = recorded.get(rel)
            if rec and rec[2] == sha(root / rel):
                continue
            if mtime <= built_ns:
                os.utime(root / rel, (now, now))
                touched += 1
        if touched:
            log(f"build: {touched} source files changed without a newer date (a release extracted over this "
                "folder?): recompiling them")
    elif (Path(build_dir) / "build.ninja").is_file() and not (root / SYNCED).is_file():
        for rel in files:
            if rel.startswith("runtime/src/"):
                os.utime(root / rel, (now, now))
                touched += 1
        log(f"build: an earlier build without a record of its sources: the runtime ({touched} files) is recompiled "
            "once, so nothing in it is older than its sources")
    return touched


def finish(root, build_dir):
    """After a successful build: records what it was built from."""
    root, state_path = Path(root), Path(build_dir) / STATE
    files = {}
    for rel, (size, mtime) in scan(root).items():
        files[rel] = [size, mtime, sha(root / rel)]
    tmp = state_path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"built_ns": time.time_ns(), "files": files}), encoding="utf-8")
    os.replace(tmp, state_path)
    try:
        (root / SYNCED).unlink()
    except OSError:
        pass
