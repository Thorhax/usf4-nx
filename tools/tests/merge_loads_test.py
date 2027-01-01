#!/usr/bin/env python3
"""Port 438 (2026-11-30; Theft4-NX's tools/regress/selftest_merge_loads.py, its U31 c2a5bf5 and U32 3a08f6a, GPL-3.0):
tools/localize_native.py's merge_vector_loads (an lvlx / lvrx / vor triple of a copy's running form as one 16-byte
load), in the base's spelling (l_rN / rN registers, l_vN vectors). Checks:
  - Theft4's: the idiom with a register move between its statements is merged, the original statements are kept for
    the fallback, the run-time offset test is written, the logged original form (o_*) is left alone, and a store, a
    write to the address register or a label between the statements stops it;
  - the allow list between the statements (a call, a memory access, a jump, a write to vA, e2's register before the
    lvrx) and the members that take registers by reference;
  - the offset register set to 16 (const16_regs): the test goes only for a triple BELOW the statement (port 438's
    fix a), and stays for every way of changing the register after it (fix b: = += -= |= &= ^= <<= >>= ++ --, its
    address, a whole copy into it, a reference argument, a macro operand), in both spellings (fix c);
  - the masks (cpu/hot/banjo_merged_loads.h's RightBytesMask, simulated) rebuild the lvlx and the lvrx of the
    generated statements byte for byte, with the generator's own tables (sdk/include/rex/ppc/intrinsics.h), for every
    misalignment 0-15, and the merged load reads only bytes the two original loads read;
  - when the generator writes them (merged_loads_wanted: the environment, else app/CMakeLists.txt's line; the tree's
    is OFF) and that the helper header compiles its check in only with RENUT_HOT_MERGED_LOADS_VERIFY (fix d).
Reads files only.
  python -I tools/tests/merge_loads_test.py
"""
import contextlib
import io
import os
import random
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import localize_native as ln  # noqa: E402

failures = 0
checks = 0


def check(cond, what):
    global failures, checks
    checks += 1
    if not cond:
        failures += 1
        print('FAIL:', what)


L = ('\ttemp.u32 = l_r3.u32;\n'
     '\tsimde_mm_store_si128((simde__m128i*)l_v13.u8, REX_SHUFFLE_TABLE(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR('
     'temp.u32 & ~0xF)), &VectorMaskL[(temp.u32 & 0xF) * 16]));\n')
MOVE = '\tl_r10.s64 = 32;\n'
VMOVE = ('\tsimde_mm_store_si128((simde__m128i*)l_v8.u32, simde_mm_unpackhi_epi32(simde_mm_load_si128((simde__m128i*)'
         'l_v10.u32), simde_mm_load_si128((simde__m128i*)l_v12.u32)));\n')
R = ('\ttemp.u32 = l_r3.u32 + l_r9.u32;\n'
     '\tsimde_mm_store_si128((simde__m128i*)l_v0.u8, temp.u32 & 0xF ? REX_SHUFFLE_TABLE(simde_mm_load_si128('
     '(simde__m128i*)REX_RAW_ADDR(temp.u32 & ~0xF)), &VectorMaskR[(temp.u32 & 0xF) * 16]) : simde_mm_setzero_si128());\n')
O = ('\tsimde_mm_store_si128((simde__m128i*)l_v12.u8, simde_mm_or_si128(simde_mm_load_si128((simde__m128i*)l_v13.u8), '
     'simde_mm_load_si128((simde__m128i*)l_v0.u8)));\n')
TRIPLE = L + MOVE + R + VMOVE + O
F = ('template <class S>\n'
     '[[gnu::noinline, gnu::cold]] static void f_sub_827598C0(PPCContext& __restrict ctx, uint8_t* base, '
     '[[maybe_unused]] S& s) {\n\tREX_CARD_RUN_DECL\n\tPPCRegister l_r3 = ctx.r3;\n\tPPCRegister l_r9 = ctx.r9;\n'
     '\tPPCRegister r11{};\n\tPPCRegister temp{};\n%s'
     '\t{ ctx.r3 = l_r3; ctx.r9 = l_r9; ctx.v0 = l_v0;\n\treturn; }\n}\n')
MEMBER = ('template <class S>\n'
          '[[gnu::always_inline]] static inline void f_sub_8275FC38(PPCContext& __restrict ctx, uint8_t* base, '
          '[[maybe_unused]] S& s, PPCRegister& l_r3, PPCRegister& l_r9, PPCVRegister& l_v0) {\n\tPPCRegister temp{};\n'
          '%s}\n')
OF = ('static void o_sub_827598C0(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] ::banjo::hot::Logged& s) '
      '{\n%s}\n')
TEST = '== uint32_t(l_r3.u32) + 16u'
LOAD = 'REX_BSWAP128(simde_mm_loadu_si128((simde__m128i*)REX_RAW_ADDR(uint32_t(l_r3.u32))))'
SET16 = '\tl_r9.s64 = 16;\n'


def merged(body, form=F):
    text, n, unchecked = ln.merge_vector_loads(form % body)
    return text, n, unchecked


# --- Theft4's checks, in the base's spelling
text, n, unchecked = merged(TRIPLE)
check(n == 1 and LOAD in text, 'the idiom with moves between was not merged')
check(text.count('VectorMaskL') == 1 and text.count('VectorMaskR') == 1 and text.count('simde_mm_or_si128') == 1,
      'the original statements are not kept for the fallback')
check('uint32_t(l_r3.u32 + l_r9.u32) ' + TEST in text and unchecked == 0, 'the run-time adjacency test is missing')
check(text.count('#if !defined(THEFT4_HOT_MERGED_LOADS_OFF)') == text.count('#endif') == 4,
      'every inserted piece has its THEFT4_HOT_MERGED_LOADS_OFF switch')
check(text.startswith(ln.MERGED_LOADS_INCLUDE), 'the helpers\' include is missing')
check('::banjo::hot::merged_loads::Check(base, uint32_t(l_r3.u32), mlw_0);' in text, 'the check call is missing')
check(re.search(r'\telse\n#endif\n\tsimde_mm_store_si128\(\(simde__m128i\*\)l_v13\.u8, REX_SHUFFLE_TABLE', text),
      'the lvlx is not the else branch')
check(merged(TRIPLE, OF)[1] == 0 and ln.MERGED_LOADS_INCLUDE not in merged(TRIPLE, OF)[0],
      'the logged original form was changed')
check(merged(TRIPLE, MEMBER)[1] == 1, 'a member with register references was not merged')
for between, why in (('\tBANJO_HOT_STORE_D_U32(l_r1.u32, 8, l_r4.u32);\n', 'a store'),
                     ('\tif (s.Note((u32)(ea), 16u)) simde_mm_storeu_si128((simde__m128i*)REX_RAW_ADDR(ea), '
                      'simde_mm_load_si128((simde__m128i*)l_v1.u8));\n', 'a logged vector store'),
                     ('\tl_r3.u64 = l_r3.u64 + 6;\n', 'a write to the address register'),
                     ('\tl_r3.s64 += 16;\n', 'a compound write to the address register'),
                     ('\tl_r9.s64 = 32;\n', 'a write to e2\'s register before the lvrx'),
                     ('\tl_r4.u64 = REX_LOAD_D_U32(l_r1.u32, 8);\n', 'a guest load'),
                     ('\tsub_82219A50(ctx, base);\n', 'a call'),
                     ('\tf_sub_8275FC38(ctx, base, s, l_r3, l_r9, l_v0);\n', 'a member call'),
                     ('\tl_r11.u64 = __builtin_rotateleft32(l_r4.u32, 3);\n', 'a builtin outside the allow list'),
                     ('\tif (l_r4.u32 == 0) goto loc_82219A60;\n', 'a branch'),
                     ('loc_82219A60:\n', 'a label'),
                     ('\tsimde_mm_store_si128((simde__m128i*)l_v13.u8, simde_mm_setzero_si128());\n', 'a write to vA'),
                     ('\tsimde_mm_storeu_si128((simde__m128i*)l_v2.u8, simde_mm_load_si128((simde__m128i*)l_v1.u8)); '
                      'l_r3.u64 = 0;\n', 'two statements on a line'),
                     ('#if 1\n', 'a preprocessor line')):
    check(merged(L + between + R + O)[1] == 0, f'merged across {why}')
check(merged(L + R + '\tsimde_mm_store_si128((simde__m128i*)l_v0.u8, simde_mm_setzero_si128());\n' + O)[1] == 0,
      'merged across a write to vB between the lvrx and the vor')
check(merged(L + R + 'loc_82219A60:\n' + O)[1] == 0, 'merged across a label before the vor')
check(merged(L + R + O.replace('l_v13.u8), ', 'l_v7.u8), '))[1] == 0, 'merged a vor of another vector')
check(merged(L + '\tcr6.compare<int32_t>(l_r4.s32, 0, xer);\n\tctx.fpscr.enableFlushMode();\n' +
             '\tsimde_mm_store_ps(l_v6.f32, simde_mm_sub_ps(simde_mm_load_ps(l_v1.f32), simde_mm_load_ps(l_v2.f32)));\n'
             + R + O)[1] == 1, 'the allow list refused register arithmetic (compare, flush mode, simde_mm_sub_ps)')
check(merged(L + ''.join(f'\tr{20 + k}.s64 = {k};\n' for k in range(8)) + R + O)[1] == 0,
      'merged across more than ML_GAP statements')

# --- the offset register set to 16 (Theft4's U32 const16_regs, with port 438's fixes a, b and c)
text, n, unchecked = merged(SET16 + 'loc_82219A60:\n' + TRIPLE)
check(n == 1 and unchecked == 1 and TEST not in text and 'Straight(uint32_t(l_r3.u32), 16u)' in text,
      'the constant-16 offset register kept its run-time test')
check(merged(SET16 + TRIPLE, MEMBER)[2] == 1, 'a member\'s own 16 kept its run-time test')
check(merged(SET16.replace('l_r9', 'r9') + TRIPLE.replace('l_r9', 'r9'))[2] == 1, 'the bare rN spelling (fix c)')
text = merged(TRIPLE + SET16 + TRIPLE)[0]
check(text.count(TEST) == 1 and text.index(TEST) < text.index('l_r9.s64 = 16;'),
      'a triple above the statement lost its run-time test (fix a)')
for after, why in (('\tl_r9.s64 = 32;\n', '='), ('\tl_r9.s64 += 16;\n', '+='), ('\tl_r9.s64 -= 16;\n', '-='),
                   ('\tl_r9.u64 |= 1;\n', '|='), ('\tl_r9.u64 &= 0xF0;\n', '&='), ('\tl_r9.u64 ^= 32;\n', '^='),
                   ('\tl_r9.u64 <<= 1;\n', '<<='), ('\tl_r9.u64 >>= 1;\n', '>>='), ('\tl_r9.u64 *= 2;\n', '*='),
                   ('\t++l_r9.u64;\n', '++ in front'), ('\tl_r9.u64++;\n', '++ behind'),
                   ('\t--l_r9.u64;\n', '-- in front'), ('\tl_r9.u64--;\n', '-- behind'),
                   ('\tl_r9.u8[0] = 0;\n', 'a byte of it'), ('\tl_r9 = ctx.r9;\n', 'a whole copy into it'),
                   ('\tuint64_t* p = &l_r9.u64;\n', 'its address'), ('\tPPCRegister& a = l_r9;\n', 'a reference to it'),
                   ('\t{ f_sub_8275FC38(ctx, base, s, l_r3, l_r9, l_v0); if (s.Stopped()) return; }\n',
                    'a reference argument'),
                   ('\tREX_LOOP_IN(ll_r9, l_r9);\n', 'a macro operand'),
                   ('\tl_r9.compare<int32_t>(l_r3.s32, 0, xer);\n', 'a method of it')):
    for at, where in ((0, 'between it and the triple'), (1, 'after the triple')):
        body = SET16 + (after + TRIPLE if at == 0 else TRIPLE + after)
        check(TEST in merged(body)[0], f'the run-time test went although the register is changed by {why} {where}')
check(TEST in merged(SET16.replace('l_r9', 'r9') + '\tr9.s64 += 1;\n' + TRIPLE.replace('l_r9', 'r9'))[0],
      'the bare rN spelling written with += (fix b and c)')
check(TEST not in merged(SET16 + '\tl_r10.u64 = l_r9.u64 + l_r3.u64;\n\tctx.r9.u64 = l_r9.u64;\n' + TRIPLE +
                         '\tctx.r9 = l_r9;\n\tif (l_r9.u32 <= 16) l_r3.u64 = 0;\n')[0],
      'reads of the register (a sum, a copy into the context, a comparison) were taken as writes')
for before, why in (('\tgoto loc_82219A60;\n', 'a goto above it'), ('loc_82219A50:\n', 'a label above it'),
                    ('\tif (l_r3.u32 == 0) {\n', 'a block around it'), ('\tif (l_r3.u32 == 0)\n', 'an if line above it'),
                    ('#if !defined(X)\n', 'a preprocessor line above it'),
                    ('\tswitch (l_r3.u32) {\n\tcase 0:\n\t\tgoto loc_82219A60;\n\t}\n', 'a switch above it')):
    body = before + SET16 + ('\t}\n' if before.endswith('{\n') else '') + 'loc_82219A60:\n' + TRIPLE
    check(TEST in merged(body)[0], f'the run-time test went with {why}')
check(TEST in merged('\t' + SET16 + TRIPLE)[0], 'a statement inside a block (two tabs) counted')
check(TEST in merged(SET16 + '\tctx.r9.s64 = 16;\n' + TRIPLE.replace('l_r9', 'ctx.r9'))[0],
      'a context register (a call can change it) counted as 16')


# --- the masks, byte for byte, with the generator's own tables
def table(name):
    src = open(os.path.join(ROOT, 'sdk', 'include', 'rex', 'ppc', 'intrinsics.h'), encoding='utf-8').read()
    m = re.search(r'inline uint8_t ' + name + r'\[\] = \{(.*?)\};', src, re.S)
    return [int(x, 16) for x in re.findall(r'0x([0-9A-Fa-f]{2})', m.group(1))]


MASK_L, MASK_R = table('VectorMaskL'), table('VectorMaskR')
check(len(MASK_L) == len(MASK_R) == 256, 'intrinsics.h: the tables were not read')


def shuffle(v, row):  # REX_SHUFFLE_TABLE: pshufb / vqtbl1q (an index with its top bit set gives 0)
    return [0 if row[i] & 0x80 else v[row[i] & 15] for i in range(16)]


def load(mem, a, touched):  # simde_mm_load(u)_si128: register byte i = host byte a + i
    touched.update(range(a, a + 16))
    return [mem[a + i] for i in range(16)]


def right_bytes_mask(a):  # simde_mm_cmpgt_epi8(set1(a & 15), setr(0 .. 15))
    return [0xFF if (a & 15) > i else 0 for i in range(16)]


rng = random.Random(438)
mem = [rng.randrange(256) for _ in range(256)]
for mis in range(16):
    for block in (32, 64, 96):
        e1 = block + mis
        e2 = e1 + 16
        orig_reads, merged_reads = set(), set()
        va = shuffle(load(mem, e1 & ~0xF, orig_reads), MASK_L[(e1 & 0xF) * 16:(e1 & 0xF) * 16 + 16])
        vb = (shuffle(load(mem, e2 & ~0xF, orig_reads), MASK_R[(e2 & 0xF) * 16:(e2 & 0xF) * 16 + 16]) if e2 & 0xF
              else [0] * 16)
        vc = [a | b for a, b in zip(va, vb)]
        w = shuffle(load(mem, e1, merged_reads), MASK_L[0:16])  # REX_BSWAP128 (the table's row 0 reverses)
        check(w == [mem[e1 + 15 - i] for i in range(16)], f'misalignment {mis}: REX_BSWAP128 is not the reversal')
        check([x & ~m & 0xFF for x, m in zip(w, right_bytes_mask(e1))] == va, f'misalignment {mis}: vA differs')
        check([x & m for x, m in zip(w, right_bytes_mask(e2))] == vb, f'misalignment {mis}: vB differs')
        check(w == vc, f'misalignment {mis}: vC differs')
        check(merged_reads <= orig_reads, f'misalignment {mis}: the merged load reads outside the original loads')

# --- when the generator writes them (merged_loads_wanted), and the tree's setting


def wanted(cmake, env):
    saved_app, saved_env = ln.APP, os.environ.get('THEFT4_LOCALIZE_MERGED_LOADS')
    with tempfile.TemporaryDirectory() as d:
        if cmake is not None:
            with open(os.path.join(d, 'CMakeLists.txt'), 'w', encoding='utf-8', newline='\r\n') as f:
                f.write(cmake)
        ln.APP = d
        if env is None:
            os.environ.pop('THEFT4_LOCALIZE_MERGED_LOADS', None)
        else:
            os.environ['THEFT4_LOCALIZE_MERGED_LOADS'] = env
        try:
            return ln.merged_loads_wanted()
        finally:
            ln.APP = saved_app
            if saved_env is None:
                os.environ.pop('THEFT4_LOCALIZE_MERGED_LOADS', None)
            else:
                os.environ['THEFT4_LOCALIZE_MERGED_LOADS'] = saved_env


check(wanted('set(THEFT4_HOT_MERGED_LOADS OFF)\n', None) is False, 'the line OFF')
check(wanted('  set(THEFT4_HOT_MERGED_LOADS ON)\n', None) is True, 'the line ON')
check(wanted('# set(THEFT4_HOT_MERGED_LOADS ON)\n', None) is False, 'a commented-out line was taken')
check(wanted('set(RENUT_GAME_NAME "X")\n', None) is False, 'no line: off')
check(wanted(None, None) is False, 'no CMakeLists.txt: off')
check(wanted('set(THEFT4_HOT_MERGED_LOADS OFF)\n', '1') is True, 'the environment\'s 1 over the line')
check(wanted('set(THEFT4_HOT_MERGED_LOADS ON)\n', '0') is False, 'the environment\'s 0 over the line')
said = io.StringIO()
with contextlib.redirect_stdout(said):
    check(wanted('set(THEFT4_HOT_MERGED_LOADS OFF)\n', 'yes') is False, 'another value in the environment: the line')
check('neither 0 nor 1' in said.getvalue(), 'another value in the environment is not named')
saved_env = os.environ.pop('THEFT4_LOCALIZE_MERGED_LOADS', None)
# Port 638 (the audit of 2026-12-09): the tree's own line, whatever it says (ports 438-439 set it ON; this check was
# written when it was OFF and failed since).
tree_line = re.search(r'^[ \t]*set\(THEFT4_HOT_MERGED_LOADS[ \t]+(\w+)[ \t]*\)',
                      open(os.path.join(ROOT, 'app', 'CMakeLists.txt'), encoding='utf-8').read(), re.M)
check(ln.merged_loads_wanted() is (bool(tree_line) and tree_line.group(1).upper() == 'ON'),
      'merged_loads_wanted() follows the tree\'s app/CMakeLists.txt line')
if saved_env is not None:
    os.environ['THEFT4_LOCALIZE_MERGED_LOADS'] = saved_env
check(merged('')[1] == 0 and merged('')[0] == F % '', 'a function without a triple changed')

# --- the helper header: the check compiled in only with RENUT_HOT_MERGED_LOADS_VERIFY (fix d)
hdr = open(os.path.join(ROOT, 'app', 'src', 'cpu', 'hot', 'banjo_merged_loads.h'), encoding='utf-8').read()
body = hdr[hdr.index('inline void Check('):]
body = body[:body.index('\n}\n')]
check(re.search(r'\{\n#if defined\(RENUT_HOT_MERGED_LOADS_VERIFY\)\n.*VerifyKey\(\).*\n#endif$', body, re.S),
      'banjo_merged_loads.h: Check does more than nothing without RENUT_HOT_MERGED_LOADS_VERIFY')
check('RightBytesMask' in hdr and 'namespace banjo::hot::merged_loads' in hdr, 'banjo_merged_loads.h: the helpers')

print(f'merge_loads_test: {checks} checks,', 'ALL OK' if not failures else f'{failures} FAILED')
sys.exit(1 if failures else 0)
