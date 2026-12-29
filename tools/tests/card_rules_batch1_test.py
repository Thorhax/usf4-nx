"""Game-code ideas 73, 75, 77, 78 and 79: the generated tree's card runs skip the flush before a call of a function that
cannot synchronise and take a single store in a loop (tools/gen_card_runs.py); a store to a constant address on a page
Renut never reads keeps no card (tools/store_cards.py); the guest compare-and-swap and fences keep their default forms
without run-time tests unless the switches ask (tools/guest_cas.py, tools/guest_fences.py).

    python tools/tests/card_rules_batch1_test.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gen_card_runs as g  # noqa: E402
import store_cards as sc  # noqa: E402
import guest_cas  # noqa: E402
import guest_fences  # noqa: E402

FUNC = '''DEFINE_REX_FUNC(sub_82000000) {
\tREX_FUNC_PROLOGUE();
\tREX_STORE_D_U32_C(ctx.r31.u32, 0, ctx.r3.u32);
\tREX_STORE_D_U32_C(ctx.r31.u32, 4, ctx.r3.u32);
\t__imp__sub_82000100(ctx, base);
\tsub_82000200(ctx, base);
\tif (REX_PROMOTED_IS(ctr.u32, 0x82000100u)) [[likely]] { REX_PROMOTED_CALL(0x82000100, sub_82000100); sub_82000100(ctx, base); } else { REX_CALL_INDIRECT_FUNC_AT(0x82000000, 1, ctr.u32); }
\treturn;
}

DEFINE_REX_FUNC(sub_82000300) {
\tREX_FUNC_PROLOGUE();
loc_82000310:
\tREX_STORE_D_U32_C(ctx.r31.u32, 0, ctx.r3.u32);
\tctx.r31.u64 = ctx.r31.u64 + 4;
\tif (!cr6.eq) goto loc_82000310;
\treturn;
}
'''


def main():
    bad = []
    lines = FUNC.split('\n')
    out, runs, _ = g.rewrite(lines, quiet=frozenset({'sub_82000100'}))
    text = '\n'.join(out)
    if '\t__imp__sub_82000100(ctx, base);' not in text:
        bad.append('a quiet callee was flushed before (idea 73)')
    if '{ REX_CARD_FLUSH_G(); sub_82000200(ctx, base); }' not in text:
        bad.append('a callee not known quiet (through a hook) lost its flush')
    if 'REX_PROMOTED_CALL(0x82000100, sub_82000100); sub_82000100(ctx, base); }' not in text:
        bad.append('the promoted call of a quiet callee was flushed')
    if '{ REX_CARD_FLUSH_G(); REX_CALL_INDIRECT_FUNC_AT(0x82000000, 1, ctr.u32); }' not in text:
        bad.append('the indirect fallback lost its flush')
    if runs != 2:
        bad.append('%d functions with runs, wanted 2 (the single store in a loop: idea 75)' % runs)
    g.LOOP_ONE = False
    _, runs1, _ = g.rewrite(lines, quiet=frozenset())
    g.LOOP_ONE = True
    if runs1 != 1:
        bad.append('the loop rule is not behind its switch')
    if g.restore(out) != lines:
        bad.append('--restore does not give the text back')

    # idea 77: constant addresses
    def unread(body, expr, disp):
        ls = ['\t' + l for l in body]
        return sc.const_unread(expr, disp, ls, len(ls))
    if not unread(['ctx.r11.s64 = -2103312384;', 'ctx.r11.s64 = ctx.r11.s64 + 1152;'], 'ctx.r11.u32', 8):
        bad.append('a store into the image data (0x82A20488) keeps its card')
    if unread(['ctx.r11.s64 = -1610608640;'], 'ctx.r11.u32', 0):  # 0xA0001000: a view Renut reads
        bad.append('a store into a view lost its card')
    if unread(['ctx.r11.s64 = -2103312384;', 'loc_82000010:'], 'ctx.r11.u32', 0):
        bad.append('a constant across a label')
    if unread(['ctx.r11.s64 = -2103312384;', 'ctx.r11.u64 = REX_LOAD_U32(ctx.r3.u32);'], 'ctx.r11.u32', 0):
        bad.append('a constant after another write')
    if unread(['ctx.r11.s64 = -2103312384;', 'sub_82000100(ctx, base);'], 'ctx.r11.u32', 0):
        bad.append('a constant across a call')
    if unread(['r11.s64 = -2097152;'], 'r11.u32', -8):  # 0xFFDFFFF8: the top view
        bad.append('a store into the top view lost its card')

    # ideas 78 and 79: the forms behind their switches
    cas, fences = guest_cas.MACROS, guest_fences.MACROS
    if '#if !defined(REX_GUEST_CAS_RUNTIME_SWITCH)' not in cas or 'if (!g_rex_guest_cas_seq_cst)' not in cas:
        bad.append('the compare-and-swap forms (idea 78)')
    if '#elif !defined(REX_GUEST_FENCES_RUNTIME_SWITCH)' not in fences or 'g_rex_guest_fence_full' not in fences:
        bad.append('the fence forms (idea 79)')
    if bad:
        sys.exit('FAIL: ' + '; '.join(bad))
    print('card_rules_batch1_test: OK')


if __name__ == '__main__':
    main()
