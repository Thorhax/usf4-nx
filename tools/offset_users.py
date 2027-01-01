#!/usr/bin/env python3
"""pgr3-nx scratch: which generated functions use a displacement (e.g. 10396) in a load/store.

  python -I out/offset_users.py app/generated 10396 10428 10384
"""
import glob
import os
import re
import sys

gen, offs = sys.argv[1], set(sys.argv[2:])
pat = re.compile(r'^\s*// (l[bhwd]z?u?x?|st[bhwd]u?|lwa|lha)\s+r\d+,(-?\d+)\(r(\d+)\)')
hits = {}
for path in sorted(glob.glob(os.path.join(gen, '*recomp*.cpp'))):
    fn = None
    for line in open(path, encoding='utf-8', errors='replace'):
        m = re.match(r'^(?:DEFINE_REX_FUNC|PPC_FUNC_IMPL)\((?:__imp__)?(sub_[0-9A-F]{8})\)', line)
        if m:
            fn = m.group(1)
            continue
        m = pat.match(line)
        if m and m.group(2) in offs and fn:
            hits.setdefault(fn, []).append(f'{m.group(1)} {m.group(2)}(r{m.group(3)})')
for fn in sorted(hits):
    print(fn, ' '.join(sorted(set(hits[fn]))))
