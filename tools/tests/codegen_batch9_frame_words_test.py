"""tools/batch9/m.py, i3814c: a store into the function's own frame goes only if nothing can read the word before the next store writes it over.

    python tools/tests/codegen_batch9_frame_words_test.py            (a second)

28 December 2026: a load was known by its name and an address of one or two parts alone. A read of four floats at once (REX_ADDR_D), a raw vector load, a copy or a comparison in
one step with the usual `if (s.Stopped()) return` in it, and a call of a function that has a name instead of its address went by as if they read nothing: the first store was dropped
and they read what had stood there before. RENUT_B9_TOOLS=<another tree's tools folder>: the rule of that tree (it must fail on one from before the mend).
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
TEXT = '''static void f_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, State& s, PPCRegister& __restrict l_r1, PPCRegister& __restrict l_r3) {
\ts.Hit(0);
\tBANJO_HOT_STORE_D_U32(REX_R1(l_r1.u32), 80, l_r3.u32);
%s\tBANJO_HOT_STORE_D_U32(REX_R1(l_r1.u32), 80, l_r4.u32);
\ts.Hit(1);
\treturn;
}
'''
READS = [
    '\trex_sl0_ = vreinterpretq_f32_u8(vld1q_u8((const uint8_t*)REX_ADDR_D(l_r1.u32, 80)));\n',
    '\trex_sl0_ = REX_SL4_LOAD(REX_ADDR_D(ll_r1.u32, 80));\n',
    '\trex_srv0_1 = REX_SP_LOAD(REX_ADDR_D(l_r11.u32, 0));\n',
    '\t/*raw*/ rraw_l_v0 = simde_mm_load_si128((simde__m128i*)(REX_RAW_ADDR((l_r11.u32) & ~0xF) + 80));\n',
    '\tREX_TEXT_COMPARE(l_r11, l_r10, l_r9, l_r8);\n',
    '\tREX_SKIP_COPY(l_r6, l_r4, ctr, BANJO_HOT_STORE_D_, 1, if (s.Stopped()) return);\n',
    '\tif (REX_SILENT_D_U32(l_r11.u32, 0, l_r10.u32)) BANJO_HOT_STORE_D_U32(REX_RQ(l_r11), 0, l_r10.u32);\n',
    '\tl_r9.u64 = REX_LOAD_H(t6__0 ? l_r1.u32 : l_r23.u32 + 4);\n',
    '\tl_r9.u64 = REX_LOAD_D_U32(REX_RQ(l_r11), 4);\n',
    '\t{ f_rex_strlen(ctx, base, s, l_r1, l_r3, rex_card_run); if (s.Stopped()) return; }\n',
    '\t{ f_sub_82000100(ctx, base, s, l_r1, l_r3, rex_card_run); if (s.Stopped()) return; }\n',
]
NO_READS = [
    '',
    '\tl_r11.u64 = REX_ONE_SUM(l_r11.s64 + 4);\n',
    '\tl_r9.u64 = REX_LOAD_D_U32(REX_R1(l_r1.u32), 128);\n',
    '\tsimde_mm_store_ps(l_v7.f32, simde_mm_add_ps(simde_mm_load_ps(l_v11.f32), simde_mm_load_ps(l_v0.f32)));\n',
    '\tsimde_mm_store_si128((simde__m128i*)l_v13.u8, simde_mm_load_si128((simde__m128i*)&VectorShiftTableL[(temp.u32 & 0xF) * 16]));\n',
    '\tl_r11.u64 = REX_VALUE_LOAD(l_r10.u32);\n',
    '\t{ if (s.Note((u32)(l_r5.u32) + (u32)(144), 16)) vst1q_u8((uint8_t*)REX_ADDR_D(l_r5.u32, 144), vreinterpretq_u8_f32(rex_sl0_)); }\n',
    '\tBANJO_HOT_STORE_D_U32(REX_RQ(l_r11), 4, l_r10.u32);\n\tif (s.Stopped()) return;\n',
]


def dropped(between):
    s = importlib.util.spec_from_file_location('m_rules', os.path.join(TOOLS, 'batch9', 'm.py'))
    m = importlib.util.module_from_spec(s)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'n_82000000.h')
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(TEXT % between)
        m.IDEAS, m.IMAGE_PATH, m.HOT, m.EVERY = {}, None, lambda root: [p], lambda root: [p]  # (the driver's)
        s.loader.exec_module(m)
        with contextlib.redirect_stdout(io.StringIO()):
            m.IDEAS['i3814c_frame_word_written_over'](d)
        with open(p, encoding='utf-8', newline='') as f:
            return 'idea 3814c' in f.read()


class TestFrameWords(unittest.TestCase):
    def test_a_read_between_the_stores_keeps_the_first(self):
        for t in READS:
            with self.subTest(line=t):
                self.assertFalse(dropped(t))

    def test_no_read_and_it_goes(self):
        for t in NO_READS:
            with self.subTest(line=t):
                self.assertTrue(dropped(t))


if __name__ == '__main__':
    unittest.main(warnings='ignore')
