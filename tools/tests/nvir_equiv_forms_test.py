#!/usr/bin/env python3
"""Port 1055 (nfsmw-nx F14, 2026-12-26): tools/nvir_equiv.py runs a SET joined with a predicate and a multiply in FMZ mode (`dnz`) as what they
are, not as the plain compare and product.
    python tools/tests/nvir_equiv_forms_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
try:
    import numpy as np
    import nvir_equiv as nv
except ImportError as e:
    print('skipped: ' + str(e))
    sys.exit(0)

bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


class Lanes:
    lanes = 6


A = np.array([1, 0, -0.0, np.inf, np.nan, 3], np.float32)
B = np.array([1, np.inf, 5, 0, 0, -2], np.float32)
P = np.array([False, True, False, True, False, True])


def run(line):
    r = nv.Run({}, Lanes())
    r.reg.update({'%r1': nv.bits_of(A), '%r2': nv.bits_of(B), '%r3': nv.bits_of(np.full(6, 0.5, np.float32)), '%p4': P})
    r.exec_alu(nv.parse_ins(line), np.ones(6, bool))
    return r.reg['%r9']


eq = A == B
for how, want in (('or', eq | P), ('and', eq & P), ('xor', eq ^ P)):
    got = run('set %s ftz u32 %%r9 eq f32 %%r1 %%r2 %%p4' % how)
    check(((got != 0) == want).all(), 'set %s with a predicate' % how)
check(((run('set ftz u32 %r9 eq f32 %r1 %r2') != 0) == eq).all(), 'a set alone, as before')
try:
    run('set u32 %r9 eq f32 %r1 %r2 %p4')
    check(False, 'a third operand without its operation is refused')
except RuntimeError:
    check(True, 'a third operand without its operation is refused')

os.environ.pop('NVIR_FMZ_ZERO', None)
f = lambda bits: bits.view(np.float32)  # noqa: E731
check((run('mul dnz f32 %r9 %r1 %r2') == nv.bits_of(np.array([1, 0, 0, 0, 0, -6], np.float32))).all(), 'mul dnz: a zero operand gives +0')
check((f(run('mad dnz f32 %r9 %r1 %r2 %r3')) == np.array([1.5, .5, .5, .5, .5, -5.5], np.float32)).all(), 'mad dnz: the product is zero, the sum stays')
check(np.isnan(f(run('mul ftz f32 %r9 %r1 %r2'))[[1, 3, 4]]).all(), 'mul ftz: the plain product, as before')
os.environ['NVIR_FMZ_ZERO'] = 'signed'
check((run('mul dnz f32 %r9 %r1 %r2')[2] == 0x80000000), 'NVIR_FMZ_ZERO=signed: -0 * 5 is -0')
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
