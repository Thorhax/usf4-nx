#!/usr/bin/env python3
"""Port 816 (mua-nx 53c8f885): tools/deko3d_variant_predict.py Predictor.predict_bools.
  - --bool-swaps N: every known full record is paired with each of the N commonest boolean vectors of the sample, projected
    onto the shader's own booleans, as a new record at score 0.01; known records are not repeated;
  - --bool-independent: every combination of an independent group's bits the shader declares, for the sample's records;
  - with neither (the default) nothing is added.
  python tools/tests/variant_predict_bools_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import deko3d_variant_predict as dvp  # noqa: E402

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


class Stub(dvp.Predictor):
    """No GLSL files: the shader's declared booleans come from a table."""
    def __init__(self, declared):
        self.sample = set()
        self.declared = declared

    def bool_ids(self, ps):
        return frozenset(self.declared.get(ps, ()))


VS, PS = '1' * 16, '2' * 16
base = {926: 5, 1128: 0, 1129: 0}                  # 926: a full record; two booleans
a = ((VS, PS), {**base, 1128: 1, 1129: 0})
b = ((VS, PS), {**base, 1128: 1, 1129: 1})
p = Stub({PS: (1128, 1129)})

out = p.predict_bools([a, b], [], swaps=8, independent=())
got = {tuple(sorted((k, v) for k, v in spec.items() if k in range(1000, 1300))) for _, spec, _ in out}
check(all(sc == 0.01 for _, _, sc in out), 'predicted at score 0.01')
check(not any(spec == a[1] or spec == b[1] for _, spec, _ in out), 'the sample\'s own records are not predicted again')
check(len(out) == 0 or all(spec.get(926) == 5 for _, spec, _ in out), 'the draw state is kept')
# the two vectors seen: (1128=1,1129=0) and (1128=1,1129=1): both are known, nothing new from swaps
check(out == [], 'swaps with every vector already known: nothing new: %r' % (out,))

c = ((VS, PS), {**base, 1128: 0, 1129: 1})
out = p.predict_bools([a, c], [], swaps=8)          # vectors (1,0) and (0,1): the swap gives each record the other's
specs = {tuple(sorted(s.items())) for _, s, _ in out}
check(not out or all(s[926] == 5 for _, s, _ in out), 'state kept')
check(out == [], 'a and c already cover the two vectors: nothing new')

d = ((VS, PS), {**base, 1128: 0, 1129: 0})
out = p.predict_bools([a, d], [], swaps=8)           # vectors (1,0), (0,0): d gets (1,0)? known; a gets (0,0)? known
check(out == [], 'both vectors are on both records: nothing new')

# an independent group: every combination of the group's bits for the sample's records
out = p.predict_bools([a], [], swaps=0, independent=(1128, 1129))
combos = {tuple(sorted((k, v) for k, v in s.items() if k in (1128, 1129))) for _, s, _ in out}
check(combos == {((1128, 0), (1129, 0)), ((1128, 0), (1129, 1)), ((1128, 1), (1129, 1))},
      'three new combinations of two free bits (the fourth is the record itself): %r' % (combos,))
out = p.predict_bools([a], [], swaps=0, independent=())
check(out == [], 'no swaps, no group: nothing added')
out = Stub({}).predict_bools([a], [], swaps=8, independent=(1128,))
check(out == [], 'a shader with no booleans declared: nothing added')

print('variant_predict_bools_test: %s' % ('ok' if not failures else '%d FAILED' % failures))
sys.exit(1 if failures else 0)
