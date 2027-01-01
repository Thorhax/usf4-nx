"""codegen_batch9_stack_test.py: ideas 5502 to 5508, 5511b, 5513, 5519, 5529 to 5531, 5536c, 5542, 5543, 5545 and 5546 (tools/batch9/cc.py, the guest's stack frame) on small functions.

    python tools/tests/codegen_batch9_stack_test.py            (some seconds)

1. Each rule takes its own shape.
2. A second statement on a line stays: each shape gets ` ctx.r1 = l_r1;` behind every plain statement in turn, and no hand-over may be gone.
3. Where a rule may not act it changes nothing: a load through a pointer, a call, a read or a narrower store between the two (5502, 5503, 5508), a lane nobody stored (5506b), a value the next turn reads (5505).
4. 5503's expressions give the bytes a big-endian memory would give.
5. 5507b hands a field over in front of a call only if no function of the callee's whole call tree names it. Its first form (5507, 27 December 2026) took `the copy does not load the register back` for that proof; the callee may write a register that
   the copy only hands back. Here: a quiet callee, one that writes the field, one that reads it, one whose callee writes it, one with a call through a pointer, one that is not in the program.
6. 5511 takes the word a member stored through a pointer into its caller's frame. Not where a store through an unknown pointer or to a low address, a real call or a second pointer of the member may have written over it; a store that stands
   in a comment (3814c leaves such lines) is none; a register that is a reference to the context's own is given up at a call.
7. 5513 leaves out a member's store into its caller's frame only at a call behind which every way writes the whole word over before anything may read it: not when a part stays, a load (of the word, or through an unknown register), a call or
   a way out comes first; not when the member itself may read it behind the store. The value still goes on by the register.
8. 5519 puts 1173's empty asm round a loaded word that is asked as 32 bits and as the whole register anywhere on its way: behind a label, through a copy, a sum, a member's parameter. The asm is all it adds: with it
   taken off the text is the old one. Not where one width asks, where the word is stored on or tested for equality (GCC then leaves the bytes as they lay), or where another value comes between.
9. 5529 does the same where the word is a number in the block that loads it and again in a later one, whatever else is asked of it. Each leaves what it is not made for.
10. A bare scope `{ .. }` with a label in it is followed like any other text, and nothing is written into it (tools/reset_guard.py knows its loops by their text).
11. 5530 writes only accesses below a register other than r1 another way, and the header gets the macro once.
12. 5531 gives a vector register that lives in the context a local in a member that calls nothing: every return of the running form writes it back, and with the locals named as the parameters the old text is
    left. Not where the member names the context's vectors, calls something, reads the register once only, or where the register is the copy's own.
13. 5536c copies a run of words in blocks behind one test of the two places: which runs it takes and which not; the old and the new text, compiled by the PC's clang++, leave the same memory, registers and marks at every
    distance of the two places, also in a build that quiets signalling NaNs; three broken forms of its helpers are found.
14. 5542 takes an exact lfs only where every reader rounds to a single first, over a copy and its members: not when a compare, a 64-bit store, a double sum, a hand-over, a call of a form it does not know, a loop's
    next turn, a member or a caller behind the return can tell a denormal from a zero, nor when the register is (or may be, through a member's parameter) the context's own and something is called.
15. 5543 asks the least single only where the vector is put together from singles directly in front and the other side holds zero wherever it is read.
16. 5545 takes a word this function stored in its frame from a local behind a line clear: made-up functions with loops, ways that skip a store, narrower stores and part stores of vectors are run in both forms by the PC's clang++ with the
    cleared line in, beside and one page off the frame; without the look, or with one that is too short, they differ. Not over a call, a store through a pointer, r1 set again or a way that does not store the word.
17. 5546 takes a lane over blocks only where every way brings the same stored vector, still in its register.
18. One process and four give the same files.
RENUT_B9_RULES=<folder>: other rules than tools/batch9.
"""
import collections
import glob
import os
import random
import re
import shutil
import struct
import subprocess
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

BEHIND = ' ctx.r1 = l_r1;'
HEAD = ('#pragma once\nnamespace banjo::hot::n_%s {\ntemplate <class S>\n'
        '[[gnu::always_inline]] static inline void f_sub_%s(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s) {\n'
        '\tREX_CARD_RUN_DECL\n\tPPCRegister l_r1 = ctx.r1; REX_STACK_RANGE(l_r1);\n\tPPCRegister l_r3 = ctx.r3;\n\tPPCRegister l_r4 = ctx.r4;\n\tPPCRegister l_r9 = ctx.r9;\n'
        '\tPPCRegister l_f1 = ctx.f1;\n\tPPCRegister l_f2 = ctx.f2;\n\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n\tPPCRegister r11{};\n\tPPCRegister r12{};\n\tPPCRegister r30{};\n'
        '\tPPCRegister f0{};\n\tPPCRegister f13{};\n\tPPCVRegister l_v0{};\n\tuint32_t ea{};\n\ts.Hit(0);\n')
TAIL = '\t{ ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); return; }\n}\n}\n'
STOP = '\tif (s.Stopped()) return;\n'
ST = '\tBANJO_HOT_STORE_D_%s(%s, %d, %s);\n' + STOP


def frame(kind, d, v, form=0):
    return ST % (kind, ('REX_R1(l_r1.u32)', 'REX_RQ(l_r1)')[form], d, v)


def frames(d, form=0):
    return '%s, %d' % (('REX_R1(l_r1.u32)', 'REX_RQ(l_r1)')[form], d)


CALL = '\t{ if (s.Open()) return; ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); sub_%08X(ctx, base);%s }\n'
POINTER = ST % ('U32', 'l_r4.u32', 0, 'r30.u32')
USE = ST % ('U32', 'l_r4.u32', 8, 'r12.u32')
USE11 = ST % ('U32', 'l_r4.u32', 8, 'r11.u32')

OVER = lambda between='', kind='U32', form=0: ('\tr11.u64 = REX_LOAD_D_U32(l_r3.u32, 0);\n' + frame('U32', 80, 'r11.u32', form) + '\tr12.u64 = r11.u32 & 0x7FFFFFFF;\n' + between
                                               + frame(kind, 80, 'r12.u%s' % kind[1:], form) + USE)
BYTES = lambda between='', form=0: ('\tr11.u64 = REX_LOAD_D_U64(l_r3.u32, 0);\n' + frame('U64', 80, 'r11.u64', form) + between + '\tr12.u64 = REX_LOAD_D_U32(%s);\n' % frames(84, form)
                                    + '\tr30.u64 = REX_LOAD_D_U16(%s);\n' % frames(82, form) + '\tl_r9.u64 = REX_LOAD_D_U8(%s);\n' % frames(80, form) + USE + ST % ('U32', 'l_r4.u32', 12, 'r30.u32') + ST % ('U32', 'l_r4.u32', 16, 'l_r9.u32'))
PART = lambda between='': (frame('F64BE', -16, 'l_f1.f64') + '\tr11.u64 = REX_LOAD_D_U32(l_r3.u32, 0);\n' + frame('U16', -16, 'r11.u16') + between + '\tf0.u64 = REX_LOAD_D_U64(%s);\n' % frames(-16)
                           + '\tl_f1.f64 = f0.f64;\n\tctx.f1 = l_f1;\n')
WORDS = lambda between='': (frame('U32', -16, 'r11.u32') + frame('U32', -12, 'r12.u32') + between + '\tl_f1.u64 = REX_LOAD_D_U64(%s);\n\tctx.f1 = l_f1;\n' % frames(-16))
SINGLES = lambda last=-200, between='': (frame('F32BE', -208, 'l_f1.f64') + '\tf0.f64 = l_f2.f64;\n' + frame('F32BE', -204, 'f0.f64') + '\tf13.f64 = l_f1.f64;\n' + frame('F32ANY', last, 'f13.f64') + between
    + '\tsimde_mm_store_si128((simde__m128i*)l_v0.u8, REX_BSWAP32X4(simde_mm_load_si128((simde__m128i*)REX_STACK_VEC(REX_R1(l_r1.u32), -208, ea))));\n'
    + '\tsimde_mm_store_si128((simde__m128i*)l_v0.u32, simde_mm_shuffle_epi32(simde_mm_load_si128((simde__m128i*)l_v0.u32), 0x24));\n\tctx.v0 = l_v0;\n')
LOOP = lambda reads='': ('\tr12.s64 = 0;\nloc_82000080:\n\ts.Hit(1);\n\tREX_LOOP_BARRIER_W();\n' + reads + '\tl_r4.s64 = 48;\n\tr11.u64 = REX_LOAD_D_U32(l_r3.u32, 4);\n\tr12.s64 = r12.s64 + 1;\n'
                         '\tcr6.compare<uint32_t>(r12.u32, r11.u32, xer);\n\tif (cr6.lt) goto loc_82000080;\n\ts.Hit(2);\n' + ST % ('U32', 'l_r3.u32', 8, 'l_r4.u32'))
RUN = (''.join('\tconst float32x4_t rex_p%d = vmulq_f32(rex_x%d, rex_y);\n' % (i, i % 3) for i in range(12))
       + ''.join('\tif (s.Note((u32)(l_r4.u32) + (u32)(%d), 16)) REX_SP_STORE(REX_ADDR_D(l_r4.u32, %d), rex_p%d);\n' % (16 * i, 16 * i, i) for i in range(12)))
SHAPE = {'i5502': (OVER(), OVER(form=1)), 'i5503': (BYTES(), BYTES(form=1)), 'i5504': (RUN,), 'i5505': (LOOP(),), 'i5506b': (SINGLES(),), 'i5508': (PART(), WORDS())}
# the same shapes with something between that forbids it
NOT = {'i5502': [OVER('\tr30.u64 = REX_LOAD_D_U32(l_r4.u32, 0);\n'), OVER(CALL % (0x82009000, '')), OVER('\tr30.u64 = REX_LOAD_D_U32(%s);\n' % frames(80)), OVER('\tr30.u64 = REX_LOAD_D_U8(%s);\n' % frames(83)), OVER(kind='U16'),
                 OVER('\tif (cr6.eq) goto loc_820000F0;\n') + '\tr11.s64 = 1;\nloc_820000F0:\n\ts.Hit(3);\n'],
       'i5503': [BYTES('\tr11.s64 = 5;\n'), BYTES(POINTER), BYTES(CALL % (0x82009000, '')), BYTES('loc_820000F0:\n') + '\tif (cr6.eq) goto loc_820000F0;\n'],
       'i5505': [LOOP('\tr30.u64 = l_r4.u64;\n')],
       'i5506b': [SINGLES(-196), SINGLES(between=POINTER), SINGLES(between=frame('U8', -207, 'r11.u8')), SINGLES(between=CALL % (0x82009000, ''))],
       'i5508': [PART(POINTER), PART(CALL % (0x82009000, '')), PART('loc_820000F0:\n') + '\tif (cr6.eq) goto loc_820000F0;\n', WORDS(POINTER)]}


def hand_overs(text):
    """how often each `ctx.X = l_X;` and `l_X = ctx.X;` stands in a text, comments left out"""
    text = re.sub(r'//[^\n]*', '', text)
    return collections.Counter(['ctx.%s = l_%s;' % (x, x) for x in re.findall(r'\bctx\.(\w+) = l_\1;', text)] + ['l_%s = ctx.%s;' % (x, x) for x in re.findall(r'\bl_(\w+) = ctx\.\1;', text)])


def code(text):
    return [l for l in (re.sub(r'\s*//.*', '', x).rstrip() for x in text.split('\n')) if l.strip() not in ('', ';')]


# 5511: a member that stores through the pointer(s) it is given, and its caller
MEMBER = ('template <class S>\n[[gnu::always_inline]] static inline void f_sub_82009000(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s, PPCRegister& l_r3, PPCRegister& l_r4, PPCRegister& l_r9) {\n'
          '\tPPCRegister r11{};\n\ts.Hit(9);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r9), 0);\n%s\treturn;\n}\n\n')
STORE64 = '\tBANJO_HOT_STORE_D_U64(REX_RQ(l_r3), 0, r11.u64);\n' + STOP
CALLER = lambda between='', r4='l_r4.s64 = l_r1.s64 + 96;', r3='l_r3.s64 = l_r1.s64 + 80;': ('\t%s\n\t%s\n\t{ f_sub_82009000(ctx, base, s, l_r3, l_r4, l_r9); if (s.Stopped()) return; }\n%s\tr11.u64 = REX_LOAD_D_U64(REX_RQ(l_r1), 80);\n' % (r3, r4, between)) + USE11
CALLED = '{ f_sub_82009000(ctx, base, s, l_r3, l_r4, l_r9); if (s.Stopped()) return; }'
TAKEN = {
    'the call in two braces': (STORE64, CALLER().replace(CALLED, '{ { PPCRegister t_r9 = ctx.r9; f_sub_82009000(ctx, base, s, l_r3, l_r4, t_r9); ctx.r9 = t_r9; } if (s.Stopped()) return; }')),
    'plain': (STORE64, CALLER()),
    'the image between': (STORE64, CALLER('\tr30.s64 = -2095644672;\n\tBANJO_HOT_STORE_D_U32(REX_RQ(r30), 16, r30.u32);\n')),
    'the second pointer is another slot': (STORE64 + '\tBANJO_HOT_STORE_D_U64(REX_RQ(l_r4), 0, r11.u64);\n', CALLER()),
    'another word of the frame between': (STORE64, CALLER('\tBANJO_HOT_STORE_D_U32(REX_RQ(l_r1), 88, r30.u32);\n')),
}
LEFT = {
    'the pointer is set again on the call\'s own line': (STORE64, CALLER('\tBANJO_HOT_STORE_D_U64(REX_RQ(l_r3), 0, r12.u64);\n').replace(CALLED, '{ f_sub_82009000(ctx, base, s, l_r3, l_r4, l_r9); l_r3 = ctx.r3; if (s.Stopped()) return; }')),
    'an unknown pointer between': (STORE64, CALLER('\tBANJO_HOT_STORE_D_U32(REX_RQ(r30), 16, r30.u32);\n')),
    'a low address between': (STORE64, CALLER('\tr30.s64 = 4096;\n\tBANJO_HOT_STORE_D_U32(REX_RQ(r30), 16, r30.u32);\n')),
    'half of the word between': (STORE64, CALLER('\tBANJO_HOT_STORE_D_U32(REX_RQ(l_r1), 84, r30.u32);\n')),
    'a call between': (STORE64, CALLER(CALL % (0x82007000, ''))),
    'the second pointer is unknown': (STORE64 + '\tBANJO_HOT_STORE_D_U64(REX_RQ(l_r4), 0, r11.u64);\n', CALLER(r4='l_r4.u64 = r30.u64;')),
    'the second pointer is the slot': (STORE64 + '\tr11.s64 = 1;\n\tBANJO_HOT_STORE_D_U32(REX_RQ(l_r4), 4, r11.u32);\n', CALLER(r4='l_r4.s64 = l_r1.s64 + 80;')),
    'another slot': (STORE64, CALLER(r3='l_r3.s64 = l_r1.s64 + 112;')),
    'only on one way': ('\tif (r11.s32 == 0) goto loc_82009040;\n' + STORE64 + 'loc_82009040:\n\ts.Hit(10);\n', CALLER()),
    'the store is a comment': ('\t// (idea 3814c, written over: BANJO_HOT_STORE_D_U64(REX_RQ(l_r3), 0, r11.u64);)\n', CALLER('\t// (idea 3814c, written over: BANJO_HOT_STORE_D_U64(REX_RQ(l_r1), 80, r30.u64);)\n')),
}

CALL13 = lambda: CALLER().replace(USE11, '\tf0.u64 = r11.u64;\n')
OVER13 = '\tBANJO_HOT_STORE_D_U64(REX_RQ(l_r1), 80, r30.u64);\n'      # the caller writes the whole word over
GONE = {'at once': CALL13() + OVER13, 'behind the image\'s words': CALL13() + '\tr30.s64 = -2095644672;\n\tr30.u64 = REX_LOAD_D_U64(REX_RQ(r30), 16);\n' + OVER13}
STAYS = {
    'nobody writes it over': (STORE64, CALL13()),
    'a store elsewhere first (it may tell another thread to look)': (STORE64, CALL13() + '\tBANJO_HOT_STORE_D_U32(REX_RQ(l_r4), 8, r11.u32);\n' + OVER13),
    'the member stores elsewhere behind it': (STORE64 + '\tBANJO_HOT_STORE_D_U64(REX_RQ(l_r4), 0, r11.u64);\n', CALL13().replace('l_r4.s64 = l_r1.s64 + 96;', 'l_r4.u64 = r30.u64;') + OVER13),
    'half of it is written over': (STORE64, CALL13() + '\tBANJO_HOT_STORE_D_U32(REX_RQ(l_r1), 80, r30.u32);\n'),
    'an unknown load first': (STORE64, CALL13() + '\tr30.u64 = REX_LOAD_D_U32(REX_RQ(r30), 0);\n' + OVER13),
    'a load of its half first': (STORE64, CALL13() + '\tctx.r8.u64 = REX_LOAD_D_U8(REX_RQ(l_r1), 83);\n\tf0.u64 = ctx.r8.u64;\n' + OVER13),
    'a call first': (STORE64, CALL13() + CALL % (0x82007000, '') + OVER13),
    'only on one way': (STORE64, CALL13() + '\tif (r11.s32 == 0) goto loc_82009080;\n' + OVER13 + 'loc_82009080:\n\ts.Hit(11);\n'),
    'the member reads through an unknown register behind it': (STORE64 + '\tl_r9.u64 = REX_LOAD_D_U32(REX_RQ(r11), 0);\n', CALL13() + OVER13),
    'the member reads it back': (STORE64 + '\tl_r9.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 4);\n', CALL13() + OVER13),
}

PROGRAM = '''DEFINE_REX_FUNC(sub_82001000) {
	// lwz r11,0(r3)  (names ctx.r9 in a comment only)
	r11.u64 = REX_LOAD_D_U32(ctx.r3.u32, 0);
	ctx.r3.u64 = r11.u64;
}
DEFINE_REX_FUNC(sub_82002000) {
	ctx.r9.u64 = ctx.r3.u64;
}
DEFINE_REX_FUNC(sub_82003000) {
	ctx.r3.u64 = ctx.r9.u64;
}
DEFINE_REX_FUNC(sub_82004000) {
	sub_82001000(ctx, base);
	sub_82002000(ctx, base);
}
DEFINE_REX_FUNC(sub_82005000) {
	REX_CALL_INDIRECT_FUNC_AT(0x82005000, 0, ctr.u32);
}
DEFINE_REX_FUNC(sub_82006000) {
	sub_82001000(ctx, base);
}
'''


# 5519: a loaded word on its way
WORD = lambda uses, load='REX_LOAD_D_U32(REX_RQ(l_r3), 0)': '\tr11.u64 = %s;\n%s' % (load, uses)
BASE = '\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 8);\n' + USE                                             # the whole register
LESS = '\tcr6.compare<uint32_t>(r11.u32, l_r9.u32, xer);\n\tif (cr6.lt) goto loc_820090C0;\n' + POINTER + 'loc_820090C0:\n\ts.Hit(14);\n'     # its low word as a number
SAME = LESS.replace('cr6.lt', 'cr6.eq')                                                                    # .. for equality only
JOIN = '\tif (l_r9.s32 == 0) goto loc_820090B0;\n\ts.Hit(15);\nloc_820090B0:\n\ts.Hit(16);\n'
BOTH = {'at once': WORD(BASE + LESS), 'the other way round': WORD(LESS + BASE), 'behind a label': WORD(BASE + JOIN + LESS), 'through a copy': WORD('\tr29.u64 = r11.u64;\n' + LESS + BASE.replace('r11', 'r29')),
        'a sum is a base and a number': WORD('\tr30.s64 = r11.s64 + 4;\n' + BASE.replace('r11', 'r30') + LESS.replace('r11', 'r30'))}
ONE = {'a base only': WORD(BASE), 'a number only': WORD(LESS), 'stored on as a word': WORD(BASE + LESS + ST % ('U32', 'l_r4.u32', 12, 'r11.u32')), 'for equality only': WORD(BASE + SAME),
       'another value comes between': WORD(BASE + '\tr11.s64 = 5;\n' + LESS), 'a halfword': WORD(BASE + LESS, 'REX_LOAD_D_U16(REX_RQ(l_r3), 0)')}
HELD20 = 'REX_VALUE_LOAD(REX_LOAD_D_U32(REX_RQ(l_r3), 0))'

STORED = ST % ('U32', 'l_r4.u32', 12, 'r11.u32')
# (rule, uses of the word): taken?
SIGN = '\tcr6.compare<int32_t>(r11.s32, 0, xer);\n\tif (cr6.gt) goto loc_820090E0;\n' + POINTER + 'loc_820090E0:\n\ts.Hit(17);\n'
KIN = {('i5529', 'a number here and later'): (LESS + JOIN + LESS.replace('90C0', '90D0'), True), ('i5529', 'greater than nothing, a number later'): (SIGN + JOIN + LESS, True), ('i5529', 'a number here only'): (LESS, False),
       ('i5529', 'a number later only'): (JOIN + LESS, False), ('i5529', 'here and later, stored on'): (LESS + JOIN + LESS.replace('90C0', '90D0') + STORED, True),
       ('i5529', 'another value later'): (LESS + JOIN + '\tr11.s64 = 5;\n' + LESS.replace('90C0', '90D0'), False)}

EPOCHS = '#define REX_R1(x) (x)\ntemplate <class T> inline constexpr bool rex_is_r1_v = 0;\n#if 1\ntemplate <int K> inline constexpr bool rex_is_r1e_v<RexR1E<K>> = true;\n#else\n#define REX_R1E(x, k) REX_R1(x)\n#endif\n'
PLAIN = '#define REX_R1(x) (x)\n#if 1\ntemplate <class T> inline constexpr bool rex_is_r1_v = 0;\n#define REX_STORE_D_U64(r, d, y) (*(u64*)(r) = (y))\n#endif\n'


def bare(t):
    '''the text without 1173's asm'''
    return re.sub(r'\bREX_VALUE_LOAD\((REX_LOAD_(?:D_)?U32\((?:[^()]|\([^()]*\))*\))\)', r'\1', t)

# 5536: made-up runs of copied fields; the PC's compiler runs the old and the new text on the same memory with the two places at every distance (also one page
# up and down: a mirror of the same physical page). Memory, registers and the marked pages must agree
SHIM36 = r'''
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <type_traits>
#include <vector>
#include <cstdlib>
using u8=uint8_t; using u16=uint16_t; using u32=uint32_t; using u64=uint64_t;
struct PPCRegister { union { uint64_t u64; int64_t s64; uint32_t u32; uint16_t u16; uint8_t u8; double f64; }; };
static uint8_t* base; static std::vector<u32> marks;
struct Z { u32 v; operator u32() const { return v; } };
#define REX_RQ(r) (Z{(r).u32})
#define REX_RQZ(r) (Z{(r).u32})
#define REX_RQE(r, k) (Z{(r).u32})
#define REX_RQN(r, k) (Z{(r).u32})
#define REX_ADDR_D(r, d) (base + (u32)((u32)(r) + (u32)(int32_t)(d)))
template <class T> static T ld(const uint8_t* p) { T v; memcpy(&v, p, sizeof v); return v; }
#define REX_LOAD_D_U8(r, d) (*(volatile u8*)REX_ADDR_D(r, d))
#define REX_LOAD_D_U16(r, d) __builtin_bswap16(ld<u16>(REX_ADDR_D(r, d)))
#define REX_LOAD_D_U32(r, d) __builtin_bswap32(ld<u32>(REX_ADDR_D(r, d)))
#define REX_LOAD_D_U64(r, d) __builtin_bswap64(ld<u64>(REX_ADDR_D(r, d)))
#define REX_VALUE_LOAD(x) (x)
struct S { u64 noted = 0; bool Note(u32 a, u32 n) { for (u32 i = 0; i < n; ++i) hit[a + i] = 1; return true; } bool Stopped() { return false; } u8* hit; };
#define ST_(T, B, r, d, y) (s.Note((u32)(r) + (u32)(d), sizeof(T)) ? (void)([&]{ T v_ = B((T)(y)); memcpy(REX_ADDR_D(r, d), &v_, sizeof v_); }()) : (void)0)
#define ID_(x) (x)
#define BANJO_HOT_STORE_D_U8(r, d, y) ST_(u8, ID_, r, d, y)
#define BANJO_HOT_STORE_D_U16(r, d, y) ST_(u16, __builtin_bswap16, r, d, y)
#define BANJO_HOT_STORE_D_U32(r, d, y) ST_(u32, __builtin_bswap32, r, d, y)
#define BANJO_HOT_STORE_D_U64(r, d, y) ST_(u64, __builtin_bswap64, r, d, y)
#define REX_CARD(x) marks.push_back((u32)(x) >> 12)
#define BANJO_HOT_STORE_D_U32_C(r, d, y) (BANJO_HOT_STORE_D_U32(r, d, y), REX_CARD((u32)(r) + (u32)(d)))
#define REX_SILENT_D_U32(r, d, y) (REX_LOAD_D_U32(r, d) != (y))
#define REX_PF_TRAIL(a, b, c) ((void)(a))
#define REX_SUM_ONE(x) (x)
namespace rex::ppc { 
#ifdef QUIET
static inline u32 QuietSingleBits(u32 v) { return (v & 0x7F800000u) == 0x7F800000u && (v & 0x7FFFFFu) ? v | 0x400000u : v; }
#else
static inline u32 QuietSingleBits(u32 v) { return v; }
#endif
 }
static inline double RexSingleToDoubleShared(u32 v) { double d; u64 x = (u64)v * 0x100000001ull; memcpy(&d, &x, 8); return d; }
typedef uint8_t uint8x16_t __attribute__((vector_size(16)));
static uint8x16_t vld1q_u8(const uint8_t* p) { uint8x16_t v; memcpy(&v, p, 16); return v; }
static void vst1q_u8(uint8_t* p, uint8x16_t v) { memcpy(p, &v, 16); }
'''
MAIN36 = r'''
static u8* A; static u64 fails, runs, fast;
template <class F, class G> static void one(int q, F o, G n, int span, int lo, int dl) {
  static u8 m0[65536], m1[65536], h0[65536], h1[65536], init[65536];
  for (int i = 0; i < 65536; ++i) init[i] = (u8)(rand() >> 7);
  for (int i = 0; i + 4 <= 65536; i += 4) if (rand() % 3 == 0) { init[i] = 0x7F; init[i + 1] = 0x80 | (rand() & 0x3F); }   // signalling NaNs
  for (int page = -4096; page <= 4096; page += 4096) for (int dist = -span - 9; dist <= span + 9; ++dist) {
    u32 sa = 20480 + 13 * (q % 5), da = sa + dist + page - dl;
    PPCRegister R[2][10]; for (int i = 0; i < 10; ++i) R[0][i].u64 = R[1][i].u64 = 0x1111111111111111ull * (i + 1);
    std::vector<u32> mk[2]; u8* m[2] = {m0, m1}; u8* h[2] = {h0, h1};
    for (int w = 0; w < 2; ++w) { memcpy(m[w], init, 65536); memset(h[w], 0, 65536); base = m[w]; marks.clear(); S s; s.hit = h[w]; auto* r = R[w]; r[8].u64 = da; r[9].u64 = sa;
      if (w) n(s, r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9]); else o(s, r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9]); mk[w] = marks; }
    ++runs; bool bad = memcmp(m0, m1, 65536) || memcmp(R[0], R[1], sizeof R[0]); for (int i = 0; i < 65536; ++i) if (h0[i] && !h1[i]) bad = true;   // a silent store that is made notes more, never less
    for (u32 a : mk[0]) { bool f = false; for (u32 b : mk[1]) f |= a == b; if (!f) bad = true; }
    if (bad && fails++ < 5) { printf("differs: body %d, distance %d, page %d;", q, dist, page); for (int i = 0; i < 10; ++i) if (R[0][i].u64 != R[1][i].u64) printf(" r[%d] %llx %llx", i, (unsigned long long)R[0][i].u64, (unsigned long long)R[1][i].u64); for (int i = 0; i < 65536; ++i) if (m0[i] != m1[i]) { printf(" byte %d", i - (int)da); break; } puts(""); }
  }
}
int main() { @CALLS@ printf("%llu runs, %llu differ\n", (unsigned long long)runs, (unsigned long long)fails); return fails != 0; }
'''
CLANG = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)


SHIM45 = SHIM36 + r'''
#define REX_FUNC_PROLOGUE() ((void)0)
#define REX_LOOP_BARRIER_W() ((void)0)
#define REX_RAW_ADDR(ea) (base + (u32)(ea))
#define REX_DCBZ128(ea) memset(REX_RAW_ADDR(ea), 0, 128)
#define REX_STVLX_C(ea, v) memcpy(REX_RAW_ADDR(ea), &(v), 16 - ((ea) & 15))
#ifndef BANJO_HOT_STORE_D_U8
#define BANJO_HOT_STORE_D_U8(r, d, v) (void)(*REX_ADDR_D(r, d) = (u8)(v))
#endif
#define REX_STORE_RUN2(T, W, B, r, d, y0, y1) do { BANJO_HOT_STORE_D_##B(r, d, y0); BANJO_HOT_STORE_D_##B(r, (d) + 4, y1); } while (0)
'''
MAIN45 = r'''
static u64 fails, runs;
template <class F> static void one(int q, F o, F n) {
  static u8 m0[65536], m1[65536], h[65536], init[65536]; for (int i = 0; i < 65536; ++i) init[i] = (u8)(rand() >> 7);
  for (int k = 0; k < 1500; ++k) { PPCRegister R[2][8]; for (int i = 0; i < 8; ++i) R[0][i].u64 = R[1][i].u64 = (u64)rand() * 0x100000001ull * (i + 1);
    const u32 r1 = 20480 + 16 * (k % 40) + (k % 7 == 6 ? 4 * (k % 4) : 0); const u32 x0 = R[0][0].u32 % 800, x1 = R[0][1].u32 % 200; u8* m[2] = {m0, m1};      // (now and then a frame that is not on sixteen bytes)
    for (int w = 0; w < 2; ++w) { auto* r = R[w]; r[5].u64 = r1; r[6].u64 = r1 - 400 + x0 + (k % 3 == 2 ? 4096 : 0); r[7].u64 = r1 - 64 + x1; memcpy(m[w], init, 65536); base = m[w]; marks.clear(); S s; s.hit = h; V v; memset(&v, k, 16);
      (w ? n : o)(s, r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], v); }
    ++runs; if (memcmp(m0, m1, 65536) || memcmp(R[0], R[1], sizeof R[0])) if (fails++ < 4) printf("differs: body %d, round %d\\n", q, k); } }
int main() { @CALLS@ printf("%llu runs, %llu differ\\n", (unsigned long long)runs, (unsigned long long)fails); return fails != 0; }
'''


def run45(rnd):
    """the lines of a made-up function: words of the frame stored, lines cleared, parts of vectors stored, words loaded, round a loop"""
    slots, regs, stop = (80, 84, 88, 92, 132, -20), ('r11', 'r10', 'l_r9', 'l_r8'), '\tif (s.Stopped()) return;'
    at = lambda: rnd.choice(('REX_RQZ(l_r1)', 'REX_RQ(l_r1)', 'l_r1.u32'))
    st = lambda d, z=32: ['\tBANJO_HOT_STORE_D_U%d(%s, %d, %s.u%d);' % (z, at(), d, rnd.choice(regs), z), stop]
    clear = lambda: ['\tea = (l_r4.u32 + %s.u32) & ~127;' % 'l_r7', '\tif (s.Note((u32)(ea), 128)) REX_DCBZ128(ea);', stop]
    left = lambda: ['\tea = l_r3.u32;', '\tif (s.Note((u32)(ea), 16u - ((u32)(ea) & 0xFu))) REX_STVLX_C(ea, l_v0);', stop]
    load = lambda d: ['\t%s.u64 = %s;' % (rnd.choice(regs), rnd.choice(('REX_LOAD_D_U32(%s, %d)', 'REX_VALUE_LOAD(REX_LOAD_D_U32(%s, %d))')) % (at(), d))]
    pair = lambda d: ['\t{ const u32 rex_wa_ = REX_LOAD_D_U32(%s, %d), rex_wb_ = REX_LOAD_D_U32(%s, %d); r11.u64 = rex_wa_; l_r9.u64 = REX_VALUE_LOAD(rex_wb_); }' % (at(), d, at(), d + 4)]
    some = lambda: rnd.choice((lambda: st(rnd.choice(slots)), lambda: load(rnd.choice(slots)), lambda: pair(rnd.choice((80, 88))), clear, left, lambda: st(rnd.choice(slots) + 2, 16), lambda: st(rnd.choice(slots) + 1, 8), lambda: ['\tr11.s64 = r11.s64 + 5;'],
                               lambda: ['\tREX_STORE_RUN2(u32, U64, U32, l_r1.u32, 80, r11.u32, l_r9.u32);', stop]))()
    lab = iter('loc_8200%04X' % (16 * k) for k in range(1, 40))
    T = ['\tREX_FUNC_PROLOGUE();', '\tuint32_t ea{};', '\tl_r7.s64 = 0;']
    for d in slots:
        if rnd.random() < .85: T += st(d)
    for _ in range(rnd.randint(1, 3)): T += some()
    head = next(lab)
    T += [head + ':', '\tREX_LOOP_BARRIER_W();']
    for _ in range(rnd.randint(2, 6)):
        if rnd.random() < .3:
            x = next(lab)
            T += ['\tif (%s.u32 & 4u) goto %s;' % (rnd.choice(regs), x)] + some() + some() + [x + ':']
        T += rnd.choice((clear, some, some))()
    T += ['\tl_r7.s64 = l_r7.s64 + 128;', '\tif (l_r7.u32 < %d) goto %s;' % (128 * rnd.randint(1, 5), head)]
    for _ in range(3): T += some()
    return T + pair(88)


def run36(rnd):
    """(lines, first displacement, target's displacement less the source's, bytes) of a made-up run"""
    n=rnd.randint(8,44); kind=rnd.choice('wwssssmmo'); lo=rnd.choice((0,4,8,-28,56,100)); dl=rnd.choice((0,4,-4,48,12)); T=[]; off=0; single=rnd.random()<.6; ahead=rnd.random()<.1; F=[]
    op=lambda r:rnd.choice(('REX_RQ(%s)','REX_RQZ(%s)','REX_RQE(%s, 3)','REX_RQN(%s, 2)','%s.u32'))%r
    Sop,Dop=op('l_r4'),op('l_r3'); stop='\tif (s.Stopped()) return;'; wait=[]; k=0; same=0
    while k<n:
        z=4 if kind!='o' else rnd.choice((4,4,4,4,4,4,8,2,1)); off=(off+z-1)//z*z
        if rnd.random()<(.06 if kind=='o' else .004): off+=4*z
        d=lo+off; r=['r11','r10','l_r9'][k%3]; e=d+dl
        for rep in range(2 if z==2 and rnd.random()<.3 else 1):
            if z==4 and rnd.random()<{'w':0,'s':1,'m':.9,'o':.6}[kind]:
                a=['\tfb0.u32 = REX_LOAD_D_U32(%s, %d);'%(Sop,d),'\tf0.f64 = RexSingleToDoubleShared(fb0.u32);','\ttemp.u32 = rex::ppc::QuietSingleBits(fb0.u32);']; b='temp.u32'
            else: a=[('\t%s.u64 = REX_LOAD_D_U%d(%s, %d);' if rnd.random()<.8 else '\t%s.u64 = REX_VALUE_LOAD(REX_LOAD_D_U%d(%s, %d));')%(r,8*z,Sop,d)]; b='%s.u%d'%(r,8*z)
            st='\tBANJO_HOT_STORE_D_U%d(%s, %d, %s);'%(8*z,Dop,e,b)
            if z==4 and rnd.random()<.1: st='\tif (REX_SILENT_D_U32(%s, %d, %s)) BANJO_HOT_STORE_D_U32(%s, %d, %s);'%(Dop,e,b,Dop,e,b)
            elif z==4 and rnd.random()<.08: st=st.replace('_U32(','_U32_C(',1)
            if ahead and b!='temp.u32': T+=a; wait+=[st,stop]; 
            if ahead and (len(wait)>=4 or b=='temp.u32') or not ahead: T+=wait; wait=[]
            if not ahead or b=='temp.u32': T+=a+[st,stop]
        if rnd.random()<.1: T.append(rnd.choice(('\tREX_CARD((u32)(l_r3.u32) + (u32)(%d));'%e,'\tREX_PF_TRAIL(l_r4.u32 + 64, 0x82000000u, 0);','\tl_r7.u64 = l_r4.u64;','\tl_r8.s64 = REX_SUM_ONE(l_r3.s64 + 28);','\t// a comment','\ts.Note(0, 0);' if rnd.random()<.2 else '\t;')))
        off+=z; k+=1
    return T+wait,lo,dl,off


def words36(n, d=0, e=0, size=4, step=4):
    return ''.join('\tr11.u64 = REX_LOAD_D_U%d(REX_RQ(l_r4), %d);\n' % (8 * size, d + step * k) + ST % ('U%d' % (8 * size), 'REX_RQ(l_r3)', e + step * k, 'r11.u%d' % (8 * size)) for k in range(n))


# 5547: a made-up copy with members, loops and calls, the old and the new text run side by side
SHIM47 = SHIM36.replace('(base + (u32)((u32)(r) + (u32)(int32_t)(d)))', '(base + (u16)((u32)(r) + (u32)(int32_t)(d)))').replace('hit[a + i] = 1; ', '') + r'''
#define REX_CTX_NAME ctx
#define REX_FUNC_PROLOGUE() ((void)0)
#define REX_LOOP_BARRIER() ((void)0)
#define REX_LOOP_BARRIER_W() ((void)0)
#define REX_LOOP_IN(a, b) a = b
#define REX_LOOP_OUT(a, b) b = a
#define REX_ONE_SUM(x) ((u64)(x))
#define REX_LOW_(x) ((u32)(x))
#define REX_LOAD_I_U32(r) REX_LOAD_D_U32(r, 0)
#define REX_STACK_RANGE(r) ((void)0)
#define REX_CARD_FLUSH() ((void)0)
struct PPCContext { PPCRegister r1, r3, r8, r10; };
static u32 seed; static u32 next_() { return seed = seed * 1103515245u + 12345u; }
static void sub_82009000(PPCContext& ctx, uint8_t* base) { for (int i = 0; i < 9; ++i) { u32 v = next_(); memcpy(base + (u16)(ctx.r1.u32 + 64 + (v >> 8) % 160), &v, 4); } ctx.r3.u64 = next_(); ctx.r10.u64 = next_() >> 4; if (next_() >> 30 >= 2) ctx.r1.u64 += 16; }
static void sub_8200A000(PPCContext& ctx, uint8_t* base) { const u64 r1 = ctx.r1.u64; sub_82009000(ctx, base); ctx.r1.u64 = r1; }
'''
MAIN47 = r'''
template <class F> static void one47(int q, F o, F n, unsigned long long& runs, unsigned long long& fails) {
  static u8 m0[65536], m1[65536], init[65536]; for (int i = 0; i < 65536; ++i) init[i] = (u8)(rand() >> 7);
  for (int k = 0; k < 400; ++k) { PPCContext C[2]; memset(C, 0, sizeof C); u8* m[2] = {m0, m1}; const u32 a = rand(), b = rand(), c = rand();
    for (int w = 0; w < 2; ++w) { C[w].r1.u64 = 20480 + 16 * (k % 40); C[w].r3.u64 = 20480 + 16 * (k % 40) - 48 + a % 24; C[w].r8.u64 = b; C[w].r10.u64 = c; seed = k * 7919 + q; memcpy(m[w], init, 65536); base = m[w]; S s; (w ? n : o)(C[w], m[w], s); }
    ++runs; if (memcmp(m0, m1, 65536) || memcmp(&C[0], &C[1], sizeof C[0])) if (fails++ < 4) printf("differs: body %d, round %d\n", q, k); } }
int main() { unsigned long long runs = 0, fails = 0; @CALLS@ printf("%llu runs, %llu differ\n", runs, fails); return fails != 0; }
'''


def run47(rnd):
    """a made-up copy: a function with a frame, loops and real calls, and members that load and store through a pointer it hands them"""
    stop, slots = '\tif (s.Stopped()) return;', (80, 84, 88, 96)
    par = 'PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s'
    lab = iter('loc_8200%04X' % (16 * k) for k in range(1, 200))
    def member(k):
        p, T = rnd.choice(('l_r3', 'r11')), ['\ts.Hit(%d);' % k, '\tREX_FUNC_PROLOGUE();', '\tPPCRegister r11{};', '\tPPCRegister r9{};']
        if p == 'r11': T.append('\tr11.u64 = REX_LOW_(l_r3.u64);')
        def touch():
            r = rnd.choice((p, p, 'l_r4')); d = rnd.choice((0, 0, 0, 4, 8)); v = rnd.choice(('l_r10', 'r9'))
            x = rnd.choice(('load', 'load', 'store', 'half', 'step'))
            if x == 'load': return ['\t%s.u64 = %s;' % (v, rnd.choice(('REX_VALUE_LOAD(REX_LOAD_I_U32(REX_RQZ(%s)))' % r, 'REX_LOAD_D_U32(REX_RQ(%s), %d)' % (r, d))))]
            if x == 'store': return ['\tBANJO_HOT_STORE_D_U32(REX_RQZ(%s), %d, %s.u32);' % (r, d, v), stop]
            if x == 'half': return ['\tBANJO_HOT_STORE_D_U16(REX_RQZ(%s), %d, %s.u16);' % (r, d + 2, v), stop]
            return ['\tl_r10.s64 = l_r10.s64 + %d;' % rnd.randint(1, 9)]
        for _ in range(rnd.randint(1, 3)): T += touch()
        if rnd.random() < .7:
            x = next(lab)
            T += ['\tif (%s.u32 & %du) goto %s;' % (rnd.choice(('l_r10', 'r9')), rnd.choice((1, 2, 4)), x)] + rnd.choice((touch, list))() + (['\tl_r3.s64 = 0;'] if rnd.random() < .5 else []) + ['\treturn;', x + ':'] + touch() + touch()
            if rnd.random() < .5: T.append('\tl_r3.s64 = 1;')
        return ['[[gnu::always_inline]] static inline void f_sub_8200%04X(%s, PPCRegister& l_r3, PPCRegister& l_r4, PPCRegister& l_r10, u32& rex_card_run)%s' % (k, par, e) for e in (';', ' {')], T + ['\treturn;', '}', '']
    M = [member(k) for k in (0x1000, 0x2000)]
    regs, at = ('r11', 'l_r10', 'r29'), lambda: rnd.choice((('m_r1', 0), ('m_r1', 0), ('l_r1', -128)))
    def frame47(d): b, o = at(); return 'REX_RQ(%s), %d' % (b, d + o)
    def some():
        x, d, v = rnd.random(), rnd.choice(slots), rnd.choice(regs)
        if x < .25: return ['\tBANJO_HOT_STORE_D_U32(%s, %s.u32);' % (frame47(d), v), stop]
        if x < .5: return ['\t%s.u64 = %s;' % (v, rnd.choice(('REX_LOAD_D_U32(%s)', 'REX_VALUE_LOAD(REX_LOAD_D_U32(%s))')) % frame47(d))]
        if x < .55: return ['\tr28.u64 = REX_LOAD_D_U64(%s);' % frame47(d & ~7), '\tr29.u64 = r29.u64 ^ r28.u64;']
        if x < .6: return ['\tBANJO_HOT_STORE_D_U8(%s, %s.u8);' % (frame47(d + 1), v), stop]
        if x < .67: return ['\tr31.s64 = m_r1.s64 + %d;' % d]
        if x < .72: return ['\tBANJO_HOT_STORE_D_U32(REX_RQ(r31), 4, %s.u32);' % v, stop]
        if x < .74: return ['\tBANJO_HOT_STORE_D_U32(REX_RQ(r30), 0, %s.u32);' % v, stop]
        if x < .77: return ['\tr28.s64 = -2113929216;', '\tBANJO_HOT_STORE_D_U32(REX_RQ(r28), 16, %s.u32);' % v, stop]
        if x < .82: return ['\t%s.s64 = %s.s64 + 3;' % (v, v)]
        if x < .87: return ['\t{ if (s.Open()) return; ctx.r1 = m_r1; ctx.r3 = l_r3; ctx.r10 = l_r10; REX_CARD_FLUSH(); sub_82009000(ctx, base); m_r1 = ctx.r1; REX_STACK_RANGE(m_r1); l_r1.u64 = m_r1.u64 + 128; l_r3 = ctx.r3; l_r10 = ctx.r10; }'] if x < .85 else ['\t{ if (s.Open()) return; ctx.r1 = m_r1; ctx.r3 = l_r3; ctx.r10 = l_r10; REX_CARD_FLUSH(); sub_8200A000(ctx, base); l_r3 = ctx.r3; l_r10 = ctx.r10; }']
        return ['\tl_r3.u64 = REX_ONE_SUM(m_r1.s64 + %d);' % rnd.choice((80, 80, 84)), rnd.choice(('\tl_r4.u64 = r30.u64;', '\tl_r4.s64 = m_r1.s64 + 84;', '\tl_r4.s64 = m_r1.s64 + 96;')), '\t{ f_sub_8200%04X(ctx, base, s, l_r3, l_r4, l_r10, rex_card_run); if (s.Stopped()) return; }' % rnd.choice((0x1000, 0x2000)), '\tr29.u64 = l_r3.u32 & 0xFF;' if rnd.random() < .5 else '\tr11 = l_r10;']
    def loop(n, depth):
        head, mid, T = next(lab), next(lab), []
        T += ['\t%s.s64 = 0;' % n] + some()
        T += ['\t{ ctx.r8 = l_r8; goto %s; }' % mid, head + ':', '\ts.Hit(1);', rnd.choice(('\tREX_LOOP_BARRIER();', '\tREX_LOOP_BARRIER_W();'))] + some() + [mid + ':'] if rnd.random() < .5 else [head + ':', '\tREX_LOOP_BARRIER();']
        for _ in range(rnd.randint(1, 4)):
            if rnd.random() < .3:
                x = next(lab); T += ['\tif (%s.u32 & 4u) goto %s;' % (rnd.choice(regs), x)] + some() + some() + [x + ':']
            T += loop('r26', 1) if depth == 0 and rnd.random() < .2 else some()
        return T + ['\t%s.s64 = %s.s64 + 1;' % (n, n), '\tif (%s.u32 < %d) goto %s; else { ctx.r8 = l_r8; }' % (n, rnd.randint(1, 4), head)]
    T = ['\ts.Hit(1);', '\tREX_FUNC_PROLOGUE();'] + ['\tPPCRegister %s{};' % r for r in ('r9', 'r11', 'r26', 'r27', 'r28', 'r29', 'r31')] + ['\tPPCRegister l_%s = ctx.%s;' % (r, r) for r in ('r1', 'r3', 'r8', 'r10')]
    T += ['\tPPCRegister r30 = l_r3;', '\tPPCRegister l_r4{};', '\tu32 rex_card_run = 0;', '\tPPCRegister m_r1{};  // 5422', '\tm_r1.u64 = l_r1.u64 - 128;  // 5422', '\tr31.s64 = m_r1.s64 + 80;']
    for _ in range(rnd.randint(1, 4)): T += some()
    T += loop('r27', 0)
    for _ in range(rnd.randint(1, 4)): T += some()
    T += ['\tctx.r3 = l_r3; ctx.r10.u64 = l_r10.u64 ^ r11.u64 ^ r29.u64;', '\treturn;']
    return '\n'.join([x[0][0] for x in M] + ['static void f_sub_82000000(%s) {' % par] + T + ['}', ''] + [y for x in M for y in x[0][1:] + x[1]]).replace('s.Hit(', '//Hit(')


class TestStack(unittest.TestCase):
    def setUp(self):
        self.made = []
        sys.setrecursionlimit(10000)

    def tearDown(self):
        for d in self.made:
            shutil.rmtree(d, ignore_errors=True)

    def tree(self, bodies, tail=TAIL):
        tmp = tempfile.mkdtemp(prefix='b9s_').replace('\\', '/')
        self.made.append(tmp)
        gen = tmp + '/app/generated'
        os.makedirs(gen + '/hot')
        with open(gen + '/renut_pch.h', 'w', newline='') as f:
            f.write('#pragma once\n#define REX_BSWAP128(v) (v)\n#define REX_VALUE_LOAD(v) (v)\n#define REX_STACK_WORD(v, n, old) (old)\n')
        with open(gen + '/renut_recomp.0.cpp', 'w', newline='') as f:
            f.write(PROGRAM)
        for i, b in enumerate(bodies):
            a = '%08X' % (0x82000000 + 256 * i)
            with open(gen + '/hot/n_%s.h' % a, 'w', newline='') as f:
                f.write(HEAD % (a, a) + b + tail)
        return step.Tree(tmp)

    def run_rule(self, rule, bodies, tail=TAIL):
        """the bodies' texts before and after the one rule"""
        t = self.tree(bodies, tail)
        old = [t.read(p).decode() for p in t.every()]
        _, _, error, _ = step._run_rule(t, {}, rule, 'cc')
        self.assertEqual(error, '', rule)
        return old, [t.read(p).decode() for p in t.every()]

    def test_the_rules_are_in_the_order(self):
        """5502, 5503, 5505 and 5507b are out since set 18: behind 5511b they bring nothing (their tests stay, the module still has them)"""
        O = [r for r, m, every in step.chosen()]; have = [r for r, m, every in step.chosen() if m == 'cc']
        self.assertEqual(sorted(have), ['i5504', 'i5506b', 'i5508', 'i5511b', 'i5513', 'i5529', 'i5530', 'i5531', 'i5536c', 'i5542', 'i5543', 'i5545', 'i5546', 'i5547'])
        self.assertLess(O.index('i5506b'), O.index('i5542'), 'the lanes 5542 and 5543 look for are made by 5506b')
        if 'i5487' in O: self.assertLess(O.index('i5487'), O.index('i5542'), '5542 has to see every reader 5487 makes')
        for before, behind, why in (('i5546', 'i5484', '5484 and 5487 rename the lanes'), ('i5545', 'i5489', ''), ('i5547', 'i5489', ''), ('i5545', 'i5547', '5545 reads whole stores'), ('i5545', 'i5490', '5490 keeps loads apart that 5545 takes out')):
            if behind in O: self.assertLess(O.index(before), O.index(behind), why)

    def test_each_takes_its_own_shape(self):
        for rule, shapes in SHAPE.items():
            old, new = self.run_rule(rule, shapes)
            for o, n in zip(old, new):
                with self.subTest(rule):
                    self.assertNotEqual(code(o), code(n))

    def test_a_second_statement_stays(self):
        for rule, shapes in SHAPE.items():
            for shape in shapes:
                at = [m.end() for m in re.finditer(r'^\t(?!if \(s\.Stopped|REX_LOOP|s\.Hit|const )[^\n{}]*;(?=\n)', shape, re.M)]
                self.assertGreater(len(at), 3, rule)
                old, new = self.run_rule(rule, [shape[:k] + BEHIND + shape[k:] for k in at])
                for o, n in zip(old, new):
                    with self.subTest(rule):
                        self.assertEqual(dict(hand_overs(o) - hand_overs(n)), {})

    def test_nothing_where_it_may_not(self):
        for rule, bodies in NOT.items():
            old, new = self.run_rule(rule, bodies)
            for i, (o, n) in enumerate(zip(old, new)):
                with self.subTest(rule, body=i):
                    if rule == 'i5503' and i == 0:  # (r11 is another value: r12 may still come from an earlier load of the same bytes, not from r11)
                        self.assertNotRegex(n, r'r12\.u64 = [^\n]*r11')
                    else:
                        self.assertEqual(code(o), code(n))

    def test_5503_gives_the_bytes_of_memory(self):
        _, (new,) = self.run_rule('i5503', [BYTES()])
        for v in (0x0123456789ABCDEF, 0xFEDCBA9876543210, 0x80000000FFFFFFFF, 0):
            mem = struct.pack('>Q', v)
            for r, at, size in (('r12', 4, 4), ('r30', 2, 2), ('l_r9', 0, 1)):
                e = re.findall(r'\t%s\.u64 = ([^;]*r11[^;]*);' % r, new)
                self.assertEqual(len(e), 1, 'the load of %d bytes is still there' % size)
                self.assertIn('(u%d)' % (8 * size), e[0])
                x = re.sub(r'\(u(\d+)\)', '', e[0]).replace('r11.u64', '(%d)' % v)
                self.assertEqual(eval(x) & ((1 << 8 * size) - 1), int.from_bytes(mem[at:at + size], 'big'))  # noqa: S307

    def test_5508_replaces_the_right_part(self):
        _, (part, words) = self.run_rule('i5508', [PART(), WORDS()])
        self.assertRegex(part, r'f0\.f64 = RexDoublePart16_3\(rex_pd\d_, rex_pw\d_\);')      # sth at the double's first byte: its highest halfword
        m = re.search(r'l_f1\.u64 = \(uint64_t\(uint32_t\((\w+)\)\) << 32\) \| uint32_t\((\w+)\);', words)
        self.assertTrue(m)
        self.assertIn('%s = r11.u32;' % m[1], words)
        self.assertIn('%s = r12.u32;' % m[2], words)

    def test_5506b_takes_the_lanes_of_the_shuffle(self):
        _, (new,) = self.run_rule('i5506b', [SINGLES()])
        m = re.search(r'RexLanesOfSingles\((\w+), (\w+), (\w+), (\w+)\)', new)
        self.assertEqual(m[1], m[4])                                                          # 0x24: lanes 0, 1, 2, 0
        self.assertIn('%s = float(l_f1.f64);' % m[1], new)
        self.assertIn('%s = float(f0.f64);' % m[2], new)
        self.assertIn('%s = REX_SINGLE_AS_STORED(f13.f64);' % m[3], new)

    def test_5504_is_the_same_statements_in_a_possible_order(self):
        (old,), (new,) = self.run_rule('i5504', [RUN])
        self.assertEqual(sorted(old.split('\n')), sorted(new.split('\n')))
        self.assertNotEqual(old, new)
        for i in range(12):
            self.assertLess(new.index('rex_p%d = ' % i), new.index(', rex_p%d);' % i))
        self.assertEqual(re.findall(r'REX_ADDR_D\(l_r4\.u32, (\d+)\)', new), [str(16 * i) for i in range(12)])

    def test_5507b_asks_the_whole_call_tree(self):
        callees = (0x82001000, 0x82006000, 0x82002000, 0x82003000, 0x82004000, 0x82005000, 0x82007000)
        bodies = ['\tl_r9.u64 = l_r4.u64;\n' + CALL % (c, ' l_r3 = ctx.r3;') for c in callees]
        old, new = self.run_rule('i5507b', bodies, '\t{ ctx.r1 = l_r1; ctx.r3 = l_r3; ctx.r9 = l_r9; REX_CARD_FLUSH(); return; }\n}\n}\n')
        for i, c in enumerate(callees):
            with self.subTest('%08X' % c):
                call = next(l for l in new[i].split('\n') if 'sub_%08X(ctx, base)' % c in l)
                self.assertEqual('ctx.r9 = l_r9;' in call, i < 2, call)
                self.assertEqual(hand_overs(new[i])['ctx.r9 = l_r9;'], 1)
                if i >= 2:
                    self.assertEqual(old[i], new[i])

    def members(self, cases):
        t = self.tree([])
        for i, (m, c) in enumerate(cases):
            a = '%08X' % (0x82000000 + 256 * i)
            h = HEAD % (a, a)
            k = h.index('template <class S>')
            with open(t.root + '/app/generated/hot/n_%s.h' % a, 'w', newline='') as f:
                f.write(h[:k] + MEMBER % m + h[k:] + c + TAIL)
        t = step.Tree(t.root)
        old = [t.read(p).decode() for p in t.every() if '/hot/n_' in p.replace(chr(92), '/')]
        _, _, error, _ = step._run_rule(t, {}, 'i5511b', 'cc')
        self.assertEqual(error, '')
        return old, [t.read(p).decode() for p in t.every() if '/hot/n_' in p.replace(chr(92), '/')]

    def test_5511_takes_what_the_member_stored(self):
        old, new = self.members(TAKEN.values())
        for name, o, n in zip(TAKEN, old, new):
            with self.subTest(name):
                self.assertIn('r11.u64 = uint64_t(rex_fw_l_r1_80_8);', n)
                self.assertRegex(n, r'BANJO_HOT_STORE_D_U64\(REX_RQ\(l_r3\), 0, r11\.u64\); if \((rex_fo_\w+)\) \*\1 = uint64_t\(r11\.u64\);')
                self.assertIn(', &rex_fw_l_r1_80_8);', n)
                self.assertEqual(o.count('BANJO_HOT_STORE'), n.count('BANJO_HOT_STORE'))
                self.assertEqual(dict(hand_overs(o) - hand_overs(n)), {})

    def test_5511_leaves_what_may_be_another_value(self):
        old, new = self.members(LEFT.values())
        for name, o, n in zip(LEFT, old, new):
            with self.subTest(name):
                self.assertIn('r11.u64 = REX_LOAD_D_U64(REX_RQ(l_r1), 80);', n)

    def test_5511b_singles_and_doubles(self):
        cases = {
            'a double read as its low word': ('\tBANJO_HOT_STORE_D_F64BE(REX_RQ(l_r1), 80, f0.f64);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r1), 84);\n', 'r11.u64 = uint32_t((rex_fw_l_r1_80_8 >> 0));'),
            'a double read as its high word': ('\tBANJO_HOT_STORE_D_F64BE(REX_RQ(l_r1), 80, f0.f64);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r1), 80);\n', 'r11.u64 = uint32_t((rex_fw_l_r1_80_8 >> 32));'),
            'a single read as a word': ('\tBANJO_HOT_STORE_D_F32BE(REX_RQ(l_r1), 80, f0.f64);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r1), 80);\n', 'r11.u64 = uint32_t(rex_fw_l_r1_80_4);'),
        }
        for name, (text, want) in cases.items():
            _, (new,) = self.members([('', '\tr12.u64 = REX_LOAD_D_U32(REX_RQ(l_r4), 0);\n' + text + USE11)])
            with self.subTest(name):
                self.assertIn(want.replace('(rex_fw_l_r1_80_8 >> 0)', 'rex_fw_l_r1_80_8'), new)
                self.assertRegex(new, r'rex_fw_l_r1_80_[48] = uint(64|32)_t\(std::bit_cast<uint(64|32)_t>\((double|float)\(f0\.f64\)\)\);')

    def test_5511_a_reference_to_the_context(self):
        ref = '\tPPCRegister& l_r10 = ctx.r10;\n\tl_r10.s64 = l_r1.s64 + 80;\n%s\tBANJO_HOT_STORE_D_U64(REX_RQ(l_r10), 0, r30.u64);\n\tr11.u64 = REX_LOAD_D_U64(REX_RQ(l_r1), 80);\n' + USE11
        for between, taken in (('', True), (CALL % (0x82007000, ''), False), ('\tctx.r10.u64 = r30.u64;\n', False)):
            _, (new,) = self.members([('', ref % between)])
            with self.subTest(between):
                self.assertEqual('r11.u64 = uint64_t(rex_fw_' in new, taken)

    def after_5513(self, cases):
        old, new = self.members(cases)
        t = self.tree([])
        for i, n in enumerate(new):
            with open(t.root + '/app/generated/hot/n_%08X.h' % (0x82000000 + 256 * i), 'w', newline='') as f: f.write(n)
        t = step.Tree(t.root)
        _, _, error, _ = step._run_rule(t, {}, 'i5513', 'cc')
        self.assertEqual(error, '')
        return new, [t.read(p).decode() for p in t.every() if '/hot/n_' in p.replace(chr(92), '/')]

    def test_5513_leaves_out_what_the_caller_writes_over(self):
        old, new = self.after_5513([(STORE64, c) for c in GONE.values()])
        for name, o, n in zip(GONE, old, new):
            with self.subTest(name):
                self.assertRegex(n, r'\tif \(!(rex_dw_l_r3_0_8)\) BANJO_HOT_STORE_D_U64\(REX_RQ\(l_r3\), 0, r11\.u64\); if \((rex_fo_\w+)\) \*\2 = uint64_t\(r11\.u64\);')
                self.assertIn(', &rex_fw_l_r1_80_8, true);', n)
                self.assertIn('bool rex_dw_l_r3_0_8 = false', n) if ');\n' in n.split('{')[0] else self.assertIn('bool rex_dw_l_r3_0_8', n)
                self.assertEqual(o.count('BANJO_HOT_STORE'), n.count('BANJO_HOT_STORE'))
                self.assertEqual(dict(hand_overs(o) - hand_overs(n)), {})

    def test_5513_leaves_the_store_where_it_may_be_read(self):
        old, new = self.after_5513(STAYS.values())
        for name, o, n in zip(STAYS, old, new):
            with self.subTest(name): self.assertNotIn('rex_dw_', n)

    def test_5519_one_swap_for_both_widths(self):
        for name, c in BOTH.items():
            with self.subTest(name):
                (old,), (new,) = self.run_rule('i5519', [c])
                self.assertEqual(new.count('r11.u64 = ' + HELD20 + ';'), 1)
                self.assertEqual(bare(new), old)
                (old,), (new,) = self.run_rule('i5519', [c.replace('\n', '\r\n')])
                self.assertEqual(bare(new), old)

    def test_5519_leaves_it(self):
        for name, c in ONE.items():
            with self.subTest(name):
                (old,), (new,) = self.run_rule('i5519', [c])
                self.assertNotIn('r11.u64 = REX_VALUE_LOAD(', new)

    def test_5519_what_a_member_asks(self):
        for body, one in ((LESS.replace('r11', 'l_r3'), True), (BASE.replace('r11', 'l_r3'), False)):
            t = self.tree([WORD(BASE + '\tl_r3.u64 = r11.u64;\n\t{ f_sub_82009000(ctx, base, s, l_r3, l_r4, l_r9); if (s.Stopped()) return; }\n')])
            p = t.every()[0]
            x = t.read(p).decode()
            k = x.index('template <class S>')
            with open(p, 'w', newline='') as f:
                f.write(x[:k] + MEMBER % body + x[k:])
            u = step.Tree(t.root)
            _, _, error, _ = step._run_rule(u, {}, 'i5519', 'cc')
            self.assertEqual(error, '')
            new = u.read(u.every()[0]).decode()
            with self.subTest('the member asks for ' + ('a number' if one else 'an address')):
                self.assertEqual('r11.u64 = ' + HELD20 in new, one)
                self.assertEqual(bare(new), x[:k] + MEMBER % body + x[k:])

    def test_5529(self):
        for (rule, name), (c, taken) in KIN.items():
            with self.subTest(rule + ': ' + name):
                (old,), (new,) = self.run_rule(rule, [WORD(c)])
                self.assertEqual('r11.u64 = ' + HELD20 + ';' in new, taken)
                self.assertEqual(bare(new), old)

    def test_5530(self):
        for header, trait in ((EPOCHS, 'rex_is_r1e_v<RexR64N<K>>'), (PLAIN, 'rex_is_r1_v<RexR64N<K>>')):
            with self.subTest(trait):
                self.below(header, trait)

    def below(self, header, trait):
        below = '\tr11.u64 = REX_LOAD_D_U32(REX_R1(%s), -4);\n'
        body = ''.join(below % x for x in ('l_r3.u32', 'r29.u32', 'l_r1.u32', 'r1.u32', 'ctx.r3.u32', 'l_r3.u32 + r9.u32')) + '\tr11.u64 = REX_LOAD_D_U32(REX_R1(l_r3.u32), 4);\n'
        t = self.tree([body, body.replace('REX_R1(', 'REX_R1E(').replace('.u32), ', '.u32, 7), ')])
        h = t.root + '/app/generated/renut_pch.h'
        with open(h, 'a', newline='') as f:
            f.write(header)
        t = step.Tree(t.root)
        old = [t.read(p).decode() for p in t.every()]
        for turn in range(2):
            self.assertEqual(step._run_rule(t, {}, 'i5530', 'cc')[2], '')
            new = [t.read(p).decode() for p in t.every()]
            for o, n, k in zip(old, new, (0, 7)):
                self.assertEqual(re.findall(r'REX_RQN\(.*?\), -?\d+', n), ['REX_RQN(l_r3, %d), -4' % k, 'REX_RQN(r29, %d), -4' % k])
                self.assertEqual(re.sub(r'REX_RQN\((\w+), (\d+)\)', lambda m: 'REX_R1E(%s.u32, 7)' % m.group(1) if k else 'REX_R1(%s.u32)' % m.group(1), n), o)
        pch = t.read(h).decode()
        self.assertEqual(pch.count('struct RexR64N'), 1)
        self.assertEqual(pch.count(trait), 1)
        self.assertLess(pch.index('bool rex_is_r1_v = '), pch.index('struct RexR64N'))
        self.assertEqual(len(re.findall(r'(?m)^#if', pch)), pch.count('#endif'))

    def test_5531(self):
        load = '\tsimde_mm_store_ps(l_v9.f32, simde_mm_add_ps(simde_mm_load_ps(l_v9.f32), simde_mm_load_ps(l_v0.f32)));\n'
        early = '\tcr6.compare<int32_t>(l_r3.s32, 0, xer);\n\tif (cr6.lt) return;\n\tif (s.Stopped()) return;\n'
        ref = '\tPPCVRegister& l_v9 = ctx.v9;\n'
        call = '\t{ f_sub_82009000(ctx, base, s, l_r3, l_v0, l_v9); if (s.Stopped()) return; }\n'
        for name, head, body, taken in (
                ('worked on twice, a way out between', ref, load + early + load + '\treturn;\n', True), ('no return at the end', ref, load + early + load, True),
                ('the copy\'s own local', ref.replace('&', ''), load + load + '\treturn;\n', False), ('one read', ref, '\tsimde_mm_store_ps(l_v0.f32, simde_mm_load_ps(l_v9.f32));\n\treturn;\n', False),
                ('it names the context\'s own', ref, load + '\tl_v0 = ctx.v9;\n' + load + '\treturn;\n', False), ('it hands the context on', ref, load + '\tsub_82005000(ctx, base);\n' + load + '\treturn;\n', False),
                ('it only sets the mode', ref, load + '\tctx.fpscr.enableFlushMode();\n' + load + '\treturn;\n', True)):
            member = ('template <class S>\n[[gnu::always_inline]] static inline void f_sub_82009000(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s, PPCRegister& l_r3, PPCVRegister& l_v0, PPCVRegister& l_v9) {\n'
                      '\ts.Hit(30);\n' + body + '}\n\n')
            t = self.tree([head + call])
            p = t.every()[0]
            x = t.read(p).decode()
            k = x.index('template <class S>')
            with open(p, 'w', newline='') as f:
                f.write(x[:k] + member + x[k:])
            u = step.Tree(t.root)
            old = u.read(p).decode()
            self.assertEqual(step._run_rule(u, {}, 'i5531', 'cc')[2], '')
            new = u.read(u.every()[0]).decode()
            with self.subTest(name):
                self.assertEqual(new != old, taken)
                if not taken:
                    continue
                self.assertEqual(new.count('\tPPCVRegister n_v9 = l_v9;'), 1)
                inside = new[new.index('n_v9 = l_v9;'):new.index('\n}\n', new.index('n_v9 = l_v9;')) + 1]
                for m in re.finditer(r'(.*)\breturn;', inside):
                    self.assertTrue(m.group(1).endswith('{ l_v9 = n_v9; ') or m.group(1).endswith('s.Stopped()) '), m.group(0))
                self.assertRegex(inside, r'l_v9 = n_v9;(?: return; \})?\s*$')
                back = re.sub(r'\tPPCVRegister n_v9 = l_v9;[^\n]*\n', '', new).replace('{ l_v9 = n_v9; return; }', 'return;').replace('\tl_v9 = n_v9;\n', '').replace('n_v9', 'l_v9')
                self.assertEqual(back, old)

    def test_5536_shapes(self):
        cut = lambda x: words36(4) + x + words36(4, 16, 16)
        for name, body, taken in (
                ('sixteen words', words36(16), 1), ('another displacement', words36(16, 8, 100), 1), ('ten words', words36(10), 1), ('five words', words36(5), 1), ('four words', words36(4), 0), ('an uncut run', cut(''), 1), ('doublewords', words36(16, size=8, step=8), 0), ('a hole', words36(4) + words36(4, 20, 20), 0), ('one word twice', words36(4) + words36(4, 12, 12), 0),
                ('two loaded, two stored', ''.join('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r4), %d);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(l_r4), %d);\n' % (8 * k, 8 * k + 4) + ST % ('U32', 'REX_RQ(l_r3)', 8 * k, 'r11.u32') + ST % ('U32', 'REX_RQ(l_r3)', 8 * k + 4, 'r12.u32') for k in range(8)), 0),
                ('downwards', words36(16, 60, 60, step=-4), 0), ('the target steps differently', ''.join(words36(1, 4 * k, 8 * k) for k in range(16)), 0),
                ('the source is written', cut('\tl_r4.u64 = l_r9.u64;\n'), 0), ('the target is written', cut('\tl_r3.u64 = l_r9.u64;\n'), 0), ('a label', cut('loc_82000010:\n'), 0),
                ('a call', cut(CALL % (0x82009000, '')), 0), ('a jump', cut('\tif (cr6.eq) goto loc_82000010;\n'), 0), ('another store', cut(ST % ('U32', 'REX_RQ(l_r9)', 0, 'r12.u32')), 0),
                ('a changed value', ''.join(words36(1, 4 * k, 4 * k).replace(';\n', ';\n\tr11.u64 = r11.u64 + 1;\n', 1) for k in range(16)), 0),
                ('the value into the source register', words36(16).replace('r11', 'l_r4'), 0), ('onto itself', words36(16).replace('l_r3', 'l_r4'), 0)):
            with self.subTest(name):
                (old,), (new,) = self.run_rule('i5536c', [body])
                self.assertEqual(new.count('REX_PLACES_APART('), taken)
                if not taken:
                    self.assertEqual(old, new)
                else:
                    arm = new[new.index('} else {\n') + 9:new.index('\n\t} }\n')]
                    self.assertEqual(arm.count('REX_STORE_WORDS_UP('), 1)
                    self.assertTrue(code(old)[code(old).index(code(arm)[1]):][:len(code(arm)) - 1] == code(arm)[1:], 'the last word by the old statements')

    def test_5536_the_mark_goes_into_both_arms(self):
        for line, n in (('\tREX_CARD((u32)(l_r3.u32));\n', 2), ('\tREX_CARD((u32)(l_r9.u32));\n', 1)):
            _, (new,) = self.run_rule('i5536c', [words36(16) + line])
            self.assertEqual(new.count(line), n)

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_5536_runs_alike(self):
        rule = sys.modules.get('cc') or __import__('cc')
        for quiet, change, good in ((0, None, True), (1, None, True), (0, ('& 0xFFFu) >= (n)', '& 0xFFFu) >= 0'), False), (0, ('& 0xFFFu) >= (n)', '& 0xFFFu) >= (n) - 4'), False),
                                    (1, ('d, n, REX_WORD_AS_SINGLE)', 'd, n, REX_WORD_AS_IT_IS)'), False)):
            text, calls, taken = [], [], 0
            for q in range(40):
                body, lo, dl, span = run36(random.Random(q))
                lines = ['template <class S>', '[[gnu::always_inline]] static inline void f_sub_%08X(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s, PPCRegister& l_r3) {' % q] + body + ['}']
                a, b = next(iter(rule.bodies(lines)))[:2]
                found, new = rule._copies36(lines, a, b), list(lines)
                for c in reversed(found):
                    rule._write36(new, c, '')
                taken += len(found)
                regs = ', '.join('PPCRegister& ' + x for x in ('r11', 'r10', 'l_r9', 'l_r8', 'l_r7', 'fb0', 'temp', 'f0', 'l_r3', 'l_r4'))
                text += ['static void %s%d(S& s, %s) {\n%s\n}\n' % (w, q, regs, '\n'.join(x[2:-1])) for w, x in (('o', lines), ('n', new))]
                calls.append('one(%d, o%d, n%d, %d, %d, %d);' % (q, q, q, span, lo, dl))
            self.assertGreater(taken, 20)
            self.assertIn('(uintptr_t)(s)) & 0xFFFu) >= (n)', rule._PCH36, 'a mirror of the same page is the same place')
            helpers = rule._PCH36
            if change:
                self.assertEqual(helpers.count(change[0]), 1)
                helpers = helpers.replace(*change)
            tmp = tempfile.mkdtemp(prefix='b9s_')
            self.made.append(tmp)
            with open(tmp + '/t.cpp', 'w', newline='') as f:
                f.write(SHIM36 + helpers + '\n'.join(text) + MAIN36.replace('@CALLS@', ' '.join(calls)))
            p = subprocess.run([CLANG, '-std=c++20', *(['-DQUIET'] * quiet), '-O1', '-w', '-fno-strict-aliasing', '-static', tmp + '/t.cpp', '-o', tmp + '/t.exe'], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr[:2000])
            p = subprocess.run([tmp + '/t.exe'], capture_output=True, text=True)
            self.assertEqual(p.returncode == 0, good, p.stdout[-2000:])

    def test_5537(self):
        put = lambda k, v, r='l_r10', d=0: ST % ('U32', 'REX_RQ(%s)' % r, d + 4 * k, v + '.u32')
        at = '\tl_r10.u64 = REX_ONE_SUM(l_r1.s64 + 84);\n'
        four = ''.join(put(k, v) for k, v in enumerate(('r11', 'r12', 'l_r3', 'l_r4')))
        load = '\tfloat32x4_t rexq_1; rexq_1 = REX_LOAD_D_F32X4(REX_R1P(l_r1.u32), 84);\n\tl_f1.f64 = double(REX_F32X4_LANE(rexq_1, 0));\n'
        for name, body, taken in (
                ('four words through a pointer to the frame', at + four + load, True), ('through r1 itself', ''.join(put(k, v, 'l_r1', 84) for k, v in enumerate(('r11', 'r12', 'l_r3', 'l_r4'))) + load, True),
                ('a word stored over by another', at + four + put(2, 'l_r9') + load, True), ('a word missing', at + four.replace(put(1, 'r12'), '') + load, False), ('half a word stored over', at + four + ST % ('U16', 'REX_RQ(l_r10)', 6, 'r12.u16') + load, False),
                ('a register written since', at + four + '\tr12.u64 = 5;\n' + load, False), ('the pointer moved in between', at + put(0, 'r11') + put(1, 'r12') + '\tl_r10.s64 = l_r10.s64 + 8;\n' + put(2, 'l_r3') + put(3, 'l_r4') + load, False),
                ('a store through an unknown pointer', at + four + ST % ('U32', 'REX_RQ(l_r9)', 0, 'r12.u32') + load, False), ('a label', at + four + 'loc_82000010:\n' + load, False),
                ('a call', at + four + CALL % (0x82009000, '') + load, False), ('not the frame', four + load.replace('REX_R1P(l_r1.u32), 84', 'REX_RQ(l_r10), 0'), False)):
            with self.subTest(name):
                (old,), (new,) = self.run_rule('i5537', [body])
                self.assertEqual(old != new, taken)
                if taken:
                    want = 'l_r9.u32' if 'by another' in name else 'l_r3.u32'
                    self.assertIn('rexq_1 = rex_f32x4_of_words_(r11.u32, r12.u32, %s, l_r4.u32);' % want, new)
                    self.assertEqual([l for l in code(new) if 'rexq_1 =' not in l], [l for l in code(old) if 'rexq_1 =' not in l])

    def floats(self, rule, cases):
        """cases: (root's body, its members' bodies by the parameters f12, f13) -> the texts behind the rule"""
        t = self.tree([])
        for i, (body, members) in enumerate(cases):
            a = '%08X' % (0x82000000 + 256 * i)
            m = ''.join('template <class S>\n[[gnu::always_inline]] static inline void f_sub_8200A%03X(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s, PPCRegister& l_f12, PPCRegister& l_f13) {\n%s}\n'
                        % (k * 16, x) for k, x in enumerate(members))
            with open(t.root + '/app/generated/hot/n_%s.h' % a, 'w', newline='') as f:
                f.write(HEAD % (a, a) + body + '\t{ ctx.r1 = l_r1; REX_CARD_FLUSH(); return; }\n}\n' + m + '}\n')
        t = step.Tree(t.root)
        self.assertEqual(step._run_rule(t, {}, rule, 'cc')[2], '')
        return [t.read(p).decode() for p in t.every() if '/hot/n_' in p.replace(chr(92), '/')], t.read(t.root + '/app/generated/renut_pch.h').decode()

    def test_5545_runs_alike(self):
        rule = sys.modules.get('cc') or __import__('cc')
        for change, good in ((None, True), (('0xFFFu) < 143u)', '0xFFFu) < 0u)'), False), (('0xFFFu) < 143u)', '0xFFFu) < 128u)'), False), ((') < 19u)', ') < 0u)'), False)):
            text, calls, taken = [], [], 0
            for q in range(120):
                body = run45(random.Random(q))
                t = self.tree([])
                path = t.root + '/app/generated/hot/n_82000000.h'
                with open(path, 'w', newline='') as f:
                    f.write('\n'.join(['template <class S>', '[[gnu::always_inline]] static inline void f_sub_82000000(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s, PPCRegister& l_r1) {'] + body + ['}', '']))
                rule.i5545_frame_words_over_a_line_clear(t.root)
                with open(path, newline='') as f: new = f.read().split('\n')[2:-2]
                taken += new != body
                if change: new = [x.replace(*change) for x in new]
                self.assertEqual(sum('REX_DCBZ128' in x or 'STORE' in x or 'STVLX' in x for x in new), sum('REX_DCBZ128' in x or 'STORE' in x or 'STVLX' in x for x in body), 'every store stays')
                regs = ', '.join('PPCRegister& ' + x for x in ('r11', 'r10', 'l_r9', 'l_r8', 'l_r7', 'l_r1', 'l_r4', 'l_r3')) + ', V& l_v0'
                text += ['static void %s%d(S& s, %s) {\n%s\n}\n' % (w, q, regs, '\n'.join(x)) for w, x in (('o', body), ('n', new))]
                calls.append('one(%d, o%d, n%d);' % (q, q, q))
            self.assertGreater(taken, 40)
            tmp = tempfile.mkdtemp(prefix='b9s_')
            self.made.append(tmp)
            with open(tmp + '/t.cpp', 'w', newline='') as f:
                f.write(SHIM45 + 'struct V { u8 b[16]; };\n' + '\n'.join(text) + MAIN45.replace('@CALLS@', ' '.join(calls)))
            p = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', '-fno-strict-aliasing', '-static', tmp + '/t.cpp', '-o', tmp + '/t.exe'], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr[:2000])
            p = subprocess.run([tmp + '/t.exe'], capture_output=True, text=True)
            self.assertEqual(p.returncode == 0, good, '%s %s' % (change, p.stdout[-2000:]))

    def test_5545_leaves_it(self):
        clear = '\tea = (l_r4.u32) & ~127;\n\tif (s.Note((u32)(ea), 128)) REX_DCBZ128(ea);\n' + STOP
        store, load, pro = frame('U32', 80, 'r11.u32', 1), '\tr12.u64 = REX_LOAD_D_U32(REX_RQ(l_r1), 80);\n', '\tREX_FUNC_PROLOGUE();\n'
        for name, body, taken in (
                ('plain', store + clear + load, True), ('no line cleared', store + '\tea = 0;\n' + load + '\t// REX_DCBZ128(\n', False), ('a pointer', store + clear + POINTER + load, False), ('a call', store + clear + CALL % (0x82009000, '') + load, False),
                ('r1 set again', store + clear + '\tl_r1.s64 = l_r1.s64 + 16;\n' + load, False), ('half the word written over', store + clear + frame('U16', 82, 'r12.u16', 1) + load, False), ('another word written', store + clear + frame('U32', 84, 'r12.u32', 1) + load, True),
                ('a way without the store', '\tif (cr6.eq) goto loc_82000010;\n' + store + 'loc_82000010:\n' + clear + load, False), ('stored on both ways', '\tif (cr6.eq) goto loc_82000010;\n' + store + '\tgoto loc_82000020;\nloc_82000010:\n' + store.replace('r11', 'r12') + 'loc_82000020:\n' + clear + load, True),
                ('a loop that waits for somebody', store + clear + 'loc_82000010:\n\tREX_LOOP_BARRIER();\n' + load + '\tif (r12.u32 == 0) goto loc_82000010;\n', False), ('a native', store + clear + '\tif (!::banjo::hand::n_82000000::Native(ctx, base, s)) return;\n' + load, False),
                ('a loop that writes', store + clear + 'loc_82000010:\n\tREX_LOOP_BARRIER_W();\n' + load + clear + '\tif (r12.u32 == 0) goto loc_82000010;\n', True)):
            with self.subTest(name):
                (old,), (new,) = self.run_rule('i5545', [pro + body])
                self.assertEqual(old != new, taken)
                if taken: self.assertIn('\tr12.u64 = rex_h80_;', new)

    def test_5547_runs_alike(self):
        rule = sys.modules.get('cc') or __import__('cc')
        with open(rule.__file__, encoding='utf-8') as f: code = f.read()
        faults = {'a call forgets nothing': ("        if kind == 2:\n            S[1] = {}; S[2] = None\n", "        if kind == 2:\n            S[2] = None\n"),
                  'half a word written over': ("                if h.hits(o, n, k[1], k[2]): del S[1][k]\n", "                if (o, n) == k[1:]: del S[1][k]\n"),
                  'what a member stores': ("                for k in eff: h.store(S, at(k))\n", "                pass\n"),
                  'one way only': ("{k: c | s[1][k] for k, c in o[1].items() if k in s[1]}", "{k: c | s[1].get(k, frozenset()) for k, c in o[1].items()}")}
        for name, fault in [('as it is', None)] + list(faults.items()):
            if fault: self.assertEqual(code.count(fault[0]), 1, name)
            m = type(sys)('cc_5547'); m.__file__ = rule.__file__; exec(compile(code.replace(*fault) if fault else code, 'cc', 'exec'), m.__dict__)
            text, calls, taken = [], [], 0
            for q in range(160 if fault else 400):
                old = run47(random.Random(q)); new, n = m.fy_file(old, m.FrameWords47, 'g'); taken += n > 0
                self.assertEqual([x.split(';')[0] for x in old.split('\n') if 'STORE' in x], [x.split(';')[0] for x in new.split('\n') if 'STORE' in x])
                text.append('namespace o%d {\n%s}\nnamespace n%d {\n%s}\n' % (q, old, q, new)); calls.append('one47(%d, o%d::f_sub_82000000, n%d::f_sub_82000000, runs, fails);' % (q, q, q))
            self.assertGreater(taken, 40 if fault else 150)
            tmp = tempfile.mkdtemp(prefix='b9s_')
            self.made.append(tmp)
            with open(tmp + '/t.cpp', 'w', newline='') as f: f.write(SHIM47.replace('bool Stopped()', 'bool Open() { return false; } bool Stopped()') + '\n'.join(text) + MAIN47.replace('@CALLS@', ' '.join(calls)))
            p = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', '-fno-strict-aliasing', '-static', tmp + '/t.cpp', '-o', tmp + '/t.exe'], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr[:2000])
            p = subprocess.run([tmp + '/t.exe'], capture_output=True, text=True)
            self.assertEqual(p.returncode == 0, fault is None, '%s %s' % (name, p.stdout[-2000:]))

    def test_a_load_inside_another_bracket(self):
        """a plain address without a displacement: the end of REX_VALUE_LOAD( stays (Table Tennis and Banjo had lines with a bracket too few, which no compiler takes)"""
        front = '\tREX_FUNC_PROLOGUE();\n\tl_r9.u64 = REX_ONE_SUM(l_r1.s64 + 84);\n' + frame('U32', 84, 'r11.u32', 1)
        for rule, y in (('i5511b', 'f'), ('i5547', 'g')):
            for load in ('REX_LOAD_U32(l_r9.u32)', 'REX_LOAD_D_U32(l_r9.u32, 0)', 'REX_LOAD_D_U32(REX_RQ(l_r9), 0)', 'REX_LOAD_D_U32(REX_RQ(l_r1), 84)'):
                for around in ('REX_VALUE_LOAD(%s)', '%s', '(uint32_t)(%s)'):
                    with self.subTest(rule + ': ' + around % load):
                        _, (new,) = self.run_rule(rule, [front + '\tr10.u64 = %s;\n' % (around % load)])
                        self.assertIn('\tr10.u64 = %s;' % (around % ('uint32_t(rex_%sw_l_r1_84_4)' % y)), new)

    def test_5547_leaves_it(self):
        pro, store, load = '\tREX_FUNC_PROLOGUE();\n', frame('U32', 80, 'r11.u32', 1), '\tr9.u64 = REX_LOAD_D_U32(REX_RQ(l_r1), 80);\n'
        first, again, wait = load.replace('r9', 'r10'), '\tif (r9.u32 == 0) goto loc_82000010;\n', 'loc_82000010:\n\tREX_LOOP_BARRIER();\n'
        for name, body, taken in (
                ('loaded twice', first + load, True), ('a pointer between', first + POINTER + load, False), ('a call between', first + CALL % (0x82009000, '') + load, False), ('loaded on one way', '\tif (cr6.eq) goto loc_82000010;\n' + first + 'loc_82000010:\n' + load, False),
                ('stored on one, loaded on the other', '\tif (cr6.eq) goto loc_82000010;\n' + first + '\tgoto loc_82000020;\nloc_82000010:\n' + store + 'loc_82000020:\n' + load, True),
                ('a loop that waits for somebody, stored in front', store + wait + load + again, False), ('the same, loaded in front', first + wait + load + again, False),
                ('stored in every round', wait + load + store + again + load.replace('r9', 'r8'), True), ('half of it written over', first + frame('U16', 82, 'r11.u16', 1) + load, False), ('its neighbour written', first + frame('U32', 84, 'r11.u32', 1) + load, True),
                ('r1 moved', first + '\tl_r1.s64 = l_r1.s64 + 16;\n' + load, False), ('a line cleared', first + '\tea = (l_r4.u32) & ~127;\n\tif (s.Note((u32)(ea), 128)) REX_DCBZ128(ea);\n' + load, False), ('a comment', '\t// ' + first[1:] + load, False)):
            with self.subTest(name):
                (old,), (new,) = self.run_rule('i5547', [pro + body])
                self.assertEqual('rex_gw_' in new, taken)
                self.assertEqual(old.count('BANJO_HOT_STORE'), new.count('BANJO_HOT_STORE'))
                if not taken: self.assertEqual(old, new)

    def test_5546(self):
        put = '\tea = REX_STACK_VEC_EA(l_r1.u32, 96, (r11.u32) & ~0xF);\n\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)REX_STACK_VEC(REX_RQZ(l_r1), 96, ea), REX_BSWAP128(simde_mm_load_si128((simde__m128i*)l_v0.u8)));\n' + STOP
        go, load = '\tif (cr6.lt) goto loc_82000010;\n\tr12.s64 = 1;\nloc_82000010:\n', '\tl_f1.f64 = REX_LOAD_D_F64ANY(REX_RQZ(l_r1), %d);\n'
        new_v = '\tsimde_mm_store_ps(l_v0.f32, simde_mm_add_ps(simde_mm_load_ps(l_v0.f32), simde_mm_load_ps(l_v0.f32)));\n'
        for name, body, lane in (('word 0', put + go + load % 96, 3), ('word 1', put + go + load % 100, 2), ('word 3', put + go + load % 108, 0), ('another word stored', put + go + frame('U32', 112, 'r11.u32', 1) + load % 100, 2),
                                 ('behind it', put + go + load % 112, None), ('in front of it', put + go + load % 92, None), ('the vector changed', put + go + new_v + load % 96, None), ('changed on one way', put + go.replace('\tr12.s64 = 1;\n', new_v) + load % 96, None),
                                 ('stored on one way', go.replace('\tr12.s64 = 1;\n', put) + load % 96, None), ('a word stored over', put + go + frame('U32', 96, 'r11.u32', 1) + load % 96, None), ('a pointer', put + go + POINTER + load % 96, None),
                                 ('a call', put + go + CALL % (0x82009000, '') + load % 96, None), ('a line cleared', put + go + '\tea = (l_r4.u32) & ~127;\n\tif (s.Note((u32)(ea), 128)) REX_DCBZ128(ea);\n' + load % 96, None),
                                 ('the vector handed on', put + go + '\tRexTouch(l_v0);\n' + load % 96, None), ('r1 moved', put + go + '\tl_r1.s64 = l_r1.s64 + 16;\n' + load % 96, None)):
            with self.subTest(name):
                (old,), (new,) = self.run_rule('i5546', [body])
                want = old if lane is None else old.replace('REX_LOAD_D_F64ANY(', 'REX_STACK_LANE_PLAIN(l_v0, %d, REX_LOAD_D_F64ANY(' % lane).replace('1), %s);' % re.search(r'F64ANY.*?, (\d+)\);', body).group(1), '1), %s));' % re.search(r'F64ANY.*?, (\d+)\);', body).group(1))
                self.assertEqual(new, want)

    def test_5542(self):
        lfs = '\tfb13.u32 = REX_LOAD_D_U32(REX_RQ(l_r4), 8);\n\tl_f13.f64 = RexSingleToDoubleShared(fb13.u32);\n'
        own = '\tPPCRegister l_f12 = ctx.f12;\n\tPPCRegister l_f13 = ctx.f13;\n'
        ref = own.replace('PPCRegister l_f13', 'PPCRegister& l_f13')
        mul = '\tf0.f64 = REX_FMULS(l_f13.f64, l_f12.f64);\n'
        cmp_ = '\tcr6.compare(l_f13.f64, l_f12.f64);\n'
        go = '\t{ f_sub_8200A000(ctx, base, s, l_f12, l_f13); if (s.Stopped()) return; }\n'
        call = CALL % (0x82007000, '')
        kill = '\tl_f13.f64 = REX_FMULS(l_f12.f64, l_f12.f64);\n'
        cases = {  # name: (root, members, places)
            'single operations': (own + lfs + mul, (), 1),
            'a store of a single': (own + lfs + ST % ('F32BE', 'REX_RQ(l_r4)', 0, 'l_f13.f64'), (), 1),
            'from a lane': (own + lfs.replace('RexSingleToDoubleShared(fb13.u32)', 'REX_STACK_LANE(l_v0, 2, RexSingleToDoubleShared(fb13.u32))') + mul, (), 1),
            'from a lane whose word is not in the frame (5487)': (own + lfs.replace('RexSingleToDoubleShared(fb13.u32)', 'REX_STACK_LANE_R(l_v0, 2, RexSingleToDoubleShared(fb13.u32))') + mul, (), 1),
            'such a lane, compared': (own + lfs.replace('RexSingleToDoubleShared(fb13.u32)', 'REX_STACK_LANE_R(l_v0, 2, RexSingleToDoubleShared(fb13.u32))') + mul + cmp_, (), 0),
            'the older name': (own + lfs.replace('RexSingleToDoubleShared', 'rex::ppc::SingleToDoublePure') + mul, (), 1),
            'the sign changed, then a single operation': (own + lfs + '\tREX_FNEG(f0, l_f13);\n\tf0.f64 = REX_FADDS(f0.f64, l_f12.f64);\n', (), 1),
            'nobody reads it': (own + lfs, (), 0),
            'a compare': (own + lfs + mul + cmp_, (), 0),
            'the sign changed, then a compare': (own + lfs + '\tREX_FNEG(f0, l_f13);\n\tcr6.compare(f0.f64, l_f12.f64);\n', (), 0),
            'a double sum': (own + lfs + mul + '\tf0.f64 = l_f13.f64 + l_f12.f64;\n', (), 0),
            'a store of the double': (own + lfs + mul + ST % ('F64BE', 'REX_RQ(l_r4)', 0, 'l_f13.f64'), (), 0),
            'a multiply-add that looks whether it is a single': (own + lfs + '\tf0.f64 = REX_FMADDS(l_f13.f64, l_f12.f64, l_f12.f64);\n', (), 0),
            'the choice of a select': (own + lfs + mul + '\tf0.f64 = rex::ppc::GeZeroAnyMode(l_f13.f64) ? l_f12.f64 : l_f12.f64;\n', (), 0),
            'handed over': (own + lfs + mul + CALL.replace('ctx.r3 = l_r3;', 'ctx.f13 = l_f13;') % (0x82007000, ''), (), 0),
            'taken back from the context': (own + lfs + mul + CALL % (0x82007000, ' l_f13 = ctx.f13;') + '\tcr6.compare(l_f12.f64, l_f12.f64);\n', (), 1),
            'taken back on one way only': (own + lfs + mul + '\tif (cr6.eq) ' + (CALL % (0x82007000, ' l_f13 = ctx.f13;')).lstrip() + cmp_, (), 0),
            'the next turn compares': (own + 'loc_82000010:\n' + cmp_ + lfs + mul + '\tif (cr6.eq) goto loc_82000010;\n', (), 0),
            'the next turn multiplies': (own + 'loc_82000010:\n' + mul + lfs + '\tif (cr6.eq) goto loc_82000010;\n', (), 1),
            'the context\'s own register, a call': (ref + lfs + mul + call, (), 0),
            'the context\'s own register, only the return': (ref + lfs + mul, (), 0),
            'its own register, a call': (own + lfs + mul + call, (), 1),
            'a member multiplies': (own + lfs + go, (mul,), 1),
            'a member compares': (own + lfs + mul + go, (cmp_,), 0),
            'a member writes it first': (own + lfs + mul + go + cmp_, (kill,), 1),
            'a member hands it back untouched': (own + lfs + mul + go + cmp_, ('\ts.Hit(1);\n',), 0),
            'the caller multiplies behind the return': (own + go + mul, (lfs + mul,), 1),
            'the caller compares behind the return': (own + go + cmp_, (lfs + mul,), 0),
            'one of two callers compares': (own + go + kill + go + cmp_, (lfs + mul,), 0),
            'a member of a member compares': (own + lfs + mul + go, (mul + go.replace('8200A000', '8200A010'), cmp_), 0),
            'a member under another name': (own + go.replace('l_f12, l_f13)', 'l_f12, rex_t13)'), (lfs + mul,), 0),
            'a member asked by a condition': (own + '\tif (cr6.eq) ' + go.lstrip() + cmp_, (lfs + mul,), 0),
            'the context\'s own register in a member that calls': (ref + go, (lfs + mul + call + kill,), 0),
            'the member calls, the register is the copy\'s own': (own + go, (lfs + mul + call + kill,), 1),
            'a loop\'s own copy is compared': (own + lfs + mul + '\tREX_LOOP_LOCAL(PPCRegister, ll_f13, l_f13);\n\tREX_LOOP_IN(ll_f13, l_f13);\n\tcr6.compare(ll_f13.f64, l_f12.f64);\n', (), 0),
            'a loop\'s own copy is multiplied': (own + lfs + '\tREX_LOOP_LOCAL(PPCRegister, ll_f13, l_f13);\n\tREX_LOOP_IN(ll_f13, l_f13);\n\tf0.f64 = REX_FMULS(ll_f13.f64, l_f12.f64);\n', (), 1),
            'old code in a comment': (own + lfs + mul + '\t// cr6.compare(l_f13.f64, l_f12.f64);\n', (), 1),
        }
        new, pch = self.floats('i5542', [c[:2] for c in cases.values()])
        for (name, (body, members, taken)), n in zip(cases.items(), new):
            with self.subTest(name):
                self.assertEqual(n.count('_FOR_SINGLES('), taken)
                back = re.sub(r'REX_LFS_FOR_SINGLES\(', 'RexSingleToDoubleShared(', re.sub(r'REX_STACK_LANE(_R)?_FOR_SINGLES\((l_v0, 2), (fb13\.u32)\)', r'REX_STACK_LANE\1(\2, RexSingleToDoubleShared(\3))', n))
                self.assertIn(body.replace('rex::ppc::SingleToDoublePure', 'RexSingleToDoubleShared' if taken else 'rex::ppc::SingleToDoublePure'), back)
        self.assertEqual(pch.count('#define REX_LFS_FOR_SINGLES('), 2)
        self.assertRegex(pch, r'#if defined\(REX_FPCR_ONE_MODE\)\n#define REX_LFS_FOR_SINGLES\(w\) double\(std::bit_cast<float>')
        self.assertRegex(pch, r'#else\n#define REX_LFS_FOR_SINGLES\(w\) rex::ppc::SingleToDoublePure\(w\)')

    def test_5543(self):
        z = '\tPPCVRegister v24{};\n\tsimde_mm_store_si128((simde__m128i*)v24.u8, REX_RO_V128W(0x82005120, 0x0000000000000000ull, 0x0000000000000000ull));\n'
        lanes = '\tsimde_mm_store_ps(l_v0.f32, RexLanesOfSingles(rex_sf0_0_, rex_sf0_8_, rex_sf0_4_, rex_sf0_0_));  // batch 11, idea 5506\n'
        mode = '\tctx.fpscr.enableFlushModeUnconditional();\n'
        ge = '\tsimde_mm_store_ps(l_v0.f32, simde_mm_cmpge_ps(simde_mm_load_ps(l_v0.f32), simde_mm_load_ps(v24.f32)));\n'
        ask = '\tcr6.setFromMask(simde_mm_load_ps(l_v0.f32), 0xF);\n'
        v23 = z.replace('v24', 'v23') + '\tPPCVRegister v24{};\n\tsimde_mm_store_si128((simde__m128i*)v24.u32, %s);\n'
        shuf = 'simde_mm_shuffle_epi32(simde_mm_load_si128((simde__m128i*)v23.u32), 0xE7)'
        cases = {
            'the shape': (z + lanes + mode + ge + ask, 1), 'without the mode line': (z + lanes + ge + ask, 1),
            'zero by a shuffle of zero': (v23 % shuf + lanes + ge + ask, 1), 'the shuffle under 5485\'s name': (v23 % ('REX_SHUF_DONE(%s)' % shuf) + lanes + ge + ask, 1),
            'not zero': (z.replace('0x0000000000000000ull)', '0x3F80000000000000ull)') + lanes + ge + ask, 0),
            'not zero any more': (z + '\tsimde_mm_store_ps(v24.f32, simde_mm_load_ps(l_v0.f32));\n' + lanes + ge + ask, 0),
            'a lane of it written': (z + '\tv24.u32[1] = r11.u32;\n' + lanes + ge + ask, 0),
            'it goes to a member': (z + '\t{ f_sub_82009000(ctx, base, s, v24); if (s.Stopped()) return; }\n' + lanes + ge + ask, 0),
            'a register of the caller': (lanes + ge + ask, 0), 'the lanes are not singles': (z + ge + ask, 0),
            'something between': (z + lanes + '\tsimde_mm_store_ps(l_v0.f32, simde_mm_load_ps(v24.f32));\n' + ge + ask, 0),
            'another vector is compared': (z + lanes + ge.replace('load_ps(l_v0', 'load_ps(l_v1') + ask, 0), 'the mask of another vector': (z + lanes + ge + ask.replace('l_v0', 'l_v1'), 0),
            'greater, not at least': (z + lanes + ge.replace('cmpge', 'cmpgt') + ask, 0), 'a label in front of the question': (z + lanes + ge + 'loc_82000010:\n' + ask, 0),
            'a lane that is an expression': (z + lanes.replace('rex_sf0_8_', 'float(f0.f64)') + ge + ask, 0),
        }
        new, pch = self.floats('i5543', [(c[0], ()) for c in cases.values()])
        for (name, (body, taken)), n in zip(cases.items(), new):
            with self.subTest(name):
                self.assertEqual(n.count('REX_ALL_GE_ZERO(cr6.lt, RexLeastSingle(RexLeastSingle(rex_sf0_0_, rex_sf0_8_), rex_sf0_4_));'), taken)
                self.assertIn(body, re.sub(r' cr6\.lt = REX_ALL_GE_ZERO\(.*\);  // batch 11, idea 5543', '', n))
        self.assertRegex(pch, r'#else\n.*RexLeastSingle.*\n#define REX_ALL_GE_ZERO\(old, least\) \(old\)\n#endif')

    def test_a_scope_with_a_label(self):
        inside = WORD(BASE + LESS)
        for name, c, taken in (('the word is asked behind the scope', '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 0);\n\t{\n' + JOIN + '\t}\n' + BASE + LESS, True), ('the load stands in the scope', '\t{\n' + JOIN + inside + '\t}\n', False)):
            with self.subTest(name):
                (old,), (new,) = self.run_rule('i5519', [c])
                self.assertEqual('r11.u64 = ' + HELD20 + ';' in new, taken)
                self.assertEqual(bare(new), old)

    def test_one_process_and_four(self):
        bodies = [s for x in SHAPE.values() for s in x] + [s for x in NOT.values() for s in x]
        rules = [r for r in step.chosen() if r[1] == 'cc']
        t = self.tree(bodies)
        one, bad1 = step.run_all(t.root, rules, 1, lambda *_: None)
        four, bad4 = step.run_all(t.root, rules, 4, lambda *_: None)
        self.assertEqual((bad1, bad4), ([], []))
        self.assertTrue(one)
        self.assertEqual(one, four)


if __name__ == '__main__':
    unittest.main(verbosity=2)
