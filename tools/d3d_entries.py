#!/usr/bin/env python3
"""pgr3-nx scratch: unhooked functions inside the Direct3D library's address range that code outside the range calls
(directly), with the number of outside callers, plus the unhooked functions they reach inside the range.

  python -I out/d3d_entries.py app/generated out/bound_hooks.txt 823C0000 823E4000
"""
import glob
import os
import re
import sys

gen, bound_path, lo, hi = sys.argv[1], sys.argv[2], int(sys.argv[3], 16), int(sys.argv[4], 16)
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
entries = {}
for f, ts in edges.items():
    if inside(f):
        continue
    for t in ts:
        if t in funcs and inside(t) and t not in bound:
            entries.setdefault(t, set()).add(f)
# reach: unhooked inside functions reachable from the entries through unhooked inside functions
seen = set()
stack = list(entries)
while stack:
    f = stack.pop()
    if f in seen:
        continue
    seen.add(f)
    for t in edges.get(f, ()):
        if t in funcs and inside(t) and t not in bound and t != f:
            stack.append(t)
for t in sorted(entries):
    print(f'{t}: {len(entries[t])} outside callers e.g. {" ".join(sorted(entries[t])[:4])}')
print('reachable unhooked inside:', len(seen))
print(' '.join(sorted(seen - set(entries))))
