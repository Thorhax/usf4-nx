"""Port 1146: tools/nvir_equiv.py's conversions of a byte or a half to a float, against plain Python: signed ones sign-extend (a signed
byte was read as an unsigned one, so a rewrite that lost the sign of an 8-bit value would have passed the checker).

    python tools/tests/nvir_equiv_cvt_test.py
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import nvir_equiv as N  # noqa: E402

VALUES = np.array([0, 1, 0x7F, 0x80, 0xFF, 0x7FFF, 0x8000, 0xFFFF, 0x80FF7F01, 0x7F80FF80, 0xFFFFFFFF, 0x12345678], np.uint32)


class In:
    lanes = len(VALUES)


def cvt(text):
    run = N.Run(N.prepare('MAIN:-1 ()\nBB:0 (1 instructions)\n'), In)
    run.reg['%r1'] = VALUES
    run.exec_alu(N.parse_ins(text), np.ones(len(VALUES), bool))
    return N.f32(run.reg['%r2'])


bad = 0
for bits, name in ((8, 's8'), (8, 'u8'), (16, 's16'), (16, 'u16')):
    for at in range(32 // bits):
        # (SUBOP counts bytes in both, as nv50 IR prints it.)
        sub = f'(SUBOP:{at * bits // 8}) ' if at else ''
        got = cvt(f'cvt {sub}f32 %r2 {name} %r1')
        want = [(int(v) >> (at * bits)) & ((1 << bits) - 1) for v in VALUES]
        if name[0] == 's':
            want = [v - (1 << bits) if v >> (bits - 1) else v for v in want]
        if [float(x) for x in got] != [float(x) for x in want]:
            bad += 1
            print('FAILED:', name, 'part', at, list(got), want)
print('nvir_equiv_cvt_test:', 'FAILED' if bad else 'ok')
sys.exit(bad != 0)
