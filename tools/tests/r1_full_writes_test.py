"""Game-code idea 41 (tools/r1_full_writes.py): r1's update-form writes become whole-register writes, the others stay,
and --restore gives the text back.

    python tools/tests/r1_full_writes_test.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import r1_full_writes as r  # noqa: E402

SRC = ['\tea = -144 + r1l.u32;', '\tr1l.u32 = ea; REX_R1_SYNC();', '\tctx.r1.u32 = ea;', '\tl_r1.u32 = ea;',
       '\t\tll_r1.u32 = ea;', '\tr31.u32 = ea;', '\tctx.r11.u32 = ea;', '\tl_r1.u32 = ea + 4;']
WANT = ['\tea = -144 + r1l.u32;', '\tr1l.u64 = ea; REX_R1_SYNC();' + r.MARK, '\tctx.r1.u64 = ea;' + r.MARK,
        '\tl_r1.u64 = ea;' + r.MARK, '\t\tll_r1.u64 = ea;' + r.MARK, '\tr31.u32 = ea;', '\tctx.r11.u32 = ea;',
        '\tl_r1.u32 = ea + 4;']


def main():
    out, n = r.rewrite(SRC, True)
    if out != WANT or n != 4:
        sys.exit('FAIL: %s' % out)
    back, _ = r.rewrite(out, False)
    if back != SRC:
        sys.exit('FAIL: restore gave %s' % back)
    again, n2 = r.rewrite(out, True)
    if again != WANT or n2 != 4:
        sys.exit('FAIL: a second run differs')
    print('r1_full_writes_test: OK')


if __name__ == '__main__':
    main()
