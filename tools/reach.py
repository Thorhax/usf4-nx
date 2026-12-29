#!/usr/bin/env python3
"""pgr3-nx scratch: for target functions, the paths from code outside [lo, hi) through unhooked functions inside it.

  python -I out/reach.py app/generated out/bound_hooks.txt 823C0000 823E4000 823DF550 823E0050 ...
Prints, per target, the entry points (inside, called from outside) that reach it, with one outside caller each.
"""
import glob
import os
import re
import sys

gen, bound_path, lo, hi = sys.argv[1], sys.argv[2], int(sys.argv[3], 16), int(sys.argv[4], 16)
targets = [a.upper() for a in sys.argv[5:]]
bound = set(x.strip()[4:] for x in open(bound_path) if x.strip())
edges = {}
call = re.compile(r'^\s*// (?:bl|b|beq|bne|blt|bgt|ble|bge)\s+(?:cr\d,)?0x([0-9a-f]{8})')
funcs = set()
for path in sorted(glob.glob(os.path.join(gen, '*recomp*.cpp'))):
    fn = None
    for line in open(path, encoding='utf-8', errors='replace'):
        m = re.match(r'^(?:DEFINE_REX_FUNC|PPC_FUNC_IMPL)\((?:__imp__)?sub_([0-9A-F]{8})\)', line)
        if m:
            fn = m.group(1)
            funcs.add(fn)
            continue
        m = call.match(line)
        if m and fn:
            edges.setdefault(fn, set()).add(m.group(1).upper())
inside = lambda a: lo <= int(a, 16) < hi
rev = {}
for f, ts in edges.items():
    for t in ts:
        if t in funcs and t != f:
            rev.setdefault(t, set()).add(f)
for t in targets:
    # walk callers backwards through unhooked inside functions
    seen = {t}
    stack = [t]
    entries = {}
    while stack:
        f = stack.pop()
        for c in rev.get(f, ()):
            if not inside(c):
                entries.setdefault(f, c)
            elif c not in bound and c not in seen:
                seen.add(c)
                stack.append(c)
    hooked_callers = sorted(c for f in seen for c in rev.get(f, ()) if inside(c) and c in bound)
    print(f'{t}: entries {" ".join(f"{e}<-{c}" for e, c in sorted(entries.items()))}; via hooked {" ".join(sorted(set(hooked_callers))[:6])}')
