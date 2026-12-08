"""Driver: recompile every ExeFS module into one program.

    python -m recomp.gen_main [--modules rtld,main,subsdk0,subsdk1,sdk]

Outputs (in generated/):
  rc_NNNN.c       recompiled functions (~12k lines per file)
  funcs.h         prototypes
  functable.c     guest address -> host function table (all modules)
  module_info.c   module layout (the runtime loads the NSOs itself from the user's ExeFS)
  symbols.h       named aliases for the functions listed in tools/recomp/symbols.txt
  sources.cmake   file list for CMake
"""
import argparse
import hashlib
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from nso import Process  # noqa: E402
from recomp.gen import Emitter, Module, discover, fn_name  # noqa: E402
from recomp.a64 import hx  # noqa: E402
from recomp.symbol_sigs import SIG_PATH, read_sigs, read_symbols, relocate as relocate_symbols  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))

# The SDK's C library routines, by their exported name, run as host library calls instead of translated
# AArch64 (the guest memcpy's byte-merging loops cost ~8% of MainThread at the busy spot). Guest memory is
# identity mapped; x0 (the returned destination) is left as is, and nothing else a caller may rely on
# changes. memcpy uses memmove: a guest call with overlapping ranges then behaves like the original.
LIBC_INTRINSICS = {
    "memcpy": "memmove((void*)HW_PTR(c->x[0]), (const void*)HW_PTR(c->x[1]), (size_t)c->x[2]);",
    "memmove": "memmove((void*)HW_PTR(c->x[0]), (const void*)HW_PTR(c->x[1]), (size_t)c->x[2]);",
    "memset": "memset((void*)HW_PTR(c->x[0]), (int)(u8)c->x[1], (size_t)c->x[2]);",
    "bzero": "memset((void*)HW_PTR(c->x[0]), 0, (size_t)c->x[1]);",
    "strlen": "c->x[0] = (u64)strlen((const char*)HW_PTR(c->x[0]));",
}


def libc_intrinsics(mod):
    """{guest address: C body} for the LIBC_INTRINSICS functions mod exports."""
    if mod.m.name != "sdk":
        return {}
    return {mod.base + s.value: LIBC_INTRINSICS[s.name] for s in mod.m.symbols
            if s.defined and s.type == 2 and s.value and s.name in LIBC_INTRINSICS}


def update_region(exefs):
    """The release ("US", "JP") of the update this ExeFS came from: tools/game_update.py writes update.json next to
    exefs/. US when it is missing or older (the only release before GitHub issue #1)."""
    import json
    from game_profile import region_of
    try:
        with open(os.path.join(exefs, "..", "update.json"), encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError):
        return "US"
    return meta.get("region") or region_of(int(meta.get("title_id", "0"), 16)) or "US"


GEN_INPUTS = ".gen-inputs"  # in --out: the fingerprint of the inputs of the last complete translation


def input_fingerprint(a, extra_paths):
    """SHA-256 of everything a translation reads: this generator (tools/recomp without the reference games/ folder,
    tools/nso.py, tools/game_profile.py), the ExeFS and its update.json, the extra entry points, hooks, symbols and
    signatures, and the options. The same fingerprint gives the same generated/, so the translation can be skipped:
    a FEW Recomp update that does not touch the generator then rebuilds only the runtime."""
    tools = os.path.dirname(HERE)
    files = [os.path.join(tools, "nso.py"), os.path.join(tools, "game_profile.py")]
    for dirpath, dirnames, names in os.walk(HERE):
        dirnames[:] = sorted(d for d in dirnames if d not in ("__pycache__", "games"))
        files += [os.path.join(dirpath, n) for n in sorted(names)]
    if os.path.isdir(a.exefs):
        files += [os.path.join(a.exefs, n) for n in sorted(os.listdir(a.exefs))]
    files += [os.path.join(a.exefs, "..", "update.json"), a.hooks, a.symbols, a.sigs] + list(extra_paths)
    h = hashlib.sha256()
    options = {k: v for k, v in vars(a).items() if k not in ("force", "out")}
    h.update(repr(sorted(options.items())).encode())
    for path in files:
        h.update(os.path.normcase(os.path.abspath(path)).encode() + b"\0")
        if os.path.isfile(path):
            with open(path, "rb") as f:
                h.update(hashlib.sha256(f.read()).digest())
        else:
            h.update(b"missing")
    return h.hexdigest()


def outputs_complete(out):
    """Every file the last translation listed in sources.cmake, and the files written beside them, exist."""
    try:
        listed = re.findall(r"\$\{GEN_DIR\}/(\S+)", open(os.path.join(out, "sources.cmake")).read())
    except OSError:
        return False
    names = listed + ["funcs.h", "functable.c", "module_info.c", "symbols.h"]
    return bool(listed) and all(os.path.isfile(os.path.join(out, n)) for n in names)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modules", default="rtld,main,subsdk0,subsdk1,sdk")
    ap.add_argument("--exefs", default=os.path.join(HERE, "..", "..", "data", "exefs"))
    ap.add_argument("--out", default=os.path.join(HERE, "..", "..", "generated"))
    ap.add_argument("--lines-per-file", type=int, default=12000)
    ap.add_argument("--extra", action="append",
                    help="extra entry points (hex, one per line) discovered at runtime; repeatable "
                         "(default: tools/recomp/extra_entries.txt plus data/extra_entries.txt if present)")
    ap.add_argument("--hooks", default=os.path.join(HERE, "hooks.txt"),
                    help="guest functions the runtime overrides (hex, one per line, # comments)")
    ap.add_argument("--symbols", default=os.path.join(HERE, "symbols.txt"),
                    help="named guest symbols; those marked `hook` are overridden like --hooks entries")
    ap.add_argument("--sigs", default=SIG_PATH,
                    help="signatures of those symbols, to find them in another build of the code (symbol_sigs.py)")
    ap.add_argument("--no-regcache", action="store_true",
                    help="keep guest registers in Ctx throughout (gen.regcache_emit; A/B tests)")
    ap.add_argument("--no-libc-intrinsics", action="store_true",
                    help="translate the SDK's memcpy/memset/... like any other function (A/B tests)")
    ap.add_argument("--force", action="store_true",
                    help="translate even when nothing it reads changed since the last complete translation")
    a = ap.parse_args()
    t0 = time.time()

    def log(s):
        print(f"[{time.time() - t0:6.1f}s] {s}", flush=True)

    extra_paths = a.extra or [os.path.join(HERE, "extra_entries.txt"),
                              os.path.join(HERE, "..", "..", "data", "extra_entries.txt")]
    fingerprint = input_fingerprint(a, extra_paths)
    stamp_path = os.path.join(a.out, GEN_INPUTS)
    try:
        previous = open(stamp_path).read().strip()
    except OSError:
        previous = ""
    if not a.force and previous == fingerprint and outputs_complete(a.out):
        log(f"up to date: nothing the translation reads changed, {a.out} kept as it is (--force translates anyway)")
        return
    if os.path.exists(stamp_path):
        os.remove(stamp_path)  # an interrupted translation must not look complete

    proc = Process(a.exefs)
    extra = set()
    for path in extra_paths:
        if os.path.exists(path):
            ents = {int(x, 16) for x in open(path).read().split() if x.strip()}
            log(f"{len(ents)} extra entry points from {path}")
            extra |= ents
    hooks = set()
    if os.path.exists(a.hooks):
        hooks = {int(ln.split("#")[0], 16) for ln in open(a.hooks) if ln.split("#")[0].strip()}
        log(f"{len(hooks)} hooked functions from {a.hooks}")
    # Addresses in symbols.txt are the US update's; another release may hold the same code elsewhere (issue #1).
    symbols = relocate_symbols(proc, read_symbols(a.symbols), read_sigs(a.sigs), log)
    sym_hooks = {addr for addr, _, _, hook in symbols if hook}
    if sym_hooks - hooks:
        log(f"{len(sym_hooks - hooks)} hooked functions from {a.symbols}")
    hooks |= sym_hooks
    sym_name = {addr: name for addr, name, _, _ in symbols}
    os.makedirs(a.out, exist_ok=True)

    all_starts, files, mod_infos, resumable = [], [], [], []
    for name in a.modules.split(","):
        if not any(m.name == name for m in proc.modules):
            continue
        mod = Module(proc, name)
        log(f"module {name}: base={mod.base:#x} text={mod.text_lo:#x}-{mod.text_hi:#x}")
        funcs, _ = discover(mod, {}, log, {x for x in extra if mod.in_text(x)})
        em = Emitter(mod, funcs, {}, log, regcache=not a.no_regcache)
        intrinsics = {} if a.no_libc_intrinsics else libc_intrinsics(mod)
        intrinsics = {st: b for st, b in intrinsics.items() if st in funcs and st not in hooks}
        if intrinsics:
            log(f"  {len(intrinsics)} C library functions as host calls")

        def emit(st):
            if st in intrinsics:  # the translated body stays as f_<addr>_guest (HWDER_GUEST_LIBC=1 selects it)
                guest = em.emit_function(st, funcs[st]).replace(
                    f"void {fn_name(st)}(Ctx* restrict c) {{", f"void {fn_name(st)}_guest(Ctx* restrict c) {{", 1)
                return (f"void {fn_name(st)}_guest(Ctx* restrict c);\n"
                        f"void {fn_name(st)}(Ctx* restrict c) {{\n"
                        f"  if (hw_guest_libc) {{ HW_MUSTTAIL return {fn_name(st)}_guest(c); }}\n"
                        f"  {intrinsics[st]}\n}}\n" + guest)
            return em.emit_function(st, funcs[st])

        starts = sorted(funcs)
        # One file per 64 KiB of guest code: adding an entry point only changes (and rebuilds) one file.
        buckets = {}
        for st in starts:
            buckets.setdefault((st - mod.text_lo) >> 16, []).append(st)
        for bucket, sts in sorted(buckets.items()):
            fname = f"rc_{name}_{bucket:03x}.c"
            body = "".join((f"// {sym_name[st]}\n" if st in sym_name else "") + emit(st) for st in sts)
            # Hooked functions keep their body as f_<addr>_orig; the runtime defines f_<addr>, so
            # direct calls, tail calls and the dispatch table all reach the hook.
            for st in sts:
                if st in hooks:
                    body = body.replace(f"void {fn_name(st)}(Ctx* restrict c) {{",
                                        f"void {fn_name(st)}_orig(Ctx* restrict c) {{", 1)
                    # A runtime without this hook (a worktree on an older branch building against this
                    # generated dir) still links: f_<addr> falls back to the original body.
                    body += (f"void {fn_name(st)}_default(Ctx* restrict c) {{ HW_MUSTTAIL return {fn_name(st)}_orig(c); }}\n"
                             f'#pragma comment(linker, "/alternatename:{fn_name(st)}={fn_name(st)}_default")\n')
            # Per-file prototypes (not a global header) so unrelated changes don't rebuild everything.
            protos = sorted(set(re.findall(r"\bf_[0-9a-f]+\b", body)))
            text = ('#include "hwder/cpu.h"\n#include "hwder/dispatch.h"\n'
                    + "".join(f"void {p}(Ctx* restrict c);\n" for p in protos) + "\n" + body)
            path = os.path.join(a.out, fname)
            old = open(path).read() if os.path.exists(path) else None
            if old != text:  # keep timestamps of unchanged files for incremental builds
                with open(path, "w") as f:
                    f.write(text)
            files.append(fname)
        log(f"  {len(starts)} functions; stats {dict(em.stats)}")
        all_starts += starts
        resumable += getattr(em, "resumable", [])
        with open(os.path.join(a.exefs, name), "rb") as nso:
            build_id = nso.read(0x60)[0x40:0x50].hex()
        mod_infos.append((name, mod.base, mod.m.image_size, mod.text_lo, mod.text_hi, build_id))

    for old in os.listdir(a.out):  # drop files from an older layout
        if old.startswith("rc_") and old.endswith(".c") and old not in files:
            os.remove(os.path.join(a.out, old))

    def write_if_changed(fname, text):
        path = os.path.join(a.out, fname)
        if not os.path.exists(path) or open(path).read() != text:
            with open(path, "w") as f:
                f.write(text)

    region = update_region(a.exefs)
    log(f"release: {region}")
    # Written only when they change, like the rc_ files: an unchanged run rebuilds nothing and CMake keeps its setup.
    write_if_changed("sources.cmake", "set(RECOMP_SOURCES\n" + "".join(f"  ${{GEN_DIR}}/{x}\n" for x in files) + ")\n"
                     # The release of the dump the code came from; CMake passes it to the runtime (hwder/game_profile.h).
                     + f'set(HW_GAME_REGION "{region}")\n')
    write_if_changed("funcs.h", '#pragma once\n#include "hwder/cpu.h"\n#include "hwder/dispatch.h"\n'
                     + "".join(f"void {fn_name(st)}(Ctx* restrict c);\n" for st in all_starts))
    table = ['#include "funcs.h"\n\nconst HwFuncEntry hw_func_table[] = {\n']
    table += [f"  {{ {hx(st)}, {fn_name(st)} }},\n" for st in all_starts]
    table.append("};\nconst unsigned hw_func_count = sizeof(hw_func_table) / sizeof(hw_func_table[0]);\n")
    # Functions that accept entry at any instruction (unresolved indirect branches), sorted.
    table.append("const unsigned long long hw_resumable[] = {" + ",".join(hx(x) for x in sorted(resumable)) + ",0};\n")
    table.append(f"const unsigned hw_resumable_count = {len(resumable)};\n")
    # Named guest symbols (tools/recomp/symbols.txt), sorted by address, for backtraces and logs.
    table.append("const HwSymbol hw_symbols[] = {\n")
    table += [f'  {{ {hx(addr)}, "{name}" }},\n' for addr, name, _, _ in sorted(symbols)]
    table.append("  { 0, 0 },\n};\n")
    table.append(f"const unsigned hw_symbol_count = {len(symbols)};\n")
    write_if_changed("functable.c", "".join(table))
    starts_set = set(all_starts)
    sym_h = ["#pragma once", '#include "hwder/cpu.h"', "// Generated by tools/recomp/gen_main.py from tools/recomp/symbols.txt.",
             "// f_<Name> is the recompiled function; f_<Name>_orig the generated body of a hooked one; HW_ADDR_<Name> the guest address.",
             "#ifdef __cplusplus", 'extern "C" {', "#endif"]
    for addr, name, is_func, hook in symbols:
        sym_h.append(f"#define HW_ADDR_{name} {hx(addr)}")
        if not is_func:
            continue
        if addr not in starts_set:
            raise SystemExit(f"symbols.txt: {name} {addr:#x} is not a recompiled function start")
        sym_h.append(f"#define f_{name} {fn_name(addr)}")
        sym_h.append(f"void {fn_name(addr)}(Ctx* c);")
        if hook:
            sym_h.append(f"#define f_{name}_orig {fn_name(addr)}_orig")
            sym_h.append(f"void {fn_name(addr)}_orig(Ctx* c);")
    sym_h += ["#ifdef __cplusplus", "}", "#endif", ""]
    write_if_changed("symbols.h", "\n".join(sym_h))
    info = ['#include "hwder/module.h"\n\nconst HwModuleInfo hw_modules[] = {\n']
    for name, base, size, tlo, thi, build_id in mod_infos:
        info.append(f'  {{ "{name}", {hx(base)}, {hx(size)}, {hx(tlo)}, {hx(thi)}\n'
                    f'#ifdef HW_MODULE_HAS_BUILD_ID\n    , "{build_id}"\n#endif\n  }},\n')
    info.append("};\nconst unsigned hw_module_count = sizeof(hw_modules) / sizeof(hw_modules[0]);\n")
    write_if_changed("module_info.c", "".join(info))
    with open(stamp_path, "w") as f:  # last: only a complete translation is skipped next time
        f.write(fingerprint + "\n")
    log(f"done: {len(all_starts)} functions in {len(files)} files")


if __name__ == "__main__":
    main()
