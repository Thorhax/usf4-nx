#!/usr/bin/env python3
"""Audit Renut's D3D hooks against the registers their guest functions really take (hydro-thunder-nx, 2026-12-14; port 954).

For every BANJO_RENUT_HOOK(sub_X, handler) in app/src/renut_engine/gpu/d3d/hooks/*.cpp:
  - the handler's parameters: integers take r3, r4, ... in order, floats/doubles f1, f2, ... (rex/ppc/function.h:
    GatherFunctionArgumentsFromTypes counts the two kinds apart);
  - the guest function's argument registers: r3-r10 and f1-f4 read before written along its straight-line start
    (the generated code's "// insn" comments, up to its first call or return; branches are followed as if not taken).
Flags a handler integer parameter whose register the guest never reads there (the Resolve bug: N&B's DestLevel and
DestSliceOrFace read from r8/r9, which Hydro Thunder's XDK 2.0.11164 Resolve does not take), and guest argument registers
the handler does not take. Heuristic: a flagged hook needs reading, not a fix by itself.

    python tools/hook_arg_audit.py [--all]
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = glob.glob(os.path.join(ROOT, "app/src/renut_engine/gpu/d3d/hooks/*.cpp"))
GEN = glob.glob(os.path.join(ROOT, "app/generated/renut_recomp.*.cpp"))
FLOAT_TYPES = {"double", "float"}

if not GEN:
    sys.exit("hook_arg_audit: no app/generated/renut_recomp.*.cpp: run the translation first (the audit reads the generated code)")

src = {f: open(f, errors="replace").read() for f in HOOKS}
hooks = []
for f, t in src.items():
    for m in re.finditer(r"^BANJO_RENUT_HOOK(?:_SHARED)?\((sub_[0-9A-F]{8}),\s*([A-Za-z0-9_:]+)\)", t, re.M):
        hooks.append((m.group(1), m.group(2)))


def handler_params(name):
    short = name.split("::")[-1]
    for t in src.values():
        m = re.search(r"^[A-Za-z_][\w:<>\s\*&]*?\b" + re.escape(short) + r"\s*\(([^)]*)\)\s*(?:noexcept\s*)?\{", t, re.M | re.S)
        if m:
            params = [p.strip() for p in m.group(1).replace("\n", " ").split(",") if p.strip() and p.strip() != "void"]
            ints, floats = [], []
            for p in params:
                p = re.sub(r"/\*.*?\*/", "", p).strip()
                typ = p.split()[0] if p.split() else p
                (floats if typ in FLOAT_TYPES else ints).append(p)
            return ints, floats
    return None, None


body_of = {}
for g in GEN:
    t = open(g, errors="replace").read()
    for m in re.finditer(r"^(?:DEFINE_REX_FUNC|PPC_FUNC_IMPL|REX_HOT_FUNC)\w*\((?:__imp__)?(sub_[0-9A-F]{8})\)\s*\{", t, re.M):
        name = m.group(1)
        if name in body_of:
            continue
        end = t.find("\n}\n", m.end())
        body_of[name] = t[m.end():end]

REG = re.compile(r"\b([rf])(\d+)\b")


def guest_args(name):
    body = body_of.get(name)
    if body is None:
        return None
    written, read = set(), set()
    n_ins = 0
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith("// "):
            continue
        ins = line[3:].strip()
        if not ins:
            continue
        mnem = ins.split()[0].rstrip(".+-")
        ops = ins[len(ins.split()[0]):].strip()
        regs = [(k, int(n)) for k, n in REG.findall(ops)]
        n_ins += 1
        if mnem == "bl" and n_ins <= 3:
            continue  # the prologue's call of the register-save helper (__savegprlr_N): no argument register touched
        if mnem in ("bl", "blr", "bctrl", "bctr", "blrl"):
            break
        reads_all = mnem.startswith(("st", "cmp", "tw", "td", "mt", "b", "dcb", "icb"))
        dest = None if reads_all or not regs else regs[0]
        srcs = regs if reads_all else regs[1:]
        if mnem.startswith("rlwimi") or mnem.startswith("rldimi") or mnem in ("fmadd", "fmsub", "fnmadd", "fnmsub"):
            srcs = regs  # inserts read their destination too
        for r in srcs:
            if r not in written:
                read.add(r)
        if dest:
            written.add(dest)
        if mnem.startswith(("stwu", "stdu", "lwzu", "ldu", "lbzu", "lhzu")) and len(regs) > 1:
            written.add(regs[-1])
    ints = sorted(n for k, n in read if k == "r" and 3 <= n <= 10)
    floats = sorted(n for k, n in read if k == "f" and 1 <= n <= 4)
    return ints, floats


show_all = "--all" in sys.argv
flagged = 0
for sub, handler in sorted(hooks):
    hi, hf = handler_params(handler)
    ga = guest_args(sub)
    if hi is None or ga is None:
        if show_all:
            print("%s %-44s (handler or guest body not found)" % (sub, handler))
        continue
    gi, gf = ga
    taken = [3 + k for k in range(min(len(hi), 8))]
    unused = [r for r in taken if r not in gi]
    missed = [r for r in gi if r not in taken]
    fmiss = [f for f in gf if f > len(hf)]
    bad = bool(unused or missed or fmiss)
    if bad:
        flagged += 1
    if bad or show_all:
        print("%s %-44s handler r3-r%d f%d | guest reads r%s f%s%s%s%s" % (
            sub, handler, 2 + len(hi), len(hf), ",".join(map(str, gi)) or "-", ",".join(map(str, gf)) or "-",
            "  UNREAD BY GUEST: r" + ",".join(map(str, unused)) if unused else "",
            "  NOT TAKEN: r" + ",".join(map(str, missed)) if missed else "",
            "  FLOATS NOT TAKEN: f" + ",".join(map(str, fmiss)) if fmiss else ""))
print("%d hooks, %d flagged" % (len(hooks), flagged))
