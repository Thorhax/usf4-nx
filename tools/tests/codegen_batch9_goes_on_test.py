"""codegen_batch9_goes_on_test.py: `{ f_sub_X(ctx, base, s, ...); if (s.Stopped()) return; }` is a call the body goes on behind, not a return.

    python tools/tests/codegen_batch9_goes_on_test.py            (a second)

tabletennis-nx, 28 December 2026: rule i884 wrote r27 for r30 in sub_82155A10 (the PC's self-check: "DIFFERENCE sub_82155A10"). One arm set r27 = r30,
the other ended in such a call; its way to the label behind both was missing, so r27 and r30 were one pointer there. Seven tests of batch 9 read the line so.
The second half: four more of the base's own look through the rules (1255, 1225, 5424, 1822), and 1161, which did not know `{ ctx.r3 = l_r3; return; }` for a return.
RENUT_B9_RULES=<folder>: other rules than tools/batch9.
"""
import contextlib
import io
import os
import sys
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.environ.get('RENUT_TOOLS') or os.path.dirname(HERE)
RULES = os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9')
os.environ['RENUT_CODEGEN_BATCH9_RULES'] = RULES
sys.path[:0] = [TOOLS, RULES]
import codegen_batch9 as step  # noqa: E402

PATH = 'X:/none/app/generated/hot/n_82155A10.h'
CALLS = ['\t{ f_sub_82009000(ctx, base, s, l_r3); if (s.Stopped()) return; }',
         '\t{ if (s.Open()) return; REX_CARD_FLUSH(); f_sub_82009000(ctx, base, s, l_r3); if (s.Stopped()) return; }']
LEAVES = ['\t{ ctx.r3 = l_r3; return; }', '\treturn;']
HEAD = ['template <class S>', '[[gnu::always_inline]] static inline void f_sub_82155A10(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s, PPCVRegister& l_v1) {']


def body(end):
    """r27 is r30 on one way to the last label, l_r9 on the other, whose last line is `end`"""
    return ['\tr30.u64 = l_r3.u64;', '\tr27.u64 = l_r9.u64;', '\tcr6.compare<uint32_t>(r27.u32, 0, xer);', '\tif (!cr6.eq) goto loc_82155A64;', '\tr27.u64 = r30.u64;', '\tgoto loc_82155A70;',
            'loc_82155A64:', end, 'loc_82155A70:', '\tl_r10.u64 = REX_LOAD_D_U32(r30.u32, 24);', '\tr11.u64 = REX_LOAD_D_U32(r27.u32, 24);', '\tl_r8.u64 = REX_LOAD_D_U32(r27.u32, 28);', '\treturn;']


def module(name, text=''):
    tree = step.Tree('X:/none', [PATH])
    tree.now[PATH] = text.encode()
    return step.load_module(name, tree), tree


class GoesOn(unittest.TestCase):
    def test_values_where_the_ways_meet(self):
        for name in ('q', 'q808', 'q842', 'q896'):
            m, _ = module(name)
            for end in CALLS:
                v = m._flowvals(body(end))[8]
                self.assertNotEqual(m._cv(v, 'r27'), m._cv(v, 'r30'), (name, end))
            for end in LEAVES:  # that way really ends: the two are one pointer behind the label
                v = m._flowvals(body(end))[8]
                self.assertEqual(m._cv(v, 'r27'), m._cv(v, 'r30'), (name, end))

    def test_one_pointer_for_one_object(self):
        for end, one in [(e, False) for e in CALLS] + [(e, True) for e in LEAVES]:
            text = '\n'.join(HEAD + body(end) + ['}', ''])
            m, tree = module('q', text)
            m.i884_one_pointer_for_one_object('X:/none')
            now = tree.read(PATH).decode()
            self.assertEqual('REX_LOAD_D_U32(r30.u32, 24)' not in now, one, end)
            if not one:
                self.assertEqual(now, text)

    def test_frame_facts(self):
        m, _ = module('cc')
        for end, on in [(e, True) for e in CALLS] + [(e, False) for e in LEAVES] + [('\t{ s.Hit(1); goto loc_82155A70; }', False)]:
            L = ['\tl_r1.u64 = l_r1.u64 - 96;', end, '\tr11.u64 = 0;', 'loc_82155A70:', '\treturn;']
            self.assertEqual(2 in m._Frame45(L, 0, len(L)).suc[1], on, end)

    def test_vector_given_back_at_the_end(self):
        m, _ = module('cc')
        quiet = HEAD[0:1] + [HEAD[1].replace('82155A10', '82009000').replace('PPCVRegister& l_v1', 'PPCRegister& l_r3'), '\tl_r3.u64 = 0;', '}']
        root = HEAD[0:1] + [HEAD[1].replace('82155A10', '82155B00').replace(', PPCVRegister& l_v1', ''), '\tPPCVRegister& l_v1 = ctx.v1;', '\tf_sub_82155A10(ctx, base, s, l_v1);', '}', '']
        for end in [c for c in CALLS if 'Open' not in c] + LEAVES[1:]:
            text = '\n'.join(quiet + HEAD + ['\tl_v1.u32[%d] = 0;' % i for i in range(4)] + [end, '}'] + root)
            now, n = m._file31(text)
            self.assertEqual(n, 1, end)
            if end in CALLS:
                self.assertIn(end + '\n\tl_v1 = n_v1;\n}', now)
            else:
                self.assertIn('l_v1 = n_v1; return; }', now)

    def test_own_object(self):
        """a virtual call on the object r3 pointed to at the entry: behind a call on one of the ways nobody knows"""
        m, _ = module('l')
        for end, known in [(e, False) for e in CALLS] + [(e, True) for e in LEAVES]:
            L = HEAD[1:] + ['\tif (cr6.eq) goto loc_82155A70;', end, 'loc_82155A70:', '\tr11.u64 = REX_LOAD_D_U32(l_r3.u32, 0);', '\tr10.u64 = REX_LOAD_D_U32(r11.u32, 8);',
                            '\tctr.u64 = r10.u64;', '\tif (REX_PROMOTED_IS(ctr.u32, 0x82009000u)) {', '\t}', '\treturn;', '}']
            self.assertEqual(m._own_sites(L, 0, len(L) - 1), {7: ('82009000', 8)} if known else {}, end)

    # ---- the base's own look through the rules
    def rn(self, rule, lines, head=HEAD):
        """the lines behind a rule of rn.py"""
        m, tree = module('rn', '\n'.join(head + ['\ts.Hit(0);'] + lines + ['}', '']))
        tree.now['X:/none/app/generated/renut_pch.h'] = b'#pragma once\n'
        with contextlib.redirect_stdout(io.StringIO()):
            getattr(m, rule)('X:/none')
        return tree.read(PATH).decode().split('\n')

    def test_1255_a_word_of_the_frame(self):
        load = '\tr10.u64 = REX_LOAD_D_U64(REX_R1(l_r1.u32), -8);'
        for end, stays in [(e, True) for e in CALLS] + [(e, False) for e in LEAVES]:
            L = ['\tBANJO_HOT_STORE_D_U64(REX_R1(l_r1.u32), -8, l_r3.u64);', '\tif (cr6.eq) goto loc_82155A70;', end, 'loc_82155A70:', load, '\treturn;']
            self.assertEqual(load in self.rn('i1255_own_frame_word_from_its_register', L), stays, end)

    def test_1225_a_test_behind_an_arm(self):
        again = '\tif (cr6.eq) goto loc_82155A70;'
        for arm, stays in (('\tif (cr6.eq) { f_sub_82009000(ctx, base, s, l_r4); if (s.Stopped()) return; }', True), ('\tif (cr6.eq) { ctx.r3 = l_r3; return; }', False)):
            L = ['\tcr6.compare<uint32_t>(l_r3.u32, 0, xer);', arm, '\tcr6.compare<uint32_t>(l_r3.u32, 0, xer);', again, '\tr11.u64 = 1;', 'loc_82155A70:', '\treturn;']
            self.assertEqual(again in self.rn('i1225_test_already_answered', L), stays, arm)

    def test_1161_the_value_a_return_hands_back(self):
        put = '\tsimde_mm_store_si128((simde__m128i*)%s.u8, %s);'; get = 'simde_mm_load_si128((simde__m128i*)%s.u8)'
        head = [HEAD[0], HEAD[1].replace('PPCVRegister& l_v1', 'PPCVRegister& l_v1, PPCVRegister& l_v2')]
        for end in LEAVES + ['\tif (cr6.eq) { ctx.r3 = l_r3; return; }']:
            L = ['\tea = l_r3.u32;', put % ('l_v0', 'REX_BSWAP128(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(ea)))'), put % ('l_v1', 'rex::ppc::simde_mm_perm_epi8_(%s, %s, %s)' % (get % 'l_v0', get % 'l_v0', get % 'l_v2')),
                 '\tea = l_r4.u32;', '\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), REX_BSWAP128(%s));' % (get % 'l_v1'), end, 'loc_82155A70:', '\tl_r5.u64 = 1;', '\treturn;']
            now = self.rn('i1161_vectors_as_in_memory', L, head); i = next(k for k, l in enumerate(now) if l == end); up = '\n'.join(now[:i])
            self.assertIn('REX_PERM_RAW', up, end)
            self.assertTrue((put % ('l_v1', 'REX_BSWAP128_TWO(rz_l_v1)')) in up or (put % ('l_v1', 'rm_')) in up, 'l_v1 has its own value at ' + end)

    def test_5424_high_halves_at_the_closing_brace(self):
        m, _ = module('cb')
        head = [HEAD[0], HEAD[1].replace('PPCVRegister& l_v1', 'PPCRegister& l_r3')]
        for end, whole in [('\t{ ctx.r4 = l_r3; f_sub_82009000(ctx, base, s, l_r3); if (s.Stopped()) return; }', False), ('\tif (cr6.eq) goto loc_82155A64;', False), ('\treturn;', False)]:
            L = head + ['loc_82155A64:', '\tl_r3.u64 = l_r4.u64 + 1;', end, '}', '']
            self.assertNotIn('l_r3', m.ZFile(L).out['f_sub_82155A10'], end)
        L = head + ['\tl_r3.u64 = REX_LOAD_D_U32(l_r4.u32, 0);', '\treturn;', '}', '']
        self.assertIn('l_r3', m.ZFile(L).out['f_sub_82155A10'])


if __name__ == '__main__':
    unittest.main()
