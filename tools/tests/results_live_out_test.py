"""Game-code idea 51 (tools/localize_native.py, live_out_keep): r3 and f1 follow the analyses' LiveOut like the other
volatile registers; r1, r2, r13 and the non-volatile registers are always written back; with the switch off r3 and
f1 are kept as before.

    python tools/tests/results_live_out_test.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import localize_native as ln  # noqa: E402

ADDR = 0x82000000
ALL = (1 << 192) - 1


def bit(reg):
    return ln.reg_bit(reg)


def keep_with(dead, results_on=True):
    mask = ALL
    for r in dead:
        mask &= ~(1 << bit(r))
    ln._live_out = {ADDR: mask & ((1 << 64) - 1)}
    ln._reg_liveness = {'live_out': {ADDR: mask}, 'sites': {}, 'indirect': {}}
    ln.RESULTS_LIVE_OUT = results_on
    return ln.live_out_keep('sub_%08X' % ADDR)


def main():
    ln.LIVE_OUT = True
    bad = []
    k = keep_with(['r3', 'f1', 'r5', 'r1', 'r2', 'r13', 'r31', 'f14'])
    for reg, want in (('r3', False), ('f1', False), ('r5', False), ('r4', True), ('f2', True),
                      ('r1', True), ('r2', True), ('r13', True), ('r31', True), ('f14', True), ('cr6', True)):
        if k(reg) != want:
            bad.append('%s kept=%s, wanted %s' % (reg, k(reg), want))
    k = keep_with(['r3', 'f1'], results_on=False)
    for reg in ('r3', 'f1'):
        if not k(reg):
            bad.append('%s dropped with the switch off' % reg)
    k = keep_with(['r5'])
    if not (k('r3') and k('f1')):
        bad.append('a live r3 / f1 dropped')
    if keep_with([]) is not None:
        bad.append('everything live is not "keep everything"')
    if bad:
        sys.exit('FAIL: ' + '; '.join(bad))
    print('results_live_out_test: OK')


if __name__ == '__main__':
    main()
