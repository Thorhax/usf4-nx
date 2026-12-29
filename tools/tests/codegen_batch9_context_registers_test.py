"""tools/line_reader.py's own(): a register of a body that is the context's own is read by every call, every return and the end of the function, without a word in the text.

    python tools/tests/codegen_batch9_context_registers_test.py            (a few seconds)

28 December 2026: i506d writes `PPCVRegister& l_v127 = ctx.v127;` where a copy mostly hands a register on, and the hand-overs go. i1730c (vectors in word order) then saw no use of the v127
that an epilogue loads back and left it in the context with its lanes turned (Table Tennis, sub_82282328; Ridge Racer 6, sub_820E3728): the caller's saved vector was wrong from there on. The
same question stood open in every rule that asks for a register's life. RENUT_B9_TOOLS=<another tree's tools folder>: the rules of that tree (these tests must fail on one from before the mend).
"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.environ.get('RENUT_B9_TOOLS') or os.path.dirname(HERE)
sys.path[:0] = [TOOLS, os.path.join(TOOLS, 'batch9')]
HEAD = 'BANJO_HOT_ROOT_SPEC static void f_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s) {\n'
MEMBER = '[[gnu::always_inline]] static inline void f_sub_82000100(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s, PPCRegister& l_r3, %s) {\n'
CALL = '\t{ ctx.r3 = l_r3; REX_CARD_FLUSH(); sub_82000200(ctx, base); l_r3 = ctx.r3; }\n'
LOAD = '\tea = (l_r3.u32) & ~0xF;\n\tsimde_mm_store_si128((simde__m128i*)%s.u8, REX_BSWAP128(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(ea))));\n'
STORE = '\tea = (l_r3.u32 + 16) & ~0xF;\n\tif (s.Note((u32)(ea), 16)) REX_CARD(ea), simde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), REX_BSWAP128(simde_mm_load_si128((simde__m128i*)%s.u8)));\n\tif (s.Stopped()) return;\n'
DECL = '\tPPCRegister l_r3 = ctx.r3;\n\tuint32_t ea{};\n'


def rules(module, path):
    s = importlib.util.spec_from_file_location('b9_' + module, os.path.join(TOOLS, 'batch9', module + '.py'))
    m = importlib.util.module_from_spec(s)
    m.IDEAS, m.IMAGE_PATH, m.HOT, m.EVERY = {}, None, lambda root: [path], lambda root: [path]  # (the driver's)
    s.loader.exec_module(m)
    m.HOT = lambda root: [path]
    return m


def after(module, rule, text):
    """the text behind a rule"""
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, 'app', 'generated', 'hot'))
        p = os.path.join(d, 'app', 'generated', 'hot', 'n_82000000.h')
        with open(os.path.join(d, 'app', 'generated', 'renut_pch.h'), 'w', encoding='utf-8', newline='') as f:
            f.write('#pragma once\n#define REX_RAW_ADDR(x) (base + (x))\n')
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(text)
        m = rules(module, p)
        with contextlib.redirect_stdout(io.StringIO()):
            (m.IDEAS.get(rule) or getattr(m, rule))(d)
        with open(p, encoding='utf-8', newline='') as f:
            return f.read()


def turned(text):
    return 'BSWAP32X4' in after('y', 'i1730c_vectors_in_word_order', text)


class TestLaneOrder(unittest.TestCase):
    def test_the_vector_an_epilogue_gives_back(self):
        self.assertFalse(turned(HEAD + '\tPPCVRegister& l_v127 = ctx.v127;\n' + DECL + STORE % 'l_v127' + LOAD % 'l_v127' + '\treturn;\n}\n'))

    def test_an_argument_in_front_of_a_call(self):
        self.assertFalse(turned(HEAD + '\tPPCVRegister& l_v1 = ctx.v1;\n' + DECL + LOAD % 'l_v1' + CALL + LOAD % 'l_v1' + STORE % 'l_v1' + '\treturn;\n}\n'))

    def test_a_result_of_arithmetic(self):
        self.assertFalse(turned(HEAD + '\tPPCVRegister& l_v1 = ctx.v1;\n\tPPCVRegister v0{};\n' + DECL + LOAD % 'v0' +
                                '\tsimde_mm_store_ps(l_v1.f32, simde_mm_add_ps(simde_mm_load_ps(v0.f32), simde_mm_load_ps(v0.f32)));\n\treturn;\n}\n'))

    def test_the_store_behind_a_call_keeps_its_order(self):
        t = after('y', 'i1730c_vectors_in_word_order', HEAD + '\tPPCVRegister& l_v1 = ctx.v1;\n' + DECL + CALL + STORE % 'l_v1' + '\treturn;\n}\n')
        self.assertIn('REX_BSWAP128(simde_mm_load_si128((simde__m128i*)l_v1.u8))', t)

    def test_a_member_that_is_lent_the_context_s_register(self):
        member = MEMBER % 'PPCVRegister& l_v127' + '\tuint32_t ea{};\n' + LOAD % 'l_v127' + CALL + '\treturn;\n}\n'
        root = HEAD + '\tPPCVRegister& l_v127 = ctx.v127;\n' + DECL + '\t{ f_sub_82000100(ctx, base, s, l_r3, l_v127); if (s.Stopped()) return; }\n\treturn;\n}\n'
        self.assertFalse(turned(member + root))

    def test_a_local_of_the_function_may_still_turn(self):
        self.assertTrue(turned(HEAD + '\tPPCVRegister v0{};\n' + DECL + LOAD % 'v0' + STORE % 'v0' + CALL + '\treturn;\n}\n'))

    def test_so_may_the_context_s_own_between_two_calls(self):
        body = CALL + LOAD % 'l_v1' + STORE % 'l_v1' + '\tsimde_mm_store_si128((simde__m128i*)l_v1.u8, simde_mm_setzero_si128());\n' + CALL
        t = after('y', 'i1730c_vectors_in_word_order', HEAD + '\tPPCVRegister& l_v1 = ctx.v1;\n' + DECL + body + '\treturn;\n}\n')
        self.assertIn('BSWAP32X4', t)


@unittest.skipUnless(os.path.exists(os.path.join(TOOLS, 'line_reader.py')), 'these tools have no line_reader.py')
class TestOwn(unittest.TestCase):
    def setUp(self):
        import line_reader
        if not hasattr(line_reader, 'own'):
            self.fail('line_reader.py does not know the registers that are the context\'s own')
        self.r = line_reader

    def test_who_is_the_context_s_own(self):
        text = (MEMBER % 'PPCRegister& l_r4, PPCRegister& l_r5' + '\treturn;\n}\n' + HEAD + '\tPPCRegister& l_r4 = ctx.r4;\n\tPPCRegister l_r5 = ctx.r5;\n\tPPCRegister l_r3 = ctx.r3;\n' +
                '\t{ f_sub_82000100(ctx, base, s, l_r3, l_r4, l_r5); if (s.Stopped()) return; }\n\treturn;\n}\n').split('\n')
        member = MEMBER[MEMBER.index('(') + 1:MEMBER.rindex(')')] % 'PPCRegister& l_r4, PPCRegister& l_r5'
        self.assertEqual([frozenset({'l_r4'}), frozenset({'l_r4'})], self.r.context_own(text, [(1, 2, 'f_sub_82000100', member), (4, 9, 'f_sub_82000000', HEAD[HEAD.index('(') + 1:HEAD.rindex(')')])]))

    def test_what_a_line_does_to_them(self):
        body = ['\tPPCRegister& l_r4 = ctx.r4;', '}']
        for _ in self.r.Bodies([(0, 1, 'f', '')], body):
            for line, reads, writes in (('\t{ REX_CARD_FLUSH(); sub_82000200(ctx, base); }', True, True), ('\treturn;', True, False), ('\tif (s.Stopped()) return;', False, False),
                                        ('\t{ REX_CARD_FLUSH(); REX_CALL_INDIRECT_FUNC_AT(0x82000000, 1, ctr.u32); }', True, True), ('\tctx.r4 = l_r4;', True, False),
                                        ('\tctx.r4 = l_r5;', True, True), ('\tl_r6.u64 = ctx.r4.u64;', True, True), ('\tl_r6.u64 = l_r7.u64;', False, False)):
                r, f, w = self.r.rw_here(line)
                self.assertEqual((reads, writes), ('l_r4' in r, 'l_r4' in w), line)

    def test_nobody_can_say_outside_of_a_walk(self):
        found = self.r.Bodies([(0, 1, 'f', ''), (2, 3, 'g', '')], ['\tPPCRegister& l_r4 = ctx.r4;', '}', '', '}'])
        for walk in (lambda: iter([0]), lambda: iter(list(found)), lambda: iter(list(reversed(found)))):
            for _ in walk():
                self.assertRaises(LookupError, self.r.own)
                self.assertRaises(LookupError, self.r.rw_here, '\tl_r6.u64 = l_r7.u64;')
        self.assertEqual([frozenset(), frozenset({'l_r4'})], [self.r.own() for _ in reversed(found)])

    def test_a_member_lent_a_register_that_its_call_changes(self):
        # 5511b keeps `register = register at entry + distance` over a member: not for a register of the context that a call in the member may write, and not by what the same line does in another body
        text = (MEMBER % 'PPCRegister& l_r7' + CALL + '\treturn;\n}\n' + MEMBER.replace('82000100', '82000300') % 'PPCRegister& l_r7' + CALL + '\treturn;\n}\n' + HEAD + '\tPPCRegister l_r3 = ctx.r3;\n\tPPCRegister l_r7 = ctx.r7;\n'
                '\t{ f_sub_82000300(ctx, base, s, l_r3, l_r7); if (s.Stopped()) return; }\n\t{ f_sub_82000100(ctx, base, s, l_r3, ctx.r7); if (s.Stopped()) return; }\n\treturn;\n}\n')
        h = rules('cc', '').FrameWords11B(text.split('\n'))
        self.assertEqual((None, ('l_r7', 0)), tuple(h.F[x].sum[3].get('l_r7') for x in ('82000100', '82000300')))


class TestLife(unittest.TestCase):
    def test_an_exact_single_that_a_call_reads(self):
        lfs = '\tfb1.u32 = REX_LOAD_D_U32(l_r3.u32, 8);\n\tl_f1.f64 = rex::ppc::SingleToDoublePure(fb1.u32);\n'
        use = '\tf0.f64 = REX_FADDS(l_f1.f64, l_f1.f64);\n\tBANJO_HOT_STORE_D_F32BE(l_r3.u32, 12, float(f0.f64));\n'
        head = HEAD + '\tPPCRegister& l_f1 = ctx.f1;\n\tPPCRegister f0{};\n\tPPCRegister fb1{};\n' + DECL
        for end in (CALL + '\treturn;\n}\n', '\treturn;\n}\n'):
            self.assertIn('SingleToDoublePure', after('y', 'i1713b_lfs_read_by_singles_only', head + lfs + use + end))
        self.assertNotIn('SingleToDoublePure', after('y', 'i1713b_lfs_read_by_singles_only', head.replace('& l_f1', ' l_f1') + lfs + use + '\treturn;\n}\n'))

    def test_an_address_that_a_member_hands_back(self):
        body = '\tl_r3.s64 = r31.s64 + 96;\n\tr11.u64 = REX_LOAD_D_U32(l_r3.u32, 4);\n%s\treturn;\n}\n'
        head = MEMBER[:MEMBER.index(', %s')] + ') {\n\tPPCRegister r31{};\n\tPPCRegister r11{};\n'
        for way in ('', '\t{ REX_CARD_FLUSH(); sub_82000200(ctx, base); }\n\tl_r3.s64 = 0;\n'):
            self.assertIn('l_r3.s64 = r31.s64 + 96;', after('q896', 'i838b_address_constant_in_displacement', head + body % way))
        local = head.replace('PPCRegister r11{};', 'PPCRegister r11{};\n\tPPCRegister r10{};') + (body % '').replace('l_r3', 'r10')
        self.assertNotIn('r10.s64 = r31.s64 + 96;\n', after('q896', 'i838b_address_constant_in_displacement', local))

    def test_the_high_half_that_a_call_reads(self):
        # `add r6, r11, r6; bl`: with r6 a reference the hand-over is gone, and 1210 (and 1215, 1217) saw nobody who reads more than the low half
        body = '\tr11.u64 = ((uint32_t)(l_r3.u32 << 2));\n\tl_r6.u64 = r11.u64 + l_r6.u64;\n'
        wrap = '\tl_r6.u64 = __builtin_rotateleft64(l_r3.u32 | (l_r3.u64 << 32), 5) & 0xFFFFFFFFE000001F;\n'
        head = HEAD + '\tPPCRegister& l_r6 = ctx.r6;\n\tPPCRegister r11{};\n' + DECL
        use = '\tBANJO_HOT_STORE_D_U32(l_r3.u32, 4, l_r6.u32);\n'
        for rule, line, short in (('i1210_shift_into_the_sum', body, '(uint32_t)(l_r6.u32 + r11.u32)'), ('i1215b_wrapped_mask_in_32_bits', wrap, '__builtin_rotateleft32(')):
            for end in (use + CALL + '\treturn;\n}\n', use + '\treturn;\n}\n'):
                self.assertNotIn(short, after('rn', rule, head + line + end), rule)
            self.assertIn(short, after('rn', rule, head + line + use + '\tl_r6.u64 = l_r3.u64;\n' + CALL + '\treturn;\n}\n'), rule)   # (nobody sees it whole: as before)
            self.assertIn(short, after('rn', rule, head.replace('& l_r6', ' l_r6') + line + use + CALL + '\treturn;\n}\n'), rule)


if __name__ == '__main__':
    unittest.main(argv=sys.argv[:1])
