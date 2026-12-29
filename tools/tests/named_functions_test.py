"""named_functions_test.py: tools/named_functions.py, and tools/codegen_batch8.py on a hot copy that calls a function by name.

    python tools/tests/named_functions_test.py
"""
import os
import sys
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
import codegen_batch8 as cb  # noqa: E402
import codegen_batch8_test as b8  # noqa: E402
from named_functions import Copies  # noqa: E402

INIT = 'PPCFuncMapping PPCFuncMappings[] = {\n%s};\n'
ROW = '\t{ 0x%s, %s },\n'
LVLX = ('simde_mm_store_si128((simde__m128i*)l_v10.u8, REX_SHUFFLE_TABLE(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(temp.u32 & ~0xF)), &VectorMaskL[(temp.u32 & 0xF) * 16]));')
LVRX = ('simde_mm_store_si128((simde__m128i*)l_v0.u8, temp.u32 & 0xF ? REX_SHUFFLE_TABLE(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(temp.u32 & ~0xF)), '
        '&VectorMaskR[(temp.u32 & 0xF) * 16]) : simde_mm_setzero_si128());')
ROT = 'simde_mm_store_si128((simde__m128i*)l_v0.u8, simde_mm_alignr_epi8(simde_mm_load_si128((simde__m128i*)l_v0.u8), simde_mm_load_si128((simde__m128i*)l_v0.u8), 12));'
OR = 'simde_mm_store_si128((simde__m128i*)l_v0.u8, simde_mm_or_si128(simde_mm_load_si128((simde__m128i*)l_v10.u8), simde_mm_load_si128((simde__m128i*)l_v0.u8)));'
DEAD = 'simde_mm_store_si128((simde__m128i*)l_v10.u8, simde_mm_load_si128((simde__m128i*)l_v11.u8));'


class Names(b8.Fixture):
    def copies(self, names):
        self.write('renut_init.cpp', INIT % ''.join(ROW % n for n in names))
        return Copies(self.gen)

    def test_there_and_back(self):
        few = [('82000100', 'rex_Foo'), ('82000200', 'rex_Foo_0'), ('82000300', 'sub_82000300'), ('82000400', '__savegprlr_14')]
        many = few + [('83%06X' % (4 * i), 'other_%d' % i) for i in range(50)]
        text = (b'f_rex_Foo(ctx, base, s, l_r3); o_rex_Foo_0(ctx, base, s); __imp__rex_Foo(ctx, base); REX_TINY(rex_Foo)(ctx, base); f_sub_82000300(ctx, base, s);\r\n'
                b'namespace n_rex_Foo { xrex_Foo(); rex_Foox(); __savegprlr_14(ctx, base); }  // rex_Foo, \xe2\x80\xa6\n')
        want = (b'f_sub_82000100(ctx, base, s, l_r3); o_sub_82000200(ctx, base, s); __imp__sub_82000100(ctx, base); REX_TINY(sub_82000100)(ctx, base); f_sub_82000300(ctx, base, s);\r\n'
                b'namespace n_rex_Foo { xrex_Foo(); rex_Foox(); __savegprlr_14(ctx, base); }  // sub_82000100, \xe2\x80\xa6\n')
        for names in (few, many):
            c = self.copies(names)
            self.assertEqual(c.by_address(text), want)
            self.assertEqual(c.by_name(want), text)
        c = self.copies([('82000300', 'sub_82000300')])
        self.assertIs(c.by_address(text), text)
        self.assertIs(c.by_name(want), want)

    def test_batch8_a_named_call_moves_the_address(self):
        """i359: the two halves of a vector load, with a call between them that takes the address by reference; they are one load only without the call"""
        for name in ('sub_82000100', 'rex_Foo'):
            self.copies([('82000100', name)])
            call = '{ f_%s(ctx, base, s, l_r8, rex_card_run); if (s.Stopped()) return; }' % name
            for lines, taken in (((), True), ((call,), False)):
                body = b8.func('l_r6.s64 = 12;', 'temp.u32 = l_r8.u32;', LVLX, *lines, 'temp.u32 = l_r8.u32 + l_r6.u32;', LVRX, ROT, OR, DEAD, 'f_%s(ctx, base, s, l_r8, rex_card_run);' % name)
                self.tree(body, b8.PCH_BASE)
                self.run_edits('i359')
                got = self.read('hot/n_82000000.h')
                self.assertEqual('REX_VEC3_LOAD' in got, taken, '%s, %d lines between' % (name, len(lines)))
                self.assertIn('f_%s(ctx, base, s, l_r8' % name, got)
                if os.path.isfile(os.path.join(self.gen, cb.STAMP)):
                    before = got
                    self.run_edits('i359')  # (the stamp knows the files as they are on disk)
                    self.assertEqual(self.read('hot/n_82000000.h'), before)
                    os.remove(os.path.join(self.gen, cb.STAMP))


if __name__ == '__main__':
    unittest.main(verbosity=2, defaultTest='Names')
