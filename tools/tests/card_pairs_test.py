#!/usr/bin/env python3
"""tools/card_pairs.py (batch 10, idea 5477): two store cards of one pointer (REX_CARDS2, a long store group's end) as one look.  python tools/tests/card_pairs_test.py [--gen app/generated]
  - what is written and taken back, on made-up text (CRLF too); a second run finds nothing
  - tools/card_pages.py reads a pair as the two marks it stands for
  - the look: over every first byte and length the two pages are card p and card p + 1 or p twice, and the group marks the same cards as two single looks (the Switch's form of
    cpu/banjo_hot_card_runs.h, step by step), whatever the neighbours hold
  --gen: every pair of that tree, put back and made again, is the text it was, and card_pages.py finds the same faults in both"""
import argparse, glob, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from card_pairs import back, pair
from card_pages import scan
E = " /* the group's end */"; H = '#pragma once\ntemplate <class S>\nBANJO_HOT_ROOT_SPEC static void f_sub_82000000(PPCContext& ctx, uint8_t* base, S& s) {\n%s\n}\n'
two = lambda r, a, b: 'REX_CARD((u32)(%s.u32)%s); REX_CARD((u32)(%s.u32) + (u32)(%d));%s' % (r, ' + (u32)(%d)' % a if a is not None else '', r, b, E)
one = lambda r, a, d: 'REX_CARD_PAIR((u32)(%s.u32)%s, %d);%s' % (r, ' + (u32)(%d)' % a if a is not None else '', d, E)
T = lambda r, a: r + (' + (uint64_t)(int64_t)(%d)' % a if a is not None else '')          # batch 9's addresses, of a register and of a name of its own
V = lambda r, a: '(u32)(%s)' % r + (' + (u32)(%d)' % a if a is not None else '')
cc = lambda F, r, a, b: 'REX_CARDS2(%s, %s);' % (F(r, a), F(r, b)); cp = lambda F, r, a, d: 'REX_CARD_PAIR(%s, %d);' % (F(r, a), d)
bad = []


def look(card, ea, n):
    """the Switch's REX_CARD_PAIR: the cards it marks"""
    p = ea >> 12
    if not (card.get(p, 0) or card.get(p + 1, 0)): return []
    return [q for q in (p, (ea + n) >> 12) if card.get(q, 0)]


for a, b, w in ((two('r3', None, 1527), one('r3', None, 1527), 1), (two('l_r31', -8, 400), one('l_r31', -8, 408), 1), (two('ctx.r9', 16, 4111), one('ctx.r9', 16, 4095), 1),
                ('if (cr6.eq) { ' + two('r3', 4, 604) + ' goto loc_1; }', 'if (cr6.eq) { ' + one('r3', 4, 600) + ' goto loc_1; }', 1),
                (two('r3', 0, 4096), None, 0), (two('r3', 8, 8), None, 0), (two('r3', 8, 700).replace('REX_CARD((u32)(r3.u32) + (u32)(700)', 'REX_CARD((u32)(r4.u32) + (u32)(700)'), None, 0), (two('r3', 8, 700).replace(E, ''), None, 0),
                (cc(T, 'l_r31.u64', None, 268), cp(T, 'l_r31.u64', None, 268), 1), (cc(T, 'r31.u64', 16, 4111), cp(T, 'r31.u64', 16, 4095), 1), (cc(T, 'ctx.r9.u64', -96, -4), cp(T, 'ctx.r9.u64', -96, 92), 1),
                (cc(T, 'r31.u64', -96, None), cp(T, 'r31.u64', -96, 96), 1), (cc(V, 'rex_cd85', 32, 68), cp(V, 'rex_cd85', 32, 36), 1), (cc(V, 'rex_cd8', None, 68), cp(V, 'rex_cd8', None, 68), 1),
                ('if (cr6.eq) { ' + cc(T, 'r3.u64', 4, 60) + ' }', 'if (cr6.eq) { ' + cp(T, 'r3.u64', 4, 56) + ' }', 1),
                (cc(T, 'r31.u64', 16, 4112), None, 0), (cc(T, 'r31.u64', 16, 16), None, 0), (cc(T, 'r31.u64', 16, 8), None, 0), (cc(T, 'r31.u64', 16, 80).replace('r31', 'r30', 1), None, 0),
                (cc(T, 'r31.u64', -96, 0), None, 0), (cc(T, 'r31.u64', None, 268) + E, None, 0), ('REX_CARDS2((u32)(-2102361328), (u32)(-2102360684));', None, 0), ('REX_CARDS2(REX_CARD_NONE, r3.u64);', None, 0),
                ('REX_CARDS3(r3.u64, r3.u64 + (uint64_t)(int64_t)(3644), r4.u64);', None, 0), ('REX_CARDS2(rex_cd1 ? rex_cd1 : r3.u64, r3.u64 + (uint64_t)(int64_t)(8));', None, 0)):
    for nl in ('\n', '\r\n'):
        t = '\tx = 1;' + nl + '\t' + a + nl; u, n = pair(t)
        if (n, u) != (w, t.replace(a, b) if w else t): bad.append('pair: %s -> %s' % (a, u))
        if pair(u)[1]: bad.append('a second run: ' + a)
        if back(u) != (t, w): bad.append('back: ' + u)
st = lambda d: '\tBANJO_HOT_STORE_D_U32(REX_RQ(r3), %d, r4.u32);\n\tif (s.Stopped()) return;\n' % d
for L in (st(8) + st(900) + '\t%s', st(8) + st(3900) + '\t%s', st(8) + st(400) + st(900) + '\t%s'):   # marked; the end not covered; marked
    for m in ((8, 903), (8, 300)):
        x, y = scan('n_82000000.h', True, H % (L % two('r3', *m)))[0], scan('n_82000000.h', True, H % (L % one('r3', m[0], m[1] - m[0])))[0]
        if [z[0] for z in x] != [z[0] for z in y]: bad.append('card_pages.py: %s %s' % (x, y))
        x, y = scan('n_82000000.h', True, H % (L % cc(T, 'r3.u64', *m)))[0], scan('n_82000000.h', True, H % (L % cp(T, 'r3.u64', m[0], m[1] - m[0])))[0]
        if [z[0] for z in x] != [z[0] for z in y]: bad.append('card_pages.py, REX_CARDS2: %s %s' % (x, y))
for ea in (0xA0001000, 0xA0001800, 0xA0001FFF, 0xE0000FF0):
    for n in (1, 257, 1527, 2047, 2048, 4095):
        for c in range(16):
            p = ea >> 12; card = {p - 1 + i: c >> i & 1 for i in range(4)}; q = (ea + n) >> 12
            if q not in (p, p + 1): bad.append('pages %x %d' % (ea, n))
            if set(look(card, ea, n)) != {z for z in (p, q) if card.get(z, 0)}: bad.append('look %x %d %x' % (ea, n, c))
A = argparse.ArgumentParser(); A.add_argument('--gen'); A = A.parse_args(); k = n = 0
for p in sorted(glob.glob(os.path.join(A.gen, 'hot', '*.h'))) if A.gen else []:
    t = open(p, encoding='utf-8', newline='').read()
    if 'REX_CARD' not in t or not (pair(t)[1] or 'REX_CARD_PAIR(' in t): continue
    u = back(t)[0]; v, c = pair(u); k += 1; n += c
    if 'REX_CARD_PAIR(' in t and v != t: bad.append('%s: made again it is another text' % p)
    if [z[:2] for z in scan(os.path.basename(p), True, u)[0]] != [z[:2] for z in scan(os.path.basename(p), True, v)[0]]: bad.append('%s: card_pages.py finds other faults' % p)
for b in bad[:20]: print('FAIL: ' + b)
print('card_pairs_test: %s%s' % ('ok' if not bad else '%d FAILED' % len(bad), ', %d pairs in %d files' % (n, k) if A.gen else '')); sys.exit(1 if bad else 0)
