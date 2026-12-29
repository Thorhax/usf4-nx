#!/usr/bin/env python3
"""pgr3-nx scratch: callers of generated functions, with names from out/rr6_pgr3_map.json and whether hooked.

  python -I out/callers.py app/generated out/bound_hooks.txt 823CFCD0 823CFD80 ...
"""
import glob
import json
import os
import re
import sys

gen, bound_path, targets = sys.argv[1], sys.argv[2], [a.upper() for a in sys.argv[3:]]
bound = set(x.strip() for x in open(bound_path) if x.strip())
names = {}
for path in ('out/rr6_pgr3_map.json',):
    if os.path.exists(path):
        for k, v in json.load(open(path)).items():
            if isinstance(v, dict) and v.get('pgr3'):
                names[v['pgr3'].upper()] = k
callers = {t: set() for t in targets}
call = re.compile(r'^\s*// (?:bl|b)\s+0x([0-9a-f]{8})')
for path in sorted(glob.glob(os.path.join(gen, '*recomp*.cpp'))):
    fn = None
    for line in open(path, encoding='utf-8', errors='replace'):
        m = re.match(r'^(?:DEFINE_REX_FUNC|PPC_FUNC_IMPL)\((?:__imp__)?sub_([0-9A-F]{8})\)', line)
        if m:
            fn = m.group(1)
            continue
        m = call.match(line)
        if m and fn:
            t = m.group(1).upper()
            if t in callers and t != fn:
                callers[t].add(fn)


def tag(a):
    return f'{a}{"[H]" if "sub_" + a in bound else ""}({names.get(a, "?")})'


for t in targets:
    cs = sorted(callers[t])
    unhooked = [c for c in cs if 'sub_' + c not in bound]
    print(f'{tag(t)}: {len(cs)} callers, {len(unhooked)} unhooked: ' + ' '.join(tag(c) for c in cs[:14]))
