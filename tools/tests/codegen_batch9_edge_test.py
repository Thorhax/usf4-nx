"""codegen_batch9_edge_test.py: faults that rules of tools/batch9 had, as tests (27 December 2026): i600b leaves r12 alone at a `bctr`; one process and several make the same tree with
the rules that write renut_pch.h (i1730c, i2005b, i2030); i650's zero test by a compare."""
import os, re
import re
import shutil
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from codegen_batch9_test import run, md5s, TOOLS  # noqa: E402

HEAD = ('#pragma once\nnamespace banjo::hot::n_%s {\ntemplate <class S>\n'
        '[[gnu::always_inline]] static inline void f_sub_%s(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s) {\n')
TAIL = '\treturn;\n}\n}\n'
# `return a == b;` as the 360's compiler writes it; the count read once more; the source written between the two lines; a call between them; a label between
ZERO = ('\tPPCRegister l_r3 = ctx.r3;\n\tPPCRegister l_r11{};\n\tl_r11.u64 = REX_CNTLZW(l_r3.u32);\n%s\tl_r3.u64 = ((l_r11.u32 >> 5) & 0x1u);\n\tctx.r3 = l_r3;\n\tctx.r4 = l_r11;\n')
# a jump through a pointer (site 1000 up) and a call through one (site 3), both with the hand-over the generator writes
JUMP = ('\tPPCRegister l_r0 = ctx.r0;\n\tPPCRegister l_r3 = ctx.r3;\n\tPPCRegister l_r11 = ctx.r11;\n\tPPCRegister l_r12 = ctx.r12;\n\tPPCRegister ctr{};\n'
        '\tctr.u64 = l_r3.u64;\n\tl_r12.u64 = l_r3.u64;\n\tl_r11.s64 = 7;\n'
        '\tctx.r0 = l_r0;\n\tctx.r3 = l_r3;\n\tctx.r11 = l_r11;\n\tctx.r12 = l_r12;\n\tREX_CARD_FLUSH();\n\tREX_CALL_INDIRECT_FUNC_AT_NC(0x82000100, %d, ctr.u32);\n')
VEC = ('\tuint32_t ea{};\n\tPPCRegister l_r3 = ctx.r3;\n\tPPCVRegister l_v0{};\n\tsimde__m128i rraw_l_v0{};\n'
       '\tea = (l_r3.u32) & ~0xF;\n'
       '\t/*raw*/ rraw_l_v0 = simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(ea)); simde_mm_store_si128((simde__m128i*)l_v0.u8, REX_BSWAP128(rraw_l_v0));\n'
       '\tea = (l_r3.u32 + 16) & ~0xF;\n'
       '\tsimde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), REX_BSWAP128(simde_mm_load_si128((simde__m128i*)l_v0.u8)));\n')
TEXT = ('\tPPCRegister l_r8{};\n\tPPCRegister l_r9{};\n\tPPCRegister r11 = ctx.r3;\n\tPPCRegister l_r10 = ctx.r4;\n\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n'
        '\tREX_SKIP_STRCMP(r11, l_r10, cr6);\nloc_820002CC:\n\ts.Hit(3);\n\tREX_LOOP_BARRIER();\n\tl_r9.u64 = REX_LOAD_U8(r11.u32);\n\tl_r8.u64 = REX_LOAD_U8(l_r10.u32);\n'
        '\tcr6.compare<int32_t>(l_r9.s32, 0, xer);\n\tl_r8.u64 = l_r9.u64 - l_r8.u64;\n\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.500)) goto loc_820002F0;\n\ts.Hit(4);\n'
        '\tr11.s64 = r11.s64 + 1;\n\tl_r10.s64 = l_r10.s64 + 1;\n\tcr6.compare<int32_t>(l_r8.s32, 0, xer);\n\tif (cr6.eq) goto loc_820002CC;\nloc_820002F0:\n\ts.Hit(5);\n\tctx.r3 = l_r8;\n')
TRAP = ('\tPPCRegister l_r3 = ctx.r3;\n\tPPCRegister l_r10 = ctx.r4;\n'
        '\tif (REX_NX_TRAPS_ON && (l_r10.s32 == 0 || l_r10.u32 < 0u)) { if (s.Open()) return; ctx.r3 = l_r3; REX_CARD_FLUSH(); ppc_trap(ctx, base, 0); }\n')
PLAIN = '\tPPCRegister l_r3 = ctx.r3;\n\tl_r3.s64 = l_r3.s64 + 1;\n\tctx.r3 = l_r3;\n'


class TestBatch9Edges(unittest.TestCase):
    def setUp(self): self.tmp = tempfile.mkdtemp(prefix='b9p_')

    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)

    def tree(self, name, bodies):
        gen = os.path.join(self.tmp, name, 'app', 'generated')
        os.makedirs(gen + '/hot')
        os.makedirs(os.path.join(self.tmp, name, 'app', 'src', 'cpu', 'hot'))
        with open(gen + '/renut_pch.h', 'w', newline='') as f:
            f.write('#pragma once\n#define REX_BSWAP128(v) (v)\n')
        for i, b in enumerate(bodies):
            a = '%08X' % (0x82000000 + 256 * i)
            with open(gen + '/hot/n_%s.h' % a, 'w', newline='') as f:
                f.write(HEAD % (a, a) + b + TAIL)
        return gen

    def read(self, gen, i):
        with open(gen + '/hot/n_%08X.h' % (0x82000000 + 256 * i), newline='') as f:
            return f.read()

    def test_a_jump_keeps_r12(self):
        """27 December: the first i600 took r12's hand-over at a `bctr` away as well; the C++ exception funclets begin with `addi r31,r12,-N`."""
        gen = self.tree('j', [JUMP % 1000, JUMP % 3])
        rc, out = run(gen, '--jobs', '1', '--only', 'i600b')
        self.assertEqual(rc, 0, out)
        self.assertNotIn('TAKEN BACK', out)
        t = self.read(gen, 0)
        for x, there in (('r0', False), ('r11', False), ('r12', True), ('r3', True)):
            self.assertEqual('ctx.%s = l_%s;' % (x, x) in t, there, (x, out, t))
        self.assertEqual(self.read(gen, 1).count('ctx.r'), (HEAD + JUMP % 3).count('ctx.r'), 'a call is not this rule\'s')

    def test_one_process_and_several_with_the_rules_that_write_the_pch(self):
        """27 December: i1730c wrote its last lines only when that process' own copies had such a load, and i2005b failed in a process without a text
        compare; the driver took both back, on this tree or that one, as the copies happened to fall. Here most processes have nothing to change."""
        b = [PLAIN] * 9
        b[1], b[4], b[8] = VEC, TEXT, TRAP
        got = []
        for jobs in (1, 2, 4, 9):
            gen = self.tree('t%d' % jobs, b)
            rc, out = run(gen, '--jobs', str(jobs), '--only', 'i1730c,i2005b,i2030')
            self.assertEqual(rc, 0, out)
            self.assertNotIn('TAKEN BACK', out)
            got.append(md5s(gen))
        for i, x in ((1, 'REX_BSWAP32X4'), (4, 'REX_TEXT_COMPARE('), (8, 'REX_TRAP_SAID(')):
            self.assertIn(x, self.read(gen, i), out)
        for g in got[1:]:
            self.assertEqual(g, got[0])

    @unittest.skipUnless(re.search(r'(?m)^i650 ', open(os.path.join(os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9'), 'order.txt'), encoding='utf-8').read()), 'i650 is not in the order')
    def test_zero_test_by_compare(self):
        between = ['', '\tl_r3.s64 = 5;\n', '\tl_r11.u64 = 9;\n', '\tl_r11.u32 += 9;\n', '\tsub_82000900(ctx, base);\n', 'loc_82000010:\n', '\tREX_LOOP_OUT(x, l_r11);\n']
        gen = self.tree('z', [ZERO % x for x in between])
        env = {'RENUT_CODEGEN_BATCH9_RULES': os.environ['RENUT_B9_RULES']} if os.environ.get('RENUT_B9_RULES') else {}
        rc, out = run(gen, '--jobs', '2', '--only', 'i650', **env)
        self.assertEqual(rc, 0, out)
        for i, x in enumerate(between):
            t = self.read(gen, i)
            if i > 1:
                self.assertIn(ZERO % x, t)
                continue
            self.assertIn('\tuint32_t rex_z1_; rex_z1_ = l_r3.u32; l_r11.u64 = REX_CNTLZW(rex_z1_);\n' + x + '\tl_r3.u64 = (rex_z1_ == 0);\n', t)


if __name__ == '__main__':
    unittest.main(verbosity=2)
