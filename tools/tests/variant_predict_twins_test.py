#!/usr/bin/env python3
"""Port 1983: tools/deko3d_variant_predict.py Predictor.predict_twins: the sample's records with one word of the draw changed.
  - the alpha function (903): every value the sample has, for every record; another word of the state or of the vertex stage only when the
    sample shows some draw with two values of it and all else the same;
  - the other size of target (bit 31 of 926), whatever the sample has;
  - one word at a time, never a record that is known, no bare record, no fetch slot's word touched, scores under a sure record's.
  python tools/tests/variant_predict_twins_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import deko3d_variant_predict as dvp  # noqa: E402

bad = []


def check(cond, what):
    if not cond:
        bad.append(what)


class Stub(dvp.Predictor):
    def __init__(self):
        self.sample = set()


BIG = 1 << 31
A, B, C, VS = 'A' * 16, 'B' * 16, 'C' * 16, '1' * 16
ZERO = dvp.ZERO


def twins(sample, predicted=()):
    out = Stub().predict_twins(sample, list(predicted))
    return {(h, tuple(sorted(s.items()))): sc for h, s, sc in out}


def key(h, s):
    return h, tuple(sorted(s.items()))


a = ((VS, A), {926: BIG | 3, 903: 5, 950: 7, 977: 1})
b = ((VS, B), {926: BIG | 1, 903: 8, 977: 1})
got = twins([a, b])
check(set(got) == {key((VS, A), {**a[1], 903: 8}), key((VS, B), {**b[1], 903: 5}), key((VS, A), {**a[1], 926: 3}), key((VS, B), {**b[1], 926: 1})},
      f'the alpha function and the size alone: {got}')
check(all(0 < sc < 1 for sc in got.values()), 'scores')

# A word nobody was seen to change alone stays (977 differs together with 903 here); one that was (909 of A) goes to the others.
c = ((VS, C), {926: BIG, 903: 5})
got = twins([a, c])
check(not any(dict(s).get(977) != {A: 1, C: None}[h[1]] for h, s in got), 'a word that never changes alone is left')
a2 = ((VS, A), {**a[1], 909: 1})
got = twins([a, a2, c])
check(key((VS, C), {**c[1], 909: 1}) in got, 'a word that changes alone goes to another shader')
check(key(a[0], a[1]) not in got and key(a2[0], a2[1]) not in got, 'no record that is known')
# The vertex stage's words too; a word that goes away is left out, not 0.
v = ((VS, B), {926: BIG | 1, 932: 5}), ((VS, B), {926: BIG | 1}), ((VS, A), {926: BIG | 3, 932: 5})
check(key((VS, A), {926: BIG | 3}) in twins(v), 'a word away')
# The size's word goes when nothing is left of it, and comes when there was none.
check(key((VS, C), {903: 5}) in twins([c]), 'no word of 0')
check(key((VS, C), {903: 5, 934: 1, 926: BIG}) in twins([((VS, C), {903: 5, 934: 1})]), 'the word made')
# One word at a time; the slots' words are never touched.
for (h, s), _ in twins([a, a2, b, c]).items():
    near = min(len(set(s) ^ set(r.items())) for q, r in (a, a2, b, c) if q == h)
    check(near <= 2, 'one word')
    check(dict(s).get(950) == (7 if h[1] == A else None), 'a slot word')
# Nothing from bare records or draws without a pixel shader; nothing twice that the predictor has.
check(not twins([((VS, A), {901: 15}), ((VS, ZERO), {926: BIG, 903: 5})]), 'bare records')
check(key((VS, A), {**a[1], 903: 8}) not in twins([a, b], [((VS, A), {**a[1], 903: 8}, 0.3)]), 'already predicted')

print('variant_predict_twins_test:', 'PASS' if not bad else 'FAIL: ' + '; '.join(bad[:5]))
sys.exit(1 if bad else 0)
