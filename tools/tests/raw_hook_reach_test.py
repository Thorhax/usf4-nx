#!/usr/bin/env python3
"""renut-ultimate (2026-12-27, batch 9, idea 5332): tools/localize_native.py's raw_hook_reach.

A raw Renut hook whose text names the context only as ctx.rN.field has a known reach; one that hands ctx on, or does anything
else with it, has none. And this game's D3DResource_AddRef and _Release are known by name, whichever form their hooks have:
A/B 717 made them raw hooks, and the copies then handed over every register round their calls without a word.

    python tools/tests/raw_hook_reach_test.py
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import localize_native as ln  # noqa: E402

H = 'BANJO_RENUT_HOOK_RAW(sub_%08X) {%s}\n'
CASES = [  # body, (mention, change) or None
    ('\n  u32 n;\n  ctx.r3.u64 = AddAtBase(base, ctx.r3.u32, n) ? n : Add(ctx.r3.u32);\n', ('f1 r1 r3', 'f1 r3')),
    ('  // ctx goes nowhere\n  Draw(ctx.r3.u32, ctx.r5.u32, ctx.f2.f64);\n', ('f1 f2 r1 r3 r5', 'f1 r3')),
    ('  if (ctx.r4.u32 == 7 && ctx.r5.u32 != 0) { ctx.r3.u64 = 0; }\n', ('f1 r1 r3 r4 r5', 'f1 r3')),
    ('  ctx.r4.u32 = 1;\n', ('f1 r1 r3 r4', 'f1 r3 r4')),          # half a register: read and written
    ('  if (a &&ctx.r6.u32) Go();\n', ('f1 r1 r3 r6', 'f1 r3')),
    ('  x = y & ctx.r6.u32;\n', ('f1 r1 r3 r6', 'f1 r3')),
    ('  __imp__sub_82000000(ctx, base);\n', None),                 # handed on
    ('  Take(&ctx.r3.u64);\n', None),                              # an address
    ('  auto &r = ctx.r4;\n', None),                               # a reference to a whole register
    ('  u64 &r = ctx.r4.u64;\n', None),                            # a reference to a field
    ('  ctx.r4.u64 += 1;\n', None),
    ('  ++ctx.r4.u64;\n', None),
    ('  ctx.r4.u64++;\n', None),
    ('  ctx.r14.u64 = 0;\n', None),                                # a register the callers keep
    ('  ctx.v1 = v;\n', None),
    ('  ctx.fpscr.enableFlushMode();\n', None),
    ('  PPCContext c = ctx;\n', None),
    ('\n#if X\n  ctx.r3.u64 = 0;\n#endif\n', None),
]


def main():
    text = ''.join(H % (0x82000000 + 16 * i, body) for i, (body, _) in enumerate(CASES))
    got = ln.raw_hook_reach(text)
    for i, (body, want) in enumerate(CASES):
        have = got.get('sub_%08X' % (0x82000000 + 16 * i))
        want = want and tuple(w.split() for w in want)
        assert (have and tuple(have)) == want, (body, have, want)
    twice = H % (0x82000000, ' ctx.r3.u64 = 0; ') * 2
    assert not ln.raw_hook_reach(twice), 'an address two hooks name'
    assert not ln.raw_hook_reach('// ' + H % (0x82000000, ' ctx.r3.u64 = 0; ')), 'a hook in a comment'

    # this tree's two: known in either form
    src = '\n'.join(open(p, encoding='utf-8', errors='replace').read() for p in
                    glob.glob(os.path.join(ln.APP, 'src', 'renut_engine', 'gpu', 'd3d', 'hooks', '*.cpp')))
    names = re.findall(r'(?m)^BANJO_RENUT_HOOK\((sub_[0-9A-F]{8}),\s*D3DResource_(?:AddRef|Release)_hook\)', src)
    names += [m.group(1) for m in re.finditer(r'(?ms)^BANJO_RENUT_HOOK_RAW\((sub_[0-9A-F]{8})\)\s*\{(.*?)^\}', src)
              if re.search(r'\bD3DResource_(?:AddRef|Release)_hook\b', m.group(2))]
    reach = ln.pure_hook_reach()
    for name in names:
        assert name in reach, name + ': a reference count hook the localizer does not know'
        assert set(reach[name][0]) <= {'r1', 'r3', 'f1'} and set(reach[name][1]) <= {'r3', 'f1'}, (name, reach[name])
    print('raw_hook_reach_test: OK (%d texts, %d reference count hooks known)' % (len(CASES) + 2, len(names)))


main()
