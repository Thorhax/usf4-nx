#!/usr/bin/env python3
"""Port 2013: tools/deko3d_variant_predict.py Predictor.predict_pairs (--pairs): the records of pairings known from elsewhere.
  python tools/tests/variant_predict_pairs_test.py
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import deko3d_variant_predict as dvp  # noqa: E402

bad = []


def check(cond, what):
    if not cond:
        bad.append(what)


class Stub(dvp.Predictor):
    def __init__(self, sample):
        self.sample = {(v, p, tuple(sorted(s.items()))) for v, p, s in sample}


V1, V2, V3, A, B, ZERO = '1' * 16, '2' * 16, '3' * 16, 'A' * 16, 'B' * 16, dvp.ZERO
# (932 is the vertex stage's word, 903 and 977 the draw's; -1 and -2 the vertex stage's too, and of a bare record)
a = V1, A, {903: 5, 977: 1, 932: 7, 926: 3}
b = V2, B, {903: 8, 932: 9, 926: 3}
assert all(dvp.is_full(x[2]) for x in (a, b)) and 932 in dvp.Predictor.VS_KEYS and 903 not in dvp.Predictor.VS_KEYS


def run(sample, predicted, pairs, **more):
    return {(h, tuple(sorted(s.items()))): sc for h, s, sc in Stub(sample).predict_pairs(predicted, pairs, **more)}


def key(vs, ps, s):
    return (vs, ps), tuple(sorted(s.items()))


got = run([a, b], [], [(V2, A)])
check(got.get(key(V2, A, {903: 5, 977: 1, 932: 9, 926: 3})) == 0.9, "the pixel shader's state with the other vertex shader's words")
check(all(h == (V2, A) for h, _ in got), 'only the pairing asked for')
check(not run([a, b], [], [(V3, A), (V1, 'C' * 16), (V1, ZERO)]), 'a shader without a record')
check(key(*a) not in run([a, b], [], [(V1, A)]), 'nothing the sample holds')
p = [((V2, A), {903: 5, 977: 1, 932: 9, 926: 3}, 0.2), ((V2, A), {903: 6, 932: 9, 926: 3}, 0.95)]
got = run([a, b], p, [(V2, A)])
check(got[key(V2, A, p[0][1])] == 0.9 and got[key(V2, A, p[1][1])] == 0.95, 'a record the predictor had: the higher score')
many = [(V1, A, {903: 100 + i, 932: 7, 926: 3}) for i in range(20)]
got = run(many + [b], [], [(V2, A)], per_shader=4)
check(sum(1 for _, s in got if dict(s).get(903)) == 4, 'so many a shader')
check(got == run(list(reversed(many)) + [b], [], [(V2, A)], per_shader=4), 'the same in every run')
with tempfile.TemporaryDirectory() as t:
    f = os.path.join(t, 'p.txt')
    open(f, 'w').write(f'# a comment\n{V1.lower()} {A.lower()} 12  # drawn\n\n')
    check(dvp.Predictor.read_pairs(f) == {(V1, A)}, 'the file')
    open(f, 'w').write('vs_1 ps_2\n')
    try:
        dvp.Predictor.read_pairs(f)
        check(False, 'a line that is no pairing')
    except SystemExit:
        pass

print('variant_predict_pairs_test:', 'PASS' if not bad else 'FAIL: ' + '; '.join(bad[:5]))
sys.exit(1 if bad else 0)
