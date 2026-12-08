#!/usr/bin/env python3
"""Brings a FEW Recomp folder where the game was already built up to this release, without building it all again.

    python tools/update_install.py --install <old folder> [--release <new folder>] [--dry-run]

Used by gerar-few.ps1 -Upgrade, build-linux.sh --upgrade and FEW Recomp Setup's "Update" (docs/updating.md). The
old folder keeps what the player's build made (generated/, build/, data/update, the game folder with its saves,
settings and caches); only the files of the release that changed are copied over it. A copied file gets a new date
and an unchanged one keeps its own, so the next build (Ninja) recompiles only what a change touches: usually the
runtime and nothing of the game's own code, minutes instead of the full build.

- Release files: everything in the new folder except what a build or the player makes (LOCAL below).
- tools/recomp/extra_entries.txt: the old list and the new one together (the old folder may have found more).
- third_party/<name>: replaced as a whole when anything in it differs (another pinned commit), so no stale file
  of the old commit is left for its build to pick up.
- Files of the old release that the new one no longer has are removed when the old folder knows its list
  (.release-files, written here after each update); a folder built from a release zip has none the first time,
  and a leftover source file is harmless (CMake lists its sources by name).
Standard library only, Python 3.8+ (Linux runs it on the system Python).
"""
import argparse
import filecmp
import os
from pathlib import Path
import re
import shutil
import stat
import sys

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ".release-files"  # in the updated folder: the release files it holds, for the next update
MERGED = "tools/recomp/extra_entries.txt"
# What a build or the player makes in a FEW Recomp folder: never copied, never removed (AGENTS.md, .gitignore).
LOCAL_DIRS = {"build", "generated", "data", "game files", "jogar no pc", "fireemblemwarriors", "recompdata", "dlc",
              "save", "envio deck", ".git", ".recomplauncher-tmp", "__pycache__"}
LOCAL_FILE = re.compile(r"(\.(nsp|nsz|xci|nca|keys|tik|log)$|^" + re.escape(MANIFEST) + r"$)", re.I)


class UpdateError(Exception):
    pass


def release_of(folder):
    """The release a folder came from (its RELEASE file), else "" (a folder made from the repository)."""
    try:
        return (Path(folder) / "RELEASE").read_text(encoding="utf-8").strip().splitlines()[0].strip()
    except (OSError, IndexError):
        return ""


def version_key(release):
    """v0.6.1 -> (0, 6, 1); None when it is not a plain version (a test build)."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", release or "")
    return tuple(int(x) for x in m.groups()) if m else None


def is_project(folder):
    folder = Path(folder)
    return (folder / "tools" / "game_profile.py").is_file() and (folder / "runtime").is_dir() and (
        (folder / "gerar-few.ps1").is_file() or (folder / "build-linux.sh").is_file())


def release_files(folder):
    """Relative POSIX paths of the release files in a folder (sorted)."""
    folder = Path(folder)
    out = []
    for dirpath, dirnames, names in os.walk(folder):
        rel_dir = Path(dirpath).relative_to(folder)
        top = rel_dir == Path(".")
        dirnames[:] = sorted(d for d in dirnames
                             if d.lower() != "__pycache__" and not (top and d.lower() in LOCAL_DIRS))
        for name in sorted(names):
            rel = (rel_dir / name).as_posix()
            if top and LOCAL_FILE.search(name) or name.lower().endswith((".nsp", ".nsz", ".xci", ".nca", ".tik")):
                continue
            if name.lower() in ("prod.keys", "title.keys"):
                continue
            out.append(rel)
    return out


def all_files(folder):
    """Relative POSIX paths of every file under a folder (a third_party tree), whatever its folders are called."""
    folder = Path(folder)
    out = []
    for dirpath, dirnames, names in os.walk(folder):
        dirnames[:] = sorted(d for d in dirnames if d.lower() != "__pycache__")
        out += [(Path(dirpath).relative_to(folder) / n).as_posix() for n in sorted(names)]
    return out


def check_folders(release, install, allow_older=False):
    release, install = Path(release).resolve(), Path(install).resolve()
    if not install.is_dir():
        raise UpdateError(f"The folder to update was not found: {install}")
    if release == install:
        raise UpdateError("Pick the folder of your earlier FEW Recomp, not the one of this version.")
    if not is_project(install):
        raise UpdateError(f"{install} is not a FEW Recomp folder (no gerar-few.ps1 / build-linux.sh, tools and runtime "
                          "in it). Pick the folder you extracted the earlier version into.")
    if not (install / "generated").is_dir() or not (install / "build").is_dir():
        raise UpdateError(f"The game was never built in {install} (no generated/ or build/ folder), so there is "
                          "nothing to reuse: build it from this folder instead.")
    new, old = release_of(release), release_of(install)
    if not new:
        raise UpdateError("This folder is not a FEW Recomp release (no RELEASE file): updates come from a release zip.")
    if old and not allow_older and version_key(old) and version_key(new) and version_key(old) > version_key(new):
        raise UpdateError(f"{install} has {old}, newer than this {new}: nothing to update.")
    return release, install, new, old or "an earlier version"


def same(a, b):
    try:
        return filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def copy_file(src, dst, dry):
    """Copies the content and the executable bit, not the date: the copy is new, so the build redoes what uses it."""
    if dry:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.update-tmp")
    shutil.copyfile(src, tmp)
    mode = os.stat(src).st_mode
    if mode & stat.S_IXUSR:
        os.chmod(tmp, os.stat(tmp).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    os.replace(tmp, dst)


def merged_entries(old_text, new_text):
    lines = {ln.strip().lower() for ln in (old_text + "\n" + new_text).splitlines() if ln.strip()}
    return "".join(f"{ln}\n" for ln in sorted(lines))


def update(release, install, dry=False, allow_older=False, log=print):
    """Copies the release in `release` over the built folder `install`. Returns a summary dict."""
    release, install, new, old = check_folders(release, install, allow_older)
    files = release_files(release)
    wanted = set(files)
    summary = {"from": old, "to": new, "changed": [], "added": [], "removed": [], "third_party": [], "unchanged": 0}

    # third_party/<name>: all or nothing.
    groups = {}
    for rel in files:
        parts = rel.split("/")
        if parts[0] == "third_party" and len(parts) > 2:
            groups.setdefault(parts[1], []).append(rel)
    for name, members in sorted(groups.items()):
        old_dir = install / "third_party" / name
        old_set = set(all_files(old_dir)) if old_dir.is_dir() else set()
        new_set = {rel.split("/", 2)[2] for rel in members}
        if old_set == new_set and all(same(release / "third_party" / name / r, old_dir / r) for r in new_set):
            summary["unchanged"] += len(members)
            continue
        summary["third_party"].append(name)
        log(f"update: third_party/{name}: replaced ({len(new_set)} files)")
        if not dry:
            if old_dir.exists():
                shutil.rmtree(old_dir)
            for r in sorted(new_set):
                copy_file(release / "third_party" / name / r, old_dir / r, dry)
    in_third_party = {rel for members in groups.values() for rel in members}

    for rel in files:
        if rel in in_third_party:
            continue
        src, dst = release / rel, install / rel
        if rel == MERGED and dst.is_file():
            text = merged_entries(dst.read_text(encoding="utf-8", errors="replace"),
                                  src.read_text(encoding="utf-8", errors="replace"))
            if text != dst.read_text(encoding="utf-8", errors="replace"):
                summary["changed"].append(rel)
                if not dry:
                    with open(dst, "w", encoding="utf-8", newline="\n") as f:
                        f.write(text)
            else:
                summary["unchanged"] += 1
            continue
        if not dst.exists():
            summary["added"].append(rel)
            copy_file(src, dst, dry)
        elif not same(src, dst):
            summary["changed"].append(rel)
            copy_file(src, dst, dry)
        else:
            summary["unchanged"] += 1

    # Files of the old release that this one no longer has (only when the old folder knows its list).
    try:
        previous = (install / MANIFEST).read_text(encoding="utf-8").splitlines()
    except OSError:
        previous = []
    for rel in previous:
        rel = rel.strip()
        if not rel or rel in wanted or rel.split("/")[0] == "third_party" or ".." in rel.split("/"):
            continue
        path = install / rel
        if path.is_file():
            summary["removed"].append(rel)
            if not dry:
                path.unlink()
    if not dry:
        # For tools/source_state.py: every changed file got a new date here, so the next build can trust the dates.
        (install / "build").mkdir(exist_ok=True)
        (install / "build" / ".sources-synced").write_text(f"{old} -> {new}\n", encoding="utf-8")
        (install / MANIFEST).write_text("".join(f"{rel}\n" for rel in files), encoding="utf-8")

    for kind in ("changed", "added", "removed"):
        for rel in summary[kind]:
            log(f"update: {kind:8} {rel}")
    log(f"update: {old} -> {new} in {install}: {len(summary['changed'])} changed, {len(summary['added'])} new, "
        f"{len(summary['removed'])} removed, third_party replaced: {', '.join(summary['third_party']) or 'none'}; "
        f"{summary['unchanged']} unchanged" + (" (dry run: nothing written)" if dry else ""))
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", required=True, help="the folder of the earlier FEW Recomp, where the game was built")
    ap.add_argument("--release", default=str(ROOT), help="the new release's folder (default: this one)")
    ap.add_argument("--dry-run", action="store_true", help="only say what would change")
    ap.add_argument("--allow-older", action="store_true", help="also go back to an older release")
    a = ap.parse_args(argv)
    try:
        update(a.release, a.install, dry=a.dry_run, allow_older=a.allow_older)
    except UpdateError as e:
        print(f"update: {e}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
