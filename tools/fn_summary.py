#!/usr/bin/env python3
"""pgr3-nx scratch: a compact summary of generated functions: size, stores (with displacements), calls.

  python -I out/fn_summary.py app/generated 823C9DB0 823C9EF8 ...
"""
import glob
import os
import re
import sys

gen, targets = sys.argv[1], set(a.upper() for a in sys.argv[2:])
body = {}
for path in sorted(glob.glob(os.path.join(gen, '*recomp*.cpp'))):
    fn = None
    for line in open(path, encoding='utf-8', errors='replace'):
        m = re.match(r'^(?:DEFINE_REX_FUNC|PPC_FUNC_IMPL)\((?:__imp__)?sub_([0-9A-F]{8})\)', line)
        if m:
            fn = m.group(1) if m.group(1) in targets else None
            if fn:
                body[fn] = []
            continue
        if fn:
            m = re.match(r'^\s*// ([a-z].*)$', line)
            if m:
                body[fn].append(m.group(1).strip())
for f in sorted(body):
    ins = body[f]
    stores = [i for i in ins if re.match(r'st[bhwd]', i)]
    loads = [i for i in ins if re.match(r'l[bhwd]z?\s', i) or re.match(r'ld\s', i)]
    calls = [i.split()[-1] for i in ins if re.match(r'bl?\s+0x', i)]
    print(f'== {f}: {len(ins)} ins; stores: {"; ".join(stores[:14])}')
    print(f'   loads: {"; ".join(loads[:12])}')
    print(f'   calls: {" ".join(calls[:10])}')
