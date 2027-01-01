#!/usr/bin/env python3
"""pgr3-nx (its out/dis.py; renamed here: tools/dis.py shadowed the standard library's dis, which numpy imports): the PowerPC listing of generated functions (the comment lines), N instructions each.

  python -I tools/generated_listing.py app/generated 60 823CA6E0 823D0D50
"""
import glob
import os
import re
import sys

gen, n, targets = sys.argv[1], int(sys.argv[2]), [a.upper() for a in sys.argv[3:]]
want = set(targets)
body = {}
for path in sorted(glob.glob(os.path.join(gen, '*recomp*.cpp'))):
    fn = None
    for line in open(path, encoding='utf-8', errors='replace'):
        m = re.match(r'^(?:DEFINE_REX_FUNC|PPC_FUNC_IMPL)\((?:__imp__)?sub_([0-9A-F]{8})\)', line)
        if m:
            fn = m.group(1) if m.group(1) in want else None
            if fn:
                body[fn] = []
            continue
        if fn:
            m = re.match(r'^\s*// ([a-z].*)$', line)
            if m:
                body[fn].append(m.group(1).strip())
for f in targets:
    ins = body.get(f, [])
    print(f'== {f} ({len(ins)})')
    for i, x in enumerate(ins[:n]):
        print(f'  {int(f, 16) + 4 * i:08X} {x}')
