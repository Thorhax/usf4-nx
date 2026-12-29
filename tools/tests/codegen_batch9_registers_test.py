"""codegen_batch9_registers_test.py: agent CB's rules (batch9/cb.py: registers and addresses) on small functions.

    python tools/tests/codegen_batch9_registers_test.py            (some seconds)

1. Each rule takes its own shape and writes the text it should, and leaves the shape alone in which its proof does not hold.
2. No rule loses a hand-over that stands behind a statement on the same line (the fault of 27 December 2026).
3. The result is the same with one process and with three.
4. The new forms' numbers: idea 5441's clamp and carry for every shift count, against the plain text.
RENUT_B9_RULES=<folder>: other rules than tools/batch9.
"""
import collections
import os
import re
import random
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

BEHIND = ' ctx.r1 = l_r1;'
PCH = ('#pragma once\n#include <rex/ppc.h>\n#if defined(__SWITCH__) && defined(__aarch64__)\n[[gnu::always_inline]] static inline u64 rex_addr_reg_(RexR64 x) { return x.v; }\n#define REX_RQ(r) (RexR64{(r).u64})\n#define REX_R1(x) (RexR1U32{(u32)(x)})\n'
       '#define REX_ADDR_D(r, d) (((int64_t)(d) < 0 && !rex_is_r1_v<decltype(r)>) ? base + (uint64_t)(u32)((u32)(r) + (u32)(int32_t)(d)) \\\n'
       '    : ({ decltype(base + 0) rex_p_; __asm__("add %x0, %x1, %w2, uxtw" : "=r"(rex_p_) : "r"(base), "r"(rex_addr_reg_(r))); rex_p_ + (int64_t)(d); }))\n'
       '#else\n#define REX_RQ(r) ((r).u32)\n#endif\nstruct RexR1Plain { u32 v; };\n'
       '#if defined(__SWITCH__) && defined(__aarch64__) && defined(REX_RQ) && !defined(REX_RQE)\n#define REX_RQE(r, k) (RexR64E<(k)>{(r).u64})\n#define REX_R1E(x, k) (RexR1E<(k)>{(u32)(x)})\n#undef REX_ADDR_D\n'
       '#define REX_ADDR_D(r, d) (((int64_t)(d) < 0 && !rex_is_r1e_v<std::remove_cvref_t<decltype(r)>>) ? base + (uint64_t)(u32)((u32)(r) + (u32)(int32_t)(d)) \\\n'
       '    : ({ decltype(base + 0) rex_p_; __asm__("add %x0, %x1, %w2, uxtw" : "=r"(rex_p_) : "r"(base), "r"(rex_addr_reg_(r)), "i"(rex_ep_v<std::remove_cvref_t<decltype(r)>>)); rex_p_ + (int64_t)(d); }))\n'
       '#elif !defined(REX_RQE)\n#define REX_RQE(r, k) REX_RQ(r)\n#define REX_R1E(x, k) REX_R1(x)\n#endif\n#if 1\n#define REX_PF_TRAIL(ea, site, ...) rex_pf_trail_(ctx, (u32)(ea) >> 6)\n'
       '#define REX_PF_TRAIL2(ea1, ea2, site, ...) rex_pf_trail2_(ctx, (u32)(ea1) >> 6, (u32)(ea2) >> 6)\n#else\n#define REX_PF_TRAIL(ea, site, ...) ((void)0)\n#define REX_PF_TRAIL2(ea1, ea2, site, ...) ((void)0)\n#endif\n#if 1\n'
       '#define REX_CALL_INDIRECT_FUNC_AT(function, site, x) do { x = RexSiteFind(&rex_site_cache_, rex_site_t_, ctx, base); } while (0)\n#endif\n'
       'static inline void rex_pf_list_(uint8_t* base, u32 p, u32 link) { u32 at_ = rex_pf_object_(p) ? p + link : 0u; __asm__("" : "+r"(at_)); }\n#if 1\n'
       '#define REX_PF_ARRAY_VIA(ea, site, a, ao, b, field, vo) REX_PF_IF_(site, { both(ea, a, b); })\n#else\n#define REX_PF_ARRAY_VIA(...) ((void)0)\n#endif\n'
       '// rex_spec_load\n#if 1\n#define REX_PF_LIST(p, site, link, ...) REX_PF_IF_(site, rex_pf_list_(base, (p), (link), __VA_ARGS__))\n#else\n#define REX_PF_LIST(p, site, link, ...) ((void)0)\n#endif\n'
       '#if 1\nstatic inline void rex_pf_array_(uint8_t* base, u32 ea, u32 step, u32 o) {\n  { const u32 ea2_ = (ea & ~0xFFFu) | ((ea + step) & 0xFFFu);\n    look(ea2_, o); }\n}\n'
       '#define REX_PF_UNP_(...) __VA_ARGS__\n#define REX_PF_ARRAY(ea, site, step, ...) REX_PF_IF_(site, rex_pf_array_(base, (u32)(ea), (u32)(step), __VA_ARGS__))\n'
       '#define REX_PF_VIA(ea, site, step, field, ...) REX_PF_IF_(site, rex_pf_via_(base, (u32)(ea), (u32)(step), (field), __VA_ARGS__))\n#else\n'
       '#define REX_PF_ARRAY(ea, site, step, ...) ((void)0)\n#define REX_PF_VIA(ea, site, step, field, ...) ((void)0)\n#endif\n'
       '#if 1\n[[gnu::always_inline]] static inline void rex_pf_run_post_(PPCContext& c, unsigned long long word) {\n  unsigned long long p;\n'
       '  __asm__("ldr %0, %1\\n\\tstr %2, [%0], #8\\n\\tand %0, %0, #0xfffffffffffff7ff\\n\\tstr %0, %1"\n                       : "=&r"(p), "+m"(c.run_box)\n                       : "r"(word));\n}\n'
       '#define REX_PF_RUN(ea, site, ...) rex_pf_run_post_(ctx, (unsigned long long)(u32)(ea) | (unsigned long long)(rex_pf_run_(site) + 1) << 32)\n#else\n#define REX_PF_RUN(ea, site, ...) ((void)0)\n#endif\n'
       '#define REX_LOAD_D_U8(r, d) (*(REX_GUEST_VOLATILE u8*)REX_ADDR_D(r, d))\n#define REX_LOAD_D_F32(r, d) RexFloatFromBigEndian(REX_ADDR_D(r, d))\n#define REX_KA(k) (k)\n#define REX_CARD_ASM1(ea) __asm__("look %w0" : : "r"((uint64_t)(ea)))\n// end of batch 8 idea 356/357: REX_BSWAP128 as REV64 + EXT\n')
LOCALS = ''.join('\tPPCRegister %s{};\n' % r for r in ('r10', 'r11', 'r12', 'r28', 'r29', 'r30', 'r31', 'temp')) + '\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n\tPPCRegister ctr{};\n\tPPCVRegister l_v1{};\n'
HEAD = ('#pragma once\nnamespace banjo::hot::n_%s {\n%stemplate <class S>\n[[gnu::always_inline]] static inline void f_sub_%s(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s) {\n'
        '\tREX_CARD_RUN_DECL\n\tPPCRegister l_r1 = ctx.r1; REX_STACK_RANGE(l_r1);\n\tPPCRegister l_r3 = ctx.r3;\n\tPPCRegister l_r4 = ctx.r4;\n' + LOCALS.replace('%', '%%') + '\ts.Hit(0);\n')
TAIL = '\t{ ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); return; }\n}\n}\n'
CALL = '\t{ if (s.Open()) return; ctx.r1 = l_r1; ctx.r3 = l_r3; REX_CARD_FLUSH(); sub_82009000(ctx, base); l_r1 = ctx.r1; l_r3 = ctx.r3; }\n'
STOP = '\tif (s.Stopped()) return;\n'
LOOP = '\tif (cr6.eq) goto loc_82000040;\n'


def st(p, d, v):
    return '\tBANJO_HOT_STORE_D_U32(%s, %d, %s.u32);\n' % (p, d, v) + STOP


SRAD = ('\ttemp.u64 = l_r4.u64 & 0x7F;\n\tif (temp.u64 > 0x3F) temp.u64 = 0x3F;\n\txer.ca = (l_r3.s64 < 0) & (((l_r3.s64 >> temp.u64) << temp.u64) != l_r3.s64);\n'
        '\tif (l_r4.u64 & 0x40) xer.ca = l_r3.s64 < 0;\n\tl_r3.s64 = l_r3.s64 >> temp.u64;\n')
VIA = ('\tr31.u64 = l_r3.u64;\nloc_82000040:\n\ts.Hit(1);\n\tREX_PF_ARRAY_VIA(r31.u32 + 0, 0x82000040u, 8, (0, 68), 4, 12, (28, 36));\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 0);\n'
       '\tr31.s64 = r31.s64 + %d;\n\tcr6.compare<uint32_t>(r11.u32, 0, xer);\n' + LOOP)
JOIN = '\tcr6.compare<uint32_t>(l_r4.u32, 0, xer);\n\tl_r3.u64 = REX_LOAD_D_U32(REX_RQ(r11), 8);\n\tif (cr6.eq) goto loc_82000040;\n\ts.Hit(1);\n%sloc_82000040:\n\ts.Hit(2);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 12);\n\tl_r4.u64 = r12.u64;\n'
MEMBER = ('template <class S>\n[[gnu::always_inline]] static inline void f_sub_82009000(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s%s) {\n\tPPCRegister r31{};\n\ts.Hit(0);\n%s}\n')
FRAME = (MEMBER % (', PPCRegister& l_r1, PPCRegister& l_r3', '\tREX_CHAIN_STORE(BANJO_HOT_STORE_D_U32(REX_R1(l_r1.u32), -96, l_r1.u32));\n\tl_r1.u64 = l_r1.u64 - 96;\n' + st('REX_R1(l_r1.u32)', 80, 'l_r3') + CALL
                   + '\tr31.u64 = REX_LOAD_D_U32(REX_R1(l_r1.u32), 80);\n\tl_r3.u64 = r31.u64;\n%s'))
QUIET = MEMBER % (', PPCRegister& l_r3', '%s')
SWAP = ('\tPPCRegister& l_r11 = ctx.r11;\n\tctr.u64 = r12.u64;\n\t{\n\t\tconst auto s_r11 = l_r11; l_r11 = r11;\n'
        '\t\tif (REX_PROMOTED_IS(ctr.u32, 0x82009000u)) [[likely]] { REX_PROMOTED_CALL(0x82009000, sub_82009000); f_sub_82009000(ctx, base, s, l_r3); if (s.Stopped()) return; } '
        'else [[unlikely]] { ctx.r3 = l_r3; REX_CARD_FLUSH(); REX_CALL_INDIRECT_FUNC_AT(0x82000200, 1, ctr.u32); l_r3 = ctx.r3; }\n\t\tl_r11 = s_r11;\n\t}\n')
DOTS = ('\tsimde__m128 rex_dp0, rex_dp1, rex_dp2, rex_dp3;\n' + ''.join('\tsimde_mm_store_ps(%s.f32, REX_DP_SUM(rex_dp%d = REX_DP_PRODUCTS(simde_mm_load_ps(%s.f32), simde_mm_load_ps(%s.f32), 0xFF)));\n' % q for q in
        (('l_v12', 0, 'l_v1', 'l_v5'), ('l_v11', 1, 'l_v2', 'l_v5'), ('l_v10', 2, 'l_v3', 'l_v5'), ('l_v9', 3, 'l_v4', 'l_v5'))) + '\tif (cr6.eq) {\n\t\tr11.u64 = 0;\n\t} else {\n\t\tr11.u64 = 1;\n\t}\n%s'
        + ''.join('\tsimde_mm_store_si128((simde__m128i*)%s.u32, simde_mm_unpackhi_epi32(simde_mm_load_si128((simde__m128i*)%s.u32), simde_mm_load_si128((simde__m128i*)%s.u32)));\n%%s' % q for q in (('l_v12', 'l_v12', 'l_v10'), ('l_v11', 'l_v11', 'l_v9')))
        + '\tsimde_mm_store_si128((simde__m128i*)l_v12.u32, simde_mm_unpackhi_epi32(simde_mm_load_si128((simde__m128i*)l_v12.u32), simde_mm_load_si128((simde__m128i*)l_v11.u32)));\n')
PAIR = ('\tif (uint32_t(r11.u32) == uint32_t(l_r3.u32) + 16u && ::banjo::hand::detail::Straight(uint32_t(l_r3.u32), 16u)) [[likely]] {\n\t\tone();\n\t} else {\n\t\ttwo();\n\t}\n')
SWITCH = QUIET % ('\t{ u32 sw1_0 = l_r3.u32; __asm__("" : "+r"(sw1_0)); if (sw1_0 > 3u) __builtin_unreachable(); switch (sw1_0) {\n\tcase 0: goto loc_82009010;\n\tdefault: goto loc_82009020;\n\t} }\n'
                  'loc_82009010:\n\ts.Hit(1);\n\tl_r3.s64 = 1;\nloc_82009020:\n\ts.Hit(2);\n')
SWAPS = ('\tsimde_mm_store_si128((simde__m128i*)l_v1.u8, REX_LOAD_UNALIGNED(l_r3.u32));\n%s\tsimde_mm_store_si128((simde__m128i*)ctx.v2.u8, REX_LOAD_UNALIGNED(l_r4.u32));\n')
BACK = ''.join('\tea = (l_r1.u32 + %d) & ~0xF;\n\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), REX_BSWAP128(simde_mm_load_si128((simde__m128i*)%s.u8)));\n' % q for q in ((80, 'l_v1'), (96, 'ctx.v2')))
BORROW = '\txer.ca = %(p)s.u32 >= %(q)s.u32;\n\t%(t)s.s64 = %(p)s.s64 - %(q)s.s64;\n\ttemp.u8 = (~%(t)s.u32 + %(t)s.u32 < ~%(t)s.u32) | (~%(t)s.u32 + %(t)s.u32 + xer.ca < xer.ca);\n\t%(t)s.u64 = ~%(t)s.u64 + %(t)s.u64 + xer.ca;\n\txer.ca = temp.u8;\n\t%(t)s.u64 = %(t)s.u32 & 0x1;\n' % dict(t='r11', p='l_r3', q='l_r4')
COUNT = ('\tr31.u64 = l_r3.u64;\n\tr30.s64 = 0;\nloc_82000040:\n\ts.Hit(1);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 0);\n%s\tr31.s64 = r31.s64 + 4;\n\tcr6.compare<uint32_t>(r11.u32, 0, xer);\n' + LOOP + '\tl_r3.u64 = r30.u64;\n')
BASEAT = ('\tr31.u64 = l_r3.u64;\nloc_82000040:\n\ts.Hit(1);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 0);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 8);\n%s\tr31.s64 = r31.s64 + 4;\n\tcr6.compare<uint32_t>(r12.u32, 0, xer);\n' + LOOP)

# rule: (body, what must be there, what must be gone), then bodies the rule must leave alone. A pair (member, body) puts a member in front.
SHAPES = {
    'i5402e': [('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 4);\n\tREX_PREFETCH_GUEST(r11.u32);\n\tREX_PF_AHEAD_D(r11.u32, 64, 0);\n', ['REX_PREFETCH_GUEST_Q(r11);', 'REX_PF_AHEAD_D(REX_RQ(r11), 64, 0)'], ['GUEST(r11.u32)']),
               ('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 4);\n\tREX_PREFETCH_GUEST(r11.u32 + 1496);\n\tREX_PREFETCH_GUEST(r11.u32 - 24);\n', ['REX_PREFETCH_GUEST_QD(r11, 1496);', 'REX_PREFETCH_GUEST_QD(r11, -24);'], ['GUEST(r11.u32']),     # port 1858
               '\tREX_PREFETCH_GUEST(r11.u32 + r12.u32);\n\tr12.u64 = REX_LOAD_D_U32(REX_R1(l_r1.u32), 8);\n'],
    'i5403': [('\tr31.s64 = l_r3.s64 + 16;\n' + LOOP + '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 4);\n' + st('REX_RQ(r31)', 8, 'r11') + 'loc_82000040:\n\ts.Hit(1);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 0);\n\tl_r3.u64 = r12.u64;\n',
               ['REX_LOAD_D_U32(REX_RQ(l_r3), 20)', 'BANJO_HOT_STORE_D_U32(REX_RQ(l_r3), 24, r11.u32)'], ['REX_RQ(r31)']),
              # the first pointer is another number by then
              '\tr31.s64 = l_r3.s64 + 16;\n\tl_r3.u64 = 0;\n' + LOOP + '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 4);\n' + st('REX_RQ(r31)', 8, 'r11') + 'loc_82000040:\n\ts.Hit(1);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 0);\n\tl_r3.u64 = r12.u64;\n',
              # a call in between may change it (l_r3 comes back from the context)
              '\tr31.s64 = l_r3.s64 + 16;\n' + CALL + LOOP + '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 4);\n' + st('REX_RQ(r31)', 8, 'r11') + 'loc_82000040:\n\ts.Hit(1);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 0);\n\tl_r3.u64 = r12.u64;\n'],
    'i5430': [('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 4);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 8);\n\tl_r3.u64 = r12.u32 + r11.u32;\n\tl_r3.u64 = r11.u64;\n', ['r11.u64 = REX_VALUE_LOAD(REX_LOAD_D_U32(REX_RQ(l_r3), 4));'], []),
              '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 4);\n\tl_r3.u64 = REX_LOAD_D_U32(REX_RQ(r11), 8);\n'],
    'i5430c': [('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 4);\n\tREX_CARD(r11.u64);\n\tl_r3.u64 = r11.u64;\n', ['r11.u64 = REX_VALUE_LOAD(REX_LOAD_D_U32(REX_RQ(l_r3), 4));'], []),
               '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 4);\n\tl_r3.u64 = REX_LOAD_D_U32(REX_RQ(r11), 8);\n'],
    'i5406': [('\tr11.u64 = l_r3.u32 & 0xFF;\n\tcr6.compare<uint32_t>(r11.u32, 0, xer);\n\tl_r3.u64 = r11.u64;\n', ['r11.u64 = REX_VALUE_LOAD(l_r3.u32 & 0xFF);'], []),
              '\tr11.u64 = l_r3.u32 & 0xFF;\n\tcr6.compare<uint32_t>(r11.u32, 0, xer);\n\tr11.u64 = 0;\n'],
    'i5407b': [('\t{ const u64 rex_w2_ = REX_LOAD_D_U64(REX_RQ(l_r3), 12); r11.u64 = rex_w2_ >> 32; r12.u64 = (u32)rex_w2_; }\n\tl_r3.u64 = r12.u64;\n\tl_r4.u64 = r11.u64;\n',
               ['{ const u32 rex_wa_ = REX_LOAD_D_U32(REX_RQ(l_r3), 12), rex_wb_ = REX_LOAD_D_U32(REX_RQ(l_r3), 16); r11.u64 = rex_wa_; r12.u64 = rex_wb_; }'], ['rex_w2_']),
              '\t{ const u64 rex_w2_ = REX_LOAD_D_U64(REX_RQ(l_r3), 12); r11.u64 = rex_w2_ >> 32; r12.u64 = (u32)rex_w2_; }\n\tcr6.compare<uint32_t>(r12.u32, 0, xer);\n\tl_r3.u64 = r11.u64;\n'],
    'i5408': [('\tr11.u64 = REX_LOAD_U32(l_r3.u32);\n\tBANJO_HOT_STORE_U32_C(l_r3.u32, r11.u32);\n' + STOP, ['REX_LOAD_D_U32(REX_RQ(l_r3), 0)', 'BANJO_HOT_STORE_D_U32_C(REX_RQ(l_r3), 0, r11.u32)'], ['l_r3.u32']),
              '\tr11.u64 = REX_LOAD_U32(l_r3.u32);\n\tl_r3.u64 = r11.u64;\n'],
    'i5410b': [('\tr11.u64 = REX_LOAD_U32(l_r3.u32 + l_r4.u32);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 4);\n', ['REX_LOAD_U32((u32)(l_r3.u64 + l_r4.u64))'], []),
              '\tr30.u64 = l_r4.u32 >> 4;\n\tr31.u64 = REX_LOAD_U32(l_r3.u32 + r30.u32);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 4);\n'],
    'i5415': [('\tcr6.eq = (((const u64*)l_v1.u8)[1] | l_v1.u32[1]) == 0;\n', ['((const u64*)l_v1.u8)[1] | ((const u64*)l_v1.u8)[0] >> 32'], ['u32[1]']), '\tcr6.eq = (((const u64*)l_v1.u8)[1] | l_v1.u32[2]) == 0;\n'],
    'i5418': [],
    'i5422': [((FRAME % '\tl_r1.s64 = l_r1.s64 + 96;\n', '\tf_sub_82009000(ctx, base, s, l_r1, l_r3); if (s.Stopped()) return;\n'),
               ['PPCRegister m_r1{};', 'm_r1.u64 = l_r1.u64 - 96;', 'REX_LOAD_D_U32(REX_R1(m_r1.u32), 80)', 'ctx.r1 = m_r1;', 'm_r1 = ctx.r1; l_r1.u64 = m_r1.u64 + 96;'], ['l_r1.s64 + 96']),
              # the frame is raised on one way only
              (FRAME % '\tif (cr6.eq) goto loc_82009040;\n\tl_r1.s64 = l_r1.s64 + 96;\nloc_82009040:\n\ts.Hit(1);\n', '\tf_sub_82009000(ctx, base, s, l_r1, l_r3); if (s.Stopped()) return;\n')],
    'i5432': [('\tREX_PF_ARRAY(l_r3.u32 + 8, 0x82000100u, 4, 0);\n\tr11.u64 = REX_LOAD_D_U32(l_r3.u32 + 8);\n'.replace('D_U32(l_r3.u32 + 8)', 'U32(l_r3.u32 + 8)'), ['U32(l_r3.u32 + 8);\n\tREX_PF_ARRAY('], []),
              '\tREX_PF_ARRAY(l_r3.u32 + 8, 0x82000100u, 4, 0);\n\tl_r3.u64 = REX_LOAD_U32(l_r3.u32 + 8);\n',  # its register is another number behind the load
              '\tREX_PF_ARRAY(l_r3.u32 + 8, 0x82000100u, 4, 0);\n' + st('REX_RQ(l_r4)', 0, 'r12') + '\tr11.u64 = REX_LOAD_U32(l_r3.u32 + 8);\n'],
    'i5434b': [('\tREX_PF_ARRAY_VIA(r31.u32 + 0, 0x82000040u, 8, (0, 68), 4, 12, (28, 36));\n', ['REX_PF_ARRAY_VIA(REX_RQ(r31), 0x82000040u, 8,'], [])],
    'i5435': [],
    'i5439': [((QUIET % '\tl_r3.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 4);\n', SWAP), ['{ const auto s_r11 = l_r11; l_r11 = r11; ctx.r3 = l_r3;', 'l_r3 = ctx.r3; l_r11 = s_r11; }', 'sub_82009000); f_sub_82009000(ctx, base, s, l_r3);'], ['\t\tl_r11 = s_r11;\n']),
              (QUIET % '\tl_r3.u64 = ctx.r11.u64;\n', SWAP), (QUIET % CALL.replace('ctx.r1 = l_r1; ', '').replace('l_r1 = ctx.r1; ', ''), SWAP)],  # the member reads the field; it makes a call
    'i5440': [('\tREX_CHAIN_STORE(BANJO_HOT_STORE_D_U32(REX_R1(l_r1.u32), -3248, l_r1.u32));  // stack\n\tl_r1.u64 = l_r1.u64 - 3248;\n', ['REX_CHAIN_STORE(BANJO_HOT_STORE_D_U32(REX_RQ_LESS(l_r1, 3248), 0, l_r1.u32));  // stack'], ['-3248']),
              '\tREX_CHAIN_STORE(BANJO_HOT_STORE_D_U32(REX_R1(l_r1.u32), -256, l_r1.u32));\n\tl_r1.u64 = l_r1.u64 - 256;\n'],
    'i5441': [(SRAD, ['temp.u64 = (l_r4.u64 | (0 - ((l_r4.u64 >> 6) & 1))) & 0x3F;', 'xer.ca = (l_r3.s64 < 0) & (((('], ['if (']),
              SRAD.replace('0x40', '0x20'), SRAD.replace('& 0x7F', '& 0x3F')],
    'i5444': [(VIA % 4, ['REX_PF_VIA_FIRST(rex_pk0, r31.u32 + 0, 4);\nloc_82000040:', 'REX_PF_ARRAY_VIA_KEPT(rex_pk0, r31.u32 + 0, 0x82000040u, 8, (0, 68), 12, (28, 36));', 'uint32_t rex_pk0{};'], ['REX_PF_ARRAY_VIA(']),
              VIA % 8,                                                                           # the other step: the nearer word is not the last round's
              LOOP + (VIA % 4),                                                                  # another way into the loop
              (VIA % 4).replace('\tr11.u64', CALL + '\tr31.u64 = l_r3.u64;\n\tr11.u64')],         # the pointer is set in the loop as well
    # GCC would take the two starts and the pointer apart again
    'i5446': [('\tr30.s64 = l_r3.s64 - l_r4.s64;\n\tr31.u64 = l_r4.u64;\nloc_82000040:\n\ts.Hit(1);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 0);\n' + st('(r30.u32 + r31.u32)', 0, 'r11').replace('_D_U32((r30.u32 + r31.u32), 0', '_U32(r30.u32 + r31.u32')
               + '\tr31.s64 = r31.s64 + 4;\n\tcr6.compare<uint32_t>(r11.u32, 0, xer);\n' + LOOP, ['r30.s64 = l_r3.s64 - l_r4.s64;  __asm__("" : "+r"(r30.u64));'], []),
              '\tr30.s64 = l_r3.s64 - l_r4.s64;\n\tr11.u64 = REX_LOAD_U32(r30.u32 + l_r4.u32);\n'],  # no loop
    'i5447': [(DOTS % ('', '', ''), ['REX_DP_QUAD2(rex_dp0, rex_dp1, rex_dp2, rex_dp3)'], []),
              DOTS % (CALL, '', ''),                                                                  # a call in between
              DOTS % ('\tctx.fpscr.enableFlushMode();\n', '', '')],                                   # the mode of the sums is another
    'i5448': [('\tr11.s64 = l_r3.s64 + 16;\n' + PAIR, ['\tif (::banjo::hand::detail::Straight(uint32_t(l_r3.u32), 16u)) [[likely]] {'], ['+ 16u &&']),
              '\tr11.s64 = l_r3.s64 + 32;\n' + PAIR, '\tr11.s64 = l_r3.s64 + 16;\n\tl_r3.u64 = l_r4.u64;\n' + PAIR, '\tr11.s64 = l_r3.s64 + 16;\nloc_82000040:\n\ts.Hit(1);\n' + PAIR],
    'i5445b': [((SWITCH, '\tl_r3.s64 = 3;\n\tf_sub_82009000(ctx, base, s, l_r3); if (s.Stopped()) return;\n'), ['if (!__builtin_constant_p(sw1_0)) __asm__("" : "+r"(sw1_0));'], []),
               (SWITCH, '\tl_r3.u64 = l_r4.u64;\n\tf_sub_82009000(ctx, base, s, l_r3); if (s.Stopped()) return;\n')],
    'i5427b': [(SWAPS % '', ['rex_swt = REX_SWAP_TABLE(', 'REX_LOAD_UNALIGNED_BY(l_r3.u32, rex_swt)', 'REX_LOAD_UNALIGNED_BY(l_r4.u32, rex_swt)'], []), SWAPS % CALL,
               SWAPS % '' + BACK],                                                               # both come in and go out again: GCC folds the known tables
    'i5427': [(SWAPS % '', ['rex_swt = REX_SWAP_TABLE(', 'REX_LOAD_UNALIGNED_BY(l_r3.u32, rex_swt)', 'REX_LOAD_UNALIGNED_BY(l_r4.u32, rex_swt)'], []), SWAPS % CALL],
    'i5449': [(BORROW + '\tl_r3.u64 = r11.u64;\n', ['r11.u64 = u64(l_r3.u32 < l_r4.u32);'], ['~r11']),
              (BORROW + '\tl_r3.u64 = r11.u64;\n').replace('r11.u64 = r11.u32 & 0x1;', 'r11.u64 = r11.u32 & 0x3;'),
              (BORROW + '\tl_r3.u64 = r11.u64;\n').replace('\ttemp.u8', '\tl_r4.u64 = r11.u64;\n\ttemp.u8')],
    'i5450b': [(COUNT % '\tr30.s64 = r30.s64 + 1;\n', ['u64 rex_n0_;', '\trex_n0_ = r31.u64;', 'r30.s64 += int64_t(r31.u64 - rex_n0_) >> 2;'], ['r30.s64 + 1']),
               (COUNT % '\tr30.s64 = r30.s64 + -4;\n', ['r30.s64 -= int64_t(r31.u64 - rex_n0_);'], ['r30.s64 + -4']),
               COUNT % '\tif (cr6.gt) goto loc_82000060;\n\tr30.s64 = r30.s64 + 1;\nloc_82000060:\n\ts.Hit(2);\n',      # not in every turn
               COUNT % '\tr30.s64 = r30.s64 + 1;\n\tl_r4.u64 = r30.u64;\n'],                                              # read inside
    'i5451': [('\tREX_PF_ARRAY(l_r3.u32 + 8, 0x82000100u, 4, 0);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 8);\n\tREX_PF_VIA(r31.u32 + 0, 0x82000104u, 4, 16, 0);\n',
                ['REX_PF_ARRAY_Q(REX_RQ(l_r3), 8, 0x82000100u, 4, 0);', 'REX_PF_VIA_Q(REX_RQ(r31), 0, 0x82000104u, 4, 16, 0);'], []),
              '\tREX_PF_ARRAY(l_r3.u32 + 0, 0x82000100u, -4, 0);\n\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 0);\n'],              # in front of the word: no displacement
    'i5461': [],
    'i5462': [('\tr11.s64 = l_r4.s16;\n\tr12.u64 = ((uint32_t)(r11.u32 << 2));\n\tl_r3.u64 = r12.u64;\n', ['{ const u32 rex_h_ = l_r4.u32; r11.s64 = l_r4.s16; r12.u64 = REX_SLW_S16(rex_h_, 2); }'], ['<< 2']),
              ('\tr11.s64 = l_r4.s16;\n\tl_r4.u64 = 0;\n\tr12.u64 = ((uint32_t)(r11.u32 << 2));\n\tl_r3.u64 = r12.u64;\n', ['r11.s64 = l_r4.s16;\n\tl_r4.u64 = 0;\n\tr12.u64 = REX_SLW_S16(r11.u32, 2);'], ['<< 2']),
              '\tr11.s64 = l_r4.s16;\n\tr12.u64 = ((uint32_t)(r11.u32 << 2));\n\tcr6.compare<uint32_t>(r12.u32, 0, xer);\n',                       # looked at as 32 bits only
              '\tr11.s64 = l_r4.s16;\n\tr12.u64 = ((uint32_t)(r11.u32 << 17));\n\tl_r3.u64 = r12.u64;\n',                                    # the instruction has no such form
              '\tr11.s64 = l_r4.s16;\n\tr11.u64 = l_r3.u64;\n\tr12.u64 = ((uint32_t)(r11.u32 << 2));\n\tl_r3.u64 = r12.u64;\n'],              # another number by then
    'i5463': [('\tr11.s64 = l_r3.s64 + -1;\n\tcr6.compare<uint32_t>(r11.u32, 6, xer);\n\tl_r3.u64 = r11.u64;\n', ['r11.u64 = REX_SUM_ONE(l_r3.s64 + -1);'], []),
              ('\tr11.u64 = l_r3.u64 + l_r4.u64;\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), -4);\n\tl_r3.u64 = r11.u64;\n', ['r11.u64 = REX_SUM_ONE(l_r3.u64 + l_r4.u64);'], []),
              '\tr11.s64 = l_r3.s64 + -1;\n\tcr6.compare<uint32_t>(r11.u32, 6, xer);\n\tr11.u64 = 0;\n',                                   # in one width only
              '\tr31.u64 = l_r3.u64;\nloc_82000040:\n\ts.Hit(1);\n\tr31.s64 = r31.s64 + 4;\n\tcr6.compare<uint32_t>(r31.u32, 64, xer);\n' + LOOP + '\tl_r3.u64 = r31.u64;\n'],   # a loop's own step
    'i5453': [],
    'i5464': [(JOIN % '\tl_r3.u64 = 0;\n', ['REX_HOLD(rex_h_r11, r11);\n\tl_r3.u64 = REX_LOAD_D_U32(REX_RQH(r11, rex_h_r11), 8);', 'r12.u64 = REX_LOAD_D_U32(REX_RQH(r11, rex_h_r11), 12);', '[[maybe_unused]] decltype(base + 0) rex_h_r11;'], []),
              JOIN % '\tr11.u64 = l_r4.u64;\n',                                                # another number on one way
              JOIN % '\tr11.s64 = r11.s64 + 4;\n',
              JOIN.replace('\tl_r3.u64 = REX_LOAD_D_U32(REX_RQ(r11), 8);\n', '') % '\tl_r3.u64 = REX_LOAD_D_U32(REX_RQ(r11), 8);\n',   # looked through on one way only
              JOIN.replace('REX_RQ(r11), 12', 'REX_RQ(r11), -12') % '',                       # its sum is cut to 32 bits
              JOIN % '\tsub_82009000(ctx, base);\n'],                                          # a call between
    'i5465': [('\tr11.s64 = -2095644672;\n\tl_r3.u64 = REX_LOAD_D_U64(REX_RQ(r11), 8);\n\tr11.u64 = 0;\n', ['r11.u64 = 2199322624u;'], ['-2095644672']),
              '\tr11.s64 = -2095644672;\n\tl_r3.u64 = REX_LOAD_D_U64(REX_RQ(r11), 8);\n\tl_r4.u64 = r11.u64;\n',             # looked at whole
              '\tr11.s64 = -2095644672;\n\tcr6.compare<int64_t>(r11.s64, 0, xer);\n',
              '\tr11.s64 = -2095644672;\n\tl_r3.f64 = 0;\n\tctx.r11 = r11;\n',                                             # handed over
              '\tl_r3.s64 = -2095644672;\n\tr11.u64 = REX_LOAD_D_U64(REX_RQ(l_r3), 8);\n',                                 # the caller's register
              '\tr11.s64 = 1140850688;\n\tl_r3.u64 = REX_LOAD_D_U64(REX_RQ(r11), 8);\n\tr11.u64 = 0;\n'],                     # no bits above
    'i5456c': [(BASEAT % '', ['decltype(base + 0) rex_bd0_;', '\trex_bd0_ = REX_BASE_B(8);  // 5456\nloc_82000040:', 'REX_LOAD_B_U32(rex_bd0_, REX_RQ(r11), 8)'], ['REX_LOAD_D_U32(REX_RQ(r11), 8)']),
               BASEAT % '\tr30.u64 = REX_LOAD_D_U32(REX_RQ(r11), 12);\n',                       # the pointer is read through twice
               LOOP + BASEAT % ''],                                                              # another way into the loop
    'i5457': [('\tREX_PF_LIST(l_r3.u32, 0x82000100u, 16, 0, 64);\n\tl_r3.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 16);\n', ['REX_PF_LIST_Q(REX_RQ(l_r3), 0x82000100u, 16, 0, 64);'], []),
              '\tREX_PF_LIST(l_r3.u32, 0x82000100u, -8, 0, 64);\n\tREX_PF_LIST(l_r3.u32 + 4, 0x82000104u, 16, 0, 64);\n'],              # a link in front of the node; a sum
    'i5452b': ['\tREX_PF_TRAIL(l_r3.u32 + 8, 0x82000100u, 0);\n'],                                    # its work is in the header: the copies stay
    'i5468': ['\tREX_PF_ARRAY_VIA(r31.u32 + 0, 0x82000040u, 8, (0, 68), 4, 12, (28, 36));\n'],                        # its work is in the header, behind 5451's
    'i5469': [('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 0);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 8);\n', ['REX_LOAD_U32(l_r3.u32);', 'REX_LOAD_D_U32(REX_RQ(r11), 8)'], ['REX_RQ(l_r3)']),
              ('\tBANJO_HOT_STORE_D_U32(REX_RQ(r31), 0, l_r4.u32);\n' + STOP + '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 0);\n', ['BANJO_HOT_STORE_U32(r31.u32, l_r4.u32)', 'REX_LOAD_U32(r31.u32)'], ['REX_RQ(']),   # two at 0: an add for nothing
              ('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 0);\n\tr31.u64 = r11.u64;\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r31), 4);\n', ['REX_LOAD_U32(r31.u32)'], []),   # the other access is through another value
              ('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 0);\nloc_82000040:\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r31), 4);\n' + LOOP, ['REX_LOAD_U32(r31.u32)'], []),            # over a join nothing is shared
              '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 0);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r31), 4);\n',
              '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 0);\n\tif (cr6.eq) goto loc_82000040;\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r31), 4);\nloc_82000040:\n\tr12.u64 = 0;\n',   # shared on the way that falls through
              '\tr11.u64 = REX_LOAD_D_U32(REX_R1(l_r1.u32), 0);\n'],
    'i5426k': [('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 8);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 12);\n', ['REX_LOAD_D_U32(REX_RQ(l_r3), 8)', 'REX_LOAD_D_U32(REX_RQZ(r11), 12)'], []),
               ('\tr11.s64 = l_r3.s64 + 8;\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 12);\n\tr11.u64 = 0;\n', ['r11.u64 = REX_LOW_(l_r3.s64 + 8);', 'REX_RQZ(r11), 12'], []),
               ('\tr12.u64 = REX_LOAD_D_U32(REX_R1(l_r1.u32), 12);\n', ['REX_R1Z(l_r1)'], []),
               '\tr11.s64 = l_r3.s64 + 8;\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 12);\n\tl_r3.u64 = r11.u64;\n',             # the sum is looked at whole
               '\tr11.s64 = l_r3.s64 + 8;\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 12);\n\tctx.r11 = r11;\n',               # handed over
               '\tr11.u64 = REX_LOAD_D_U64(REX_RQ(l_r3), 8);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 12);\n',               # eight bytes: bits above
               '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 8);\n\tr11.s64 = r11.s64 + -4;\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 12);\n\tl_r4.u64 = r11.u64;\n'],   # a borrow
}
SHAPES['i5456e'] = SHAPES['i5456c'] + [((BASEAT % '').replace('REX_RQ(r11), 8', 'REX_RQE(r11, 3), 8'), ['decltype(base + 0) rex_bd0_;', 'REX_LOAD_B_U32(rex_bd0_, REX_RQ(r11), 8)'], ['REX_RQE('])]
SHAPES['i5426n'] = SHAPES['i5426k'] + [
    ('\tr11.u64 = REX_LOAD_D_U32(REX_RQE(l_r3, 2), 8);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQE(r11, 3), 12);\n', ['REX_LOAD_D_U32(REX_RQE(l_r3, 2), 8)', 'REX_LOAD_D_U32(REX_RQEZ(r11, 3), 12)'], []),
    ('\tr12.u64 = REX_LOAD_D_U32(REX_R1E(l_r1.u32, 4), 12);\n', ['REX_R1EZ(l_r1, 4)'], [])]
SHAPES['i5470'] = [
    ('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 8);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 12);\n', ['REX_LOAD_D_U32(REX_RQ(l_r3), 8)', 'REX_LOAD_O_U32(REX_RQ(r11), 12)'], []),
    ('\tr11.u64 = REX_VALUE_LOAD(REX_LOAD_D_U32(REX_RQ(l_r3), 8));\n\tr11.u64 = REX_LOADV_D_U8(REX_RQE(r11, 2), 12);\n', ['REX_LOADV_O_U8(REX_RQE(r11, 2), 12)'], []),
    '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 8);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 12);\n\tr10.u64 = REX_LOAD_D_U32(REX_RQ(r11), 16);\n',   # two accesses share the pointer's sum
    '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 8);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 0);\n',        # no displacement
    '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 8);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), -4);\n',       # wraps at 32 bits
    '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 8);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 4096);\n',     # no immediate
    '\tr12.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 12);\n']   # not loaded here
SHAPES['i5471'] = ['\tr12.u64 = REX_LOAD_D_U32(REX_R1P(l_r1.u32), 12);\n']   # its work is in the header
SHAPES['i5474'] = [
    ('\tr31.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 8);\n\tBANJO_HOT_STORE_D_U32_C(REX_RQ(r31), 12, l_r4.u32);\n' + STOP, ['BANJO_HOT_STORE_U32_C(r31.u32 + 12, l_r4.u32);'], ['BANJO_HOT_STORE_D_']),
    '\tr30.u64 = REX_LOAD_D_U32(REX_RQ(r31), 8);\n\tBANJO_HOT_STORE_D_U32_C(REX_RQ(r31), 12, l_r4.u32);\n' + STOP,     # the pointer is shared with a load
    '\tBANJO_HOT_STORE_D_U32(REX_RQ(r31), 12, l_r4.u32);\n' + STOP,                                                     # no card, no sum
    '\tBANJO_HOT_STORE_D_U32_C(REX_RQ(r31), -4, l_r4.u32);\n' + STOP]                                                   # wraps at 32 bits
SHAPES['i5475b'] = [
    ('\tr11.u64 = REX_LOAD_D_U32(REX_RQ(l_r3), 0);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r11), 8);\n', ['REX_LOAD_I_U32(REX_RQ(l_r3));', 'REX_LOAD_D_U32(REX_RQ(r11), 8)'], []),
    ('\tr11.u64 = REX_VALUE_LOAD(REX_LOAD_D_U64(REX_RQE(r31, 2), 0));\n', ['REX_VALUE_LOAD(REX_LOAD_I_U64(REX_RQE(r31, 2)))'], []),
    '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 0);\n\tr12.u64 = REX_LOAD_D_U32(REX_RQ(r31), 4);\n',                       # two accesses share the sum
    '\tBANJO_HOT_STORE_D_U32(REX_RQ(r31), 0, l_r4.u32);\n' + STOP,                                                      # a store stays
    '\tr11.u64 = REX_LOAD_D_U32(REX_RQ(r31), 4);\n',                                                                    # a displacement
    '\tr11.u64 = REX_LOAD_D_U32(REX_R1(l_r1.u32), 0);\n']                                                               # the stack
IN_PCH = {'i5471': ['REX_ADDR_D(r, d) (std::is_same_v<std::remove_cvref_t<decltype(r)>, RexR1Plain> ? base + (uint64_t)(u32)(r) + (int64_t)(d) : ((int64_t)(d) < 0 && !rex_is_r1e_v'],
          'i5475b': ['#define REX_LOAD_I_U32(q) REX_LOAD_D_U32(q, 0)', '#define REX_I_VOL_ volatile', '"m"(*(const REX_I_VOL_ uint8_t(*)[0x100000000ull])base)'],   # (volatile: GCC must not run it in front of its test)
          'i5470': ['#if defined(RENUT_POINTER_INDEX)', '#define REX_LOAD_O_U32(q, d) REX_LOAD_D_U32(q, d)', '#define REX_LOADV_O_U8(q, d) REX_LOADV_D_U8(q, d)', '__asm__("add %0, %1, %2" : "=r"(rex_b_) : "r"(base), "I"(d), '],
          'i5426n': ['#define REX_PLAIN_ADD_(r)\n', '#define REX_PLAIN_ADD_E_(r)\n', '#define REX_RQZ(r) REX_RQ(r)', '#define REX_RQEZ(r, k) REX_RQE(r, k)', '#define REX_R1EZ(r, k) REX_R1E((r).u32, k)', 'REX_PLAIN_ADD_E_(r) __asm__("add %x0, %x1, %w2, uxtw"', 'REX_PLAIN_ADD_(r) __asm__("add %x0, %x1, %w2, uxtw"'],
          'i5452b': ['#define REX_PF_TRAIL_ADDRESSES 1', '#define REX_PF_TRAIL_E_(ea) ((u32)(ea))', '#define REX_PF_TRAIL_E_(ea) ((u32)(ea) >> 6)', 'rex_pf_trail2_(ctx, REX_PF_TRAIL_E_(ea1), REX_PF_TRAIL_E_(ea2))'],
          'i5426k': ['#define REX_PLAIN_ADD_(r)\n', '#define REX_RQZ(r) REX_RQ(r)', '#define REX_LOW_(x) (x)', '#define REX_LOW_(x) ((u32)(x))', 'REX_PLAIN_ADD_(r) __asm__("add %x0, %x1, %w2, uxtw"'],
          'i5464': ['#define REX_HOLD(h, r) (h = rex_addr_of_(base, REX_RQ(r)))'], 'i5461': ['"r"((ea))'], 'i5462': ['sbfiz %w0, %w1, %2, #16', '#define REX_SLW_S16(h, k) ((u64)((u32)(int32_t)(int16_t)(h) << (k)))'], 'i5463': ['#define REX_SUM_ONE(v) '],
          'i5427b': ['#define REX_SWAP_TABLE(n) RexSwapTable<n>()', '#define REX_SWAP_TABLE(n) simde_mm_setzero_si128()'],
          'i5427': ['#define REX_SWAP_TABLE(n) RexSwapTable<n>()', '#define REX_SWAP_TABLE(n) simde_mm_setzero_si128()'],
          'i5451': ['  { const u32 ea2_ = ea + step;', '#define REX_PF_ARRAY_Q(...) ((void)0)', '  { const u32 ea2_ = (ea & ~0xFFFu) | ((ea + step) & 0xFFFu);', '#define REX_PF_ARRAY_Q(r, k, site, step, ...) REX_PF_ARRAY('],
          'i5457': ['#define REX_PF_LIST_Q(...) ((void)0)', '#define REX_PF_LIST_Q(r, site, link, ...) REX_PF_LIST((u32)(r), site, link, __VA_ARGS__)'],
          'i5453': ['stp %w2, %w3, [%0], #8', 'rex_pf_run_post_(ctx, (u32)(ea), (u32)(rex_pf_run_(site) + 1))'],
          'i5456c': ['#define REX_BASE_B(d) base\n', '#define REX_LOAD_B_U32(b, r, d) REX_LOAD_D_U32(r, d)', '#define BANJO_HOT_STORE_B_U32(b, r, d, y) BANJO_HOT_STORE_D_U32(r, d, y)'],
          'i5456e': ['#define REX_BASE_B(d) base\n', '#define REX_LOAD_B_U32(b, r, d) REX_LOAD_D_U32(r, d)', '#define BANJO_HOT_STORE_B_U32(b, r, d, y) BANJO_HOT_STORE_D_U32(r, d, y)'],
          'i5418': ['REX_SITE_MISS_(rex_site_cache_, rex_site_t_, ctx, base)', '#define REX_SITE_MISS_(slot, t, c, b) RexSiteFind(&slot, t, c, b)'], 'i5435': ['at_ &= (u32)((int32_t)at_ >> 31);'],
          'i5434b': ['csel %0, %0, %3, ls'], 'i5440': ['REX_RQ_LESS(r, n) (RexR64{', 'REX_RQ_LESS(r, n) ((r).u32'], 'i5402e': ['REX_PREFETCH_GUEST_QD(r, d) __builtin_prefetch', 'REX_PREFETCH_GUEST_QD(r, d) REX_PREFETCH_GUEST(', 'REX_PREFETCH_GUEST_Q(r) __builtin_prefetch', 'REX_PREFETCH_GUEST_Q(r) REX_PREFETCH_GUEST('],
          'i5444': ['#define REX_PF_VIA_FIRST(k, ea, b) (k', '#define REX_PF_VIA_FIRST(k, ea, b) ((void)0)']}
HAND_OVERS = {'i5422', 'i5439'}  # their work is hand-overs: i5422 hands r1 over from its own variable, i5439 moves a swap into the arms
PLAIN = re.compile(r'^\t(?:BANJO_HOT_STORE\w*\(|(?:l_|ll_)?r\d+\.\w+ = |temp\.\w+ = |xer\.|cr6\.|REX_PF_\w+\(|REX_PREFETCH\w*\(|REX_CHAIN_STORE\()[^\n]*?;(?=[ \t]*(?://[^\n]*)?$)', re.M)


def hand_overs(text):
    text = re.sub(r'//[^\n]*', '', text)
    return collections.Counter(re.findall(r'\bctx\.\w+ = l_\w+;|\bl_\w+ = ctx\.\w+;', text))


class TestRegisters(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='b9r_')
        self.mine = [r for r in step.chosen() if r[1] == 'cb']
        self.assertTrue(self.mine, 'no rule of cb.py in the order')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def tree(self, bodies):
        shutil.rmtree(self.tmp, ignore_errors=True)
        gen = self.tmp + '/app/generated'
        os.makedirs(gen + '/hot')
        with open(gen + '/renut_pch.h', 'w', newline='') as f:
            f.write(PCH)
        out = []
        for i, b in enumerate(bodies):
            a = '%08X' % (0x82000000 + 256 * i)
            member, body = b if isinstance(b, tuple) else ('', b)
            out.append(HEAD % (a, member, a) + body + TAIL)
            with open(gen + '/hot/n_%s.h' % a, 'w', newline='') as f:
                f.write(out[-1])
        return step.Tree(self.tmp), out

    def run_rule(self, bodies, rule):
        tree, old = self.tree(bodies)
        module = [m for r, m, _ in self.mine if r == rule]
        self.assertTrue(module, rule)
        text, shared, error, _ = step._run_rule(tree, {}, rule, module[0])
        self.assertEqual(error, '', rule)
        return old, [tree.read(p).decode() for p in tree.every()], tree.read(self.tmp + '/app/generated/renut_pch.h').decode()

    def test_every_rule_has_its_shape_here(self):
        self.assertEqual([r for r, _, _ in self.mine if r not in SHAPES], [])

    def test_each_rule_takes_its_shape_and_no_other(self):
        for rule, _, _ in self.mine:
            with self.subTest(rule):
                S = SHAPES[rule]
                old, new, pch = self.run_rule([s[0] if isinstance(s, tuple) and len(s) == 3 else s for s in S] or [''], rule)
                for s, a, b in zip(S, old, new):
                    if isinstance(s, tuple) and len(s) == 3:
                        for x in s[1]:
                            self.assertIn(x, b, '\n' + b[-900:])
                        for x in s[2]:
                            self.assertNotIn(x, b)
                    else:
                        self.assertEqual(a, b, 'a shape that is not this rule\'s was changed')
                for x in IN_PCH.get(rule, ()):
                    self.assertEqual(pch.count(x), 1, x)
                self.assertEqual(pch.count('\n#if'), pch.count('\n#endif'))

    def test_a_second_statement_stays(self):
        for rule, _, _ in self.mine:
            for s in SHAPES[rule][:1]:
                with self.subTest(rule):
                    member, body = s[0] if isinstance(s[0], tuple) else ('', s[0])
                    at = [m.end() for m in PLAIN.finditer(body)]
                    if rule in HAND_OVERS or not at:
                        continue
                    old, new, _ = self.run_rule([(member, body[:k] + BEHIND + body[k:]) for k in at], rule)
                    for a, b in zip(old, new):
                        self.assertEqual(dict(hand_overs(a) - hand_overs(b)), {}, rule)

    def test_the_header_names_no_type_of_the_switch_alone(self):
        """s8 to s64 are libnx's names: a macro of the PC's branch that casts to one passed the Switch build and broke the PC's (idea 5462, 27 December 2026)"""
        self.tree([s[0] if isinstance(s, tuple) and len(s) == 3 else s for S in SHAPES.values() for s in S])
        changed, failed = step.run_all(self.tmp, self.mine, 1, lambda *_: None)
        self.assertEqual(failed, [])
        for p, t in changed.items():
            if p.endswith('renut_pch.h'):
                self.assertEqual(re.findall(r'(?<![\w.>])s(?:8|16|32|64)\b(?=\s*[)(*&])', t.decode()), [])

    def test_one_process_and_three(self):
        bodies = [s[0] if isinstance(s, tuple) and len(s) == 3 else s for S in SHAPES.values() for s in S]
        self.tree(bodies)
        a, fa = step.run_all(self.tmp, self.mine, 1, lambda *_: None)
        b, fb = step.run_all(self.tmp, self.mine, 3, lambda *_: None)
        self.assertEqual((fa, fb), ([], []))
        self.assertGreater(len(a), len(self.mine))
        self.assertEqual(a, b)

    def test_the_clamped_count(self):
        """idea 5441: `n = min(c & 127, 63); ca = (x < 0) & (((x >> n) << n) != x); if (c & 64) ca = x < 0`, and the word's form"""
        rnd = random.Random(5441)
        for bits, k in ((64, 6), (32, 5)):
            top = (1 << bits) - 1
            signed = lambda v: v - (top + 1) if v >> (bits - 1) else v
            values = [0, 1, top, 1 << (bits - 1), (1 << (bits - 1)) - 1] + [rnd.getrandbits(bits) for _ in range(40)] + [top & ~((1 << i) - 1) for i in range(bits)]
            for c in list(range(256)) + [rnd.getrandbits(bits) for _ in range(40)]:
                n = min(c & (2 * bits - 1), bits - 1)
                m = (c | (-((c >> k) & 1) & top)) & (bits - 1)
                self.assertEqual(n, m, c)
                for v in values:
                    x = signed(v)
                    lost = signed(((x >> n) << n) & top) != x
                    ca = (x < 0) & lost
                    if c & bits:
                        ca = x < 0
                    self.assertEqual(ca, bool((x < 0) & (lost | ((c >> k) & 1))), (c, v))


if __name__ == '__main__':
    unittest.main(verbosity=1)
