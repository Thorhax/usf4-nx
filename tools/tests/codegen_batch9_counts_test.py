"""codegen_batch9_counts_test.py: ideas 5550b, 5552b (counted pointers whose references cancel), 5553, 5554 and 5558 (rows of interlocked adds), 5555 and 5557 (a member is told what its caller releases next; all tools/batch9/cc22.py) on small functions.

    python tools/tests/codegen_batch9_counts_test.py            (four minutes)

1. Each rule takes its own shape, a prefetch note in a loop or not.
2. Where a rule may not act it changes nothing: a fence, a call or a label between, another count's place, a register that is written, a member that does more, a mask that is none.
3. The old and the new text, compiled by the PC's clang++ and run by one thread: the same memory, registers and last references, at random counts (0, 1, all ones ...), null pointers, one object twice, objects seen at a second address, counts
   that lie in a slot. Broken forms of the helpers and of the rules are found.
4. The same with another thread that changes counts and slots at every point between two accesses, one or two steps of it: what it sees and what is left is something the old text gives, too (a store seen behind
   the add that follows it counted in, as both machines allow it). 5552b without its look is found.
5. What other threads can see by the ARMv8 memory model (all executions of small programs counted out): the pair of exclusives and the look give nothing the old loops cannot give, whatever fences stand around; without the store (5549,
   5550 and 5552 as they were first written), without the look, or with a look that does not wait for the other object's add, there is something.
6. The machine code that the helpers of 5550b, 5553 and 5554 write out, run step by step on numbers: every word gets its own add, no carry goes from one into the next.
7. One process and four give the same files.
RENUT_B9_RULES=<folder>: other rules than tools/batch9.
"""
import itertools
import os
import re
import shutil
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

CLANG = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
STOP = '\tif (s.Stopped()) return;\n'


def loop(label, hit, reg, k, note='', a='ll_r10', b='l_r10', x4='r11'):
    """an interlocked loop as tools/interlocked.py leaves it"""
    inn, out = ('\tREX_LOOP_IN(%s, %s);\n' % (a, b), '\tREX_LOOP_OUT(%s, %s);\n' % (a, b)) if a != b else ('', '')
    return ('\t{x}.s64 = {r}.s64 + 4;\n{inn}loc_{l}:\n\ts.Hit({h});\n\tREX_LOOP_BARRIER();\n{note}#if defined(REX_INTERLOCKED)\n\tea = {x}.u32;\n\tREX_INTERLOCKED_ADD({a}, {a}, reserved, ea, {k}, REX_CARD);\n'
            '\tcr0.lt = 0;\n\tcr0.gt = 0;\n\tcr0.eq = 1;\n\tcr0.so = xer.so;\n#else  // (tools/interlocked.py)\n\tea = {x}.u32;\n\treserved.u32 = *(uint32_t*)REX_RAW_ADDR(ea);\n#endif  // (tools/interlocked.py)\n'
            '\tif (__builtin_expect_with_probability(!cr0.eq, 1, 0.050)) goto loc_{l};\n\ts.Hit({h1});\n{out}').format(x=x4, r=reg, inn=inn, out=out, l=label, h=hit, h1=hit + 1, note=note, a=a, k=k)


NOTE = '\tREX_PF_TRAIL(r11.u32, 0x82002010u, 0);\n'
LOCALS = '\tstatic constexpr PPCXERRegister xer{};\n\tPPCRegister reserved{};\n\tPPCCRRegister cr0{};\n\tPPCCRRegister cr6{};\n\tPPCRegister r11{};\n\tuint32_t ea{};\n'
OWN = ', PPCRegister& l_r1, PPCRegister& l_r3, PPCRegister& l_r4, PPCRegister& l_r10, u32& rex_card_run'
ZERO = '\tr11.u64 = l_r10.u64;\n\tr11.u64 = r11.u32 & 0x3FFFFF;\n\tcr6.compare<int32_t>(r11.s32, 0, xer);\n'
GONE = '\t{ f_sub_82004000(ctx, base, s, l_r3, l_r4, l_r10); if (s.Stopped()) return; }\n'
UP = '\ts.Hit(1);\n\tREX_FUNC_PROLOGUE();\n' + LOCALS + loop('82001010', 2, 'l_r3', 1, a='l_r10', b='l_r10') + '\treturn;\n'
DOWN = '\ts.Hit(4);\n\tREX_FUNC_PROLOGUE();\n\tREX_LOOP_LOCAL(PPCRegister, ll_r10, l_r10);\n' + LOCALS + loop('82003010', 5, 'l_r3', -1) + ZERO + '\tif (!cr6.eq) return;\n\ts.Hit(7);\n' + GONE + '\treturn;\n'
TWO = lambda note='', x='r30', p='REX_VALUE_LOAD(REX_LOAD_I_U32(REX_RQ(r31)))': (
    '\tcr6.compare<uint32_t>(%s.u32, 0, xer);\n\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.500)) goto loc_82002020;\n\ts.Hit(9);\n' % x + loop('82002010', 10, x, 1, note)
    + 'loc_82002020:\n\ts.Hit(12);\n\tl_r3.u64 = %s;\n\tcr6.compare<uint32_t>(l_r3.u32, 0, xer);\n\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.500)) goto loc_82002060;\n\ts.Hit(13);\n' % p + loop('82002030', 14, 'l_r3', -1))
SET = lambda note='', p='REX_VALUE_LOAD(REX_LOAD_I_U32(REX_RQ(r31)))', d=0, more='', mask='0x3FFFFF': (
    '\ts.Hit(8);\n\tREX_FUNC_PROLOGUE();\n\tREX_LOOP_LOCAL(PPCRegister, ll_r10, l_r10);\n' + LOCALS + '\tPPCRegister r12{};\n\tPPCRegister r30{};\n\tPPCRegister r31{};\n\tREX_LR_READ(r12);\n'
    '\tREX_DEAD_LR_SAVE(BANJO_HOT_STORE_D_U32(REX_R1Z(l_r1), -8, r12.u32));\n' + STOP + '\tREX_DEAD_SAVE(BANJO_HOT_STORE_D_U64(REX_R1Z(l_r1), -24, r30.u64));\n' + STOP
    + '\tREX_DEAD_SAVE(BANJO_HOT_STORE_D_U64(REX_R1Z(l_r1), -16, r31.u64));\n' + STOP + '\tea = -112 + l_r1.u32;\n\tREX_CHAIN_STORE(BANJO_HOT_STORE_D_U32(REX_R1Z(l_r1), -112, l_r1.u32));  // stack\n' + STOP
    + '\tr30.u64 = l_r4.u64;\n\tr31.u64 = l_r3.u64;\n' + TWO(note, p=p) + ZERO.replace('0x3FFFFF', mask) + '\tif (__builtin_expect_with_probability(!cr6.eq, 1, 0.500)) goto loc_82002060;\n\ts.Hit(16);\n' + GONE
    + 'loc_82002060:\n\ts.Hit(17);\n%s\t{ BANJO_HOT_STORE_D_U32(REX_RQ(r31), %d, r30.u32); REX_CARD(r31.u64); }\n' % (more, d) + STOP
    + '\tr12.u64 = REX_LOAD_D_U32_R(REX_R1Z(l_r1), -8);\n\tREX_LR_WRITE_SAME(r12);\n\tr30.u64 = REX_LOAD_D_U64_R(REX_R1Z(l_r1), -24);\n\tr31.u64 = REX_LOAD_D_U64_R(REX_R1Z(l_r1), -16);\n\treturn;\n')
LAST = '\ts.Hit(20);\n\tdead_(l_r3.u32);\n\tl_r4.u64 += 7;\n\tl_r10.u64 ^= l_r3.u64;\n\treturn;\n'
MEMBERS = lambda note='', **kw: (('82004000', ', PPCRegister& l_r3, PPCRegister& l_r4, PPCRegister& l_r10', LAST), ('82001000', ', PPCRegister& l_r3, PPCRegister& l_r10, u32& rex_card_run', UP), ('82003000', OWN, DOWN), ('82002000', OWN, SET(note, **kw)))
ROOT_LOCALS = '\tREX_CARD_RUN_DECL\n\tPPCRegister l_r1 = ctx.r1;\n\tPPCRegister l_r3 = ctx.r3;\n\tPPCRegister l_r4 = ctx.r4;\n\tPPCRegister l_r9 = ctx.r9;\n\tPPCRegister l_r10 = ctx.r10;\n\tPPCRegister r27 = ctx.r5;\n\tPPCRegister r30 = ctx.r6;\n\tPPCRegister r31 = ctx.r7;\n\tPPCRegister r7 = ctx.r0;\n\tREX_LOOP_LOCAL(PPCRegister, ll_r10, l_r10);\n' + LOCALS.replace('static constexpr PPCXERRegister xer{}', 'PPCXERRegister xer = xer_')
OUT = '\tctx.r1 = l_r1; ctx.r3 = l_r3; ctx.r4 = l_r4; ctx.r10 = l_r10; ctx.r5 = r27; ctx.r6 = r30; ctx.r7 = r31; ctx.r0 = r7; ctx.r8 = ll_r10; ctx.r2 = l_r9; ctx.r11.u64 = r11.u64; ctx.r12.u64 = ((uint64_t)ea << 32) | reserved.u32; ctx.r9.u64 = cr0.lt | cr0.gt << 1 | cr0.eq << 2 | cr0.so << 3 | cr6.lt << 4 | cr6.gt << 5 | cr6.eq << 6 | cr6.so << 7;\n'
ARGS = 'ctx, base, s, l_r1, l_r3, l_r4, l_r10, rex_card_run'
CALL = lambda n, args=ARGS, pre='', post='': '\t{ %sf_sub_%s(%s);%s if (s.Stopped()) return; }\n' % (pre, n, args, post)
UPS = CALL('82001000', 'ctx, base, s, l_r3, l_r10, rex_card_run')
# a set in the copy's own body: r30 the new object, r31 the slot
TWICE = lambda mid='', x='r30', second=None: ('\tcr6.compare<uint32_t>(r30.u32, 0, xer);\n\tif (cr6.eq) goto loc_82005110;\n\ts.Hit(31);\n' + loop('82005100', 32, 'r30', 1) + 'loc_82005110:\n\ts.Hit(34);\n\tBANJO_HOT_STORE_D_U32(REX_R1Z(l_r1), 80, r27.u32);\n' + STOP
                              + '\tBANJO_HOT_STORE_D_U32(REX_R1Z(l_r1), 84, r30.u32);\n' + STOP + mid + '\tcr6.compare<uint32_t>(%s.u32, 0, xer);\n\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.500)) goto loc_82005130;\n\ts.Hit(35);\n' % x + (second or loop('82005120', 36, x, 1)) + 'loc_82005130:\n\ts.Hit(38);\n')
AT = lambda r, d: '\t%s.s64 = -2095644672;\n\t%s.s64 = %s.s64 + %d;\n' % (r, r, r, d)      # 0x83170000 + d
def count(label, hit, ad, t, v, k, note=''):
    """an add to a counter at a known place"""
    return loop(label, hit, 'r0', k, note, 'TT', 'TT').split('\n', 1)[1].replace('ea = r11.u32', 'ea = %s.u32' % ad).replace('REX_INTERLOCKED_ADD(TT, TT,', 'REX_INTERLOCKED_ADD(%s, %s,' % (t, v))
ROW = lambda mid='', d=2628, k3='r31.s64', at='l_r3': (
    AT(at, 2632) + count('82005200', 41, at, 'l_r4', 'l_r10', 'r30.s64', NOTE.replace('r11.u32', at + '.u32')) + '\tr27.u64 = l_r10.u64;\n' + mid + '\tll_r10.s64 = 0;\n' + count('82005210', 43, at, 'l_r10', 'r11', 'll_r10.s64') + AT('l_r4', d) + count('82005220', 45, 'l_r4', 'r11', 'r11', k3)
    + '\tr7.u64 = r11.u64;\n' + AT('r27', 2636) + count('82005230', 47, 'r27', 'r11', 'll_r10', '-1') + AT('l_r3', 2668) + count('82005240', 49, 'l_r3', 'l_r10', 'r30', '1') + AT('l_r3', 2664) + count('82005250', 51, 'l_r3', 'l_r4', 'll_r10', 'r7.s64')
    + loop('82005260', 53, 'r31', 1) + loop('82005270', 55, 'r31', -1))
# 5555, 5557: a release that calls on, a set of a counted word, a member that copies a counted pointer out, a member that gives its argument back
SAVES = lambda size, *regs: ('\tPPCRegister r12{};\n\tPPCRegister r28{};\n\tPPCRegister r29{};\n\tPPCRegister r30{};\n\tPPCRegister r31{};\n\tREX_LR_READ(r12);\n\tREX_DEAD_LR_SAVE(BANJO_HOT_STORE_D_U32(REX_R1Z(l_r1), -8, r12.u32));\n' + STOP
                             + ''.join('\tREX_DEAD_SAVE(BANJO_HOT_STORE_D_U64(REX_R1Z(l_r1), -%d, %s.u64));\n' % (16 + 8 * i, x) + STOP for i, x in enumerate(regs)) + '\tea = -%d + l_r1.u32;\n\tREX_CHAIN_STORE(BANJO_HOT_STORE_D_U32(REX_R1Z(l_r1), -%d, l_r1.u32));  // stack\n' % (size, size) + STOP)
BACK = lambda *regs: '\tr12.u64 = REX_LOAD_D_U32_R(REX_R1Z(l_r1), -8);\n\tREX_LR_WRITE_SAME(r12);\n' + ''.join('\t%s.u64 = REX_LOAD_D_U64_R(REX_R1Z(l_r1), -%d);\n' % (x, 16 + 8 * i) for i, x in enumerate(regs)) + '\treturn;\n'
HEAD_ = '\tREX_FUNC_PROLOGUE();\n\tREX_LOOP_LOCAL(PPCRegister, ll_r10, l_r10);\n' + LOCALS
NULL = lambda r, l: '\tcr6.compare<uint32_t>(%s.u32, 0, xer);\n\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.500)) goto %s;\n' % (r, l)
RELEASE = '\ts.Hit(60);\n' + HEAD_ + SAVES(96, 'r31') + '\tr31.u64 = l_r3.u64;\n' + loop('82006010', 61, 'r31', -1) + '\tr11.u64 = l_r10.u64;\n\tcr6.compare<int32_t>(r11.s32, 0, xer);\n\tif (!cr6.eq) goto loc_82006020;\n\ts.Hit(63);\n\tl_r3.u64 = r31.u64;\n' + GONE + 'loc_82006020:\n\ts.Hit(64);\n' + BACK('r31')
ASSIGN = ('\ts.Hit(65);\n' + HEAD_ + SAVES(112, 'r31', 'r30') + '\tr31.u64 = l_r3.u64;\n\tr30.u64 = REX_VALUE_LOAD(REX_LOAD_U32(l_r4.u32));\n\tREX_PF_TRAIL(r31.u32 + 0, 0x82007014u, 0);\n\tr11.u64 = REX_LOAD_I_U32(REX_RQ(r31));\n\tcr6.compare<uint32_t>(r30.u32, r11.u32, xer);\n\tif (cr6.eq) goto loc_82007040;\n\ts.Hit(66);\n'
          + NULL('r30', 'loc_82007020') + '\ts.Hit(67);\n' + loop('82007010', 68, 'r30', 1) + 'loc_82007020:\n\ts.Hit(70);\n\tl_r3.u64 = REX_LOADV_D_U32(r31.u32, 0);\n' + NULL('l_r3', 'loc_82007030') + '\ts.Hit(71);\n' + CALL('82006000', pre='ctx.r2 = l_r4; ', post=' l_r4 = ctx.r2;')
          + 'loc_82007030:\n\ts.Hit(72);\n\t{ BANJO_HOT_STORE_D_U32(REX_RQ(r31), 0, r30.u32); REX_CARD(r31.u64); }\n' + STOP + 'loc_82007040:\n\ts.Hit(73);\n\tl_r3.u64 = r31.u64;\n' + BACK('r31', 'r30'))
GET = lambda d=4, tail='': ('\ts.Hit(74);\n' + HEAD_ + SAVES(128) + '\tl_r1.u64 = l_r1.u64 - 128;  // game-code idea 41  // stack\n\tr30.u64 = l_r3.u64;\n\tr31.u64 = REX_ONE_SUM(l_r1.s64 + 0);\n\tr28.u64 = REX_ONE_SUM(l_r4.s64 + 28);\n\tr29.u64 = REX_ONE_SUM(r30.s64 + %d);\n\tr11.u64 = l_r10.u32 & 7 ? 0 : l_r10.u32 >> 3;\n' % d
                            + '\tBANJO_HOT_STORE_D_U32(REX_RQ(r30), 0, r11.u32);\n' + STOP + '\tBANJO_HOT_STORE_D_U32(REX_RQ(r29), 0, r11.u32);\n' + STOP + '\tcr6.compare<uint32_t>(l_r10.u32 & 0xF0, 0, xer);\n\tif (cr6.eq) goto loc_82008020;\n\ts.Hit(75);\n'
                            + '\tl_r10.u64 = REX_LOAD_D_U32(REX_RQ(r28), 0);\n\tBANJO_HOT_STORE_D_U32(REX_RQ(r30), 0, l_r10.u32);\n' + STOP + '\tl_r4.u64 = REX_ONE_SUM(r28.s64 + 4);\n\tl_r3.u64 = r29.u64;\n' + CALL('82007000') + tail + 'loc_82008020:\n\ts.Hit(76);\n\tl_r3.u64 = r30.u64;\n\tl_r1.s64 = r31.s64 + 128;\n\treturn;\n')
ASK = lambda zero='0', more='': ('\ts.Hit(77);\n' + HEAD_ + SAVES(144) + '\tl_r1.u64 = l_r1.u64 - 144;  // game-code idea 41  // stack\n\tr28.u64 = l_r4.u64;\n\tr31.u64 = REX_ONE_SUM(l_r1.s64 + 0);\n\tcr6.compare<uint32_t>(l_r10.u32 & 7, 0, xer);\n\tif (cr6.eq) goto loc_82009020;\n\ts.Hit(78);\n'
                                 + '\tl_r3.u64 = REX_VALUE_LOAD(REX_LOAD_D_U32(REX_RQ(r28), 4));\n' + NULL('l_r3', 'loc_8200900C') + '\ts.Hit(79);\n' + CALL('82006000', pre='ctx.r2 = l_r4; ', post=' l_r4 = ctx.r2;') + more + 'loc_8200900C:\n\ts.Hit(80);\n\tl_r3.s64 = %s;\nloc_82009010:\n\tREX_FORGET();\n\ts.Hit(81);\n\tl_r1.s64 = r31.s64 + 144;\n\treturn;\n' % zero
                                 + 'loc_82009020:\n\ts.Hit(82);\n\tl_r3.u64 = REX_VALUE_LOAD(REX_LOAD_D_U32(REX_RQ(r28), 4));\n' + NULL('l_r3', 'loc_82009030') + '\ts.Hit(83);\n' + CALL('82006000') + 'loc_82009030:\n\ts.Hit(84);\n\tl_r3.s64 = 1;\n\tgoto loc_82009010;\n')
ADD = '\ts.Hit(85);\n\tREX_FUNC_PROLOGUE();\n' + LOCALS + '\tr11.s64 = -2095644672;\n\tl_r10.u64 = REX_VALUE_LOAD(((uint32_t)(l_r3.u32 << 2)));\n\tr11.s64 = r11.s64 + 2624;\n\tr11.u64 = (uint32_t)(r11.u32 + l_r10.u32);\n' + count('8200A010', 86, 'r11', 'l_r9', 'l_r8', 'l_r4.s64') + '\tl_r3.s64 = 0;\n\treturn;\n'
SMART = lambda get=None, ask=None, assign=ASSIGN, release=RELEASE: (('82004000', ', PPCRegister& l_r3, PPCRegister& l_r4, PPCRegister& l_r10', LAST), ('82006000', OWN, release), ('82007000', OWN, assign), ('82008000', OWN, get or GET()), ('82009000', OWN, ask or ASK()),
                                                                    ('8200A000', ', PPCRegister& l_r3, PPCRegister& l_r4, PPCRegister& l_r8, PPCRegister& l_r9, PPCRegister& l_r10, u32& rex_card_run', ADD))
DROP = lambda mid='', d=84, load='REX_LOAD_U32(r11.u32)': '\tl_r4.u64 = r27.u64;\n\tl_r3.u64 = REX_ONE_SUM(l_r1.s64 + 80);\n\trex_card_run = 0;\n' + CALL('82008000') + '\tr11.u64 = l_r3.u64;\n' + mid + '\tl_r3.u64 = REX_VALUE_LOAD(REX_LOAD_D_U32(REX_RQZ(l_r1), %d));\n\tcr6.compare<uint32_t>(l_r3.u32, 0, xer);\n\tr31.u64 = %s;\n' % (d, load) + '\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.500)) goto loc_82005210;\n\ts.Hit(87);\n' + CALL('82006000') + 'loc_82005210:\n\ts.Hit(88);\n'
BYVALUE = lambda mid='', at='', y='r30': ('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r27), 28);\n\tBANJO_HOT_STORE_D_U32(REX_R1Z(l_r1), 84, r11.u32);\n\tl_r4.u64 = REX_ONE_SUM(l_r1.s64 + 80);\n' + CALL('82009000') + '\tr11.u64 = l_r3.u32 & 0xFF;\n\tcr6.compare<uint32_t>(r11.u32, 0, xer);\n' + mid + '\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.500)) goto loc_82005310;\n\ts.Hit(89);\n'
                                          + '\t{ BANJO_HOT_STORE_D_U32(REX_RQ(r27), 4, r31.u32); REX_CARD(r27.u64); }\nloc_82005310:\n\ts.Hit(90);\n' + at + NULL(y, 'loc_82005320') + '\ts.Hit(91);\n\tl_r3.u64 = %s.u64;\n' % y + CALL('82006000') + 'loc_82005320:\n\ts.Hit(92);\n')
ADDS = lambda a=4, b=5, mid='', second='r31.u64': ('\tl_r4.u64 = r30.u64;\n\tl_r3.s64 = %d;\n%s\tl_r4.u64 = %s;\n\tl_r3.s64 = %d;\n%s' % (a, CALL('8200A000', ADDARGS) + mid, second, b, CALL('8200A000', ADDARGS)))
ADDARGS = 'ctx, base, s, l_r3, l_r4, ctx.r8, l_r9, l_r10, rex_card_run'
PAIR = '\tcr6.compare<uint32_t>(r30.u32, 0, xer);\n\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.500)) goto loc_82005020;\n\ts.Hit(21);\n\tl_r3.u64 = r30.u64;\n' + UPS + '\tl_r3.u64 = r30.u64;\n' + CALL('82003000') + 'loc_82005020:\n\ts.Hit(22);\n'
SWAP = lambda first=UPS, mid='', between='', last=CALL('82003000'), second='\tl_r4.u64 = r30.u64;\n\tl_r3.s64 = r27.s64 + 28;\n': (
    '\tr30.u64 = REX_VALUE_LOAD(REX_LOAD_D_U32(REX_RQ(r27), 32));\n\tcr6.compare<uint32_t>(r30.u32, 0, xer);\n\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.500)) goto loc_82005010;\n\ts.Hit(23);\n\tl_r3.u64 = r30.u64;\n' + first
    + 'loc_82005010:\n\ts.Hit(24);\n\tl_r3.s64 = r27.s64 + 32;\n\tl_r4.u64 = REX_VALUE_LOAD(REX_LOAD_D_U32(REX_RQ(r27), 28));\n' + mid + CALL('82002000', pre='ctx.r8 = r31; ', post=' ctx.r2 = ctx.r8;') + between + second + CALL('82002000')
    + '\tcr6.compare<uint32_t>(r30.u32, 0, xer);\n\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.500)) goto loc_82005040;\n\ts.Hit(25);\n\tl_r3.u64 = r30.u64;\n' + last + 'loc_82005040:\n\ts.Hit(26);\n')
HEAD = '[[gnu::always_inline]] static inline void f_sub_%s(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s%s)'


def copy(body, members=None, name='82005000'):
    m = MEMBERS() if members is None else members
    return ('#pragma once\n' + ''.join('template <class S>\n' + HEAD % (n, p) + ';\n' for n, p, _ in m) + ''.join('template <class S>\n' + HEAD % (n, p) + ' {\n' + t + '}\n\n' for n, p, t in m)
            + 'template <class S>\n' + HEAD % (name, '') + ' {\n' + ROOT_LOCALS + body + OUT + '\treturn;\n}\n\n')


SHIM = r'''#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <set>
#include <string>
typedef uint32_t u32; typedef uint8_t u8; typedef uint64_t q64;
struct PPCRegister { union { uint64_t u64 = 0; int64_t s64; uint32_t u32; int32_t s32; }; };
struct PPCXERRegister { u8 so = 0; };
struct PPCCRRegister { u8 lt = 0, gt = 0, eq = 0, so = 0; template <class T> void compare(T a, T b, const PPCXERRegister& x) { lt = a < b; gt = a > b; eq = a == b; so = x.so; } };
struct PPCContext { PPCRegister r0, r1, r2, r3, r4, r5, r6, r7, r8, r9, r10, r11, r12; };
struct G { void Hit(int) {} bool Open() { return false; } bool Stopped() { return false; } };
static u8 M[0x1000]; static u32 dead[16]; static int nd, pairs, clock_; static PPCXERRegister xer_; static uint8_t* base = M;
// the other thread: two steps at most, each in front of one of the accesses
struct Step { int at, what; u32 where, value; }; static Step F[2]; static int nf, fi; static u32 seen[2];
#define RAW(a) (M + ((u32)(a) & 0xFFF))
static void other(const Step& f, int i) { u32* p = (u32*)RAW(f.where); seen[i] = __builtin_bswap32(*p); *p = __builtin_bswap32(f.what ? f.value : seen[i] + f.value); }
static void tick() { while (fi < nf && F[fi].at <= clock_) { other(F[fi], fi); ++fi; } ++clock_; }
static void flush();
static u32 word(u32 a) { flush(); tick(); return __builtin_bswap32(*(u32*)RAW(a)); }
static void keep(u32 a, u32 v);
static void put(u32 a, u32 v) { flush(); keep(a, v); }
static void dead_(u32 a) { const u32 c = word(a + 4); dead[nd++ & 7] = a; dead[8 + (nd & 7)] = c; *(u32*)RAW(a + 12) = 0xDEADDEADu; }
// late: a store may be seen behind the next interlocked add on another word (no fence stands between them; the 360 and the Switch both do that)
static bool late, kept; static u32 kept_at, kept_word; static void flush() { if (kept) { kept = false; tick(); *(u32*)RAW(kept_at) = __builtin_bswap32(kept_word); } }
static u32 pair_(u32 a, int k) { tick(); u32* p = (u32*)RAW(a); const u32 o = *p; *p = __builtin_bswap32(__builtin_bswap32(o) + k); ++pairs; return o; }
static void keep(u32 a, u32 v) { if (late) { kept = true; kept_at = a; kept_word = v; } else { tick(); *(u32*)RAW(a) = __builtin_bswap32(v); } }
static u32 pair(u32 a, int k) { if (kept && (((a - kept_at) + 3) & 0xFFF) < 7) flush(); const u32 o = pair_(a, k); flush(); return o; }
#define REX_CTX_NAME ctx
#define REX_CARD_RUN_DECL u32 rex_card_run = 0;
#define REX_RAW_ADDR(a) RAW(a)
#define REX_RQ(r) (r).u32
#define REX_R1Z(r) (r).u32
#define REX_VALUE_LOAD(x) (x)
#define REX_FUNC_PROLOGUE() ((void)0)
#define REX_LOOP_LOCAL(T, a, b) T a
#define REX_LR_READ(r) (r).u64 = 0x82787640u
#define REX_LR_WRITE_SAME(r) ((void)0)
#define REX_DEAD_LR_SAVE(x) x
#define REX_DEAD_SAVE(x) x
#define REX_CHAIN_STORE(x) x
#define REX_RQZ(r) (r).u32
#define REX_ONE_SUM(x) (x)
#define REX_FORGET() ((void)0)
#define REX_LOAD_U32(a) word(a)
#define REX_LOADV_D_U32(b, d) word((b) + (d))
#define REX_LOAD_I_U32(a) word(a)
#define REX_LOAD_D_U32(b, d) word((b) + (d))
#define REX_LOAD_D_U32_R(b, d) __builtin_bswap32(*(u32*)RAW((b) + (d)))
#define REX_LOAD_D_U64_R(b, d) __builtin_bswap64(*(q64*)RAW((b) + (d)))
#define BANJO_HOT_STORE_D_U32(b, d, v) ((d) < 0 ? (void)(*(u32*)RAW((b) + (d)) = __builtin_bswap32(v)) : put((b) + (d), v))
#define BANJO_HOT_STORE_D_U64(b, d, v) (*(q64*)RAW((b) + (d)) = __builtin_bswap64(v))
#define REX_LOOP_BARRIER() ((void)0)
#define REX_LOOP_IN(a, b) a = b
#define REX_LOOP_OUT(a, b) b = a
#define REX_PF_TRAIL(a, b, c) ((void)0)
#define REX_CARD(x) ((void)0)
#define REX_GUEST_CAS_ORDER @ORDER@
#define REX_IL_STRICT_ @STRICT@
#define REX_INTERLOCKED 1
#define REX_INTERLOCKED_ADD(T, S_, RES, EA, K, CARD) do { (RES).u32 = pair(EA, K); (T).u64 = __builtin_bswap32((RES).u32); (S_).s64 = (T).s64 + (K); } while (0)
#define REX_COUNT_TOUCHED(EA) pair(EA, 0)
static u32 one_row(u32 a, u32 k) { return __builtin_bswap32(pair(a, (int)k)); }
static void row(u32 a, int n, const u32* k, u32* was) { flush(); tick(); if (a & (4 * n - 1)) dead[nd++ & 7] = ~a; for (int i = 0; i < n; ++i) { u32* p = (u32*)RAW(a + 4 * i); was[i] = __builtin_bswap32(*p); *p = __builtin_bswap32(was[i] + k[i]); } ++pairs; }
static u32 down2(u32 a) { if (kept && (((a - kept_at) + 3) & 0xFFF) < 7) flush(); tick(); u32* p = (u32*)RAW(a); const u32 w = __builtin_bswap32(*p); *p = __builtin_bswap32(w == 1 ? w : w - 2); ++pairs; flush(); return w; }
#define REX_COUNT_DOWN2(EA) down2(EA)
#define REX_ROW_1(EA, K) one_row(EA, K)
#define REX_ROW_8(EA, K0, K1) ({ const u32 k_[2] = {(u32)(K0), (u32)(K1)}; u32 w_[2]; row(EA, 2, k_, w_); (uint64_t)w_[0] << 32 | w_[1]; })
#define REX_ROW_16(A, B, EA, K0, K1, K2, K3) do { const u32 k_[4] = {(u32)(K0), (u32)(K1), (u32)(K2), (u32)(K3)}; u32 w_[4]; row(EA, 4, k_, w_); A = (uint64_t)w_[0] << 32 | w_[1]; B = (uint64_t)w_[2] << 32 | w_[3]; } while (0)
#define REX_COUNT_LOOK(EA, AFTER) (flush(), tick(), *(u32*)RAW(EA))
@PCH@
'''
MAIN = r'''
struct State { u8 m[0x1000]; PPCContext c; u8 so; };
typedef std::string Out;
template <class T> static Out run(T&& f, const State& s, int* spared) {
  memcpy(M, s.m, sizeof M); PPCContext c = s.c; xer_.so = s.so; nd = pairs = clock_ = fi = 0; memset(dead, 0, sizeof dead); memset(seen, 0, sizeof seen); G g; f(c, M, g); flush(); const int n = clock_; clock_ = 1 << 20; tick(); clock_ = n; if (spared) *spared = pairs;
  Out o((const char*)M, sizeof M); o.append((const char*)&c, sizeof c); o.append((const char*)dead, sizeof dead); o.append((const char*)seen, sizeof seen); o.push_back((char)nd); return o;
}
int main(int argc, char** argv) {
  const int N = atoi(argv[1]), others = atoi(argv[2]); srand(11); int fails = 0, deaths = 0, same = 0; long spared = 0; auto was_ = [](PPCContext& c, u8* b, G& g) { was::f_sub_82005000(c, b, g); }; auto now_ = [](PPCContext& c, u8* b, G& g) { now::f_sub_82005000(c, b, g); };
  const u32 counts[] = {0, 1, 1, 1, 2, 2, 3, 5, 0x3FFFFE, 0x3FFFFF, 0x400000, 0x400001, 0x7FFFFF, 0xFFFFFFFFu, 0xFFC00001u, 0x7FFFFFFFu, 0x80000000u}, hi[] = {0, 0, 0, 0x40000000u, 0xA0000000u};
  for (int k = 0; k < N; ++k) {
    static State s; for (int i = 0; i < 0x1000; i += 4) *(u32*)(s.m + i) = rand() * 2654435761u; auto q = [] { return ((q64)rand() << 33) ^ ((q64)rand() << 15) ^ rand(); };
    for (int i = 0; i < 13; ++i) (&s.c.r0)[i].u64 = q(); s.so = rand() & 1; s.c.r1.u64 = 0xE00 + 16 * (rand() % 16); const u32 slot = 0x800 + 4 * (rand() % 32) + hi[rand() % 5];
    u32 ob[2]; for (auto& x : ob) { x = rand() % 12 ? 0x100 + 64 * (rand() % 16) : 0; if (x) x += hi[rand() % 5]; }
    if (rand() % 6 == 0) ob[0] = s.c.r1.u32 + 80 - 11 + rand() % 24;  // (a count in or beside the frame's words)
    if (rand() % 8 == 0) { ob[0] = s.c.r1.u32 - 300 + rand() % 400; if (rand() & 1) ob[1] = ob[0]; }  // (or where a member keeps its own)
    if (rand() % 3 == 0) ob[1] = ob[0]; if (rand() % 16 == 0 && ob[0]) ob[1] = ob[0] ^ 0x40000000u;
    if (rand() % 8 == 0) { const u32 x = (slot + 28 * (rand() & 1) + 4 * (rand() & 1)) - 8 + rand() % 16; ob[rand() & 1] = x; if (rand() & 1) ob[0] = ob[1] = rand() & 1 ? x : x ^ 0x40000000u; }  // (a count in or beside a slot)
    auto w = [&](u32 a) { return (u32*)(s.m + (a & 0xFFF)); }; for (u32 x : ob) if (x) *w(x + 4) = __builtin_bswap32(counts[rand() % (others ? 8 : 17)]);
    *w(slot + 32) = __builtin_bswap32(ob[0]); *w(slot + 28) = __builtin_bswap32(ob[1]); *w(slot) = __builtin_bswap32(ob[1]);
    s.c.r5.u64 = (rand() & 1 ? (q64)rand() << 32 : 0) | slot; s.c.r6.u64 = (rand() & 1 ? (q64)rand() << 32 : 0) | ob[0]; s.c.r7.u64 = (rand() & 1 ? (q64)rand() << 32 : 0) | slot; same += ob[0] && ob[0] == ob[1];
    if (!others) { int p0, p1; nf = 0; const Out a = run(was_, s, &p0); deaths += nd > 0; const Out b = run(now_, s, &p1); spared += p0 - p1; if (a != b && !fails++) printf("objects %x %x slot %x\n", ob[0], ob[1], slot); continue; }
    nf = 1 + rand() % others; for (int i = 0; i < nf; ++i) { const u32 x = ob[rand() & 1]; if (rand() % 3 == 0) F[i] = {0, rand() & 1, 0xA40u + 4 * (rand() % 12), (u32)rand()}; else if (x && rand() % 4) F[i] = {0, 0, x + 4, rand() & 1 ? 1u : ~0u}; else F[i] = {0, 1, slot + (rand() % 3 == 0 ? 0 : rand() & 1 ? 28 : 32), rand() & 1 ? ob[0] : ob[1]}; }
    std::set<Out> A; const int L = 24; bool bad = false;
    for (int i = 0; i < L; ++i) for (int j = i; j < (nf > 1 ? L : i + 1); ++j) { F[0].at = i; F[1].at = j; late = false; A.insert(run(was_, s, nullptr)); late = true; A.insert(run(was_, s, nullptr)); late = false; }
    for (int i = 0; i < L && !bad; ++i) for (int j = i; j < (nf > 1 ? L : i + 1); ++j) { F[0].at = i; F[1].at = j; if (!A.count(run(now_, s, nullptr))) { bad = true; break; } }
    if (bad && !fails++) printf("objects %x %x slot %x, steps %d at %d, %d at %d\n", ob[0], ob[1], slot, F[0].what, F[0].at, F[1].what, F[1].at);
  }
  printf("%d runs, one object twice in %d, %d with a last reference gone, %ld interlocked adds spared, %d differ\n", N, same, deaths, spared, fails); return fails ? 1 : 0;
}
'''
READ_ONCE = '*(u32*)RAW(ea)'


class TestCounts(unittest.TestCase):
    def setUp(self):
        self.made = []
        sys.setrecursionlimit(10000)

    def tearDown(self):
        for d in self.made:
            shutil.rmtree(d, ignore_errors=True)

    def tree(self, texts):
        tmp = tempfile.mkdtemp(prefix='b9c_').replace('\\', '/')
        self.made.append(tmp)
        os.makedirs(tmp + '/app/generated/hot')
        with open(tmp + '/app/generated/renut_pch.h', 'w', newline='') as f:
            f.write('#pragma once\n')
        for i, t in enumerate(texts):
            with open(tmp + '/app/generated/hot/n_%08X.h' % (0x82010000 + i), 'w', newline='') as f:
                f.write(t)
        return tmp

    def run_rule(self, rules, texts, jobs=1):
        root = self.tree(texts)
        chosen = [r for r in step.chosen() if any(r[0] == x for x in rules)]
        self.assertEqual(len(chosen), len(rules))
        now, bad = step.run_all(root, chosen, jobs, lambda *_: None)
        self.assertEqual(bad, [])
        now = {k.replace('\\', '/').lower(): v.decode() for k, v in now.items()}
        get = lambda p, old: now.get((root + p).lower(), old)
        return [get('/app/generated/hot/n_%08X.h' % (0x82010000 + i), t) for i, t in enumerate(texts)], get('/app/generated/renut_pch.h', '')

    CASES = {'i5553': TWICE(), 'i5554': ROW(), 'i5550b': PAIR, 'i5552b': SWAP(), 'i5552b, its own reference kept': SWAP(last=''), 'i5555': DROP(), 'i5555, the member writes elsewhere': DROP(d=84), 'i5557': BYVALUE(), 'i5558': ADDS(), 'i5558, over the end of a block': ADDS(5, 6)}
    WITH = {'i5555': SMART(), 'i5555, the member writes elsewhere': SMART(GET(8)), 'i5557': SMART(), 'i5558': SMART(), 'i5558, over the end of a block': SMART()}

    def test_shapes(self):
        for note in ('', NOTE):
            (b, c), pch = self.run_rule(['i5550b', 'i5552b'], [copy(PAIR, MEMBERS(note)), copy(SWAP(), MEMBERS(note))])
            self.assertEqual((b.count('idea 5550b: '), b.count('f_sub_8E003000(')), (1, 3))
            self.assertEqual((c.count('idea 5552b: the object'), c.count('f_sub_8D002000('), c.count('f_sub_8C002000(')), (1, 3, 3))
            self.assertEqual(pch.count('#define REX_COUNT_TOUCHED(EA) ({'), 1)

    def test_left_alone(self):
        up, down, fence = UPS, CALL('82003000'), '\tREX_GUEST_LWSYNC();\n'
        m = dict((n, (n, p, t)) for n, p, t in MEMBERS())
        with_ = lambda n, t: tuple((k, p, t if k == n else x) for k, p, x in MEMBERS())
        pairs = {
            'a fence between': copy(PAIR.replace(up, up + fence)), 'a fence in the first': copy(PAIR, with_('82001000', UP.replace('\treturn;\n', fence + '\treturn;\n'))),
            'a fence in front of the second add': copy(PAIR, with_('82003000', DOWN.replace('\tr11.s64 = l_r3.s64 + 4;', fence + '\tr11.s64 = l_r3.s64 + 4;'))), 'another object': copy(PAIR.replace('\tl_r3.u64 = r30.u64;\n' + down, '\tl_r3.u64 = r27.u64;\n' + down)),
            'a label between': copy(PAIR.replace(up, up + 'loc_82005014:\n')), 'counts at two places': copy(PAIR, with_('82003000', DOWN.replace('l_r3.s64 + 4', 'l_r3.s64 + 8'))),
            'two at once': copy(PAIR, with_('82001000', UP.replace('ea, 1, REX_CARD', 'ea, 2, REX_CARD'))), 'the first says more': copy(PAIR, with_('82001000', UP.replace('\treturn;\n', '\tl_r3.u64 = l_r10.u64;\n\treturn;\n'))),
            'a hand-over with the first': copy(PAIR.replace(up, up.replace('{ f_', '{ ctx.r8 = l_r10; f_')))}
        got, _ = self.run_rule(['i5550b'], list(pairs.values()))
        for (name, old), new in zip(pairs.items(), got):
            with self.subTest(name):
                self.assertEqual(new, old)
        sw = {'a fence between': copy(SWAP(between=fence)), 'a fence behind the first add': copy(SWAP(mid=fence)), 'a load between': copy(SWAP(between='\tr31.u64 = REX_LOAD_I_U32(REX_RQ(r27));\n')), 'a call between': copy(SWAP(between='\tsub_82009000(ctx, base);\n')),
              'no reference of its own': copy(SWAP(first='')), 'another object goes on': copy(SWAP(second='\tl_r4.u64 = r31.u64;\n\tl_r3.s64 = r27.s64 + 28;\n')), 'its register is written': copy(SWAP(between='\tr30.u64 = r31.u64;\n')),
              'the member stores more': copy(SWAP(), MEMBERS(more='\t{ BANJO_HOT_STORE_D_U32(REX_RQ(r30), 4, r31.u32); REX_CARD(r30.u64); }\n')), 'the member reads more': copy(SWAP(), MEMBERS(more='\tl_r4.u64 = REX_LOAD_I_U32(REX_RQ(r30));\n')),
              'the member has a fence': copy(SWAP(), MEMBERS(more=fence)), 'it stores elsewhere': copy(SWAP(), MEMBERS(d=4)), 'no mask of low bits': copy(SWAP(), MEMBERS(mask='0x3FFFF0'))}
        got, _ = self.run_rule(['i5552b'], list(sw.values()))
        for (name, old), new in zip(sw.items(), got):
            with self.subTest(name):
                self.assertEqual(new, old)

        load, store = '\tl_r10.u64 = REX_LOAD_I_U32(REX_RQ(r27));\n', '\t{ BANJO_HOT_STORE_D_U32(REX_RQ(r27), 0, r30.u32); REX_CARD(r27.u64); }\n'
        two = {'a fence between': TWICE(fence), 'a store that others see': TWICE(store), 'a load': TWICE(load), 'a call': TWICE('\tsub_82009000(ctx, base);\n'), 'another object': TWICE(x='r31'), 'another place': TWICE(second=loop('82005120', 36, 'r30', 1).replace('+ 4', '+ 8')),
               'its register is written': TWICE('\tr30.u64 = r31.u64;\n'), 'the sum is read': TWICE('\tr31.u64 = ll_r10.u64;\n\tll_r10.u64 = r31.u64;\n'), 'a frame that moves': TWICE('\tl_r1.u64 = l_r3.u64;\n')}
        got, _ = self.run_rule(['i5553'], [copy(b, ()) for b in two.values()])
        for (name, old), new in zip(two.items(), got):
            with self.subTest('5553: ' + name):
                self.assertEqual(new, copy(old, ()))
        self.assertEqual(self.row_sizes(ROW()), [4, 2, 2])
        for name, body, sizes in (('a fence', ROW(fence), [2, 2, 2]), ('a load', ROW(load), [2, 2, 2]), ('a store', ROW(store), [2, 2, 2]), ('a test', ROW('\tif (cr6.eq) goto loc_82005220;\n'), [2, 2, 2]), ('another block', ROW(d=2644), [2, 2, 2]), ('no aligned word', ROW(d=2630), [2, 2, 2]),
                                  ('a number made on the way', ROW(k3='l_r10.s64'), [2, 2, 2, 2]), ('a place from memory', ROW(at='r31').replace(AT('r31', 2632), ''), [2, 2, 2, 2])):
            with self.subTest('5554: ' + name):
                self.assertEqual(self.row_sizes(body), sizes)

        smart = {'5555': ('i5555', {'as it is': (DROP(), SMART(), 1), 'a fence between': (DROP(fence), SMART(), 0), 'a load of others between': (DROP(load), SMART(), 0), 'a store between': (DROP(store), SMART(), 0), 'the returned place read further on': (DROP(load='REX_LOAD_D_U32(REX_RQZ(r11), 16)'), SMART(), 0),
                                    'another word of the frame': (DROP(d=96), SMART(), 0), 'the member goes on': (DROP(), SMART(GET(tail=store.replace('r27', 'r28'))), 0), 'the member has a fence behind it': (DROP(), SMART(GET(tail=fence)), 0), 'a fence in the set': (DROP(), SMART(assign=ASSIGN.replace('loc_82007020:\n', 'loc_82007020:\n' + fence)), 0),
                                    'a fence in the release': (DROP(), SMART(release=RELEASE.replace('\tr31.u64 = l_r3.u64;\n', '\tr31.u64 = l_r3.u64;\n' + fence, 1)), 0), 'counts at two places': (DROP(), SMART(release=RELEASE.replace('r31.s64 + 4', 'r31.s64 + 8')), 0), 'the set does more': (DROP(), SMART(assign=ASSIGN.replace('loc_82007040:\n', store.replace('r27', 'r30') + 'loc_82007040:\n')), 0)}),
                 '5557': ('i5557', {'as it is': (BYVALUE(), SMART(), 1), 'a fence between': (BYVALUE(fence), SMART(), 0), 'a fence in front of the second': (BYVALUE(at=fence), SMART(), 0), 'a load between': (BYVALUE(load), SMART(), 0), 'the member returns 2': (BYVALUE(), SMART(ask=ASK('2')), 0), 'the member goes on': (BYVALUE(), SMART(ask=ASK(more=store.replace('r27', 'r28'))), 0),
                                    'the member has a fence behind it': (BYVALUE(), SMART(ask=ASK(more=fence)), 0)}),
                 '5558': ('i5558', {'as it is': (ADDS(), SMART(), 1), 'a fence between': (ADDS(mid=fence), SMART(), 0), 'a load between': (ADDS(mid=load), SMART(), 0), 'the first sum is added': (ADDS(second='l_r9.u64'), SMART(), 0), 'the argument of the first': (ADDS(second='l_r3.u64'), SMART(), 0)})}
        for idea, (rule, D) in smart.items():
            got, _ = self.run_rule([rule], [copy(b, m) for b, m, k in D.values()])
            for (name, (b, m, k)), new in zip(D.items(), got):
                with self.subTest(idea + ': ' + name):
                    self.assertEqual(new.count('batch 11, idea ' + idea), k)
                    self.assertTrue(k or new == copy(b, m))

    def row_sizes(self, body):
        (new,), _ = self.run_rule(['i5554'], [copy(body, ())])
        return [int(x) for x in re.findall(r'idea 5554: (\d+) adds', new)]

    def test_the_machine_code(self):
        _, pch = self.run_rule(['i5550b', 'i5554', 'i5557'], [copy(PAIR), copy(ROW(), ()), copy(BYVALUE(), SMART())])
        M64, M32 = 2 ** 64 - 1, 2 ** 32 - 1
        import random
        rnd = random.Random(5)
        for name, words in (('REX_COUNT_TOUCHED', 1), ('REX_COUNT_DOWN2', 0), ('REX_ROW_8', 2), ('REX_ROW_16', 4)):
            text = re.search(r'#define %s\(.*?__asm__ __volatile__\("(.*?)" : (.*?)\); ' % name, pch)
            code = [x.strip() for x in text[1].replace('\\t', ' ').split('\\n')]
            two = not words; words = words or 1; zero = False
            for turn in range(3000):
                val = lambda: rnd.choice((0, 1, M32, M32 - 1, 0x80000000, 0x7FFFFFFF, rnd.getrandbits(32), rnd.getrandbits(32)))
                was, k, R = [val() for _ in range(words)], [val() for _ in range(words)], {}
                mem = int.from_bytes(b''.join(w.to_bytes(4, 'big') for w in was), 'little')
                R.update(zip({1: (), 2: (5, 6), 4: (6, 7, 8, 9)}[words], (k[i] if i & 1 else k[i] << 32 for i in range(words)))); place = 3 if two else {1: 2, 2: 4, 4: 5}[words]; again = turn % 3 == 0; pc = 0; steps = 0
                while pc < len(code):
                    steps += 1; self.assertLess(steps, 60); l = re.sub(r'^1:\s*', '', code[pc]); op, a = l.split(None, 1); a = [x.strip() for x in a.split(',')]; pc += 1
                    n = lambda x: int(x[2:]); g = lambda x: R[n(x)] & (M32 if x[1] == 'w' else M64)
                    if op == 'prfm': pass
                    elif op == 'ldxr': self.assertEqual(n('%x' + a[1][1:]), place); R[n(a[0])] = mem
                    elif op == 'ldxp': R[n(a[0])], R[n(a[1])] = mem & M64, mem >> 64
                    elif op == 'rev': z = 4 if a[0][1] == 'w' else 8; R[n(a[0])] = int.from_bytes(g(a[1]).to_bytes(z, 'little'), 'big')
                    elif op == 'add': R[n(a[0])] = (g(a[1]) + g(a[2])) & (M32 if a[0][1] == 'w' else M64)
                    elif op == 'sub': R[n(a[0])] = (g(a[1]) - int(a[2][1:])) & M32
                    elif op == 'cmp': zero = g(a[0]) == int(a[1][1:])
                    elif op == 'csel': self.assertEqual(a[3], 'eq'); R[n(a[0])] = g(a[1] if zero else a[2])
                    elif op == 'bfi': self.assertEqual(a[2:], ['#0', '#32']); R[n(a[0])] = R[n(a[0])] & ~M32 | R[n(a[1])] & M32
                    elif op in ('stxr', 'stxp'):
                        R[n(a[0])] = int(again)
                        if not again: mem = g(a[1]) if op == 'stxr' else g(a[1]) | g(a[2]) << 64
                        again = False
                    elif op == 'cbnz': pc = 0 if g(a[0]) else pc
                    else: self.fail(l)
                    self.assertFalse(set(R) & {place})
                got = mem.to_bytes(4 * words, 'little'); now = [int.from_bytes(got[4 * i:4 * i + 4], 'big') for i in range(words)]
                self.assertEqual(now, [(a + b) & M32 for a, b in zip(was, k)] if words > 1 else [w if w == 1 else (w - 2) & M32 for w in was] if two else was)
                before = {1: lambda: [R[0] & M32] if two else [int.from_bytes((R[0] & M32).to_bytes(4, 'little'), 'big')], 2: lambda: [R[0] >> 32, R[0] & M32], 4: lambda: [R[0] >> 32, R[0] & M32, R[1] >> 32, R[1] & M32]}[words]()
                self.assertEqual(before, was)

    def both(self, rule, runs, others, fault=None, order='__ATOMIC_RELAXED', strict='false', members=None):
        """(return code, last line) of the old and the new text side by side"""
        old = copy(self.CASES[rule], members or self.WITH.get(rule))
        (new,), pch = self.run_rule([rule.split(',')[0]], [old])
        self.assertNotEqual(new, old)
        pch = re.sub(r'(?m)^// .*\n|^#pragma once\n', '', pch)
        if fault:
            for which, a, b in fault:
                text = pch if which == 'pch' else new
                self.assertIn(a, text)
                text = text.replace(a, b)
                pch, new = (text, new) if which == 'pch' else (pch, text)
        flat = lambda t: re.sub(r'(?m)  // .*$', '', t.replace('#pragma once\n', ''))
        d = self.tree([])
        with open(d + '/t.cpp', 'w', newline='') as f:
            f.write(SHIM.replace('@ORDER@', order).replace('@STRICT@', strict).replace('@PCH@', pch) + 'namespace was {\n' + flat(old) + '}\nnamespace now {\n' + flat(new) + '}\n' + MAIN)
        r = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', '-fno-strict-aliasing', '-static', d + '/t.cpp', '-o', d + '/t.exe'], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 0, r.stderr[:2000])
        r = subprocess.run([d + '/t.exe', str(runs), str(others)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if os.environ.get('SHOW'):
            print(rule, others, fault, order, r.stdout.strip().replace('\n', ' | '))
        return r.returncode, r.stdout

    FAULTS = {  # (what, where, before, after); alone: found by one thread; else only by two
        'i5555': (('the count one too high', 1, [('new', 'rex_left_ = l_r10.u32 - 1u', 'rex_left_ = l_r10.u32')]), ('a place that is not empty', 1, [('new', ' && r11.u32 == 0u', ' && true')]), ('any place', 1, [('new', 'r31.u32 == rex_into_ && ', 'true && ')]),
                  ('the count may lie in the frame', 1, [('pch', '(uint32_t)(N) + 3u)', '0u)')]), ('the last reference not looked for', 1, [('new', 'if (__builtin_expect_with_probability(rex_done_, 1, 0.95)) {', 'if (rex_done_) goto loc_82005210; else if (rex_done_) {')])),
        'i5557': (('a last reference of the member', 1, [('new', ')) != 1u,', ')) != 0u,')]), ('any object', 1, [('new', 'rex_next_ == l_r3.u32, 1', 'true, 1')]), ('the count may lie in the frame', 1, [('pch', '(uint32_t)(N) + 3u)', '0u)')]),
                  ('the count one too high', 1, [('new', 'rex_left_ = rex_was_ - 2u', 'rex_left_ = rex_was_ - 1u')]), ('the first as the second', 1, [('new', 'rex_card_run, rex_was_ - 1u)', 'rex_card_run, rex_was_ - 2u)')])),
        'i5558': (('the block not asked', 1, [('new', ' && !(r11.u32 & 7u)', '')]), ('two sums exchanged', 1, [('new', '(uint32_t)rex_row_, l_r4', '(uint32_t)(rex_row_ >> 32), l_r4')]), ('the second as the first', 1, [('new', '(uint64_t)(r31.u64)', '(uint64_t)(r30.u64)')])),
        'i5553': (('one of the two', 1, [('new', '.u32 + 4, 2u)', '.u32 + 4, 1u)')]), ('the count may lie in the frame', 1, [('pch', '(uint32_t)(N) + 3u)', '0u)')]), ('three bytes not asked', 1, [('pch', '+ 3u) & 0xFFFu) >= (uint32_t)(N) + 3u)', ') & 0xFFFu) >= (uint32_t)(N))')]),
                  ('the first sum twice', 1, [('new', 'rex_row_ + (uint32_t)(1), 1)', 'rex_row_, 1)')])),
        'i5554': (('32 bits of a sum', 1, [('pch', '(uint64_t)rex_rb_ + (uint64_t)rex_rk_', '(uint32_t)(rex_rb_ + rex_rk_)')]), ('two words exchanged', 1, [('new', '(uint32_t)(rex_row_)', '(uint32_t)((rex_row_ >> 32))')]), ('a word\'s first add forgotten', 1, [('new', ' + rex_rk0_', '')])),
        'i5550b': (('the count as in front of the first', 1, [('pch', '((K) < 0 ? 1u : 0u)', '0u')]), ('one add too many', 1, [('new', 'REX_COUNT_TOUCHED(ea)', 'pair(ea, 1)')]), ('the last reference not looked for', 1, [('new', '\tif (!cr6.eq) return;\n', '\treturn;\n')])),
        'i5552b': (('the last reference of others', 1, [('new', ' & 0x3FFFFFu) > 1u', ' & 0x3FFFFFu) > 0u')]), ('any object', 1, [('new', 'l_r3.u32 == rex_held_', 'true')]), ('the count may lie in the slot', 1, [('pch', '+ 3u) & 0xFFFu) >= 7u', '+ 3u) & 0xFFFu) >= 0u')]), ('the count may lie in the frames', 1, [('new', ', rex_fr_, rex_fn_)', ', rex_fr_ + 2048u, 4u)')]),
                   ('no look', 0, [('new', '(__builtin_bswap32(rex_look_) & 0x3FFFFFu) > 1u', 'true')]), ('the count taken as looked at', 1, [('new', '__builtin_bswap32(__builtin_bswap32(rex_look_) - 1u)', 'rex_look_')])),
    }

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_one_thread(self):
        for rule in self.CASES:
            with self.subTest(rule):
                code, said = self.both(rule, 60000, 0)
                self.assertEqual(code, 0, said)
                if ', ' not in rule or rule.startswith('i5552b'):
                    self.assertGreater(int(re.search(r'(-?\d+) interlocked adds spared', said)[1]), 5000, said)
                if rule[:5] not in ('i5553', 'i5554', 'i5558') and rule != 'i5555, the member writes elsewhere':
                    self.assertGreater(int(re.search(r'(\d+) with a last', said)[1]), 500, said)
            for order, strict in (('__ATOMIC_ACQUIRE', 'false'), ('__ATOMIC_RELAXED', 'true')):
                with self.subTest(rule + ' where the exclusives order: the old text'):
                    code, said = self.both(rule, 5000, 0, order=order, strict=strict)
                    self.assertEqual((code, re.search(r'(-?\d+) interlocked adds spared', said)[1]), (0, '0'), said)
            for name, alone, fault in self.FAULTS.get(rule, ()):
                if alone:
                    with self.subTest('%s, planted: %s' % (rule, name)):
                        self.assertIn(1, [self.both(r, 100000, 0, fault)[0] for r in self.CASES if r.startswith(rule) or r == rule])

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_another_thread_between(self):
        for rule in self.CASES:
            with self.subTest(rule):
                code, said = self.both(rule, 1500, 2)
                self.assertEqual(code, 0, said)
        with self.subTest('5552b without its look'):
            self.assertEqual(self.both('i5552b', 1500, 2, [f for n, _, f in self.FAULTS['i5552b'] if n == 'no look'][0])[0], 1)

    def test_what_other_threads_can_see(self):
        up, down = ('U', 'a', 1, 'r1'), ('U', 'a', -1, 'r2')
        O = foreign([[('U', 'a', 1)], [('U', 'a', -1)]])
        old, init = [up, down, ('Z', 'r2', -1)], {'a': 2}
        self.assertEqual(compare(old, [('U', 'a', 0, 'r2'), ('Z', 'r2', 0)], O, init), 0)
        self.assertGreater(compare(old, [('P', 'a', 'r2'), ('Z', 'r2', 0)], O, init), 0)  # (5550 as it was first written: the count only read)
        for a, p, moves in ((1, 1, [[('U', 'a', 1)], [('U', 'a', -1)], [('W', 'p', 0), ('U', 'a', -1)]]), (0, 0, [[('U', 'a', 1), ('W', 'p', 1)]]), (1, 0, [[('U', 'a', 1), ('W', 'p', 1)]])):
            O, init, S = foreign(moves), {'a': a, 'p': p}, [('R', 'p', 's'), ('E', 's', 1)]
            old = [up] + S + [('U', 'a', -1, 'r2', 's'), ('Z', 'r2', -1), ('W', 'p', 1)]
            self.assertEqual(compare(old, S + [('U', 'a', 0, 'r2'), ('Z', 'r2', 0), ('W', 'p', 1)], O, init), 0)
            if not a or p:
                self.assertGreater(compare(old, S + [('P', 'a', 'r2'), ('Z', 'r2', 0), ('W', 'p', 1)], O, init), 0)
        moves = [[('U', 'a', -1)], [('U', 'a', 1)], [('U', 'b', 1)], [('U', 'a', -1), ('U', 'b', 1)], [('U', 'b', -1), ('U', 'a', 1)], [('U', 'b', 1), ('U', 'a', -1)]]
        O = foreign(moves, PLAIN[:2], (('lw', 'lw'), ('full', 'full')))
        old = [('U', 'a', 1, 'r1'), ('U', 'b', 1, 'r2'), ('U', 'a', -1, 'r3'), ('Z', 'r3', -1), ('W', 's', 1), ('U', 'a', 1, 'r4'), ('U', 'b', -1, 'r5'), ('Z', 'r5', -1), ('W', 't', 1), ('U', 'a', -1, 'r6'), ('Z', 'r6', -1)]
        rest = [('W', 's', 1), ('U', 'b', -1, 'r5'), ('Z', 'r5', -1), ('W', 't', 1), ('U', 'a', -1, 'r6'), ('Z', 'r6', -1)]
        zeros, bad = (lambda s: tuple(x[0] for x in s if x[1])), {}
        for a, b in ((1, 1), (1, 0), (2, 1)):
            for name, new in (('behind a look', old[:2] + [('P', 'a', 'r3', 'r2'), ('G', 'r3', 2)] + rest), ('the look does not wait', old[:2] + [('P', 'a', 'r3'), ('G', 'r3', 2)] + rest), ('no look', old[:2] + rest),
                              ('all six', [('P', 'a', 'r1'), ('G', 'r1', 1), ('P', 'b', 'r2'), ('G', 'r2', 1), ('W', 's', 1), ('W', 't', 1)]), ('a pair for each', [('U', 'a', 0, 'r1'), ('G', 'r1', 1), ('U', 'b', 0, 'r2'), ('G', 'r2', 1), ('W', 's', 1), ('W', 't', 1)])):
                bad[name] = bad.get(name, 0) + sum(compare(old, new, O, {'a': a, 'b': b, 's': 0, 't': 0}, zeros, (None, 'lw'), ppc) for ppc in ((False, True) if name.endswith('a look') else (True,)))
        self.assertEqual(bad.pop('behind a look'), 0)
        # the same with the slots as words that others read and write, and two other threads
        U = lambda d: ('U', 'a', d)
        head = [('R', 's', 'r0'), ('E', 'r0', 5), ('U', 'a', 1, 'r1', 'r0'), ('R', 't', 'r7'), ('E', 'r7', 6), ('U', 'b', 1, 'r2', 'r7'), ('R', 's', 'r8'), ('E', 'r8', 5)]
        tail = lambda up: [('W', 's', 6)] + up + [('R', 't', 'r9'), ('E', 'r9', 6), ('U', 'b', -1, 'r5', 'r9'), ('Z', 'r5', -1), ('W', 't', 5), ('U', 'a', -1, 'r6'), ('Z', 'r6', -1)]
        old, new = head + [('U', 'a', -1, 'r3', 'r8'), ('Z', 'r3', -1)] + tail([('U', 'a', 1, 'r4')]), head + [('P', 'a', 'r3', 'r2'), ('G', 'r3', 2)] + tail([])
        O = foreign([[U(-1), ('W', 's', 7)], [('W', 's', 7), U(-1)], [U(-1), ('R', 's', 'os')], [('R', 's', 'os'), U(-1)], [U(-1), ('W', 't', 7)], [('W', 't', 7), U(-1)], [U(1), ('R', 't', 'ot')], [('R', 't', 'ot'), ('R', 's', 'os')]], PLAIN[:1], (('lw', 'lw'), ('full', 'full')))
        self.assertEqual(compare(old, new, O, {'a': 2, 'b': 1, 's': 5, 't': 6}, zeros, (None, 'lw')), 0)
        one = [[('U', 'a', -1, 'o'), ('F', f), x][::d] for f in ('lw', 'full') for x in (('W', 's', 7), ('R', 's', 'os'), ('R', 't', 'ot')) for d in (1, -1)]
        for p, q in itertools.combinations_with_replacement(one, 2):
            see = [{(zeros(z[0]),) + z[1:] for z in outcomes([t, p, q], {'a': 2, 'b': 1, 's': 5, 't': 6})} for t in (old, new)]
            self.assertFalse(see[1] - see[0], (p, q))
        # 5553: two adds on one word as one (5554 is the same with words side by side: one pair of exclusives, no order between the old ones)
        O = foreign([[('U', 'a', 1)], [('U', 'a', -1)], [('W', 'p', 1), ('U', 'a', 1)], [('U', 'a', -1), ('W', 'p', 1)]])
        for a in (0, 1):
            for ppc in (False, True):
                for c in (0, 1, 2):
                    old, new = [('U', 'a', 1, 'r1'), ('U', 'a', 1, 'r2'), ('Z', 'r2', -1 - c), ('W', 'p', 2)], [('U', 'a', 2, 'r2'), ('Z', 'r2', -c), ('W', 'p', 2)]
                    self.assertEqual(compare(old, new, O, {'a': a, 'p': 0}, ppc=ppc), 0)
        # 5557: two references given back as one, a first one that is not the last
        some = lambda s: tuple(sorted(x[1] for x in s))
        for a in (2, 3):
            for ppc in (False, True):
                old = [('U', 'a', -1, 'r1'), ('Z', 'r1', -1), ('U', 'a', -1, 'r2'), ('Z', 'r2', -1), ('W', 'p', 2)]
                self.assertEqual(compare(old, [('U', 'a', -2, 'r1'), ('G', 'r1', 2), ('Z', 'r1', -1), ('Z', 'r1', -2), ('W', 'p', 2)], O, {'a': a, 'p': 0}, some, (None, 'lw', 'full'), ppc), 0)
        self.assertGreater(compare([('U', 'a', 1, 'r1'), ('F', 'full'), ('R', 'p', 'xp'), ('U', 'a', 1, 'r2')], [('F', 'full'), ('R', 'p', 'xp'), ('U', 'a', 2, 'r2')], O, {'a': 0, 'p': 0}), 0)      # (over a fence and a load: not the same)
        for name, n in bad.items():
            with self.subTest('5552, ' + name):
                self.assertGreater(n, 0)

    def test_one_process_and_four(self):
        texts = [copy(b, self.WITH.get(k) or MEMBERS(n)) for k, b in self.CASES.items() for n in ('', NOTE)]
        rules = sorted({k[:6].rstrip(',') for k in self.CASES})
        self.assertEqual(self.run_rule(rules, texts, 1), self.run_rule(rules, texts, 4))


# ---- the ARMv8 memory model (external order over observations, dependencies and barriers; whole exclusives; coherence), all executions counted out. A thread is a list of
# ('W', loc, v), ('R', loc, reg), ('F', 'st' | 'lw' | 'full'), ('U', loc, d, reg[, dep]) a pair of exclusives that adds d, ('P', loc, reg[, dep]) a look at a count, ('Z', reg, k) reg + k is asked for 0, ('G', reg, lo) goes on from lo up, ('E', reg, v) from v only
def acyclic(n,E):
    out=[0]*n; ind=[0]*n
    for a,b in E: out[a]|=1<<b
    for a in range(n):
        for b in range(n):
            if out[a]>>b&1: ind[b]+=1
    st=[a for a in range(n) if not ind[a]]; k=0
    while st:
        a=st.pop(); k+=1
        for b in range(n):
            if out[a]>>b&1:
                ind[b]-=1
                if not ind[b]: st.append(b)
    return k==n
def merges(seqs):
    seqs=[s for s in seqs if s]
    if not seqs: yield (); return
    for i,s in enumerate(seqs):
        for r in merges(seqs[:i]+[s[1:]]+seqs[i+1:]): yield (s[0],)+r
def outcomes(threads,init,ppc=False,low=None):
    """set of (flags and registers seen by the observers, final memory)"""
    ev=[]; base=[]; res=set(); regs={}; marks=[]
    for t,prog in enumerate(threads):
        fences=[]; ctrl=[]; mine=[]; sq=[]
        def order(i,kind):
            for f_at,f in fences:
                for j in mine:
                    if ev[j]['q']<f_at:
                        k=ev[j]['k']
                        if f=='full' or f=='lw' and (k=='R' or k=='W' and kind=='W') or f=='st' and k=='W' and kind=='W': base.append((j,i))
            if kind=='W': base.extend((c,i) for c in ctrl if c!=i)
        def new(kind,loc,**kw):
            i=len(ev); ev.append(dict(k=kind,l=loc,t=t,q=len(sq),i=i,**kw)); order(i,kind); mine.append(i); return i
        for op in prog:
            sq.append(op); o=op[0]
            if o=='F': fences.append((len(sq),op[1])); continue
            if o=='W': new('W',op[1],v=op[2]); continue
            if o in 'RP':
                i=new('R',op[1],reg=(t,op[2])); regs[t,op[2]]=i
                if len(op)>3 and op[3]: base.append((regs[t,op[3]],i))
                continue
            if o=='U':
                r=new('R',op[1],reg=(t,op[3])); w=new('W',op[1],d=op[2],r=r); ev[r]['w']=w; regs[t,op[3]]=r; base.append((r,w))
                if len(op)>4 and op[4]: base += [(regs[t,op[4]],r),(regs[t,op[4]],w)]
                if ppc: ctrl.append(r)
                continue
            if o in 'ZGE': ctrl.append(regs[t,op[1]]); marks.append((t,)+op)
    n=len(ev); locs=sorted({e['l'] for e in ev}); po=[(a,b) for a in range(n) for b in range(n) if a<b and ev[a]['t']==ev[b]['t'] and ev[a]['l']==ev[b]['l']]
    per=[]
    for l in locs:
        ws=[[e['i'] for e in ev if e['l']==l and e['k']=='W' and e['t']==t] for t in range(len(threads))]; opts=[]
        for co in merges(ws):
            val=[init[l]]; ok=True
            for w in co:
                e=ev[w]; val.append(e['v'] if 'v' in e else val[-1]+e['d'])
            rd=[]
            for e in ev:
                if e['l']!=l or e['k']!='R': continue
                if 'w' in e: rd.append([(e['i'],co.index(e['w']))])      # reads its predecessor
                else: rd.append([(e['i'],p) for p in range(len(co)+1)])
            for pick in itertools.product(*rd):
                E=[]; R={}; V={}
                for a in range(len(co)):
                    for b in range(a+1,len(co)): E.append((co[a],co[b]))
                for i,p in pick:
                    V[i]=val[p]; R[i]=co[p-1] if p else None
                    if p: E.append((co[p-1],i))
                    E+=[(i,co[q]) for q in range(p,len(co)) if co[q]!=ev[i].get('w')]
                if not acyclic(n,E+[x for x in po if ev[x[0]]['l']==l]): continue
                ext=[(a,b) for a,b in E if ev[a]['t']!=ev[b]['t']]; dep=[]
                for i,w in R.items():      # (data);rfi
                    if w is not None and ev[w]['t']==ev[i]['t'] and 'r' in ev[w]: dep.append((ev[w]['r'],i))
                opts.append((ext+dep,V,val[-1]))
        per.append(opts)
    for c in itertools.product(*per):
        V={}; E=list(base); fin=[]
        for e,v,f in c: E+=e; V.update(v); fin.append(f)
        good=True; seen=[]
        for m in marks:
            v=V[regs[m[0],m[2]]]
            if m[1]=='G': good&=v>=m[3]
            elif m[1]=='E': good&=v==m[3]
            else: seen.append(((m[0],m[2]),v+m[3]==0))
        if not good: continue
        vis=[(r,V[i]) for r,i in regs.items() if r[1][0] in 'xyo']      # registers named x.. y.. o.. are looked at by their thread
        if acyclic(n,E): res.add((tuple(sorted(seen)),tuple(sorted(vis)),tuple(fin)))
    return res


PLAIN = ((('W', 'y', 1), ('R', 'x', 'xB')), (('R', 'y', 'yB'), ('R', 'x', 'xB')), (('R', 'y', 'yB'), ('W', 'x', 2)), (('W', 'y', 2), ('W', 'x', 2)))


def foreign(moves, plain=PLAIN, fences=(('st', 'lw'), ('full', 'full'))):
    """other threads: a plain access, a fence, the counts, a fence, a plain access"""
    O = []
    for mv in moves:
        for f1, f2 in fences:
            for p, q in plain:
                P = [p]
                for k, m in enumerate(mv, 1):
                    P += [('F', f1)] + ([('U', m[1], m[2], 'o%d' % k), ('Z', 'o%d' % k, 0)] if m[0] == 'U' else [m])
                O.append([P + [('F', f2), q]])
    return O


def compare(old, new, others, init, flags=lambda s: s, fences=(None, 'st', 'lw', 'full'), ppc=False):
    """in how many programs the new text has an outcome that the old one cannot have; ppc: the guest's own loops, whose branch holds later stores back"""
    bad = 0
    around = lambda mid, b, a, first, last: [first] + ([('F', b)] if b else []) + mid + ([('F', a)] if a else []) + [last]
    see = lambda s: {(flags(z[0]),) + z[1:] for z in s}
    for b, a, first, last, O in itertools.product(fences, fences, (('W', 'x', 1), ('R', 'y', 'yA')), (('R', 'y', 'yA2'), ('W', 'y', 1)), others):
        i = dict(init, x=0, y=0)
        bad += bool(see(outcomes([around(new, b, a, first, last)] + O, i, ppc)) - see(outcomes([around(old, b, a, first, last)] + O, i, ppc)))
    return bad


if __name__ == '__main__':
    unittest.main(verbosity=2)
