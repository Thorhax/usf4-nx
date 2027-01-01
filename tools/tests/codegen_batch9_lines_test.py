"""codegen_batch9_lines_test.py: the faults of 27 December 2026 as tests, and the check behind them.

    python tools/tests/codegen_batch9_lines_test.py            (some seconds)

1. A rule that puts a new line in the place of an old one must not take a second statement with it. Idea 500 moved `ctx.r1 = l_r1;` behind a store,
   on the store's line; idea 1811 replaced the four stores by one and the hand-over was gone: the next calls ran with the caller's stack pointer.
   Here every rule that has no business with hand-overs runs over small functions with `ctx.r1 = l_r1;` behind each plain statement in turn, and
   the number of these must stay as it was.
   Ideas 1765, 1802 and 1803 did the same without harm to the game at hand (nothing stood behind those statements in its text): 1765 wrote its remark
   into the middle of the line, the other two knew a line by its beginning and replaced the whole of it; so did 3508b with the load of a virtual
   call's slot and 2005b with the barrier of a text compare's loop. Their shapes are here too.
2. Idea 1753 turns an `lvsl` row into a table index together with every vperm that reads it. It took a vperm that only WRITES the row's register for
   a reader: `v7 = vperm(v31, v30, v1)` became an indexed one with a plain row in v1, and 16 bytes came out mixed up. Here every indexed vperm
   needs an index row in its control register.
3. The second set (rn.py): each rule's shape, with a hand-over behind every statement in turn; and ideas 1250m, 1251 and 1141p write odds and nothing else.
RENUT_B9_TREE=<folder with app/generated in front of the step>: both checks over a whole tree, too (many minutes, one process).
RENUT_B9_RULES=<folder>: other rules than tools/batch9.
"""
import collections
import glob
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.environ.get('RENUT_TOOLS') or os.path.dirname(HERE)
RULES = os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9')
os.environ['RENUT_CODEGEN_BATCH9_RULES'] = RULES
sys.path[:0] = [TOOLS, RULES]
import codegen_batch9 as step  # noqa: E402

# the rules whose work is hand-overs, or whole members and calls: they may take one away
HAND_OVERS = 'i541c i541e i602g i601 i600b i500d i506d i1403 i1410c i1426 i4103 i3814c'.split()
# and two that do in passing: i1205c makes one arm of two with the same text (under both conditions), i2030's trap hands nothing over (nobody reads it)
HAND_OVERS += ['i1205c', 'i2030', 'i5312']
# (i5311v moves a register's reload behind a call to where it is read, by a data flow over the function: codegen_batch9_calls_test.py)
HAND_OVERS += ['i5311v']
BEHIND = ' ctx.r1 = l_r1;'

HEAD = ('#pragma once\nnamespace banjo::hot::n_%s {\ntemplate <class S>\n'
        '[[gnu::always_inline]] static inline void f_sub_%s(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s) {\n'
        '\tREX_CARD_RUN_DECL\n\tPPCRegister l_r1 = ctx.r1; REX_STACK_RANGE(l_r1);\n\tPPCRegister l_r3 = ctx.r3;\n\tPPCRegister l_r4 = ctx.r4;\n'
        '\tPPCRegister l_f1 = ctx.f1;\n\tPPCRegister l_f2 = ctx.f2;\n\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n\tPPCRegister r11{};\n'
        '\tPPCRegister r12{};\n\tPPCRegister r30{};\n\tPPCRegister r31{};\n\tPPCRegister f0{};\n\tPPCRegister f11{};\n\tPPCRegister f12{};\n'
        '\tPPCRegister f13{};\n\tPPCRegister fb0{};\n\tPPCRegister fb11{};\n\tPPCRegister fb12{};\n\tPPCRegister fb13{};\n\tPPCRegister temp{};\n'
        '\tPPCVRegister l_v0{};\n\tPPCVRegister l_v1{};\n\tPPCVRegister l_v7{};\n\tPPCVRegister l_v9{};\n\tPPCVRegister l_v10{};\n\tPPCVRegister v30{};\n'
        '\tPPCVRegister v31{};\n\tuint32_t ea{};\n\ts.Hit(0);\n')
TAIL = ('\t{ if (s.Open()) return; ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); REX_CALL_INDIRECT_FUNC_AT(0x82000100, 0, r11.u32); l_r3 = ctx.r3; }\n'
        '\t{ ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); return; }\n}\n}\n')


def stored(r, d, v):
    return '\tBANJO_HOT_STORE_D_U32(%s.u32, %d, %s.u32);\n\tif (s.Stopped()) return;\n' % (r, d, v)


# four singles read, stored in a row to the stack: ideas 1810, 1811, 1813
ROW = ''.join('\tfb%d.u32 = REX_LOAD_D_U32(l_r3.u32, %d);\n\tf%d.f64 = rex::ppc::SingleToDoublePure(fb%d.u32);\n' % (r, 4 * i, r, r) for i, r in enumerate((0, 13, 12, 11)))
ROW += ''.join('\ttemp.u32 = rex::ppc::QuietSingleBits(fb%d.u32);\n' % r + stored('l_r1', 144 + 4 * i, 'temp') for i, r in enumerate((0, 13, 12, 11)))
# the same with sums in between: idea 1810
SUM = ''.join('\tf%d.f64 = double(REX_LOAD_D_F32(l_r3.u32, %d));\n\tf%d.f64 = double(float(f%d.f64 + l_f1.f64));\n' % (r, 4 * i, r, r) for i, r in enumerate((0, 13, 12, 11)))
SUM += ''.join('\tBANJO_HOT_STORE_D_F32BE(l_r4.u32, %d, f%d.f64);\n\tif (s.Stopped()) return;\n' % (4 * i, r) for i, r in enumerate((0, 13, 12, 11)))
# words copied one by one, a constant's address, an addition of zero, a test
WORDS = ''.join('\tr%d.u64 = REX_LOAD_D_U32(l_r3.u32, %d);\n' % (r, 4 * i) for i, r in enumerate((11, 12, 30, 31)))
WORDS += ''.join(stored('l_r4', 4 * i, 'r%d' % r) for i, r in enumerate((11, 12, 30, 31)))
WORDS += '\tr11.s64 = -2095644672;\n\tr11.s64 = r11.s64 + 8648;\n\tr12.u64 = REX_LOAD_D_U32(r11.u32, 4);\n\tr12.u64 = r12.u32 & 0xFF;\n\tcr6.compare<uint32_t>(r12.u32, 0, xer);\n'
WORDS += '\tr31.u64 = ((uint32_t)(r12.u32 << 2));\n\tr31.u64 = r31.u64 + r11.u64;\n' + stored('r31', 8, 'r12') + '\tif (cr6.eq) goto loc_82000040;\n\tr11.s64 = 5;\nloc_82000040:\n\ts.Hit(1);\n'

V = 'simde_mm_load_si128((simde__m128i*)%s.u8)'


def lvsl(v, r):
    return ('\ttemp.u32 = %s.u32;\n\tsimde_mm_store_si128((simde__m128i*)%s.u8, simde_mm_load_si128((simde__m128i*)&VectorShiftTableL[(temp.u32 & 0xF) * 16]));\n' % (r, v))


def vperm(d, a, b, c, name='REX_VPERM_LT32'):
    return '\tsimde_mm_store_si128((simde__m128i*)%s.u8, %s(%s, %s, %s));\n' % (d, name, V % a, V % b, V % c)


# the shape of 27 December: v7's row, one reader of it, then a vperm that writes v7 by the row in v1
PERM = (lvsl('l_v7', 'l_r3') + vperm('l_v10', 'l_v10', 'l_v9', 'l_v7') + lvsl('l_v1', 'l_r4') + vperm('l_v7', 'v31', 'v30', 'l_v1')
        + '\tsimde_mm_store_si128((simde__m128i*)l_v1.u8, simde_mm_unpackhi_epi8(%s, %s));\n' % (V % 'l_v7', V % 'l_v0'))
PERM_TAIL = '\tctx.v7 = l_v7;\n\tctx.v1 = l_v1;\n\tctx.v10 = l_v10;\n'

LANE = {'L': 'REX_SHUFFLE_TABLE(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(temp.u32 & ~0xF)), &VectorMaskL[(temp.u32 & 0xF) * 16])',
        'R': 'temp.u32 & 0xF ? REX_SHUFFLE_TABLE(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(temp.u32 & ~0xF)), &VectorMaskR[(temp.u32 & 0xF) * 16]) : simde_mm_setzero_si128()'}


def lvx(side, v, address):
    return '\ttemp.u32 = %s;\n\tsimde_mm_store_si128((simde__m128i*)%s.u8, %s);\n' % (address, v, LANE[side])


# an unaligned vector out of its two blocks (idea 1802), and three floats (idea 1803)
PAIR = ('\tr11.s64 = 16;\n' + lvx('L', 'v31', 'l_r3.u32') + lvx('R', 'v30', 'l_r3.u32 + r11.u32')
        + '\tsimde_mm_store_si128((simde__m128i*)l_v10.u8, simde_mm_or_si128(%s, %s));\n' % (V % 'v31', V % 'v30'))
THREE = ('\tr12.s64 = 12;\n' + lvx('L', 'v31', 'l_r4.u32') + lvx('R', 'v30', 'l_r4.u32 + r12.u32')
         + '\tsimde_mm_store_si128((simde__m128i*)v30.u8, simde_mm_alignr_epi8(%s, %s, 12));\n' % (V % 'v30', V % 'v30')
         + '\tsimde_mm_store_si128((simde__m128i*)l_v7.u8, simde_mm_or_si128(%s, %s));\n' % (V % 'v31', V % 'v30'))
# a double to an integer, back, and to an integer again (idea 1765)
ROUND = ('\tf0.s64 = rex::ppc::fctid(l_f1.f64);\n\tf0.f64 = double(f0.s64);\n\tf13.f64 = double(float(l_f2.f64 - f0.f64));\n\tf12.s64 = rex::ppc::fctidz(f0.f64);\n'
         '\tl_f1.f64 = double(float(f13.f64 + l_f1.f64));\n\tl_f2.f64 = double(f12.s64);\n')
# a virtual call that was promoted to one target, asked by the class table (idea 3508b); F is the member that makes one on the same object
ASK = ('\t%s.u64 = REX_LOAD_D_U32(l_r3.u32, 0);\n\t%s.u64 = REX_LOAD_D_U32(%s.u32, %d);\n\tctr.u64 = %s.u64;\n\tif (REX_PROMOTED_IS(ctr.u32, 0x%Xu)) [[likely]] { REX_PROMOTED_CALL(0x%X, sub_%X); '
       '%s } else [[unlikely]] { ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); REX_CALL_INDIRECT_FUNC_AT(0x82000200, 1, ctr.u32); l_r3 = ctx.r3; }\n')
F, G, TABLE = 0x82009000, 0x8200A000, 0x82100000


def ask(reg, slot, target, call):
    return ASK % (reg, reg, reg, slot, reg, target, target, target, call)


MEMBER = ('\n[[gnu::always_inline]] static inline void f_sub_%08X(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s, PPCRegister& l_r1, PPCRegister& l_r3) {\n'
          '\tPPCRegister r11{};\n\tPPCRegister ctr{};\n' % F
          + ask('r11', 8, G, '{ ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); sub_%08X(ctx, base); l_r3 = ctx.r3; }' % G) + '}\ntemplate <class S>\n')
VIRTUAL = '\tPPCRegister ctr{};\n' + ask('r11', 4, F, '{ f_sub_%08X(ctx, base, s, l_r1, l_r3); if (s.Stopped()) return; }' % F)

# an inlined strcmp (idea 2005b): the loop goes, all of it
TEXT = ('\tPPCCRRegister cr0{};\n\tr11.u64 = l_r3.u64;\n\tr31.u64 = l_r4.u64;\n\tREX_SKIP_STRCMP(r11, r31, cr6);\nloc_82000080:\n\tREX_LOOP_BARRIER();\n\tr12.u64 = REX_LOAD_U8(r11.u32);\n'
        '\tr30.u64 = REX_LOAD_U8(r31.u32);\n\tcr0.compare<int32_t>(r12.s32, 0, xer);\n\tr30.u64 = r12.u64 - r30.u64;\n\tif (cr0.eq) goto loc_820000A0;\n\tr11.s64 = r11.s64 + 1;\n'
        '\tr31.s64 = r31.s64 + 1;\n\tcr6.compare<int32_t>(r30.s32, 0, xer);\n\tif (cr6.eq) goto loc_82000080;\nloc_820000A0:\n\ts.Hit(1);\n\tl_r3.s64 = r30.s32;\n')

# rn.py's rules (the second set of 27 December): one shape each
IF = '\tcr6.compare<%s>(%s, %s, xer);\n'
RN = {
    'i1255': '\tBANJO_HOT_STORE_D_U64(REX_R1(l_r1.u32), -8, l_r5.u64);\n' + IF % ('int32_t', 'l_r3.s32', '64') + '\tif (cr6.lt) goto loc_82000050;\n\ts.Hit(2);\n\tr11.u64 = l_r4.u64;\nloc_82000050:\n\ts.Hit(3);\n'
             '\tr10.u64 = REX_LOAD_D_U64(REX_R1(l_r1.u32), -8);\n\tl_r3.u64 = r10.u64;\n',
    'i1100': IF % ('int32_t', 'l_r3.s32', '64') + '\tr11.u64 = l_r3.u64;\n\tif (cr6.lt) goto loc_82000050;\n\ts.Hit(2);\n\tr11.u64 = l_r4.u64;\nloc_82000050:\n\ts.Hit(3);\n',
    'i1101': IF % ('int32_t', 'l_r3.s32', '512') + '\tif (!cr6.lt) goto loc_82000050;\n\ts.Hit(2);\n\tr11.u64 = ((uint32_t)(l_r3.u32 << 1));\n\tgoto loc_82000054;\nloc_82000050:\n\ts.Hit(3);\n'
             '\tr11.s64 = l_r3.s64 + 512;\nloc_82000054:\n\ts.Hit(4);\n',
    'i1113b': '\tfb0.u32 = REX_LOAD_D_U32(l_r3.u32, 0);\n\tf0.f64 = rex::ppc::SingleToDoublePure(fb0.u32);\n\ttemp.u32 = REX_RO_U32(0x82000B34, 0x00000000);\n\tf13.f64 = double(temp.f32);\n'
              '\tcr6.compare(f0.f64, f13.f64);\n\tif (!cr6.gt) goto loc_82000050;\n\ts.Hit(2);\n\tr11.s64 = 7;\nloc_82000050:\n\ts.Hit(3);\n',
    'i1153b': '\tr12.u64 = REX_LOAD_D_U32(l_r3.u32, 0);\n\tr30.u64 = REX_LOAD_D_U32(l_r3.u32, 8);\n' + IF % ('uint32_t', 'r12.u32', '7') + '\tif (cr6.eq) goto loc_82000050;\n\tr31.u64 = REX_LOAD_D_U32(l_r3.u32, 4);\n'
              + IF % ('uint32_t', 'r31.u32', '9') + '\tif (cr6.eq) goto loc_82000050;\n\ts.Hit(2);\n' + stored('l_r4', 0, 'r30') + 'loc_82000050:\n\ts.Hit(3);\n\tcr6.compare<int32_t>(l_r3.s32, 0, xer);\n\tr31.s64 = 1;\n',
    'i1154b': '\tr12.u64 = REX_LOAD_D_U32(l_r3.u32, 0);\n\tr30.u64 = REX_LOAD_D_U32(l_r3.u32, 8);\n' + IF % ('uint32_t', 'r12.u32', '7') + '\tif (cr6.eq) goto loc_82000050;\n\tr31.u64 = REX_LOAD_D_U32(l_r3.u32, 4);\n'
              + IF % ('uint32_t', 'r31.u32', '9') + '\tif (cr6.eq) goto loc_82000060;\nloc_82000050:\n\ts.Hit(3);\n' + stored('l_r4', 0, 'r30') + '\tcr6.compare<int32_t>(l_r3.s32, 0, xer);\n\tr31.s64 = 1;\nloc_82000060:\n\ts.Hit(4);\n'
              '\tcr6.compare<int32_t>(l_r3.s32, 0, xer);\n\tr31.s64 = 1;\n',
    'i1204': '\tr12.u64 = REX_LOAD_D_U16(l_r3.u32, 4);\n\tr11.u64 = r12.u64 + l_r4.u64;\n\tr12.s64 = 1;\n',
    'i1151': '\tf0.f64 = double(REX_LOAD_D_F32(l_r3.u32, 0));\n\tf13.f64 = double(REX_LOAD_D_F32(l_r3.u32, 4));\n\tcr6.compare(f0.f64, f13.f64);\n\tif (!cr6.gt) goto loc_82000050;\n\ts.Hit(2);\n'
             '\tr11.s64 = 7;\nloc_82000050:\n\ts.Hit(3);\n',
    'i1162': '\tr11.s64 = l_r3.s64 + 16;\n\tea = l_r3.u32;\n\tif (s.Note((u32)(ea), 16u - ((u32)(ea) & 0xFu))) REX_STVLX_C(ea, l_v0);\n\tif (s.Stopped()) return;\n\tr12.s64 = 5;\n\tea = r11.u32;\n'
             '\tif (s.Note((u32)(ea) & ~0xFu, (u32)(ea) & 0xFu)) REX_STVRX_C(ea, l_v0);\n\tif (s.Stopped()) return;\n',
    'i1164': IF % ('uint32_t', 'l_r3.u32', '0') + '\tf0.f64 = l_f1.f64;\n\tif (cr6.eq) goto loc_82000050;\n\ts.Hit(2);\n\tREX_FNEG(f0, f0);\nloc_82000050:\n\ts.Hit(3);\n\tl_f1.f64 = f0.f64;\n',
    'i1174c': '\tr12.s64 = l_r3.s64 + 4;\n\tr30.s64 = r12.s64 + 4;\n\tr31.u64 = r12.u32 & 0xFF;\n' + stored('l_r4', 0, 'r31') + '\tl_r3.u64 = r12.u64;\n',
    'i1203': IF % ('uint32_t', 'l_r3.u32', '3') + '\tif (!cr6.gt) goto loc_82000050;\n\ts.Hit(2);\n\tr12.s64 = l_r3.s64 + -4;\n\tr12.u64 = (r12.u32 >> 2);\n\tr12.s64 = r12.s64 + 1;\n\tr11.u64 = r12.u64;\nloc_82000050:\n\ts.Hit(3);\n',
    'i1206': '\tr12.u64 = REX_LOAD_D_U32(l_r3.u32, 0);\n\tr30.u64 = REX_LOAD_D_U32(l_r3.u32, 4);\n' + IF % ('uint32_t', 'r12.u32', '7') + '\tif (cr6.eq) goto loc_82000050;\n\ts.Hit(2);\n'
             + IF % ('uint32_t', 'r30.u32', '9') + '\tif (cr6.eq) goto loc_82000060;\nloc_82000050:\n\ts.Hit(3);\n' + stored('l_r4', 0, 'r12') + 'loc_82000060:\n\ts.Hit(4);\n',
    'i1210': '\tr12.u64 = ((uint32_t)(l_r3.u32 << 1));\n\tr12.u64 = l_r3.u64 + r12.u64;\n\tr12.u64 = ((uint32_t)(r12.u32 << 5));\n' + stored('l_r4', 0, 'r12') + '\tr11.s64 = 1;\n',
    'i1215b': '\tr12.u64 = REX_LOAD_D_U32(l_r3.u32, 36);\n\tr12.u64 = __builtin_rotateleft64(r12.u32 | (r12.u64 << 32), 0) & 0xFFFFFFFFFFFFFFF7;\n' + stored('l_r3', 36, 'r12') + '\tr12.s64 = 1;\n',
    'i1216': '\tr12.u64 = __builtin_rotateleft64(l_r3.u64, 1) & 0xFFFFFFFFFFFFFFFE;\n\tr11.u64 = r12.u64;\n',
    'i1217': '\tr12.s64 = l_r3.s32 >> 1;\n\tl_r3.s64 = r12.s64 + l_r4.s64;\n',
}


def without_odds(text):
    """`if (__builtin_expect_with_probability(c, 1, p))` and the plain expects as `if (c)`"""
    while True:
        m = re.search(r'__builtin_expect(?:_with_probability)?\(', text)
        if not m:
            return re.sub(r'\(\(([^()]*)\)\)', r'(\1)', text)
        i, depth, comma = m.end(), 1, None
        while depth:
            depth += {'(': 1, ')': -1}.get(text[i], 0)
            comma = i if depth == 1 and text[i] == ',' and comma is None else comma
            i += 1
        text = text[:m.start()] + text[m.end():comma] + text[i:]

# the shared macros' lines that ideas 1250m and 1251 know (renut_pch.h): one for each row of their tables
MACROS = {
    'i1250m': r'''  if (__builtin_expect((double(fa) == a) & (double(fb) == b) & (double(fc) == c), 1)) return double(__builtin_fmaf(fa, fb, fc));
#define REX_TRUSTED_CALL(x, target, function, site, level) REX_PROMOTED_IS(x, target)
    PPCFunc* const rex_site_f_ = (uint32_t)rex_site_c_ == rex_site_t_ \
''',
    'i1251': r'''#define REX_PF_ARRAY_VIA(ea, a) { const u32 rex_pe_ = (u32)(ea); if (((rex_pe_ ^ (rex_pe_ + (u32)(a))) >> 12) == 0) [[likely]] { f(a); } }
  if ((bits << 1) == 0) [[likely]] return converted;
  if ((uint32_t(v) << 1) == 0) [[likely]] return converted;
#define REX_STORE_UNALIGNED(ea_, v) do { const u32 rex_ue_ = (ea_); if (::banjo::hand::detail::Straight(rex_ue_, 16u)) [[likely]] { f(v); } } while (0)
#define REX_STRAIGHT_LOAD(a, n) (REX_PHYS_HOST_OFFSET(a) == REX_PHYS_HOST_OFFSET((u32)(a) + (n) - 1u))
'''}

V_TAIL = '\tctx.v7 = l_v7;\n\tctx.v10 = l_v10;\n'
F_TAIL = '\tctx.f1 = l_f1;\n\tctx.f2 = l_f2;\n'

PLAIN = re.compile(r'^\t(?:BANJO_HOT_STORE\w*\(|REX_STORE\w*\(|(?:l_|ll_|ctx\.)?(?:r|f|v|fb)\d+\.\w+ = |temp\.\w+ = |ea = |simde_mm_store|REX_STV)[^\n{}]*?;(?=[ \t]*(?://[^\n]*)?\r?$)', re.M)


def hand_overs(text):
    """how often each `ctx.X = l_X;` and `l_X = ctx.X;` stands in a text, comments left out"""
    text = re.sub(r'//[^\n]*', '', text)
    return collections.Counter(['ctx.%s = l_%s;' % (x, x) for x in re.findall(r'\bctx\.(\w+) = l_\1;', text)]
                               + ['l_%s = ctx.%s;' % (x, x) for x in re.findall(r'\bl_(\w+) = ctx\.\1;', text)])


def wrong_rows(text):
    """the indexed vperms without an index row in their control register, and the plain ones with one"""
    kind, n, bad = {}, 0, []
    for i, l in enumerate(text.split('\n'), 1):
        if l.startswith('\t//'):
            continue
        if re.match(r'\w+:', l) or re.search(r'static (?:inline )?void \w+\(.*\{\s*$', l):
            kind = {}
        for m in re.finditer(r'(RexPermIndexed|simde_mm_perm_epi8_|REX_VPERM_LT32)\(', l):
            a = re.findall(r'\(\(simde__m128i\*\)(\w+(?:\.v\d+)?)\.u8\)', l[m.end():])
            if len(a) < 3:
                continue
            n += m[1] == 'RexPermIndexed'
            if a[2] in kind and (kind[a[2]] == 'index') != (m[1] == 'RexPermIndexed'):
                bad.append((i, a[2], l.strip()[:160]))
        m = re.match(r'\s*(?:/\*raw\*/ )?simde_mm_store_si\w*\(\(simde__m128i\*\)(\w+(?:\.v\d+)?)\.\w+, (.*)$', l)
        if m:
            kind[m[1]] = 'index' if m[2].startswith('REX_LVSL_INDEX') else 'other'
        for r in re.findall(r'\b((?:l_|ll_)?v\d+) = ', l):
            kind[r] = 'other'
    return n, bad


class TestLines(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='b9l_')
        sys.setrecursionlimit(10000)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def tree(self, bodies, pch=''):
        gen = self.tmp + '/app/generated'
        os.makedirs(gen + '/hot')
        os.makedirs(self.tmp + '/app/src/cpu/hot')
        with open(gen + '/renut_pch.h', 'w', newline='') as f:
            f.write('#pragma once\n#define REX_BSWAP128(v) (v)\n' + pch)
        for i, b in enumerate(bodies):
            a = '%08X' % (0x82000000 + 256 * i)
            with open(gen + '/hot/n_%s.h' % a, 'w', newline='') as f:
                f.write(HEAD % (a, a) + b + TAIL)
        return step.Tree(self.tmp)

    def rules(self):
        return [(r, m) for r, m, _ in step.chosen()]

    def check(self, tree, rules, minutes=False):
        """runs the rules one after the other; what a rule took away that it should not have, and which rules changed something"""
        text = {p: tree.read(p).decode('utf-8', 'replace') for p in tree.every()}
        mods, lost, busy = {}, [], []
        for rule, module in rules:
            _, _, error, n = step._run_rule(tree, mods, rule, module)
            if error and not minutes:
                continue            # (a small tree without what this rule looks for: codegen_batch9_test.py's business)
            busy += [rule] if n else []
            for p in text:
                now = tree.read(p).decode('utf-8', 'replace')
                if now != text[p]:
                    gone = hand_overs(text[p]) - hand_overs(now)
                    if gone and rule not in HAND_OVERS:
                        lost.append((rule, os.path.basename(p), dict(gone)))
                    text[p] = now
        return text, lost, busy

    def test_a_second_statement_stays(self):
        """each plain statement of the shapes gets the hand-over behind it once"""
        bodies = []
        for shape in (ROW, SUM, WORDS, PERM):
            at = [m.end() for m in PLAIN.finditer(shape)]
            self.assertGreater(len(at), 4)
            bodies += [shape] + [shape[:k] + BEHIND + shape[k:] for k in at]
        text, lost, busy = self.check(self.tree(bodies), [r for r in self.rules() if r[0] not in HAND_OVERS])
        self.assertEqual(lost, [], 'a rule took a second statement on a line with it')
        self.assertGreater(len(busy), 3, 'the shapes are nothing to the rules any more: %s' % busy)

    def test_nothing_behind_a_replaced_line_is_lost(self):
        """ideas 1765, 1802, 1803, 2005b: they still take the plain shapes, and leave what stands behind a statement"""
        for rule, shape, tail in (('i1765', ROUND, F_TAIL), ('i1802', PAIR, V_TAIL), ('i1804', THREE, V_TAIL), ('i2005b', TEXT, '')):
            with self.subTest(rule):
                at = sorted({m.end() for m in PLAIN.finditer(shape)} | {m.end() for m in re.finditer(r'(?:REX_\w+\([\w, ]*\)|compare<int32_t>\([^;]*\));', shape)})
                self.assertGreater(len(at), 3, rule)
                text, lost, busy = self.check(self.tree([shape + tail] + [shape[:k] + BEHIND + shape[k:] + tail for k in at]), [r for r in self.rules() if r[0] == rule])
                self.assertEqual(lost, [], rule)
                self.assertTrue(busy, rule + ' does nothing with its own shape')
                self.assertNotEqual(text[min(text)], (HEAD % (('82000000',) * 2)) + shape + tail + TAIL, rule)
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_class_table_question_leaves_what_stands_behind(self):
        """idea 3508b, with a class table of its own: F at 4, G at 8"""
        at = [m.end() for m in PLAIN.finditer(VIRTUAL)] + [VIRTUAL.index('ctr.u64 = r11.u64;') + 18]
        tree = self.tree([VIRTUAL] + [VIRTUAL[:k] + BEHIND + VIRTUAL[k:] for k in at])
        for p in tree.every():
            t = tree.read(p).decode()
            tree.write(p, t.replace('template <class S>\n', 'template <class S>' + MEMBER, 1).encode())
        old = {p: tree.read(p).decode() for p in tree.every()}
        module = step.load_module('l', tree)
        module.print = lambda *_, **__: None
        module._known_class(tree.root, 'i3508b', {(4, F): TABLE}, lambda t, s: {4: F, 8: G}.get(s))
        new = {p: tree.read(p).decode() for p in tree.every()}
        first = min(old)
        self.assertIn('== 0x%08Xu' % TABLE, new[first], 'the rule does nothing with its own shape')
        for p in old:
            self.assertEqual(dict(hand_overs(old[p]) - hand_overs(new[p])), {}, os.path.basename(p))

    def rn(self, *names):
        have = {r for r, _ in self.rules()}
        if not have & set(names):
            self.skipTest('rn.py is not among the rules')
        return [n for n in names if n in have]

    def test_the_second_set_leaves_what_stands_behind(self):
        """rn.py: every rule takes its plain shape, and none takes a hand-over behind any statement of it"""
        for rule in self.rn(*RN):
            with self.subTest(rule):
                shape = RN[rule]
                at = sorted({m.end() for m in PLAIN.finditer(shape)} | {m.end() for m in re.finditer(r'(?:REX_\w+\([\w., ]*\)|compare(?:<\w+>)?\([^;]*\)|return);', shape)} - {m.end() for m in re.finditer(r'return;', shape)})
                self.assertGreater(len(at), 1, rule)
                text, lost, busy = self.check(self.tree([shape] + [shape[:k] + BEHIND + shape[k:] for k in at]), [r for r in self.rules() if r[0] == rule])
                self.assertEqual(lost, [], rule)
                self.assertNotEqual(text[min(text)], (HEAD % (('82000000',) * 2)) + shape + TAIL, rule + ' does nothing with its own shape')
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_guarded_load_proves_nothing(self):
        """i1205c, a chain of three tests: p + 8 and p are only read where p is not 0, so p + 4 behind them keeps its guard too; read in front of the chain, the two do prove it"""
        test = IF % ('uint32_t', '%s', '%d') + '\tif (cr6.eq) goto loc_82000050;\n\ts.Hit(%d);\n'
        two = '\tr31.u64 = REX_LOAD_D_U32(l_r3.u32, 8);\n\tr12.u64 = REX_LOAD_D_U32(l_r3.u32, 0);\n'
        chain = test % ('l_r3.u32', 0, 2) + '%s' + test % ('r12.u32', 7, 3) + '\tr30.u64 = REX_LOAD_D_U32(l_r3.u32, 4);\n' + test % ('r30.u32', 9, 4) + \
            '\tr11.s64 = 1;\nloc_82000050:\n\ts.Hit(5);\n\tr12.s64 = 1;\n\tr30.s64 = 1;\n\tr31.s64 = 1;\n'
        rules = [r for r in self.rules() if r[0] == 'i1205c']
        if not rules: self.skipTest('i1205c is not among the rules')
        for body, guards in ((chain % two, 3), (two + chain % '', 0)):
            with self.subTest(guards=guards):
                text, lost, busy = self.check(self.tree([body]), rules)
                t = text[min(text)]
                self.assertIn(' | (cr6.eq);', t, 'no chain')
                self.assertEqual(t.count('? l_r1.u32 : '), guards)
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_quiet_store_brings_its_macros(self):
        """i2306: `if (REX_SILENT_D_U8(..)) store` in a game without a silent_stores.txt, whose header has no such macros: the rule adds them, once, and only where it writes such a line"""
        import silent_stores
        rules = [r for r in self.rules() if r[0] == 'i2306']
        if not rules: self.skipTest('i2306 is not among the rules')
        turn = '\tr12.s64 = 8;\nloc_82000010:\n\ts.Hit(2);\n\tBANJO_HOT_STORE_D_U8_C(%s.u32, 8, r31.u8);\n\tif (s.Stopped()) return;\n\tr12.s64 = r12.s64 + -1;\n' + IF % ('int32_t', 'r12.s32', '0') + '\tif (!cr6.eq) goto loc_82000010;\n'
        for body, pch, took, more in ((turn % 'r30', '', 1, 1), (turn % 'r30', silent_stores.MACROS, 1, 0), (turn % 'r12', '', 0, 0)):
            with self.subTest(took=took, more=more):
                tree = self.tree([body], pch); h = self.tmp + '/app/generated/renut_pch.h'; old = tree.read(h).decode()
                text, lost, busy = self.check(tree, rules, minutes=True); new = tree.read(h).decode()
                self.assertEqual(text[min(text)].count('if (REX_SILENT_D_U8(r30.u32, 8, r31.u8)) BANJO_HOT_STORE_D_U8_C('), took)
                self.assertEqual(new, old + silent_stores.MACROS * more)
                self.assertEqual(new.count('#define REX_SILENT_D_U8('), 2 * took)       # (the Switch's form and the PC's)
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_guarded_word_below_the_stack_pointer(self):
        """i1205c, i1206: `test ? r1 : address` with the address a word below the stack pointer, or far above: the sum is one of two numbers (REX_R1(..), a type of its own, has no `-`)"""
        one = IF % ('uint32_t', 'l_r3.u32', '0') + '\tif (cr6.eq) goto loc_82000050;\n\ts.Hit(2);\n\tr11.u64 = REX_LOAD_D_U16(REX_R1(l_r1.u32), %d);\n' + IF % ('uint32_t', 'r11.u32', '7')
        shapes = {'i1205c': one + '\tif (cr6.eq) goto loc_82000050;\n\tr11.s64 = 1;\nloc_82000050:\n\ts.Hit(5);\n\tr11.s64 = 1;\n',
                  'i1206': one + '\tif (cr6.eq) goto loc_82000060;\nloc_82000050:\n\ts.Hit(3);\n\tr12.s64 = 1;\nloc_82000060:\n\ts.Hit(4);\n\tr11.s64 = 2;\n'}
        have = {r[0] for r in self.rules()}
        for rule in [r for r in shapes if r in have]:
            for off, want in ((-224, 'l_r1.u32 : l_r1.u32 - 224)'), (8192, 'l_r1.u32 : l_r1.u32 + 8192)'), (80, 'REX_LOAD_D_U16(REX_R1(l_r1.u32), 80)')):
                with self.subTest(rule, off=off):
                    text, lost, busy = self.check(self.tree([shapes[rule] % off]), [r for r in self.rules() if r[0] == rule])
                    t = text[min(text)]
                    self.assertEqual(lost, [], rule)
                    self.assertIn(want, t)
                    self.assertNotRegex(t, r'REX_R1P?\(l_r1\.u32\) [-+]')
                shutil.rmtree(self.tmp, ignore_errors=True)

    def test_an_address_in_the_image_needs_no_guard(self):
        """i1206 (idea 1261): a load whose address the block knows and that lies in the image goes without `test ? r1 : address`; one outside keeps it, and the text comes back whole"""
        two = IF % ('uint32_t', 'l_r3.u32', '0') + '\tif (cr6.eq) goto loc_82000050;\n\ts.Hit(2);\n\tr11.s64 = -2095841280;\n\tr11.u64 = REX_LOAD_D_U32(r11.u32, -25344);\n' + IF % ('uint32_t', 'r11.u32', '7')
        shapes = {'i1206': two + '\tif (cr6.eq) goto loc_82000060;\nloc_82000050:\n\ts.Hit(3);\n\tr12.s64 = 1;\nloc_82000060:\n\ts.Hit(4);\n\tr11.s64 = 2;\n'}
        for rule in self.rn(*shapes):
            for size, guards in (('0x11F0000ull', 0), ('0x10000ull', 1)):
                with self.subTest(rule, size=size):
                    tree = self.tree([shapes[rule]], '#define REX_IMAGE_BASE 0x82000000ull\n#define REX_IMAGE_SIZE %s\n' % size)
                    text, lost, busy = self.check(tree, [r for r in self.rules() if r[0] == rule])
                    t = text[min(text)]
                    self.assertEqual(lost, [], rule)
                    self.assertEqual(t.count('if (cr6.eq) goto loc_82000050;'), 0, 'the two tests are not one')
                    self.assertEqual(t.count('? l_r1.u32 : '), guards)
                    self.assertEqual(t.count('REX_LOAD_D_U32(r11.u32, -25344)'), 1 - guards)
                    self.assertNotIn('rex_kl_', t)
                shutil.rmtree(self.tmp, ignore_errors=True)

    def test_odds_are_all_that_the_hints_write(self):
        """rn.py's i1250m, i1251 and i1141p: with the odds taken out the text is the one before"""
        for rule in self.rn('i1250m', 'i1251', 'i1141p'):
            with self.subTest(rule):
                self.only_odds([rule])
            shutil.rmtree(self.tmp, ignore_errors=True)

    def only_odds(self, rule):
        bodies = [''.join(RN[r] for r in ('i1100', 'i1151')).replace('82000050', '82000070', 2), RN['i1101'], RN['i1206'], RN['i1203'], ROW, WORDS,
                  IF % ('uint32_t', 'l_r3.u32', 'l_r4.u32') + '\tif (cr6.eq) goto loc_82000050;\n\ts.Hit(2);\n\tr11.s64 = 1;\n\tif (cr6.lt) goto loc_82000050;\n\tr11.s64 = 2;\n\tif (cr6.gt) return;\nloc_82000050:\n\ts.Hit(3);\n',
                  '\tbool mlk_0;\n\tmlk_0 = ::banjo::hand::detail::Straight(uint32_t(l_r3.u32 + l_r4.u32), 16u);\n\tif (mlk_0) [[likely]] r11.s64 = 1;\n',
                  '\tctr.u64 = r11.u64;\n\tif (REX_PROMOTED_IS(ctr.u32, 0x82000100u)) [[likely]] { ctx.r3 = l_r3; sub_82000100(ctx, base); } else { REX_CALL_INDIRECT_FUNC_AT_COLD(0x82000000, 0, ctr.u32); }\n'
                  '\tif ((!t3_0) & REX_PROMOTED_IS(ctr.u32, 0x82000100u)) [[likely]] { ctx.r3 = l_r3; sub_82000100(ctx, base); } else if (t3_0) { goto loc_82000020; } else { REX_CALL_INDIRECT_FUNC_AT_COLD(0x82000000, 4, ctr.u32); }\n']
        lines = MACROS.get(rule[0], '')
        tree = self.tree(bodies, lines)
        pch = self.tmp.replace('\\', '/') + '/app/generated/renut_pch.h'
        old = {p: tree.read(p).decode() for p in tree.every() + [pch]}
        text, lost, busy = self.check(tree, [r for r in self.rules() if r[0] in rule])
        text[pch] = tree.read(pch).decode()
        self.assertTrue(lines or busy, 'the hint knows its line no more')
        self.assertEqual([l for l, k in zip(lines.split('\n'), text[pch].split('\n')[2:]) if l and l == k], [], 'a row of the table does not know its line')
        self.assertEqual(lost, [])
        for p in old:
            self.assertEqual(without_odds(text[p]), without_odds(old[p]), os.path.basename(p))

    def test_the_four_stores_of_27_december(self):
        """idea 1811 still takes the plain row of four; with a hand-over behind the last store that stays"""
        text, lost, busy = self.check(self.tree([ROW, ROW[:ROW.rindex(';\n\tif')] + ';' + BEHIND + ROW[ROW.rindex(';\n\tif') + 1:]]), [r for r in self.rules() if r[0] in ('i1810', 'i1811')])
        self.assertEqual(lost, [])
        a, b = (text[p] for p in sorted(text))
        self.assertEqual((a.count(BEHIND.strip()), b.count(BEHIND.strip())), (2, 3))
        self.assertTrue(busy, 'neither rule took the plain row')
        self.assertLess(a.count('BANJO_HOT_STORE_D_U32'), 4)

    def test_an_indexed_vperm_has_an_index_row(self):
        both = PERM.replace('REX_VPERM_LT32', 'rex::ppc::simde_mm_perm_epi8_')
        text, _, busy = self.check(self.tree([PERM + PERM_TAIL, both + PERM_TAIL]), [r for r in self.rules() if r[0] == 'i1753'])
        self.assertTrue(busy)
        for p, t in text.items():
            n, bad = wrong_rows(t)
            self.assertEqual(bad, [], os.path.basename(p))
            self.assertEqual(n, 2, 'both vperms can be indexed, each with its own row')

    def test_the_checks_find_the_faults(self):
        t = '\tBANJO_HOT_STORE_D_U32(l_r1.u32, 188, temp.u32);' + BEHIND + '\n'
        self.assertEqual(dict(hand_overs(t) - hand_overs('\t;\n')), {BEHIND.strip(): 1})
        self.assertEqual(dict(hand_overs(t) - hand_overs('\t;  //' + BEHIND + '\n')), {BEHIND.strip(): 1})
        old = PERM.replace(vperm('l_v7', 'v31', 'v30', 'l_v1'), vperm('l_v7', 'v31', 'v30', 'l_v1', 'RexPermIndexed'))
        self.assertEqual([b[1] for b in wrong_rows(old)[1]], ['l_v1'])

    @unittest.skipUnless(os.environ.get('RENUT_B9_TREE'), 'RENUT_B9_TREE is not set')
    def test_a_whole_tree(self):
        src = os.environ['RENUT_B9_TREE']
        # (all of it, with the file times: ideas 601, 602 and 3508 look at the plain code, the image's list of functions and out/reg_liveness.json, and do nothing without)
        shutil.copytree(src + '/app', self.tmp + '/app')
        os.makedirs(self.tmp + '/out')
        shutil.copy2(src + '/out/reg_liveness.json', self.tmp + '/out/reg_liveness.json')
        text, lost, _ = self.check(step.Tree(self.tmp), self.rules(), minutes=True)
        self.assertEqual(lost, [])
        bad = [(os.path.basename(p), b) for p, t in text.items() for b in wrong_rows(t)[1]]
        self.assertEqual(bad, [])

    def after(self, rule, body):
        """the text one rule makes of one body"""
        rules = [r for r in self.rules() if r[0] == rule]
        if not rules: self.skipTest(rule + ' is not among the rules')
        try:
            text, lost, busy = self.check(self.tree([body]), rules)
            return text[min(text)]
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_lent_field_is_the_field(self):
        """i1273: a name that is the context's own field at every call is written as the field, a declaration of one goes, and a name that is a local once stays"""
        sig = '[[gnu::always_inline]] static inline void f_sub_82000200(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s, PPCVRegister& l_v0, PPCRegister& l_r3, PPCRegister& l_r5) {\n'
        call = '\t{ f_sub_82000200(ctx, base, s, %s, l_r3, %s); if (s.Stopped()) return; }\n'
        back = '\t{ ctx.r5 = l_r5; ctx.r3 = l_r3; sub_82000300(ctx, base); l_v0 = ctx.v0; l_r3 = ctx.r3; l_r5 = ctx.r5; }\n\tif (cr6.eq) l_r5 = ctx.r5;\n\tll_r5.u64 = l_r5.u64 + REX_LOAD_U32(l_r5.u32);\n'
        own = '\tPPCRegister& l_r5 = ctx.r5;\n\tl_r5.u64 = 1;\n'
        for name, body, want in (
                ('lent', call % ('ctx.v0', 'ctx.r5') + '\treturn;\n}\n' + sig + back, {'l_v0 = ': 0, 'l_r5': 1, 'ctx.r5 = ctx.r5;': 1, 'll_r5.u64 = ctx.r5.u64 + REX_LOAD_U32(ctx.r5.u32);': 1, 'l_r3 = ctx.r3;': 3}),
                ('a reference of its own', own + call % ('l_v1', 'l_r5') + '\treturn;\n}\n' + sig + back, {'PPCRegister& l_r5 = ': 0, '\tctx.r5.u64 = 1;': 1, 'l_v0 = ctx.v0;': 1, 'l_v1, l_r3, ctx.r5)': 1}),
                ('a local once', call % ('ctx.v0', 'ctx.r5') + call % ('ctx.v0', 'l_r4') + '\treturn;\n}\n' + sig + back, {'l_v0 = ': 0, 'l_r5 = ctx.r5;': 2, 'ctx.r5 = l_r5;': 1, 'l_r5.u64 + REX_LOAD_U32(l_r5.u32)': 1})):
            with self.subTest(name):
                t = self.after('i1273', body)
                self.assertEqual({k: t.count(k) if k != 'l_r5' else len(re.findall(r'(?<!\w)l_r5(?!\w)', t)) for k in want}, want)


if __name__ == '__main__':
    unittest.main(verbosity=2)
