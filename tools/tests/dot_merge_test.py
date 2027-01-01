#!/usr/bin/env python3
"""tools/dot_merge.py (game-code ideas 146 and 149): what it merges, what it must leave, and that --restore gives the text
back. Also that the passes over the machine copies see every form of a copy's opening line (idea 162).
  python tools/tests/dot_merge_test.py"""
import collections
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import card_groups  # noqa: E402
import dot_merge as dm  # noqa: E402
import ssasr_copy_rewrites  # noqa: E402
import vec_const_fold  # noqa: E402
import vec_dp_merge  # noqa: E402


def dp(d, a, b, imm='0xFF'):
    return f'\tsimde_mm_store_ps({d}.f32, simde_mm_dp_ps(simde_mm_load_ps({a}.f32), simde_mm_load_ps({b}.f32), {imm}));'


def merge(d, b, a, hl='hi'):    # vmrghw / vmrglw d, b, a as the generator writes it (the registers' words lie reversed)
    return (f'\tsimde_mm_store_si128((simde__m128i*){d}.u32, simde_mm_unpack{hl}_epi32(simde_mm_load_si128((simde__m128i*){a}.u32), '
            f'simde_mm_load_si128((simde__m128i*){b}.u32)));')


def load(d, a):
    return f'\tsimde_mm_store_si128((simde__m128i*){d}.u8, REX_SHUFFLE_TABLE(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR({a}.u32)), 0));'


TRANSPOSE = [merge('v20', 'v10', 'v12'), merge('v21', 'v11', 'v13'), merge('v22', 'v10', 'v12', 'lo'), merge('v23', 'v11', 'v13', 'lo'),
             merge('v24', 'v20', 'v21'), merge('v25', 'v20', 'v21', 'lo'), merge('v26', 'v22', 'v23'), merge('v27', 'v22', 'v23', 'lo')]
DOTS = [dp('v1', 'v0', 'v24'), dp('v2', 'v0', 'v25'), dp('v3', 'v0', 'v26'), dp('v4', 'v0', 'v27')]
QUAD = [merge('v5', 'v1', 'v3'), merge('v6', 'v2', 'v4'), merge('v7', 'v5', 'v6')]
LOADS = [load('v%d' % k, 'r%d' % k) for k in (10, 11, 12, 13, 0)]
ENDS = []


def run(name, body, want):
    text = '\n'.join(['DEFINE_REX_FUNC(sub_82000000) {'] + body + ['}', ''])
    st = collections.Counter({'dots': 0, 'pairs': 0, 'quads': 0, 'rows': 0, 'functions': 0})
    out = dm.one(text, st)
    got = {k: st[k] for k in want}
    ok = got == want and dm.restore(out) == text and dm.one(dm.restore(out), collections.Counter()) == out
    # every temporary is set before it is read, outside any conditional part
    depth, seen = 0, set()
    for l in out.split('\n')[2:]:
        s = l.strip()
        depth += s.startswith('#if') - s.startswith('#endif') + (s.endswith('{') and not s.startswith('}')) - (s == '}')
        w = re.match(r'rex_mv\d+(?= = )', s)
        if w:
            ok &= depth == 0
            seen.add(w.group(0))
        else:
            ok &= set(re.findall(r'rex_mv\d+', s)) <= seen
    print('%-44s %s %s' % (name, dict(got), 'ok' if ok else 'WRONG (wanted %s)\n%s' % (want, out)))
    ENDS.append(ok)


run('a pair', DOTS[:2] + [merge('v5', 'v1', 'v2')], dict(pairs=1, quads=0, rows=0))
run('a matrix row', LOADS + TRANSPOSE + DOTS + QUAD, dict(pairs=2, quads=0, rows=1))
run('four dots of no matrix', DOTS + QUAD, dict(pairs=2, quads=1, rows=0))
run('a dot overwritten before the merge', DOTS + [load('v1', 'r9')] + QUAD, dict(pairs=1, quads=0, rows=0))
run('a label between', DOTS + ['loc_82000010:'] + QUAD, dict(pairs=0, quads=0, rows=0))
run('a call between', DOTS + ['\tsub_82000100(ctx, base);'] + QUAD, dict(pairs=0, quads=0, rows=0))
run('the flush mode changed between', DOTS + ['\tctx.fpscr.disableFlushMode();'] + QUAD, dict(pairs=0, quads=0, rows=0))
run('a three-element dot product', [dp('v1', 'v0', 'v24', '0xEF'), dp('v2', 'v0', 'v25', '0xEF'), merge('v5', 'v1', 'v2')], dict(pairs=1, rows=0))
run('a transposed vector written before the dots', LOADS + TRANSPOSE[:4] + [load('v21', 'r9')] + TRANSPOSE[4:] + DOTS + QUAD, dict(quads=1, rows=0))
run('the loads in conditional parts',
    ['#if !defined(X)', '\tbool k;', '\tk = r3.u32 == 1;', '\tif (k) [[likely]] {', '\t\tw = 1;', '\t}', '#endif'] +
    sum([['#if !defined(X)', '\tif (k) [[likely]] ' + l.strip(), '\telse', '#endif', l] for l in LOADS], []) + TRANSPOSE + DOTS + QUAD,
    dict(pairs=2, quads=0, rows=1))
run('a block that writes a row after the transposition', LOADS + TRANSPOSE + ['\tif (r3.u32) {', load('v10', 'r9'), '\t}'] + DOTS + QUAD,
    dict(quads=0, rows=1))
run('a block that writes a row before it', LOADS + ['\tif (r3.u32) {', load('v10', 'r9'), '\t}'] + TRANSPOSE + DOTS + QUAD, dict(quads=0, rows=1))
run('a block that writes one dot product', LOADS + TRANSPOSE + DOTS + ['\tif (r3.u32) {', load('v1', 'r9'), '\t}'] + QUAD, dict(pairs=1, rows=0))

TAIL = ' void f_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s'
for head in ('static', 'BANJO_HOT_ROOT_SPEC static', '[[gnu::always_inline]] static inline', '[[gnu::noinline, gnu::cold]] static'):
    for mod in (card_groups.FUNC_START, vec_const_fold.FUNC_START, vec_dp_merge.FUNC_START, ssasr_copy_rewrites.HEAD):
        ENDS.append(bool(mod.match(head + TAIL + ') {')))
        ENDS.append(bool(mod.match(head + TAIL + ', PPCRegister& l_r3, u32& rex_card_run) {')))
        ENDS.append(not mod.match(head + TAIL + ');'))
print('opening lines of a copy: %s' % ('all seen' if all(ENDS[-48:]) else 'MISSED'))
print('PASS' if all(ENDS) else 'FAIL')
sys.exit(not all(ENDS))
