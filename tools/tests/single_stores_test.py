"""Game-code idea 88 (tools/single_stores.py): a plain conversion's store becomes the vector-unit form, one whose temp
is read again (a forwarded load) stays, and --restore gives the text back.

    python tools/tests/single_stores_test.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import single_stores as ss  # noqa: E402

SRC = '''DEFINE_REX_FUNC(sub_1) {
\ttemp.f32 = float(f0.f64);
\tREX_STORE_D_U32(r31.u32, 5268, temp.u32);
\t// lfs f13,2868(r11)
\ttemp.f32 = float(ctx.f13.f64);
\tREX_STORE_U32(ea, temp.u32);
\ttemp.f32 = float(l_f2.f64);
\tBANJO_HOT_STORE_D_U32_C(l_r3.u32, 16, temp.u32);
\ttemp.f32 = float(f3.f64);
\tREX_STORE_D_U32(r1l.u32, 80, temp.u32);
\tr4.u32 = temp.u32;  /*fwd*/
\ttemp.u32 = rex::ppc::QuietSingleBits(fb0.u32);
\tREX_STORE_D_U32(r1l.u32, 84, temp.u32);
\ttemp.f32 = float(f5.f64 + 1.0);
\tREX_STORE_D_U32(r1l.u32, 88, temp.u32);
}'''
WANT = '''DEFINE_REX_FUNC(sub_1) {
\tREX_STORE_D_F32BE(r31.u32, 5268, f0.f64);
\t// lfs f13,2868(r11)
\tREX_STORE_F32BE(ea, ctx.f13.f64);
\tBANJO_HOT_STORE_D_F32BE_C(l_r3.u32, 16, l_f2.f64);
\ttemp.f32 = float(f3.f64);
\tREX_STORE_D_U32(r1l.u32, 80, temp.u32);
\tr4.u32 = temp.u32;  /*fwd*/
\ttemp.u32 = rex::ppc::QuietSingleBits(fb0.u32);
\tREX_STORE_D_U32(r1l.u32, 84, temp.u32);
\ttemp.f32 = float(f5.f64 + 1.0);
\tREX_STORE_D_U32(r1l.u32, 88, temp.u32);
}'''


def main():
    out, n, kept = ss.rewrite(SRC, True)
    if out != WANT or n != 3 or kept != 1:
        sys.exit('FAIL (%d, %d):\n%s' % (n, kept, out))
    back, _, _ = ss.rewrite(out, False)
    if back != SRC:
        sys.exit('FAIL: restore gave\n' + back)
    again, n2, _ = ss.rewrite(out, True)
    if again != WANT or n2 != 3:
        sys.exit('FAIL: a second run differs')
    if 'REX_SINGLE_STORES_INTEGER' not in ss.MACROS or 'FloatToBigEndian' not in ss.MACROS:
        sys.exit('FAIL: the macros')
    print('single_stores_test: OK')


if __name__ == '__main__':
    main()
