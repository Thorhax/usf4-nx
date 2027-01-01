#!/usr/bin/env python3
"""Port 940 (mua2-nx d16a208d): tools/deko3d_variant_cache.py --sub-one-x (opt-in) and its sub_one_x_copies().

A pipeline with a pixel shader whose 926 has bit 31 (sasrt_gpu_one_x: set only at resolution_scale 1.0) is also made as dynamic resolution
below 720 lines draws it: bit 31 clear, and with the step mask's bits of 1401 / 926 cleared where set. Pipelines without a pixel shader or
without the bit, and the originals, are not touched; the flag is off by default.

    python tools/tests/sub_one_x_test.py
"""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import deko3d_variant_cache as dvc  # noqa: E402

fails = 0


def check(cond, what):
    global fails
    if not cond:
        fails += 1
        print('FAIL:', what)


VS, PS, NOPS = '1' * 16, '2' * 16, '0' * 16
BIT = 0x80000000
plain = ((VS, PS), {926: BIT})
steps = ((VS, PS), {926: BIT | 0x140, 1401: 0x140 | 0x2})
nops = ((VS, NOPS), {926: BIT})
nobit = ((VS, PS), {926: 0x140})
none = ((VS, PS), {})

out = dvc.sub_one_x_copies([plain], 0x140)
check(out == [(0, ((VS, PS), {}))], 'bit 31 only: the copy has 926 gone: %r' % out)
out = dvc.sub_one_x_copies([steps], 0x140)
specs = [sp for _, (_, sp) in out]
check({926: 0x140, 1401: 0x140 | 0x2} in specs, 'bit 31 cleared, steps kept')
check({926: 0x140, 1401: 0x2} in specs, '1401 steps cleared too')
check({926: 0, 1401: 0x140 | 0x2} not in specs and {1401: 0x2} in specs, '926 steps cleared as well (the fetch no longer plain): %r' % specs)
check(len(out) == 4 and all(i == 0 for i, _ in out), 'four copies, all from the source index 0: %d' % len(out))
check(dvc.sub_one_x_copies([nops, nobit, none], 0x140) == [], 'no pixel shader / no bit / empty: nothing')
check(dvc.sub_one_x_copies([plain], 0) == [(0, ((VS, PS), {}))], 'step mask 0: the bit only')
src = {926: BIT | 0x140, 1401: 0x142}
dvc.sub_one_x_copies([((VS, PS), src)], 0x140)
check(src == {926: BIT | 0x140, 1401: 0x142}, 'the source spec is not modified')
check(not any(dvc.sub_one_x_copies([plain], 0x140)[0][1][1].get(926, 0) >> 31 for _ in [0]), 'no copy keeps bit 31')

text = open(os.path.join(ROOT, 'tools', 'deko3d_variant_cache.py'), encoding='utf-8').read()
check("ap.add_argument('--sub-one-x', action='store_true'" in text, 'the flag is store_true (off by default)')
check('if a.sub_one_x:' in text, 'the main block runs only with the flag')
if fails:
    sys.exit(1)
print('sub_one_x_test: OK')
