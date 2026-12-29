"""Game-code idea 86 (tools/double_stores.py): the stores of a float register's bits become the vector-unit form, the
others stay, and --restore gives the text back.

    python tools/tests/double_stores_test.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import double_stores as ds  # noqa: E402

SRC = '''\tREX_STORE_D_U64(r1l.u32, -40, f31.u64);
\tREX_DEAD_SAVE(REX_STORE_D_U64(ctx.r1.u32, -48, ctx.f30.u64));
\tREX_STORE_D_U64_C(ctx.r3.u32, 8, f1.u64);
\tBANJO_HOT_STORE_D_U64_C(l_r3.u32, 16, l_f2.u64);
\tBANJO_HOT_STORE_D_U64(l_r1.u32, -56, ll_f13.u64);
\tREX_STORE_D_U64(ctx.r3.u32, 8, ctx.r4.u64);
\tREX_STORE_D_U64(ctx.r3.u32, 8, f1.u64 ^ 1);
\tf0.s64 = int64_t(f1.f64);
\tREX_STORE_D_U64(r1l.u32, -8, f0.u64);'''
WANT = '''\tREX_STORE_D_F64BE(r1l.u32, -40, f31.f64);
\tREX_DEAD_SAVE(REX_STORE_D_F64BE(ctx.r1.u32, -48, ctx.f30.f64));
\tREX_STORE_D_F64BE_C(ctx.r3.u32, 8, f1.f64);
\tBANJO_HOT_STORE_D_F64BE_C(l_r3.u32, 16, l_f2.f64);
\tBANJO_HOT_STORE_D_F64BE(l_r1.u32, -56, ll_f13.f64);
\tREX_STORE_D_U64(ctx.r3.u32, 8, ctx.r4.u64);
\tREX_STORE_D_U64(ctx.r3.u32, 8, f1.u64 ^ 1);
\tf0.s64 = int64_t(f1.f64);
\tREX_STORE_D_U64(r1l.u32, -8, f0.u64);'''


def main():
    out, n = ds.rewrite(SRC, True)
    if out != WANT or n != 5:
        sys.exit('FAIL:\n' + out)
    back, _ = ds.rewrite(out, False)
    if back != SRC:
        sys.exit('FAIL: restore gave\n' + back)
    again, n2 = ds.rewrite(out, True)
    if again != WANT or n2 != 5:
        sys.exit('FAIL: a second run differs')
    if 'REX_DOUBLE_STORES_INTEGER' not in ds.MACROS or 'DoubleToBigEndian' not in ds.MACROS:
        sys.exit('FAIL: the macros')
    print('double_stores_test: OK')


if __name__ == '__main__':
    main()
