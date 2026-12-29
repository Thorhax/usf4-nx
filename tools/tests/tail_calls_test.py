"""Port 469: tools/tail_calls.py on a small generated file: which calls become guaranteed tail calls and which stay.

  python tools/tests/tail_calls_test.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import tail_calls  # noqa: E402

SRC = '''DEFINE_REX_FUNC(sub_82000000) {
\tREX_FUNC_PROLOGUE();
\t// b 0x82000100
\tsub_82000100(ctx, base);
\treturn;
loc_82000010:
\tif (ctx.r3.u32 == 0) {
\t\t__imp__sub_82000200(ctx, base);
\t\treturn;
\t}
\tREX_INL(sub_82000300)(ctx, base);
\treturn;
}

static inline void inl_sub_82000400(PPCContext& __restrict ctx, uint8_t* base) {
\t__imp__KeSetEvent(ctx, base);
\treturn;
}

static void copy_sub_82000500(PPCContext& __restrict ctx, uint8_t* base, PPCRegister& r3) {
\tsub_82000600(ctx, base);
\treturn;
}

DEFINE_REX_FUNC(sub_82000700) {
\tsub_82000800(ctx, base);
\tctx.r3.u64 = 0;
\treturn;
\tsub_82000900(ctx, base, 1);
\treturn;
\tsub_82000A00(ctx, base);
\t\treturn;
}
'''

WANT_TAIL = ['sub_82000100', '__imp__sub_82000200', '__imp__KeSetEvent']
WANT_KEPT = ['REX_INL(sub_82000300)(ctx, base);', '\tsub_82000600(ctx, base);', '\tsub_82000800(ctx, base);',
             'sub_82000900(ctx, base, 1);', '\tsub_82000A00(ctx, base);']


def main():
    out, n = tail_calls.rewrite(SRC)
    bad = 0
    for name in WANT_TAIL:
        if f'REX_MUSTTAIL return {name}(ctx, base);' not in out:
            print('FAIL: not a tail call:', name)
            bad += 1
    for text in WANT_KEPT:
        if text not in out or ('REX_MUSTTAIL return ' + text.strip()) in out:
            print('FAIL: changed:', text.strip())
            bad += 1
    if n != len(WANT_TAIL):
        print(f'FAIL: {n} rewrites, wanted {len(WANT_TAIL)}')
        bad += 1
    # the return after a rewritten call is gone; the others stay
    if out.count('return;') != SRC.count('return;') - len(WANT_TAIL):
        print('FAIL: return count', out.count('return;'))
        bad += 1
    print('tail_calls_test:', 'PASS' if not bad else f'FAIL ({bad})')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
