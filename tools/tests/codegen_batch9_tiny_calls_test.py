#!/usr/bin/env python3
"""codegen_batch9_tiny_calls_test.py: ideas 5562 (a tiny function at its call works on the copy's own registers), 5563 (a word of the context nobody reads is not
written) and 5564 (a loop without calls works on locals, not on the context's registers) and 5565 (a value
that only plain statements of one function read stands in a local), module cc23

    python tools/tests/codegen_batch9_tiny_calls_test.py            (about a minute; needs clang++ or g++ for the last two)

1. The forms the rule takes and what it makes of them; what it leaves alone.
2. Made-up copies (members, jumps, loops, blocks over lines, #if, real calls that read the context, with and without hand-overs) as they are and rewritten, side by side: every real call sees the same
   context, and so does the root's caller.
3. Planted faults in the analysis (a call, the root's caller, a jump, one arm of two, a member, the way out of a member, the way round a block) are found.
RENUT_B9_RULES=<folder>, RENUT_TOOLS=<folder>: other rules, other tools."""
import os, random, re, shutil, subprocess, sys, tempfile, unittest
from multiprocessing.pool import ThreadPool

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.environ.get('RENUT_TOOLS') or os.path.dirname(HERE)
RULES = os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9')
sys.dont_write_bytecode = True
sys.path[:0] = [TOOLS, RULES]
import cc23  # noqa: E402

CLANG = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
FN = '[[gnu::always_inline]] static inline void tiny_sub_%s(PPCContext& __restrict ctx, uint8_t* base) {\n\tREX_FUNC_PROLOGUE();\n%s\treturn;\n}\n'
TINY = (FN % ('82100000', '\tctx.r3.u64 = REX_LOAD_D_U32(ctx.r3.u32, 8);  // a getter\n') + FN % ('82100010', '\tctx.r3.s64 = 5;\n') + FN % ('82100020', '')
        + FN % ('82100030', '\tPPCRegister r11{};\n\tr11.u64 = ctx.r4.u64 + 7;\n\tctx.r3.u64 = r11.u64 ^ ctx.r3.u64;\n') + FN % ('82100040', '\tctx.r4.u64 = ctx.r3.u64 + 1;\n\tctx.r3.s64 = 0;\n')
        + '[[gnu::always_inline]] static inline void tiny_sub_82100050(PPCContext& __restrict ctx, uint8_t* base) {\n\tREX_FUNC_PROLOGUE();\n\tctx.r4.s64 = 2;\n\tREX_MUSTTAIL return sub_82009000(ctx, base);\n}\n'
        + FN % ('82100060', '\tREX_STORE_D_U32_C(ctx.r3.u32, 4, ctx.r4.u32);\n\tctx.r4.u64 = REX_LOAD_D_U32(ctx.r3.u32, 4);\n')
        + (FN % ('82100070', '\tREX_CARD_RUN_DECL_G  // cards\n\tPPCRegister r11{};\n\tr11.u64 = ctx.r3.u64 + 3;\n\tctx.r3.u64 = ctx.r4.u64;\n\tREX_STORE_D_U32_C(r11.u32, 8, ctx.r3.u32);\n\t{ REX_CARD_FLUSH_G(); return; }\n\tREX_CARD_FLUSH_G();\n')).replace('\treturn;\n}', '}')
        + (FN % ('82100080', '\tctx.r3.u64 = REX_LOAD_D_U32(ctx.r3.u32, 4);\n\tctx.r4.u64 = ctx.r4.u64 + ctx.r3.u64;\n\tREX_MUSTTAIL return sub_82009000(ctx, base);\n')).replace('\treturn;\n}', '}'))
PCH = '#define REX_FUNC_PROLOGUE() ((void)0)\n#define REX_CARD_FLUSH() ((void)0)\n#define REX_LOUD(x) (ctx.r3.u64 = (x))\n#define REX_LOUDER(x) REX_LOUD(x)\n#define REX_SOFT(x) (x)\n'
HEAD = 'template <class S> static inline void f_sub_%s(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s%s) {\n'
ROOT = 'inline void Native(PPCContext& REX_CTX_NAME, uint8_t* base) {\n\tFast s;\n\tf_sub_82000000(ctx, base, s);\n}\n'
BODIES, EMPTY, QUIET = cc23._tiny_bodies(TINY), {'82100020'}, cc23._quiet_macros(PCH)
KILL = '\tctx.r3.u64 = 1;\n\tctx.r4.u64 = 1;\n'
rule = lambda t, m=cc23: m._file62(t, BODIES, EMPTY, QUIET)
last = lambda t, m=cc23: m._file63(t, BODIES, EMPTY, QUIET)
loop = lambda t, m=cc23: m._file64(t, QUIET, BODIES, EMPTY)
web = lambda t, m=cc23: m._file65(t, QUIET, BODIES, EMPTY)


def one(body, extra=''):
    return HEAD % ('82000000', '') + body + '}\n' + extra + ROOT


class TestTinyCalls(unittest.TestCase):
    def test_bodies(self):
        self.assertEqual({k: (''.join(sorted(v[1])), ''.join(sorted(v[2])), v[3]) for k, v in BODIES.items()}, {'82100000': ('r3', 'r3', None), '82100010': ('', 'r3', None), '82100030': ('r3r4', 'r3', None), '82100040': ('r3', 'r3r4', None),
                         '82100050': ('', 'r4', 'sub_82009000'), '82100060': ('r3r4', 'r4', None), '82100070': ('r3r4', 'r3', None), '82100080': ('r3r4', 'r3r4', 'sub_82009000')})
        self.assertEqual({n for n in ('REX_LOUD', 'REX_LOUDER', 'REX_SOFT', 'REX_CARD_FLUSH') if n in QUIET}, {'REX_SOFT', 'REX_CARD_FLUSH'})

    def test_taken(self):
        call = '\t{ if (s.Open()) return; ctx.r3 = l_r3; REX_TINY(__imp__sub_82100000)(ctx, base); l_r3 = ctx.r3; }\n'
        s, n, g = rule(one(call + KILL)); self.assertEqual((n, g), (1, 2), s); self.assertIn('{ if (s.Open()) return; { PPCRegister rex_t_r3_ = l_r3; { rex_t_r3_.u64 = REX_LOAD_D_U32(rex_t_r3_.u32, 8); } l_r3 = rex_t_r3_; } }', s)
        s, n, g = rule(one(call)); self.assertEqual((n, g), (1, 1), s); self.assertIn('ctx.r3 = rex_t_r3_; l_r3 = rex_t_r3_;', s)        # (the root's caller may read it)
        s, n, g = rule(one(call.replace('ctx.r3 = l_r3; ', '') + KILL)); self.assertEqual((n, g), (1, 1), s); self.assertIn('PPCRegister rex_t_r3_ = ctx.r3;', s)
        s, n, g = rule(one(call.replace('l_r3 = ctx.r3; }', 'l_r3 = ctx.r3; l_r5 = ctx.r5; }') + KILL)); self.assertEqual(n, 1); self.assertIn('l_r3 = rex_t_r3_; } l_r5 = ctx.r5; }', s)
        s, n, g = rule(one(call.replace('00000)', '00010)').replace('ctx.r3 = l_r3; ', '') + KILL)); self.assertEqual((n, g), (1, 1)); self.assertIn('{ PPCRegister rex_t_r3_{}; { rex_t_r3_.s64 = 5; } l_r3 = rex_t_r3_; }', s)
        # one hand-over in front of both ways: it goes into each
        two = ('\t{ if (s.Open()) return; ctx.r3 = l_r3; if (REX_PROMOTED_IS(ctr.u32, 0x82100000u)) [[likely]] { REX_PROMOTED_CALL(0x82100000, sub_82100000); {  REX_TINY(__imp__sub_82100000)(ctx, base); } } '
               'else [[unlikely]] { {  ctx.r4 = l_r4; REX_CARD_FLUSH(); REX_CALL_INDIRECT_FUNC_AT_COLD(0x82000000, 1, ctr.u32); l_r4 = ctx.r4; } } l_r3 = ctx.r3; }\n')
        s, n, g = rule(one(two + KILL)); self.assertEqual((n, g), (1, 2), s); self.assertRegex(s, r'else \[\[unlikely\]\] \{ \{ ctx\.r3 = l_r3; +ctx\.r4 = l_r4; .* l_r4 = ctx\.r4; l_r3 = ctx\.r3; \} \} \}')

        # a function that ends in another: the words it writes over are not written first, all it leaves are there at the call
        s, n, g = rule(one(call.replace('00000)', '00080)').replace('REX_TINY', 'ctx.r4 = l_r4; REX_CARD_FLUSH(); REX_TINY') + KILL)); self.assertEqual((n, g), (1, 2), s)
        self.assertIn('{ if (s.Open()) return; REX_CARD_FLUSH(); { PPCRegister rex_t_r3_ = l_r3; PPCRegister rex_t_r4_ = l_r4; {', s); self.assertIn('ctx.r3 = rex_t_r3_; ctx.r4 = rex_t_r4_; sub_82009000(ctx, base); } l_r3 = ctx.r3; }', s)
        # its stores stay, in their order
        s, n, g = rule(one(call.replace('00000)', '00070)').replace('REX_TINY', 'ctx.r4 = l_r4; REX_TINY') + KILL)); self.assertEqual((n, g), (1, 3), s); self.assertIn('REX_STORE_D_U32_C(r11.u32, 8, rex_t_r3_.u32); REX_CARD_FLUSH_G(); } l_r3 = rex_t_r3_; }', s)
        # a register lent to a member by reference is written as before
        m = HEAD % ('82000100', ', PPCRegister& l_r3') + '\treturn;\n}\n'; s, n, g = rule(m + one(call + '\tf_sub_82000100(ctx, base, s, ctx.r3);\n' + KILL)); self.assertEqual(n, 0, s)        # (a register of the context that a member borrows by reference: left alone)
        self.assertEqual(rule(m.replace('& l_r3', '& l_r4') + one(call + '\tf_sub_82000100(ctx, base, s, ctx.r3);\n' + KILL))[1], 0)      # (under another register's name: not touched)

    def test_left_alone(self):
        call = '\t{ if (s.Open()) return; REX_TINY(__imp__sub_82100010)(ctx, base); l_r3 = ctx.r3; }\n'
        for after in ('', '\tl_r5.u64 = ctx.r3.u64;\n' + KILL, '\t{ sub_82009000(ctx, base); }\n' + KILL, '\tREX_LOUDER(1);\n' + KILL, '\tif (l_r3.u32) goto loc_82000010;\n' + KILL + '\treturn;\nloc_82000010:\n\tl_r4 = ctx.r3;\n' + KILL,
                      '\tif (l_r3.u32) { ctx.r3 = l_r3; }\n', '\tif (l_r3.u32) {\n' + KILL + '\t}\n', '#if X\n' + KILL + '#endif\n', '#if X\n' + KILL + '#else\n\tl_r4 = ctx.r3;\n#endif\n' + KILL, '\tif (l_r3.u32) return;\n' + KILL,
                      '\twhile (l_r4.u32) {\n\tif (l_r3.u32) break;\n' + KILL + '\t}\n', '\tREX_UNHEARD_OF(l_r3.u32);\n' + KILL, '\t{ REX_TINY(__imp__sub_82100050)(ctx, base); }\n' + KILL,
                      '\tswitch (l_r4.u32) {\n\tcase 0:\n\t\tgoto loc_82000010;\n\tcase 1:\n\t\tgoto loc_82000020;\n\t}\nloc_82000010:\n' + KILL + 'loc_82000020:\n\tl_r4 = ctx.r3;\n' + KILL, '\tif (l_r3.u32)\n\t\tgoto loc_82000010;\n\tl_r4 = ctx.r3;\nloc_82000010:\n' + KILL,
                      '\tgoto done_1;\n' + KILL + 'done_1:\n\tl_r4 = ctx.r3;\n', '\tif (l_r3.u32) {\n\tgoto loc_82000010;\n\t}\n\tl_r4 = ctx.r3;\nloc_82000010:\n' + KILL):
            t = one(call + after); self.assertEqual(rule(t), (t, 0, 0), after)
        s, n, g = rule(one(call + '\t{ REX_TINY(__imp__sub_82100000)(ctx, base); }\n' + KILL)); self.assertEqual((n, g), (1, 1)); self.assertIn(call, s); self.assertIn('rex_t_r3_ = ctx.r3; ', s)      # (the second reads what the first wrote)
        for t in (one(call + KILL).replace(' f_sub_82000000(PPC', ' o_sub_82000000(PPC'), one('\tPPCRegister& l_r3 = ctx.r3;\n' + call + KILL), one(call + KILL).replace('82100010', '82100020'), one(call + KILL).replace('82100010', '82100050')): self.assertEqual(rule(t)[0], t)
        for sw in ('\tswitch (l_r4.u32) {\n\tcase 0:\n\t\tgoto loc_82000010;\n\tcase 1:\n\t\tgoto loc_82000020;\n\tdefault: __asm__ volatile("nop // 7 }"); __builtin_unreachable();\n\t}\n', '\tREX_CARD_RUN_DECL\n\t{ u32 a_ = l_r4.u32; switch (a_) {  // 1\n\tcase 0: goto loc_82000010;\n\tcase 1: goto loc_82000020;\n\tdefault: goto loc_82000020; } }\n'):
            self.assertEqual(rule(one(call + sw + 'loc_82000010:\n' + KILL + '\treturn;\nloc_82000020:  // (a comment)\n' + KILL))[1], 1, sw)
        both = '\t{ if (s.Open()) return; ctx.r3 = l_r3; ctx.r4 = l_r4; REX_TINY(__imp__sub_82100030)(ctx, base); l_r4 = ctx.r4; l_r3 = ctx.r3; }\n'
        s, n, g = rule(one(both + KILL)); self.assertEqual((n, g), (1, 2)); self.assertIn('ctx.r4 = l_r4; {', s)       # (what is taken back behind it reads the word)
        member = HEAD % ('82000100', ', PPCRegister& l_r3') + call + '}\n'
        for after, n in ((KILL, 1), ('\tl_r4 = ctx.r3;\n', 0)):          # behind the member's end its callers go on, whatever form names it
            for form in ('\tf_sub_82000100(ctx, base, s, l_r3);\n', '\tREX_DECLINED(f_sub_82000100, base, s);\n'): self.assertEqual(rule(member + one(form + after))[1], n)

    def test_a_word_written_another_way(self):
        """the rule sees a write in `ctx.rN.u64 = ..;` only: a function that writes a register through a pointer, in part, or as a vector or a condition stays a call (its value would stay in the local)"""
        call = '\t{ if (s.Open()) return; ctx.r3 = l_r3; ctx.r4 = l_r4; REX_TINY(__imp__sub_82100000)(ctx, base); l_r3 = ctx.r3; }\n' + KILL
        for body, n in (('ctx.r3.u64 = REX_LOAD_D_U32(ctx.r4.u32, 8);', 1), ('ctx.r3.u64 = ctx.r3.u64 <= 5;', 1), ('ctx.r3.u64 = REX_LOAD_D_U32(REX_RQ(ctx.r4), 8);', 1), ('ctx.r3.u64 = ctx.r4.u64 & ctx.r3.u64;', 1),
                        ('simde_mm_store_si128((simde__m128i*)ctx.v0.u8, simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(ctx.r3.u32)));', 0), ('ctx.cr6.compare<int32_t>(ctx.r3.s32, 0, ctx.xer);', 0), ('ctx.xer.ca = ctx.r3.u32 > 1;', 0),
                        ('ctx.r3.u32 = 5;', 0), ('ctx.r3.u64 += 5;', 0), ('ctx.r3.u64++;', 0), ('ctx.r4.u64 = 5; ctx.r3.u64 = 6;', 0), ('memcpy(&ctx.r3.u64, base, 8);', 0), ('swap_of(ctx.r3, ctx.r4);', 0), ('*(uint64_t*)&ctx.r3 = 5;', 0)):
            with self.subTest(body):
                b = cc23._tiny_bodies(FN % ('82100000', '\t' + body + '\n\tctx.r5.u64 = 7;\n')); self.assertIn('82100000', b); t = one(call + '\tctx.r5.u64 = 1;\n'); s, k = cc23._file62(t, b, EMPTY, QUIET)[:2]; self.assertEqual((k, s == t), (n, not n), s)

    def test_nobody_reads(self):
        put = '\t{ if (s.Open()) return; ctx.r4 = l_r4; ctx.r5 = l_r5; REX_CARD_FLUSH(); }\n'; self.assertEqual(last(one(put + KILL)), (one(put.replace('ctx.r4 = l_r4; ', '') + KILL), 1))
        self.assertEqual(last(one('\tctx.r3.s64 = 7;\n' + KILL)), (one('\t;\n' + KILL), 1)); self.assertEqual(last(one('\tif (l_r3.u32) ctx.r3 = l_r3;\n' + KILL))[1], 0)
        for t in (one(put), one(put + '\tl_r3 = ctx.r4;\n' + KILL), one(put + '\t{ sub_82009000(ctx, base); }\n' + KILL), one('\tPPCRegister& l_r7 = ctx.r4;\n' + put + KILL), one(put + KILL).replace(' f_sub_82000000(PPC', ' o_sub_82000000(PPC')): self.assertEqual(last(t), (t, 0))

    def test_loops(self):
        def t(body, head='', tail=KILL): return one('\tl_r6.s64 = 4;\n' + head + 'loc_82000010:\n' + body + '\tif (l_r6.s32 > 0) goto loc_82000010;\n' + tail)
        s, n, g = loop(t('\tctx.r5.s64 = ctx.r5.s64 + 4;\n\tif (l_r3.u32) goto loc_82000020;\n', tail='\treturn;\nloc_82000020:\n')); self.assertEqual((n, g), (1, 1)); self.assertNotRegex(s, r'loc_82000010:\n[^\0]*ctx\.r5\.')
        self.assertIn('\tx_r5_ = ctx.r5;\nloc_82000010:\n\tx_r5_.s64 = x_r5_.s64 + 4;\n\tif (l_r3.u32) { ctx.r5 = x_r5_; goto loc_82000020; }\n', s); self.assertIn('goto loc_82000010;  // idea 5564\n\tctx.r5 = x_r5_;\n\treturn;', s)
        s, n, g = loop(t('\tctx.r3.s64 = ctx.r3.s64 + 4;\n', '\tctx.r3.u64 = l_r3.u64;\n')); self.assertEqual(n, 1); self.assertNotIn('= ctx.r3', s); self.assertNotIn('ctx.r3 = x', s)      # (written in front, written over behind)
        s, n, g = loop(t('\tl_r3.u64 += ctx.r5.u64;\n')); self.assertEqual(n, 1); self.assertNotIn('ctx.r5 = x', s)                      # (only read)
        s, n, g = loop(t('\tREX_TEXT_COMPARE(l_r5, l_r3, l_r4, ctx.r5);\n')); self.assertIn('\tctx.r5 = x_r5_;\n', s)
        s, n, g = loop(t('\tl_r5.u64 = l_r5.u64 + 1;\n\tif (l_r3.u32) goto loc_82000030;\n', '\tif (l_r3.u32) goto loc_82000010;\n\tctx.r5.u64 = 1;\n').replace('l_r5.u64 + 1', 'ctx.r5.u64 + 1').replace('goto loc_82000030', 'l_r3.u64 = 0')); self.assertIn('{ x_r5_ = ctx.r5; goto loc_82000010; }', s); self.assertIn('ctx.r5.u64 = 1;\n', s)
        work = '\tctx.r5.s64 = ctx.r5.s64 + 4;\n'
        for x in ('\t{ sub_82009000(ctx, base); }\n', '\t{ REX_TINY(__imp__sub_82100050)(ctx, base); }\n', '\tif (l_r3.u32) return;\n', '\tREX_LOUDER(1);\n', '\tREX_UNHEARD_OF(l_r3);\n', '\tif (l_r3.u32) break;\n', '\tREX_HAND_PAIR(r5, l_r3);\n'):
            c = t(work + x); self.assertEqual(loop(c), (c, 0, 0), x)
        c = t(work + 'loc_82000040:\n', '\tif (l_r3.u32) goto loc_82000040;\n'); self.assertEqual(loop(c), (c, 0, 0))                  # (a second way in)
        c = t('\tl_r3.u64 += 1;\n\tif (l_r3.u32) { ctx.r5 = l_r5; goto loc_82000020; }\n', tail='loc_82000020:\n'); self.assertEqual(loop(c), (c, 0, 0))      # (a hand-over on the way out only)
        m = (HEAD % ('82000100', ', PPCRegister& l_r5') + '\tl_r3 = l_r5;\nloc_82000010:\n' + work + '\tif (l_r3.u32) goto loc_82000010;\n\treturn;\n}\n').replace('l_r3', 'l_r7'); c = m + one('\tf_sub_82000100(ctx, base, s, ctx.r5);\n'); self.assertEqual(loop(c), (c, 0, 0))
        self.assertEqual(loop(c.replace('l_r7 = l_r5', 'l_r7.u64 = 1'))[1], 1)                                            # (the reference is not used)

        s, n, g = loop(t('\tl_r3.u64 += ctx.r5.u64;\n\tif (l_r3.u32) { ctx.r5 = l_r3; goto loc_82000020; }\n', tail='loc_82000020:\n').replace('goto loc_82000010;\n', 'goto loc_82000010; else { ctx.r5 = l_r5; }\n')); self.assertEqual(n, 1)      # (read in the loop, written on the way out)
        self.assertIn('{ ctx.r5 = l_r3; goto loc_82000020; }', s); self.assertIn('else { ctx.r5 = l_r5; }', s); self.assertNotIn('ctx.r5 = x', s); self.assertIn('l_r3.u64 += x_r5_.u64', s)
        two = 'loc_82000010:\n\tl_r3.u64 += ctx.r5.u64;\n\tif (l_r3.u32) goto loc_82000010;\n'                                      # (a loop of the member reads what the caller's loop leaves: asked of the text as it was)
        s, n, g = loop(HEAD % ('82000100', '') + two + '\treturn;\n}\n' + one(two.replace('l_r3.u64 += ctx.r5.u64', 'ctx.r5.u64 += 1') + '\tf_sub_82000100(ctx, base, s);\n' + KILL)); self.assertEqual(n, 2); self.assertIn('\tctx.r5 = x_r5_;\n\tf_sub_82000100', s)

    def test_webs(self):
        P = '\tctx.r5.u64 = l_r3.u64 + 1;\n'; Q = '\tl_r3.u64 += ctx.r5.u64;\n'; call = '\t{ sub_82009000(ctx, base); }\n'; tail = KILL + '\tctx.r5.u64 = 0;\n'
        s, n, g = web(one(P + Q + tail)); self.assertEqual((n, g), (1, 1)); self.assertIn('\ty_r5_.u64 = l_r3.u64 + 1;\n\tl_r3.u64 += y_r5_.u64;\n', s); self.assertIn('\tctx.r5.u64 = 0;', s)
        self.assertEqual(web(one(P + '\tif (l_r3.u32) goto loc_82000010;\n' + P + 'loc_82000010:\n' + Q + tail))[1:], (2, 1))                                                    # (two writes, one read)
        self.assertEqual(web(one('loc_82000010:\n' + P + '\tctx.r5.s64 = ctx.r5.s64 + 4;\n\tif (ctx.r5.u32) goto loc_82000010;\n' + tail))[1:], (2, 2))
        for x in (P + call + Q + tail, P + Q + call + tail, P + Q, 'loc_82000010:\n' + Q + P + '\tif (l_r3.u32) goto loc_82000010;\n' + tail, '\tif (l_r3.u32) goto loc_82000010;\n' + P + 'loc_82000010:\n' + Q + tail,      # (a call, the caller, the head's value, a way round)
                  '\tif (l_r4.u32) { ctx.r5 = l_r3; }\n\tif (l_r3.u32) goto loc_82000010;\n' + P + 'loc_82000010:\n' + Q + tail, P + '\tREX_TEXT_COMPARE(l_r3, l_r4, l_r3, ctx.r5);\n' + tail, P + '\tl_r3 = ctx.r5;\n' + call + tail):
            self.assertEqual(web(one(x)), (one(x), 0, 0), x)

    def test_webs_a_caller_holds_the_register(self):
        # the member's word is read behind the call by the name the caller has for it (`PPCRegister& l_r9 = ctx.r9;`, or a parameter the word is lent to)
        m = HEAD % ('82000100', ', PPCRegister& l_r3') + '\tctx.r9.u64 = l_r3.u32 + 4;\n\tl_r3.u64 = ctx.r9.u32 + 1;\n\treturn;\n}\n'
        call = '\t{ f_sub_82000100(ctx, base, s, l_r3); if (s.Stopped()) return; }\n'; read = '\tl_r3.u64 += l_r9.u64;\n'; end = '\tctx.r9.u64 = 0;\n' + KILL
        self.assertEqual(web(m + one(call + end))[1:], (1, 1))
        t = m + one('\tPPCRegister& l_r9 = ctx.r9;\n' + call + read + end); self.assertEqual(web(t), (t, 0, 0))
        two = HEAD % ('82000200', ', PPCRegister& l_r3, PPCRegister& l_r9') + call + read + '\treturn;\n}\n'
        t = m + two + one('\tf_sub_82000200(ctx, base, s, l_r3, ctx.r9);\n' + end); self.assertEqual(web(t), (t, 0, 0))
        t = m + two.replace(', PPCRegister& l_r9', '').replace(read, '') + one('\tPPCRegister& l_r9 = ctx.r9;\n\tf_sub_82000200(ctx, base, s, l_r3);\n' + read + end); self.assertEqual(web(t), (t, 0, 0))      # (two calls away)

    def copy(self, R):
        """a made-up copy's text"""
        lab = iter('loc_8200%04X' % (16 * k) for k in range(1, 900)); I = ['82100000', '82100010', '82100030', '82100040', '82100020', '82100050', '82100060', '82100070', '82100080']; W4 = ('82100040', '82100050', '82100060', '82100080')
        cond = lambda: '(l_r5.u64 >> %d) & 1' % R.randrange(0, 40)
        def real():
            f = ''.join(x for x in ('ctx.r3 = l_r3; ', 'ctx.r4 = l_r4; ') if R.random() < 0.8); return '%sREX_CARD_FLUSH(); sub_82009000(ctx, base); l_r3 = ctx.r3; %s' % (f, 'l_r4 = ctx.r4; ' if R.random() < 0.5 else '')
        def tiny():
            x = R.choice(I); f = ''.join(y for y, p in (('ctx.r3 = l_r3; ', 0.7), ('ctx.r4 = l_r4; ', 0.6 if x in ('82100030', '82100060', '82100070', '82100080') else 0.1)) if R.random() < p); b = ('l_r3 = ctx.r3; ' if R.random() < 0.9 else '') + ('l_r4 = ctx.r4; ' if R.random() < (0.8 if x in W4 else 0.15) else '')
            if R.random() < 0.25 and x != '82100020':
                return ('\tctr.u64 = 0x%s + (%s);\n\t{ if (s.Open()) return; %sif (REX_PROMOTED_IS(ctr.u32, 0x%su)) [[likely]] { REX_PROMOTED_CALL(0x%s, sub_%s); {  REX_TINY(__imp__sub_%s)(ctx, base); } } %selse [[unlikely]] { {  REX_CARD_FLUSH(); sub_82009000(ctx, base); } } %s}'
                        % (x, cond(), f or 'ctx.r3 = l_r3; ', x, x, x, x, 'else if (REX_PROMOTED_IS(ctr.u32, 0x82100001u)) [[unlikely]] { REX_PROMOTED_CALL(0x82100000, sub_82100000); {  REX_TINY(__imp__sub_82100000)(ctx, base); } } ' if R.random() < 0.3 else '', b))
            return '\t{ if (s.Open()) return; %sREX_TINY(__imp__sub_%s)(ctx, base); %s}' % (f, x, b)
        lent = R.random() < 0.15
        def body(n, members, out):
            T = []; wait = []; depth = []
            for k in range(n):
                x = R.random()
                if x < 0.30: T.append(tiny())
                elif x < 0.36: T.append('\t{ if (s.Open()) return; %s}' % real())
                elif x < 0.46: T.append('\t%s.u64 = l_r5.u64 * %d + 1;' % (R.choice(['ctx.r3', 'ctx.r4']), R.randrange(3, 99, 2)))
                elif x < 0.50: T.append('\tl_r5.u64 = l_r5.u64 * 3 + ctx.%s.u64;' % R.choice(['r3', 'r4']))
                elif x < 0.60: T.append('\tl_r5.u64 = l_r5.u64 * 5 + l_r3.u64 + (l_r4.u64 << 9);')
                elif x < 0.70: g = next(lab); wait.append(g); T.append('\tif (%s) goto %s;' % (cond(), g) if R.random() < 0.5 else '\tif (%s) { ctx.r3 = l_r5; goto %s; } else { ctx.r4 = l_r5; }' % (cond(), g))
                elif x < 0.75: T.append('\tif (%s) { ctx.r3 = l_r5; }%s' % (cond(), ' else { ctx.r3 = l_r3; }' if R.random() < 0.5 else ''))
                elif x < 0.80 and members: T.append('\t{ %s(ctx, base, s, %s, l_r4, l_r5); if (s.Stopped()) return; }' % (R.choice(members), 'ctx.r3' if lent else 'l_r3'))
                elif x < 0.82:
                    g = [next(lab) for _ in range(R.randrange(2, 4))]; wait += g[1:]
                    T += ['\tswitch ((l_r5.u64 >> %d) %% %d) {' % (R.randrange(40), len(g))] + (['\tcase %d:\n\t\tgoto %s;' % (k, y) for k, y in enumerate(g)] if R.random() < 0.5 else ['\tcase %d: goto %s;' % (k, y) for k, y in enumerate(g)]) + (['\t}'] if R.random() < 0.5 else ['\tdefault:\n\t\t__builtin_unreachable();\n\t}']) + ['%s:' % g[0]]
                elif x < 0.84 and len(depth) < 2: depth.append('}'); T.append('\tif (%s) {' % cond())
                elif x < 0.87 and '#' not in depth: depth.append('#'); T.append('#if %d' % R.randrange(2)); T.append('\tctx.r3 = l_r5;' if R.random() < 0.6 else '\tl_r5.u64 += 3;'); T.append('#else')
                elif x < 0.89: T.append('\tif (%s) { REX_CARD_FLUSH(); return; }' % cond())
                elif x < 0.92: T += ['\tfor (int k_ = 0; k_ < 2; ++k_) {', tiny() if R.random() < 0.5 else '\tl_r4.u64 = l_r5.u64;', '\tctx.%s = l_r5;' % R.choice(['r3', 'r4']) if R.random() < 0.6 else '\tl_r5.u64 += 7;', '\t}']
                elif x < 0.96:
                    top, out = next(lab), next(lab); wait.append(out); inner = []; A = ['ctx.r3', 'ctx.r4', 'ctx.r5']; reg = lambda: R.choice(A)
                    T.append('\tl_r6.s64 = %d;' % R.randrange(1, 6))
                    if R.random() < 0.3: T.append('\tif (%s) goto %s;' % (cond(), top))
                    if R.random() < 0.6: T += ['\t%s.u64 = l_r5.u64 * %d;' % (reg(), R.randrange(3, 99, 2))] + ['\tl_r5.u64 += 5;'] * R.randrange(2)
                    T.append(top + ':')
                    for _ in range(R.randrange(2, 8)):
                        y = R.random()
                        if y < 0.25: a = reg(); T.append('\t%s.s64 = %s.s64 + %d;' % (a, a, R.randrange(1, 50)))
                        elif y < 0.35: T.append('\t%s.u64 = l_r5.u64 ^ %d;' % (reg(), R.randrange(1000)))
                        elif y < 0.60: T.append('\tl_r5.u64 = l_r5.u64 * 3 + %s.u64;' % reg())
                        elif y < 0.68: T.append('\tREX_TEXT_COMPARE(l_r5, l_r3, l_r4, %s);' % reg())
                        elif y < 0.76: T.append('\tif (%s) goto %s;' % (cond(), out))
                        elif y < 0.82: T.append('\tif (%s) { ctx.r3 = l_r3; goto %s; }' % (cond(), out))
                        elif y < 0.88: g = next(lab); inner.append(g); T.append('\tif (%s) goto %s;' % (cond(), g))
                        elif y < 0.94: T += ['\tif (%s) {' % cond(), '\t%s.u64 = 9;' % reg(), '\t}']
                        elif y < 0.96: T.append('\t{ REX_CARD_FLUSH(); sub_82009000(ctx, base); }')
                        else: T.append(tiny())
                    T += [g + ':' for g in inner] + ['\tl_r6.s64 = l_r6.s64 + -1;', '\tif (l_r6.s32 > 0) goto %s;' % top + (' else { ctx.r4 = l_r4; }' if R.random() < 0.3 else '')]
                elif x < 0.98 and wait and not depth: T.append('%s:' % wait.pop(R.randrange(len(wait))))
                if depth and R.random() < 0.4: T.append({'}': '\t}', '#': '#endif'}[depth.pop()])
            while depth: T.append({'}': '\t}', '#': '#endif'}[depth.pop()])
            T += ['%s:' % g for g in wait] + ['\tl_r5.u64 += 11;']
            if out: T += ['\tctx.r3 = l_r3;'] * (R.random() < 0.6) + ['\tctx.r5 = l_r5;']
            return '\n'.join(T) + '\n\treturn;\n'
        par = ', PPCRegister& l_r3, PPCRegister& l_r4, PPCRegister& l_r5'; dec = '\tPPCRegister ctr{};\n\tPPCRegister l_r6{};\n'
        a = HEAD % ('82000200', par) + dec + body(R.randrange(3, 9), [], False) + '}\n\n'; b = HEAD % ('82000100', par) + dec + body(R.randrange(3, 9), ['f_sub_82000200'], False) + '}\n\n'
        return a + b + HEAD % ('82000000', '') + '\tPPCRegister l_r3 = ctx.r3;\n\tPPCRegister l_r4 = ctx.r4;\n\tPPCRegister l_r5 = ctx.r5;\n' + dec + body(R.randrange(8, 26), ['f_sub_82000100', 'f_sub_82000200'], True) + '}\n\n' + ROOT

    def differ(self, seed, count, m=cc23):
        """(copies whose two texts differ in what a real call or the root's caller sees, places, words not written)"""
        R = random.Random(seed); T = []; n = g = self.loops = self.webs = 0
        while len(T) < count:
            old = self.copy(R)
            new, a, b = rule(old, m); new, d, e = loop(new, m); new, q, e = web(new, m); new, c = last(new, m); b += c; self.loops += d; self.webs += q
            if a or d or q: T.append((old, new)); n += a; g += b
        t = SHIM + TINY + ''.join('namespace a%d {\n%s}\nnamespace b%d {\n%s}\n' % (i, o, i, w) for i, (o, w) in enumerate(T)) + 'static void (*F[][2])(PPCContext&, uint8_t*) = {%s};\n' % ', '.join('{a%d::Native, b%d::Native}' % (i, i) for i in range(len(T))) + MAIN
        d = tempfile.mkdtemp(prefix='b9t_')                                 # (no __restrict: the made-up copies reach a lent register by both of its names, which the word forbids)
        try:
            with open(d + '/t.cpp', 'w') as f: f.write(t)
            p = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', '-D__restrict=', '-fno-strict-aliasing', '-static', d + '/t.cpp', '-o', d + '/t.exe'], capture_output=True, text=True); self.assertEqual(p.returncode, 0, p.stderr[:3000])
            return int(subprocess.run([d + '/t.exe'], capture_output=True, text=True, check=True).stdout), n, g
        finally: shutil.rmtree(d, ignore_errors=True)

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_side_by_side(self):
        bad, n, g = self.differ(5562, 700); print('700 copies, %d calls, %d words of the context not written, %d copies differ' % (n, g, bad)); self.assertEqual(bad, 0); self.assertGreater(n, 1500); self.assertGreater(g, 1200); print('%d loops and %d values on locals' % (self.loops, self.webs)); self.assertGreater(self.loops, 150); self.assertGreater(self.webs, 150)

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_faults_are_found(self):
        with open(cc23.__file__, encoding='utf-8') as f: code = f.read()
        faults = (('a real call reads nothing', "        if c: raise _Fail\n", "        if c: return\n"),
                  ("the root's caller reads nothing", "        if not m: raise _Fail                                       # the root's caller, or the way back: they see the context\n", "        if not m: return\n"),
                  ('jumps are not followed', "            self.push(self.lab[self.fn[i], g[1]]); return False\n", "            return False\n"),
                  ('a write in one arm stands for both', "            return a or b\n", "            return a and b\n"),
                  ('a member is not looked into', "            self.push(self.heads[m[1]] + 1); return False\n", "            return False\n"),
                  ('the way out of a member is not followed', "        for j, o in self.calls.get(m[1], ()): self.push(j, o)", "        pass"),
                  ('no way round a block', "            for e in self.close.get(i, ()): self.push(e)\n", ""),
                  ('no way round an #if', "            for e in self.close.get(i, ()): self.push(e + 1)\n", ""),
                  ('a switch goes to its first case', "self.L[k]): self.push(k)\n        t = self.tree(i)\n", "self.L[k]): self.push(k); break\n        t = self.tree(i)\n"),
                  ('a loop left by a jump stores nothing', "if store.get(later.lab[h, g[1]]) and not t <=", "if 0 and not t <="),
                  ('a loop left at its end stores nothing', "            if store[z + 1]: add", "            if 0: add"),
                  ('a loop entered by a jump loads nothing', "{ %s %s }' % (loadall, g[0]) if later.lab[h, g[1]] == t else", "{ %s %s }' % (loadall, g[0]) if 0 else"),
                  ('what a macro writes is overlooked', " or any(('ctx.' + x) in", " or False and any(('ctx.' + x) in"),
                  ('a loop asks the text that others have changed', "later = _Later(list(L), tiny, whole, quiet); later.w", "later = _Later(L, tiny, whole, quiet); later.w"),
                  ('a value of a call or another write is overlooked', "[h + 1] + calls + [i for i in lines if i not in simple]", "[h + 1]"),
                  ('the value at the head is overlooked', "[h + 1] + calls", "calls"),
                  ('a write on the way out goes to the local', "if put[g[1]] or not _SET64.match(g.string, g.end()) else g[0]", ""),
                  ('a read is overlooked', "        if self.w.search(t): raise _Fail\n", ""))

        def differ(fault):                                                  # four at a time: the compiler's work, 20 s each
            what, a, b = fault
            self.assertEqual(code.count(a), 1, what); m = type(sys)('cc23_fault'); m.__file__ = cc23.__file__; exec(compile(code.replace(a, b), 'cc23', 'exec'), m.__dict__)
            return what, next((b for b in (self.differ(q, 250, m)[0] for q in (77, 78, 79, 80, 81)) if b), 0)
        with ThreadPool(4) as pool:
            for what, bad in pool.imap(differ, faults): print('%s: %d of 250 copies differ' % (what, bad)); self.assertGreater(bad, 0, what)


SHIM = r'''#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>
typedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64;
union PPCRegister { u64 u64_; ::u64 u64; int64_t s64; uint32_t u32; int32_t s32; double f64; };
struct PPCContext { PPCRegister r3, r4, r5; };
struct Fast { static constexpr bool Open() { return false; } static constexpr bool Stopped() { return false; } };
static std::vector<u64> said; static u64 turn;
static u32 word(u32 a) { u64 x = (a ^ 0x9E3779B9u) * 0xD1342543DE82EF95ull; return (u32)(x >> 29); }
#define REX_CTX_NAME ctx
#define REX_FUNC_PROLOGUE() ((void)0)
#define REX_CARD_FLUSH() ((void)0)
#define REX_LOAD_D_U32(a, d) word((u32)(a) + (d))
#define REX_PROMOTED_IS(a, b) ((a) == (b))
#define REX_PROMOTED_CALL(a, b) ((void)0)
#define REX_TINY(n) tiny_##n
#define REX_MUSTTAIL
#define REX_TEXT_COMPARE(a, b, c, d) ((c).u64 = (a).u64 * 7 + (b).u64, (d).u64 = (a).u64 ^ (b).u64)
#define REX_CARD_RUN_DECL_G [[maybe_unused]] u32 rex_card_run_g = 0;
#define REX_CARD_FLUSH_G() ((void)rex_card_run_g)
#define REX_STORE_D_U32_C(a, d, v) (said.push_back((u32)(a) + (d)), said.push_back((u32)(v)))
static __attribute__((noinline)) void sub_82009000(PPCContext& ctx, uint8_t*) { said.push_back(ctx.r3.u64); said.push_back(ctx.r4.u64); ctx.r3.u64 = ctx.r3.u64 * 31 + ++turn; if (turn & 1) ctx.r4.u64 ^= turn * 77; }
''' + ''.join('#define tiny___imp__sub_%s tiny_sub_%s\n' % (x, x) for x in ('82100000', '82100010', '82100020', '82100030', '82100040', '82100050', '82100060', '82100070', '82100080'))
MAIN = r'''
int main() { u64 X = 88172645463325252ull; auto rnd = [&] { X ^= X << 13; X ^= X >> 7; X ^= X << 17; return X; }; int bad = 0;
  for (auto& f : F) { bool d = false; for (int k = 0; k < 400 && !d; ++k) { PPCContext c[2]; c[0].r3.u64 = rnd(); c[0].r4.u64 = rnd(); c[0].r5.u64 = rnd(); c[1] = c[0]; std::vector<u64> v[2];
      for (int w = 0; w < 2; ++w) { said.clear(); turn = k; f[w](c[w], nullptr); v[w] = said; }
      d = v[0] != v[1] || memcmp(&c[0], &c[1], sizeof c[0]); } bad += d; } printf("%d\n", bad); }
'''

if __name__ == '__main__': unittest.main(verbosity=2)
