"""Game-code idea 92 (tools/stack_stores.py): the marking of a function's stack stores by their instruction index (only a
D-form statement that still names the comment's base register), the restore, and store_cards.py taking a marked base
as the stack (and double_stores.py still finding a marked double store).

    python tools/tests/stack_stores_test.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stack_stores as ss  # noqa: E402
import store_cards as sc  # noqa: E402
import double_stores as ds  # noqa: E402

BODY = '''\tREX_FUNC_PROLOGUE();
\t// stw r11,8(r3)
\tREX_STORE_D_U32(ctx.r3.u32, 8, r11.u32);
\t// stfs f1,12(r31)
\ttemp.f32 = float(ctx.f1.f64);
\tREX_STORE_D_U32(r31.u32, 12, temp.u32);
\t// stw r11,16(r4)
\tREX_STORE_D_U32(ctx.r4.u32, 16, r11.u32);
\t// stfd f2,24(r3)
\tREX_STORE_D_U64(ctx.r5.u32, 24, ctx.f2.u64);
\t// stw r0,0(r3)
\tREX_STORE_D_U32(ctx.r3.u32, 0, r0.u32);'''
WANT = '''\tREX_FUNC_PROLOGUE();
\t// stw r11,8(r3)
\tREX_STORE_D_U32(REX_SD(ctx.r3.u32), 8, r11.u32);
\t// stfs f1,12(r31)
\ttemp.f32 = float(ctx.f1.f64);
\tREX_STORE_D_U32(REX_SD(r31.u32), 12, temp.u32);
\t// stw r11,16(r4)
\tREX_STORE_D_U32(ctx.r4.u32, 16, r11.u32);
\t// stfd f2,24(r3)
\tREX_STORE_D_U64(ctx.r5.u32, 24, ctx.f2.u64);
\t// stw r0,0(r3)
\tREX_STORE_D_U32(ctx.r3.u32, 0, r0.u32);'''


def main():
    bad = []
    lines = BODY.split('\n')
    # instructions 0, 1 and 3 are stack stores by the analysis; 3's statement names another base (r5): left as it is;
    # 2 and 4 are not in the set
    n = ss.mark_lines(lines, {0, 1, 3})
    if '\n'.join(lines) != WANT or n != 2:
        bad.append('marking (%d):\n%s' % (n, '\n'.join(lines)))
    if ss.MARK.sub(r'\1', WANT) != BODY:
        bad.append('restore')
    if not sc.stack_arg('REX_SD(l_r3.u32)', [], 0) or sc.stack_arg('l_r3.u32', [], 0):
        bad.append('store_cards does not take a marked base as the stack (or takes an unmarked one)')
    out, k = ds.rewrite('\tBANJO_HOT_STORE_D_U64(REX_SD(l_r3.u32), 8, l_f2.u64);', True)
    if k != 1 or 'BANJO_HOT_STORE_D_F64BE(REX_SD(l_r3.u32), 8, l_f2.f64)' not in out:
        bad.append('double_stores misses a marked base: ' + out)
    if 'define REX_SD(base) base' not in ss.MACROS:
        bad.append('the pch macro')
    if bad:
        sys.exit('FAIL: ' + '; '.join(bad))
    print('stack_stores_test: OK')


if __name__ == '__main__':
    main()
