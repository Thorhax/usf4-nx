"""Game-code idea 99 (tools/r1_same_returns.py): a copy's r1 write-backs are left out only when the root preserves r1,
makes no real call, calls no hand native and nothing else in the header writes ctx.r1.

    python tools/tests/r1_same_returns_test.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import r1_same_returns as rs  # noqa: E402

HEAD = '''// sub_82000000
template <class S>
[[gnu::always_inline]] static inline void f_sub_82000100(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s, PPCRegister& l_r1) {
\tl_r1.s64 = l_r1.s64 + -16;
\tl_r1.s64 = l_r1.s64 + 16;
}
'''
ROOT = '''template <class S>
BANJO_HOT_ROOT_SPEC static void f_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s) {
\tPPCRegister l_r1 = ctx.r1;
\tPPCRegister l_r3 = ctx.r3;
\tl_r1.u32 = l_r1.u32 - 96;
\tif (l_r3.u32 == 0) { ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); return; }
\tf_sub_82000100(ctx, base, s, l_r1);
\tl_r1.s64 = l_r1.s64 + 96;
\t{ ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); return; }
\tctx.r1 = l_r1; ctx.r3 = l_r3;
\tREX_CARD_FLUSH();
}
static void o_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, ::banjo::hot::Logged& s) {
\tctx.r1.s64 = ctx.r1.s64 + -96;
}
'''


def main():
    bad = []
    text = HEAD + ROOT
    out, n = rs.process(text, '82000000', {'sub_82000000'})
    body = out[out.index('f_sub_82000000('):out.index('static void o_sub_82000000')]
    if n != 3 or 'ctx.r1 = l_r1' in body or 'ctx.r3 = l_r3' not in body or 'ctx.r1.s64 = ctx.r1.s64 + -96' not in out:
        bad.append('the root\'s write-backs (%d):\n%s' % (n, out))
    if rs.process(text, '82000000', set())[1]:
        bad.append('a root the proof does not list lost its write-backs')
    called = text.replace('\tf_sub_82000100(ctx, base, s, l_r1);',
                          '\t{ if (s.Open()) return; ctx.r1 = l_r1; sub_82000200(ctx, base); l_r1 = ctx.r1; }')
    if rs.process(called, '82000000', {'sub_82000000'})[1]:
        bad.append('a root with a real call lost its write-backs')
    member_writes = text.replace('\tl_r1.s64 = l_r1.s64 + 16;\n}', '\tl_r1.s64 = l_r1.s64 + 16;\n\tctx.r1 = l_r1;\n}')
    if rs.process(member_writes, '82000000', {'sub_82000000'})[1]:
        bad.append('a header where a member writes ctx.r1 lost the root\'s write-backs')
    # (2026-12-10, b4verify's sub_82536F90) a hand-over of r1 before a member called in the context form: nothing done.
    ctx_member = text.replace('\tf_sub_82000100(ctx, base, s, l_r1);',
                              '\t{ ctx.r1 = l_r1; ctx.r3 = l_r3; f_sub_82000300(ctx, base, s); l_r3 = ctx.r3; }')
    if rs.process(ctx_member, '82000000', {'sub_82000000'})[1]:
        bad.append('a root handing r1 over to a context-form member lost its write-backs')
    if bad:
        sys.exit('FAIL: ' + '; '.join(bad))
    print('r1_same_returns_test: OK')


if __name__ == '__main__':
    main()
