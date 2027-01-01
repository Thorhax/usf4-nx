"""Port 906 (tools/codegen_batch8.py): game-code batch 8's 27 codegen edits as one post-codegen step.

    python tools/tests/codegen_batch8_test.py            (the synthetic cases, a few seconds)

Per edit a small before / after case in the shape of the generated text, the switches (one edit off, a list, all off), that a
second run changes nothing, that an edit whose pch anchor is missing is skipped whole, and that an edit that fails is
taken back. TestEquivalence runs when the console-tested tree of the batch is at hand (RENUT_B8_TREE, default
<repository>/../scratch/b8/tree, with the batch's scripts in RENUT_B8_IDEAS, default <repository>/../scratch/b8): it
applies the 27 original scripts to one copy of that tree and the tool to another and compares every file byte for byte
(RENUT_B8_EQUIV=0 leaves it out; it takes about three minutes and 300 MB of disk).
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import codegen_batch8 as cb  # noqa: E402

HEAD = 'BANJO_HOT_ROOT_SPEC static void f_sub_82000000(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s) {'


def func(*lines, decl=()):
    """one machine copy's f_ body: the head line, `decl` (lines right after it), the statements (one tab in), the closing brace"""
    return '\n'.join([HEAD] + ['\t' + d for d in decl] + [('' if l.startswith('loc_') else '\t') + l for l in lines] + ['}', ''])


# a pch with the anchors the edits look for, in the shape of the generated one (trimmed)
PCH_SHARED = '''#if defined(REX_INDIRECT_SHARED)
extern "C" __attribute__((visibility("hidden"))) void RexSiteAnchor(PPCContext& ctx, uint8_t* base);
#endif
extern "C" __attribute__((visibility("hidden"))) uint64_t rex_targets[2048];
[[gnu::always_inline]] static inline uint32_t rex_target_place_(uint32_t t) { return ((t >> 2) ^ (t >> 13)) & 2047u; }
[[gnu::always_inline]] static inline PPCFunc* rex_word_function_(uint64_t word) {
  return (PPCFunc*)((intptr_t)&RexSiteAnchor + (intptr_t)(int32_t)(uint32_t)word);
}
[[gnu::noinline]] inline PPCFunc* RexTargetFind(uint32_t t, PPCContext& ctx, uint8_t* base) {
  const intptr_t off = (intptr_t)f - (intptr_t)&RexSiteAnchor;
    __atomic_store_n(&rex_targets[rex_target_place_(t)], (uint64_t(t) << 32) | uint32_t(int32_t(off)), __ATOMIC_RELAXED);
}
[[gnu::always_inline]] static inline PPCFunc* rex_target_function_(uint32_t t, PPCContext& ctx, uint8_t* base) {
  const uint64_t word = __atomic_load_n(&rex_targets[rex_target_place_(t)], __ATOMIC_RELAXED);
  if ((word >> 32) == t) [[likely]] return rex_word_function_(word);
  return RexTargetFind(t, ctx, base);
}
#define REX_CALL_INDIRECT_FUNC_AT_NC(function, site, x) rex_target_function_(x, ctx, base)(ctx, base)
[[gnu::noinline]] inline void RexCallTarget(PPCContext& ctx, uint8_t* base, uint32_t t) {
  rex_target_function_(t, ctx, base)(ctx, base);
}
#define REX_CALL_INDIRECT_FUNC_AT_COLD(function, site, x) RexCallTarget(ctx, base, (uint32_t)(x))
#endif  // REX_INDIRECT_SHARED
'''
PCH_BASE = ('#pragma once\n' + cb._I310_OLD + '\n#ifndef REX_FMADDS\n' + cb._I349_OLD + '\n#endif  // REX_FMADDS\n' +
            'static simde__m128 rex_dp_ps_(simde__m128 a, simde__m128 b, int imm8) {\n' + cb._I353_OLD + '\n}\n' +
            '#define REX_PF_TRAIL(ea, site, ...) rex_pf_trail_(ctx, (u32)(ea) >> 6)\n'
            '#define REX_PF_TRAIL(ea, site, ...) ((void)0)\n' + PCH_SHARED)


def tree_files(root):
    out = {}
    for dp, _dirs, files in os.walk(root):
        for name in files:
            out[os.path.relpath(os.path.join(dp, name), root).replace('\\', '/')] = os.path.join(dp, name)
    return out


def snapshot(root):
    out = {}
    for k, p in tree_files(root).items():
        with open(p, 'rb') as f:
            out[k] = hashlib.sha256(f.read()).hexdigest()
    return out


class Fixture(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='b8test_')
        self.gen = os.path.join(self.dir, 'generated')
        os.makedirs(os.path.join(self.gen, 'hot'))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, name, text):
        with open(os.path.join(self.gen, name), 'w', encoding='utf-8', newline='') as f:
            f.write(text)

    def read(self, name):
        with open(os.path.join(self.gen, name), encoding='utf-8', newline='') as f:
            return f.read()

    def tree(self, body, pch=PCH_BASE, name='hot/n_82000000.h'):
        self.write('renut_pch.h', pch)
        self.write(name, body)

    def run_edits(self, wanted, off=''):
        return cb.apply(self.gen, cb.select(wanted, off), verbose=False)

    def one(self, name, before, after, pch=PCH_BASE, extra_pch=()):
        """the edit `name` alone turns the function `before` into `after`; the pch gains each text of extra_pch; a second
        run (the stamp removed, so that the edit itself has to be idempotent) leaves everything as it is"""
        self.tree(before, pch)
        done = self.run_edits(name)
        self.assertEqual(self.read('hot/n_82000000.h'), after)
        self.assertTrue(list(done.values())[0])
        pch_after = self.read('renut_pch.h')
        for text in extra_pch:
            self.assertIn(text, pch_after)
        os.remove(os.path.join(self.gen, cb.STAMP))
        self.run_edits(name)
        self.assertEqual(self.read('hot/n_82000000.h'), after)
        self.assertEqual(self.read('renut_pch.h'), pch_after)


LVX = 'simde_mm_store_si128((simde__m128i*)%s.u8, REX_BSWAP128(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(ea))));'


class TestEdits(Fixture):
    def test_i310_pc_branch(self):
        # pgr3-nx (2026-12-18): the pch's PC / Mac branch has no REX_ADDR_D; REX_R1 is the plain u32 there, added once
        pch = ('#pragma once\n#if REX_PLATFORM_WIN32 || (REX_PLATFORM_MAC && REX_ARCH_ARM64)\n' + cb._I310_WIN_ANCHOR +
               '#else\n' + cb._I310_OLD + '\n#endif\n')
        self.tree(func('r12.u64 = REX_LOAD_D_U32(l_r1.u32, -8);'), pch)
        self.run_edits('i310')
        got = self.read('renut_pch.h')
        self.assertEqual(got.count(cb._I310_WIN_DEF), 1)
        self.assertLess(got.index(cb._I310_WIN_DEF), got.index('#else'))   # in the PC branch
        self.assertIn('#define REX_R1(x) (RexR1U32{(u32)(x)})', got)       # and the Switch's form in its own
        os.remove(os.path.join(self.gen, cb.STAMP))
        self.run_edits('i310')
        self.assertEqual(self.read('renut_pch.h'), got)

    def test_i310_r1_negative_displacements(self):
        self.one('i310',
                 func('REX_DEAD_LR_SAVE(BANJO_HOT_STORE_D_U32(l_r1.u32, -8, r12.u32));',
                      'r12.u64 = REX_LOAD_D_U32(l_r1.u32, -8);',
                      'r11.u64 = REX_LOAD_D_U32(l_r1.u32, 16);',       # positive: as it was
                      'r11.u64 = REX_LOAD_D_U32(r11.u32, -8);',        # not r1
                      'r11.u64 = REX_LOAD_D_U32(l_r1.u32, -40000);'),  # beyond the range
                 func('REX_DEAD_LR_SAVE(BANJO_HOT_STORE_D_U32(REX_R1(l_r1.u32), -8, r12.u32));',
                      'r12.u64 = REX_LOAD_D_U32(REX_R1(l_r1.u32), -8);',
                      'r11.u64 = REX_LOAD_D_U32(l_r1.u32, 16);',
                      'r11.u64 = REX_LOAD_D_U32(r11.u32, -8);',
                      'r11.u64 = REX_LOAD_D_U32(l_r1.u32, -40000);'),
                 extra_pch=['struct RexR1U32', '#define REX_R1(x)'])

    def test_i319_zero_displacement(self):
        self.one('i319',
                 func('r11.u64 = REX_LOAD_D_U32(l_r3.u32, 0);',
                      'BANJO_HOT_STORE_D_U32(l_r5.u32, 0, r10.u32);',
                      'r10.u64 = REX_LOAD_D_U32(l_r4.u32, 0);',   # l_r4 has a nonzero access in the same stretch
                      'r9.u64 = REX_LOAD_D_U32(l_r4.u32, 8);'),
                 func('r11.u64 = REX_LOAD_U32(l_r3.u32);',
                      'BANJO_HOT_STORE_U32(l_r5.u32, r10.u32);',
                      'r10.u64 = REX_LOAD_D_U32(l_r4.u32, 0);',
                      'r9.u64 = REX_LOAD_D_U32(l_r4.u32, 8);'))

    def test_i295_load_from_the_stores(self):
        self.one('i295',
                 func('BANJO_HOT_STORE_D_U64(l_r1.u32, 80, f0.u64);', 'if (s.Stopped()) return;',
                      'l_r4.u64 = REX_LOAD_D_U16(l_r1.u32, 86);',
                      'l_r5.u64 = REX_LOAD_D_U64(l_r1.u32, 80);'),   # the same store whole: left to GCC
                 func('BANJO_HOT_STORE_D_U64(l_r1.u32, 80, (u64)(rex_c0 = (u64)(u64)(f0.u64)));', 'if (s.Stopped()) return;',
                      'l_r4.u64 = ((u16)(((rex_c0) & 0xFFFFull)));',
                      'l_r5.u64 = REX_LOAD_D_U64(l_r1.u32, 80);',
                      decl=['[[maybe_unused]] u64 rex_c0;']))

    def test_i295_a_label_ends_the_stretch(self):
        body = func('BANJO_HOT_STORE_D_U64(l_r1.u32, 80, f0.u64);', 'loc_82000010:', 'l_r4.u64 = REX_LOAD_D_U16(l_r1.u32, 86);')
        self.tree(body)
        self.run_edits('i295')
        self.assertEqual(self.read('hot/n_82000000.h'), body)

    def test_i297_group_card_at_the_base_page(self):
        self.one('i297',
                 func('BANJO_HOT_STORE_D_U8(l_r3.u32, 48, r11.u8);', 'if (s.Stopped()) return;',
                      'REX_CARD((u32)(l_r3.u32) + (u32)(16));',
                      'BANJO_HOT_STORE_D_U8(l_r4.u32, 5000, r11.u8);', 'if (s.Stopped()) return;',
                      'REX_CARD((u32)(l_r4.u32) + (u32)(5000));'),   # beyond one page: stays
                 func('BANJO_HOT_STORE_D_U8(l_r3.u32, 48, r11.u8);', 'if (s.Stopped()) return;',
                      'REX_CARD((u32)(l_r3.u32));',
                      'BANJO_HOT_STORE_D_U8(l_r4.u32, 5000, r11.u8);', 'if (s.Stopped()) return;',
                      'REX_CARD((u32)(l_r4.u32) + (u32)(5000));'))

    def test_i348_stfs_pair(self):
        self.one('i348',
                 func('BANJO_HOT_STORE_D_F32BE(r11.u32, 4, l_f13.f64);', 'if (s.Stopped()) return;',
                      'f0.f64 = REX_FMULS(l_f11.f64, f0.f64);', 'BANJO_HOT_STORE_D_F32BE(r11.u32, 8, f0.f64);'),
                 func('// (the stfs of l_f13.f64 at 4 is in the pair below)', 'if (s.Stopped()) return;',
                      'f0.f64 = REX_FMULS(l_f11.f64, f0.f64);',
                      'BANJO_HOT_STORE_D_F32X2BE(r11.u32, 4, l_f13.f64, f0.f64);  // stfs pair (idea 348)'),
                 extra_pch=['RexStoreF2', '#define BANJO_HOT_STORE_D_F32X2BE'])

    def test_i348_a_write_of_the_first_value_blocks_it(self):
        body = func('BANJO_HOT_STORE_D_F32BE(r11.u32, 4, l_f13.f64);', 'l_f13.f64 = REX_FMULS(l_f11.f64, f0.f64);',
                    'f0.f64 = REX_FMULS(l_f11.f64, f0.f64);', 'BANJO_HOT_STORE_D_F32BE(r11.u32, 8, f0.f64);')
        self.tree(body)
        self.run_edits('i348')
        self.assertEqual(self.read('hot/n_82000000.h'), body)

    def test_i349_fmadds_fcmp(self):
        self.tree(func('f0.f64 = REX_FMADDS(a, b, c);'))
        self.run_edits('i349')
        pch = self.read('renut_pch.h')
        self.assertIn('RexFmaddsFcmp', pch)
        self.assertIn('#define REX_FMADDS(a, b, c) rex::ppc::FmaddsSingle((a), (b), (c))\n#endif', pch)
        os.remove(os.path.join(self.gen, cb.STAMP))
        self.run_edits('i349')
        self.assertEqual(self.read('renut_pch.h'), pch)

    def test_i350_shuffles_rev_dup(self):
        shuf = 'simde_mm_store_si128((simde__m128i*)l_v9.u32, simde_mm_shuffle_epi32(simde_mm_load_si128((simde__m128i*)l_v12.u32), %s));'
        self.one('i350', func(shuf % '0x54', shuf % '0x4E', shuf % '0x78'),
                 func('simde_mm_store_si128((simde__m128i*)l_v9.u32, REX_SHUF_84_(simde_mm_load_si128((simde__m128i*)l_v12.u32)));',
                      shuf % '0x4E', shuf % '0x78'),
                 extra_pch=['#define REX_SHUF_84_(a) RexShuf84(a)', 'RexShuf27', '#define REX_SHUF_84_(a) simde_mm_shuffle_epi32((a), 84)'])

    def test_i351_shuffles_ext_zip(self):
        shuf = 'simde_mm_store_si128((simde__m128i*)l_v7.u32, simde_mm_shuffle_epi32(simde_mm_load_si128((simde__m128i*)l_v3.u32), %s));'
        self.one('i351', func(shuf % '0x78', shuf % '0x54'),
                 func('simde_mm_store_si128((simde__m128i*)l_v7.u32, REX_SHUF_120_(simde_mm_load_si128((simde__m128i*)l_v3.u32)));', shuf % '0x54'),
                 extra_pch=['#define REX_SHUF_120_(a) RexShuf120(a)'])

    def test_i352_blend_two_lanes(self):
        blend = 'simde_mm_store_ps(l_v13.f32, simde_mm_blend_ps(simde_mm_load_ps(l_v13.f32), simde_mm_permute_ps(simde_mm_load_ps(l_v0.f32), 147), %d));'
        self.one('i352', func(blend % 9, blend % 3),
                 func('simde_mm_store_ps(l_v13.f32, REX_BLEND2(simde_mm_load_ps(l_v13.f32), simde_mm_load_ps(l_v0.f32), 147, 9, 0, 3, 3, 2));', blend % 3),
                 extra_pch=['#define REX_BLEND2'])

    def test_i353_dp3_mask_insert(self):
        self.tree(func('x;'))
        self.run_edits('i353')
        pch = self.read('renut_pch.h')
        self.assertIn('vsetq_lane_u32(0, z, 2)', pch)
        self.assertIn('    } else {\n    const uint32x4_t m =', pch)
        os.remove(os.path.join(self.gen, cb.STAMP))
        self.run_edits('i353')
        self.assertEqual(self.read('renut_pch.h'), pch)

    def test_i354_vperm_after_lvsl(self):
        lvsl = 'simde_mm_store_si128((simde__m128i*)l_v7.u8, simde_mm_load_si128((simde__m128i*)&VectorShiftTableL[(temp.u32 & 0xF) * 16]));'
        perm = 'simde_mm_store_si128((simde__m128i*)l_v9.u8, rex::ppc::simde_mm_perm_epi8_(simde_mm_load_si128((simde__m128i*)l_v12.u8), simde_mm_load_si128((simde__m128i*)l_v11.u8), simde_mm_load_si128((simde__m128i*)%s.u8)));'
        self.one('i354', func(lvsl, 'temp.u32 = r3.u32;', perm % 'l_v7', perm % 'l_v6'),
                 func(lvsl, 'temp.u32 = r3.u32;', (perm % 'l_v7').replace('rex::ppc::simde_mm_perm_epi8_', 'REX_VPERM_LT32'), perm % 'l_v6'),
                 extra_pch=['RexPermLt32'])

    def test_i355_lvsl_pair(self):
        lvsl = 'simde_mm_store_si128((simde__m128i*)l_v5.u8, simde_mm_load_si128((simde__m128i*)&VectorShiftTableL[(temp.u32 & 0xF) * 16]));'
        perm = 'simde_mm_store_si128((simde__m128i*)l_v10.u8, rex::ppc::simde_mm_perm_epi8_(simde_mm_load_si128((simde__m128i*)l_v6.u8), simde_mm_load_si128((simde__m128i*)l_v7.u8), simde_mm_load_si128((simde__m128i*)l_v5.u8)));'
        head = ['ea = (l_r9.u32) & ~0xF;', LVX % 'l_v6', 'ea = (l_r9.u32 + 16) & ~0xF;', LVX % 'l_v7', 'temp.u32 = l_r9.u32;', lvsl]
        new = 'simde_mm_store_si128((simde__m128i*)l_v10.u8, REX_LOAD_UNALIGNED(l_r9.u32));  // was a vperm of lvx(l_r9.u32), lvx(l_r9.u32 + 16) by lvsl(l_r9.u32) (idea 355)'
        self.one('i355', func(*head, perm), func(*head, new))

    def test_i356_bswap_two_permutes(self):
        self.one('i356', func(LVX % 'l_v8'), func((LVX % 'l_v8').replace('REX_BSWAP128(', 'REX_BSWAP128_TWO(')),
                 extra_pch=['RexByteReverse128Two', '#define REX_BSWAP128_TWO(v) RexByteReverse128Two(v)'])

    def test_i358_unaligned_copy_loop(self):
        lvsl = 'simde_mm_store_si128((simde__m128i*)l_v0.u8, simde_mm_load_si128((simde__m128i*)&VectorShiftTableL[(temp.u32 & 0xF) * 16]));'
        perm = 'simde_mm_store_si128((simde__m128i*)l_v13.u8, rex::ppc::simde_mm_perm_epi8_(simde_mm_load_si128((simde__m128i*)l_v13.u8), simde_mm_load_si128((simde__m128i*)l_v12.u8), simde_mm_load_si128((simde__m128i*)l_v0.u8)));'
        loop = ['ea = (r31.u32) & ~0xF;', LVX % 'l_v13', 'r11.s64 = r11.s64 + -1;', 'ea = (r31.u32 + r27.u32) & ~0xF;',
                LVX % 'l_v12', 'r31.s64 = r31.s64 + 16;']
        tail = ['cr6.compare<uint32_t>(r11.u32, 0, xer);', 'if (!cr6.eq) goto loc_82000010;']
        pre = ['r27.s64 = 15;', 'temp.u32 = r31.u32;', lvsl, 'loc_82000010:', 's.Hit(28);']
        new = 'simde_mm_store_si128((simde__m128i*)l_v13.u8, REX_LOAD_UNALIGNED(r31.u32 - 16));  // was a vperm of the next two blocks by the lvsl of the loop head (idea 358)'
        self.one('i358', func(*pre, *loop, perm, *tail, decl=['PPCRegister r27{};']), func(*pre, *loop, new, *tail, decl=['PPCRegister r27{};']))

    def test_i359_vec3_load(self):
        lvlx = 'simde_mm_store_si128((simde__m128i*)l_v10.u8, REX_SHUFFLE_TABLE(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(temp.u32 & ~0xF)), &VectorMaskL[(temp.u32 & 0xF) * 16]));'
        lvrx = 'simde_mm_store_si128((simde__m128i*)l_v0.u8, temp.u32 & 0xF ? REX_SHUFFLE_TABLE(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(temp.u32 & ~0xF)), &VectorMaskR[(temp.u32 & 0xF) * 16]) : simde_mm_setzero_si128());'
        rot = 'simde_mm_store_si128((simde__m128i*)l_v0.u8, simde_mm_alignr_epi8(simde_mm_load_si128((simde__m128i*)l_v0.u8), simde_mm_load_si128((simde__m128i*)l_v0.u8), 12));'
        orr = 'simde_mm_store_si128((simde__m128i*)l_v0.u8, simde_mm_or_si128(simde_mm_load_si128((simde__m128i*)l_v10.u8), simde_mm_load_si128((simde__m128i*)l_v0.u8)));'
        dead = 'simde_mm_store_si128((simde__m128i*)l_v10.u8, simde_mm_load_si128((simde__m128i*)l_v11.u8));'
        before = func('l_r6.s64 = 12;', 'temp.u32 = l_r8.u32;', lvlx, 'temp.u32 = l_r8.u32 + l_r6.u32;', lvrx, rot, orr, dead)
        # the statements of the original (the two loads and the rotation) run only where the address is 1 to 3 mod 16
        after = '\n'.join([HEAD, '\tl_r6.s64 = 12;',
                           '{ const u32 rex_a3_ = (u32)(l_r8.u32); const bool rex_f3_ = ((rex_a3_ & 0xFu) == 0) | ((rex_a3_ & 0xFu) >= 4); temp.u32 = l_r8.u32;',
                           'if (!rex_f3_) ' + lvlx, '\ttemp.u32 = l_r8.u32 + l_r6.u32;', 'if (!rex_f3_) ' + lvrx, 'if (!rex_f3_) ' + rot,
                           'if (rex_f3_) simde_mm_store_si128((simde__m128i*)l_v0.u8, REX_VEC3_LOAD(rex_a3_)); else ' + orr + ' }  // vec3 load (idea 359)',
                           '\t' + dead, '}', ''])
        self.one('i359', before, after, extra_pch=['#define REX_VEC3_LOAD(a)'])

    def test_i359_interleaved_not_nested(self):
        # pgr3-nx (2026-12-18): two interleaved vec3 loads were rewritten into nested scopes of the same names (the outer load then
        # read the inner one's address). Now the inner one is rewritten and the outer one, which overlaps it, stays as it was.
        def lvlx(v): return 'simde_mm_store_si128((simde__m128i*)%s.u8, REX_SHUFFLE_TABLE(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(temp.u32 & ~0xF)), &VectorMaskL[(temp.u32 & 0xF) * 16]));' % v
        def lvrx(v): return 'simde_mm_store_si128((simde__m128i*)%s.u8, temp.u32 & 0xF ? REX_SHUFFLE_TABLE(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(temp.u32 & ~0xF)), &VectorMaskR[(temp.u32 & 0xF) * 16]) : simde_mm_setzero_si128());' % v
        def rot(v): return 'simde_mm_store_si128((simde__m128i*)%s.u8, simde_mm_alignr_epi8(simde_mm_load_si128((simde__m128i*)%s.u8), simde_mm_load_si128((simde__m128i*)%s.u8), 12));' % (v, v, v)
        def orr(d, a, b): return 'simde_mm_store_si128((simde__m128i*)%s.u8, simde_mm_or_si128(simde_mm_load_si128((simde__m128i*)%s.u8), simde_mm_load_si128((simde__m128i*)%s.u8)));' % (d, a, b)
        dead = 'simde_mm_store_si128((simde__m128i*)l_v10.u8, simde_mm_load_si128((simde__m128i*)l_v11.u8));'
        dead2 = 'simde_mm_store_si128((simde__m128i*)l_v12.u8, simde_mm_load_si128((simde__m128i*)l_v11.u8));'
        before = func('l_r6.s64 = 12;',
                      'temp.u32 = l_r8.u32;', lvlx('l_v10'), 'temp.u32 = l_r8.u32 + l_r6.u32;', lvrx('l_v0'),            # A begins
                      'temp.u32 = l_r9.u32;', lvlx('l_v12'), 'temp.u32 = l_r9.u32 + l_r6.u32;', lvrx('l_v1'),           # B whole
                      rot('l_v1'), orr('l_v1', 'l_v12', 'l_v1'),
                      rot('l_v0'), orr('l_v0', 'l_v10', 'l_v0'),                                                         # A ends
                      dead, dead2)
        self.tree(before)
        self.run_edits('i359')
        got = self.read('hot/n_82000000.h')
        self.assertEqual(got.count('{ const u32 rex_a3_'), 1, got)
        depth = nested = 0
        for line in got.split('\n'):
            if '{ const u32 rex_a3_' in line:
                nested += depth > 0
                depth += 1
            if '// vec3 load (idea 359)' in line:
                depth -= 1
        self.assertEqual(nested, 0)
        self.assertIn('REX_VEC3_LOAD(rex_a3_)); else ' + orr('l_v1', 'l_v12', 'l_v1'), got)   # B, the inner one
        self.assertIn('\t' + orr('l_v0', 'l_v10', 'l_v0'), got)                                    # A as it was

    def test_i361_shift16_masked(self):
        body = ('simde__m128i shift = simde_mm_and_si128(b, simde_mm_set1_epi16(0xF));\n'
                '  return rex::ppc::simde_mm_sllv_epi16(a, shift);\n')
        self.one('i361', body, body.replace('rex::ppc::simde_mm_sllv_epi16(a, shift)', 'REX_SLLV16_M(a, shift)'), extra_pch=['RexSllv16Masked'])

    def test_i362_shift8_masked(self):
        body = ('simde__m128i shift = simde_mm_and_si128(b, simde_mm_set1_epi8(0x7));\n'
                '  return rex::ppc::simde_mm_sllv_epi8(a, shift);\n')
        self.one('i362', body, body.replace('rex::ppc::simde_mm_sllv_epi8(a, shift)', 'REX_SLLV8_M(a, shift)'), extra_pch=['RexSllv8Masked'])

    def test_i380_site_word_key_low(self):
        self.tree(func('x;'))
        self.run_edits('i380')
        pch = self.read('renut_pch.h')
        self.assertIn('((int64_t)word >> 32))', pch)
        self.assertIn('(uint64_t(uint32_t(int32_t(off))) << 32) | t', pch)
        self.assertIn('if ((uint32_t)word == t) [[likely]]', pch)
        self.assertNotIn('(word >> 32) == t', pch)
        os.remove(os.path.join(self.gen, cb.STAMP))
        self.run_edits('i380')
        self.assertEqual(self.read('renut_pch.h'), pch)

    def test_i381_anchor_page(self):
        self.tree(func('x;'))
        self.run_edits('i381')
        pch = self.read('renut_pch.h')
        self.assertIn('static inline intptr_t rex_anchor_()', pch)
        self.assertNotIn('(intptr_t)&RexSiteAnchor +', pch)
        os.remove(os.path.join(self.gen, cb.STAMP))
        self.run_edits('i381')
        self.assertEqual(self.read('renut_pch.h'), pch)

    def test_i381_anchor_page_inline(self):
        """port 1041: a pch from before it has the anchor inline: the alignment goes there"""
        self.tree(func('x;'))
        path = os.path.join(self.gen, 'renut_pch.h')
        text = self.read('renut_pch.h')
        declaration = 'extern "C" __attribute__((visibility("hidden"))) void RexSiteAnchor(PPCContext& ctx, uint8_t* base);\n'
        self.assertIn(declaration, text)
        inline = ('[[gnu::noinline, gnu::used]] inline void RexSiteAnchor(PPCContext& ctx, uint8_t* base) {\n'
                  '  rex::runtime::ResolveIndirectFunction(0)(ctx, base);\n}\n')
        open(path, 'w', encoding='utf-8', newline='\n').write(text.replace(declaration, inline))
        self.run_edits('i381')
        pch = self.read('renut_pch.h')
        self.assertIn('gnu::aligned(4096)]] inline void RexSiteAnchor', pch)
        self.assertIn('static inline intptr_t rex_anchor_()', pch)

    def test_i381_anchor_page_no_aligned_definition(self):
        """port 1041: without the sdk's page-aligned definition the two-instruction form stays"""
        self.tree(func('x;'))
        keep = cb.sdk_anchor_on_a_page
        cb.sdk_anchor_on_a_page = lambda: False
        try:
            self.run_edits('i381')
        finally:
            cb.sdk_anchor_on_a_page = keep
        self.assertNotIn('rex_anchor_', self.read('renut_pch.h'))

    def test_i382_call_target_tail(self):
        self.tree(func('x;'))
        self.run_edits('i382')
        pch = self.read('renut_pch.h')
        self.assertIn('RexCallTargetMiss', pch)
        self.assertIn('if ((word >> 32) == t) [[likely]] return rex_word_function_(word)(ctx, base);', pch)
        os.remove(os.path.join(self.gen, cb.STAMP))
        self.run_edits('i382')
        self.assertEqual(self.read('renut_pch.h'), pch)
        # after i380 the test is the low half's
        self.tree(func('x;'))
        self.run_edits('i380,i382')
        self.assertIn('if ((uint32_t)word == t) [[likely]] return rex_word_function_(word)(ctx, base);', self.read('renut_pch.h'))

    def test_i384_nc_sites_shared(self):
        self.tree(func('REX_CALL_INDIRECT_FUNC_AT_NC(f, 0x82000000u, r3.u32);'))
        self.run_edits('i384')
        pch = self.read('renut_pch.h')
        self.assertIn('#undef REX_CALL_INDIRECT_FUNC_AT_NC\n#define REX_CALL_INDIRECT_FUNC_AT_NC(function, site, x) RexCallTarget(ctx, base, (uint32_t)(x))  // REX_CALL_INDIRECT_FUNC_AT_NC_SHARED\n', pch)
        os.remove(os.path.join(self.gen, cb.STAMP))
        self.run_edits('i384')
        self.assertEqual(self.read('renut_pch.h'), pch)

    def test_i412_card_merge(self):
        self.one('i412',
                 func('BANJO_HOT_STORE_D_F32BE(l_r3.u32, 0, f0.f64);', 'if (s.Stopped()) return;',
                      'REX_CARD((u32)(l_r3.u32) + (u32)(0));', 'if (cr0.gt) { REX_CARD_FLUSH(); return; }', 's.Hit(2);',
                      'r11.u64 = REX_LOAD_D_U32(l_r3.u32, 12);', 'cr6.compare<int32_t>(r11.s32, 0, xer);',
                      'if (cr6.eq) { REX_CARD_FLUSH(); return; }', 's.Hit(3);', 'r11.s64 = 2;',
                      'BANJO_HOT_STORE_D_U32_C(l_r3.u32, 12, r11.u32);', 'if (s.Stopped()) return;',
                      '{ REX_CARD_FLUSH(); return; }'),
                 func('BANJO_HOT_STORE_D_F32BE(l_r3.u32, 0, f0.f64);', 'if (s.Stopped()) return;',
                      'if (cr0.gt) { REX_CARD((u32)(l_r3.u32) + (u32)(0)); REX_CARD_FLUSH(); return; }', 's.Hit(2);',
                      'r11.u64 = REX_LOAD_D_U32(l_r3.u32, 12);', 'cr6.compare<int32_t>(r11.s32, 0, xer);',
                      'if (cr6.eq) { REX_CARD((u32)(l_r3.u32) + (u32)(0)); REX_CARD_FLUSH(); return; }', 's.Hit(3);', 'r11.s64 = 2;',
                      'BANJO_HOT_STORE_D_U32(l_r3.u32, 12, r11.u32);', 'if (s.Stopped()) return;',
                      'REX_CARD((u32)(l_r3.u32) + (u32)(0));',
                      '{ REX_CARD_FLUSH(); return; }'))

    def test_i412_keeps_line_ends(self):
        body = func('BANJO_HOT_STORE_D_U32_C(l_r3.u32, 0, r11.u32);', 'if (s.Stopped()) return;',
                    'BANJO_HOT_STORE_D_U32_C(l_r3.u32, 8, r11.u32);', 'if (s.Stopped()) return;').replace('\n', '\r\n')
        self.tree(body)
        self.run_edits('i412')
        got = self.read('hot/n_82000000.h')
        self.assertEqual(got.count('\r\n'), got.count('\n'))
        self.assertIn('BANJO_HOT_STORE_D_U32(l_r3.u32, 8, r11.u32);\r\n\tif (s.Stopped()) return;\r\n\tREX_CARD((u32)(l_r3.u32) + (u32)(0));\r\n', got)

    def test_i414_trail_visits(self):
        before = func('REX_PF_TRAIL(l_r3.u32 + 0, 0x82536118u, 0);', 'r11.u64 = REX_LOAD_D_U32(l_r3.u32, 0);',
                      'REX_PF_TRAIL(l_r3.u32 + 4, 0x82536120u, 0);', 'r11.u64 = REX_LOAD_D_U32(l_r3.u32, 8);',
                      'l_r3.s64 = l_r3.s64 + 16;', 'REX_PF_TRAIL(l_r3.u32 + 0, 0x82536128u, 0);')   # a write of the base ends the run
        after = func('r11.u64 = REX_LOAD_D_U32(l_r3.u32, 0);',
                     'REX_PF_TRAIL2(l_r3.u32 + 0, l_r3.u32 + 4, 0x82536120u, 0);', 'r11.u64 = REX_LOAD_D_U32(l_r3.u32, 8);',
                     'l_r3.s64 = l_r3.s64 + 16;', 'REX_PF_TRAIL(l_r3.u32 + 0, 0x82536128u, 0);')
        self.one('i414', before, after, extra_pch=['rex_pf_trail4_', '#define REX_PF_TRAIL2(ea1, ea2, site, ...) ((void)0)'])

    def test_i451_zero_compare(self):
        self.one('i451',
                 func('cr6.compare<int32_t>(r11.s32, 0, xer);', 'if (cr6.eq) goto loc_82000020;',
                      'cr6.compare<int32_t>(r11.s32, 5, xer);', 'if (cr6.eq) goto loc_82000020;',
                      'cr6.compare<uint32_t>(r11.u32, 0u, xer);', 'if (!cr6.eq) goto loc_82000020;', 'loc_82000020:'),
                 func('cr6.compare<int32_t>(r11.s32, 0, xer);', 'if (__builtin_expect_with_probability(cr6.eq, 1, 0.500)) goto loc_82000020;',
                      'cr6.compare<int32_t>(r11.s32, 5, xer);', 'if (cr6.eq) goto loc_82000020;',
                      'cr6.compare<uint32_t>(r11.u32, 0u, xer);', 'if (__builtin_expect_with_probability(!cr6.eq, 1, 0.500)) goto loc_82000020;',
                      'loc_82000020:'))

    def test_i449_fp_compare(self):
        self.one('i449',
                 func('cr6.compare(l_f1.f64, f0.f64);', 'if (cr6.gt) goto loc_82000020;', 'cr6.compare<int32_t>(r11.s32, 1, xer);',
                      'if (cr6.gt) goto loc_82000020;', 'loc_82000020:'),
                 func('cr6.compare(l_f1.f64, f0.f64);', 'if (__builtin_expect_with_probability(cr6.gt, 1, 0.700)) goto loc_82000020;',
                      'cr6.compare<int32_t>(r11.s32, 1, xer);', 'if (cr6.gt) goto loc_82000020;', 'loc_82000020:'))

    def test_i454_cas_retry(self):
        self.one('i454',
                 func('cr0.eq = REX_GUEST_CAS_C(ea, r10.u32, r11.u32);', 'if (!cr0.eq) goto loc_82000020;', 'loc_82000020:'),
                 func('cr0.eq = REX_GUEST_CAS_C(ea, r10.u32, r11.u32);', 'if (__builtin_expect_with_probability(!cr0.eq, 1, 0.050)) goto loc_82000020;',
                      'loc_82000020:'))

    def test_i456_promoted_chain(self):
        chain = ('if (REX_PROMOTED_IS(ctr.u32, 0x826D2620u)) [[likely]] { A(); } else if (REX_PROMOTED_IS(ctr.u32, 0x826D2630u)) { B(); } '
                 'else { C(); }')
        want = ('if (REX_PROMOTED_IS(ctr.u32, 0x826D2620u)) [[likely]] { A(); } else if (REX_PROMOTED_IS(ctr.u32, 0x826D2630u)) [[unlikely]] { B(); } '
                'else [[unlikely]] { C(); }')
        self.one('i456', func(chain), func(want))


BODY = func('REX_DEAD_LR_SAVE(BANJO_HOT_STORE_D_U32(l_r1.u32, -8, r12.u32));',
            'r11.u64 = REX_LOAD_D_U32(l_r3.u32, 0);',
            'cr6.compare<int32_t>(r11.s32, 0, xer);', 'if (cr6.eq) goto loc_82000020;', 'loc_82000020:')


class TestSwitches(Fixture):
    # three independent edits' shapes in one copy: i310, i319, i451
    def result(self, wanted='', off=''):
        self.tree(BODY)
        self.run_edits(wanted, off)
        out = (self.read('hot/n_82000000.h'), self.read('renut_pch.h'))
        self.tearDown()
        self.setUp()
        return out

    def test_all_on(self):
        hot, pch = self.result()
        self.assertIn('REX_R1(l_r1.u32)', hot)
        self.assertIn('REX_LOAD_U32(l_r3.u32)', hot)
        self.assertIn('__builtin_expect_with_probability(cr6.eq, 1, 0.500)', hot)
        self.assertIn('RexR1U32', pch)

    def test_one_edit_off_is_the_other_26(self):
        others = lambda n: ','.join('i%d' % e[0] for e in cb.EDITS if e[0] != n)
        for n, token in ((319, 'i319'), (319, '319'), (319, 'i319_zero_disp_plain'), (310, 'i310'), (451, 'i451')):
            hot, pch = self.result(off=token)
            self.assertEqual((hot, pch), self.result(wanted=others(n)), token)
        hot, pch = self.result(off='i319')
        self.assertIn('REX_LOAD_D_U32(l_r3.u32, 0)', hot)
        self.assertIn('REX_R1(l_r1.u32)', hot)

    def test_an_edit_off_takes_its_pch_text_with_it(self):
        hot, pch = self.result(off='i310')
        self.assertNotIn('REX_R1', hot)
        self.assertNotIn('RexR1U32', pch)
        self.assertIn(cb._I310_OLD, pch)
        hot, pch = self.result(off='i451')
        self.assertIn('if (cr6.eq) goto loc_82000020;', hot)

    def test_all_off(self):
        self.assertEqual(cb.select('0', ''), [])
        self.assertEqual(cb.select('', ','.join('i%d' % e[0] for e in cb.EDITS)), [])
        self.tree(BODY)
        before = snapshot(self.gen)
        env = dict(os.environ, RENUT_CODEGEN_BATCH8='0')
        subprocess.run([sys.executable, os.path.join(TOOLS, 'codegen_batch8.py'), '--gen', self.gen], env=env, check=True, stdout=subprocess.DEVNULL)
        self.assertEqual(snapshot(self.gen), before)       # not even a stamp

    def test_environment_through_the_command_line(self):
        self.tree(BODY)
        env = dict(os.environ, RENUT_CODEGEN_BATCH8_OFF='i310,i319,i451')
        env.pop('RENUT_CODEGEN_BATCH8', None)
        subprocess.run([sys.executable, os.path.join(TOOLS, 'codegen_batch8.py'), '--gen', self.gen], env=env, check=True, stdout=subprocess.DEVNULL)
        self.assertEqual(self.read('hot/n_82000000.h'), BODY)
        self.assertIn('RexFmaddsFcmp', self.read('renut_pch.h'))
        self.assertNotIn('RexR1U32', self.read('renut_pch.h'))

    def test_a_list_and_an_unknown_name(self):
        self.assertEqual([e[0] for e in cb.select('i310, 412')], [310, 412])
        with self.assertRaises(SystemExit):
            cb.select('i999')
        with self.assertRaises(SystemExit):
            cb.select('', 'nonsense')

    def test_the_tested_order(self):
        names = ('i310_r1_neg_shared+i319_zero_disp_plain+i295_fwd_all+i297_card_base_groups+i348_stfs_pair_near+i349_fmadds_exact_test_fcmp+'
                 'i350_shuffle_rev_dup+i351_shuffle_ext_zip+i352_blend_two_lanes+i353_dp3_mask_insert+i354_vperm_lvsl_control+'
                 'i355_lvsl_pair_unaligned_load+i356_bswap128_load_two_permutes+i358_unaligned_copy_loop+i359_vec3_load_unaligned+'
                 'i361_shift16_masked+i362_shift8_masked+i380_site_word_key_low+i381_anchor_page+i382_call_target_tail+i384_nc_sites_shared+'
                 'i412_card_merge_both+i414_trail_run4+i451_zero_compare_neutral+i449_fp_compare_taken+i454_cas_retry_expect+'
                 'i456_promoted_tail_unlikely')
        self.assertEqual([e[1] for e in cb.EDITS], names.split('+'))


class TestSafety(Fixture):
    def test_second_run_is_a_noop_and_stamped(self):
        self.tree(BODY)
        cb.apply(self.gen, verbose=False)
        once = snapshot(self.gen)
        self.assertIn(cb.STAMP, once)
        self.assertEqual(cb.apply(self.gen, verbose=False), {})
        self.assertEqual(snapshot(self.gen), once)
        # without the stamp the edits find their own work done
        os.remove(os.path.join(self.gen, cb.STAMP))
        once.pop(cb.STAMP)
        cb.apply(self.gen, verbose=False)
        self.assertEqual(snapshot(self.gen), once)

    def test_a_stamped_tree_with_other_switches_is_refused(self):
        self.tree(BODY)
        cb.apply(self.gen, verbose=False)
        with self.assertRaises(SystemExit):
            cb.apply(self.gen, cb.select('i310', ''), verbose=False)

    def test_regenerated_hot_copies_with_the_pch_kept(self):
        # post_codegen.py makes the hot copies again and the pch keeps its edits: the pch edits find their markers, the sites are done again
        self.tree(BODY)
        cb.apply(self.gen, verbose=False)
        pch = self.read('renut_pch.h')
        self.write('hot/n_82000000.h', BODY)
        cb.apply(self.gen, verbose=False)
        self.assertEqual(self.read('renut_pch.h'), pch)
        self.assertIn('REX_R1(l_r1.u32)', self.read('hot/n_82000000.h'))

    def test_a_missing_anchor_skips_the_edit_whole(self):
        body = func('REX_DEAD_LR_SAVE(BANJO_HOT_STORE_D_U32(l_r1.u32, -8, r12.u32));',
                    'REX_PF_TRAIL(l_r3.u32 + 0, 0x82536118u, 0);', 'r11.u64 = REX_LOAD_D_U32(l_r3.u32, 0);',
                    'REX_PF_TRAIL(l_r3.u32 + 4, 0x82536120u, 0);')
        # no REX_ADDR_D to teach the stack pointer's form: i310 touches nothing; no trail macros to build on: i414 touches nothing
        for pch, names in (('#pragma once\n', 'i310,i414'), (PCH_BASE.replace(cb._I310_OLD, '// gone'), 'i310')):
            self.tree(body, pch)
            self.run_edits(names)
            self.assertEqual(self.read('hot/n_82000000.h'), body)       # no site changed without its macros
            self.assertEqual(self.read('renut_pch.h'), pch)             # nothing added to the pch
        for name in ('i349', 'i353', 'i380', 'i381', 'i382', 'i384', 'i414'):
            self.tree(body, '#pragma once\n')
            self.run_edits(name)
            self.assertEqual(self.read('renut_pch.h'), '#pragma once\n', name)
            self.assertEqual(self.read('hot/n_82000000.h'), body, name)

    def test_no_pch_at_all(self):
        body = func('REX_DEAD_LR_SAVE(BANJO_HOT_STORE_D_U32(l_r1.u32, -8, r12.u32));',
                    'simde_mm_store_si128((simde__m128i*)l_v8.u8, REX_BSWAP128(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(ea))));')
        self.write('hot/n_82000000.h', body)
        # the edits that need pch macros (all of them here) are skipped or taken back whole: no site is rewritten without its macro
        done = cb.apply(self.gen, cb.select('i310,i349,i353,i356,i380,i381,i382,i384,i414'), verbose=False)
        self.assertEqual(self.read('hot/n_82000000.h'), body)
        self.assertFalse(any(done.values()))
        self.assertFalse(os.path.isfile(os.path.join(self.gen, 'renut_pch.h')))

    def test_a_failing_edit_is_taken_back(self):
        self.tree(BODY)
        saved = list(cb.EDITS)

        def broken(t):
            t.put(t.pch, t.text(t.pch) + '// half\n')
            raise RuntimeError('boom')
        cb.EDITS.insert(0, (1, 'i1_broken', 'a test', broken))
        try:
            done = cb.apply(self.gen, list(cb.EDITS)[:2], verbose=False)
        finally:
            cb.EDITS[:] = saved
        self.assertIsNone(done['i1_broken'])
        self.assertNotIn('// half', self.read('renut_pch.h'))
        self.assertIn('REX_R1(l_r1.u32)', self.read('hot/n_82000000.h'))
        self.assertFalse(os.path.isfile(os.path.join(self.gen, cb.STAMP)))   # a failed run is not stamped: the next run tries again

    def test_a_file_that_is_not_changed_is_not_written(self):
        self.tree(func('x = 1;'))
        path = os.path.join(self.gen, 'hot', 'n_82000000.h')
        os.utime(path, (1000000000, 1000000000))
        cb.apply(self.gen, verbose=False)
        self.assertEqual(os.path.getmtime(path), 1000000000)


WORKTREE = os.path.dirname(TOOLS)
B8_IDEAS = os.environ.get('RENUT_B8_IDEAS', os.path.normpath(os.path.join(WORKTREE, '..', 'scratch', 'b8')))
B8_TREE = os.environ.get('RENUT_B8_TREE', os.path.join(B8_IDEAS, 'tree'))
# Source files the tool makes permanent edits of, with their text before the edit (the scripts appended to them at build time).
# None: all 27 edits change app/generated only (the macros they need are appended to the pch).
SOURCE_EDITS = {}


@unittest.skipUnless(os.path.isdir(os.path.join(B8_TREE, 'generated', 'hot')) and os.path.isfile(os.path.join(B8_IDEAS, 'b8_ideas.py'))
                     and os.environ.get('RENUT_B8_EQUIV', '1') != '0', 'the batch 8 tree is not at hand (or RENUT_B8_EQUIV=0)')
class TestEquivalence(unittest.TestCase):
    def test_tool_equals_the_scripts_on_the_console_tested_tree(self):
        sys.path.insert(0, B8_IDEAS)
        import b8_ideas
        names = open(os.path.join(B8_IDEAS, 'group2build.txt'), encoding='utf-8').read().strip().split('+')
        self.assertEqual(names, [e[1] for e in cb.EDITS])
        tmp = tempfile.mkdtemp(prefix='b8equiv_')
        try:
            ref, got = os.path.join(tmp, 'ref'), os.path.join(tmp, 'tool')
            shutil.copytree(os.path.join(B8_TREE, 'generated'), os.path.join(ref, 'app', 'generated'))
            shutil.copytree(os.path.join(B8_TREE, 'generated'), os.path.join(got, 'generated'))
            # the scripts' app/src: the worktree's, with the pre-edit text of the files the tool edits permanently
            shutil.copytree(os.path.join(WORKTREE, 'app', 'src'), os.path.join(ref, 'app', 'src'))
            for rel, pre in SOURCE_EDITS.items():
                with open(os.path.join(ref, rel), 'w', encoding='utf-8', newline='\n') as f:
                    f.write(pre)
            for n in names:
                b8_ideas.IDEAS[n](ref)
            cb.apply(os.path.join(got, 'generated'), verbose=False)
            a, b = tree_files(os.path.join(ref, 'app', 'generated')), tree_files(os.path.join(got, 'generated'))
            self.assertIsNotNone(b.pop(cb.STAMP, None), 'the run leaves its stamp')
            self.assertEqual(sorted(a), sorted(b))
            # the one line the scripts never had: REX_R1 in the pch's PC branch (pgr3-nx's report, 2026-12-18; no Switch code)
            win = cb._I310_WIN_DEF.encode('utf-8')
            def body(path):
                data = open(path, 'rb').read()
                return data.replace(win, b'') if path.endswith('renut_pch.h') else data
            def nested359(path):
                depth = n = 0
                for line in open(path, encoding='utf-8', errors='replace'):
                    if '{ const u32 rex_a3_' in line:
                        n += depth > 0
                        depth += 1
                    if '// vec3 load (idea 359)' in line:
                        depth = max(0, depth - 1)
                return n
            differ = [k for k in a if body(a[k]) != body(b[k])]
            # pgr3-nx (2026-12-18): the scripts nested two interleaved vec3 loads (idea 359), a wrong result; the tool leaves the outer
            # one as it was. Only such files may differ, and the tool's have no nest.
            wrong = [k for k in differ if not nested359(a[k])]
            self.assertEqual(wrong, [], 'files that differ without a nest in the scripts\' output: %s' % wrong[:10])
            self.assertEqual([k for k in b if k.endswith('.h') and nested359(b[k])], [], 'the tool nests a vec3 load')
            print('equivalence: %d files of app/generated compared, identical' % len(a))
            # the sources: the worktree's own text is what the scripts made of the pre-edit files
            src_ref, src_wt = tree_files(os.path.join(ref, 'app', 'src')), tree_files(os.path.join(WORKTREE, 'app', 'src'))
            self.assertEqual(sorted(src_ref), sorted(src_wt))
            differ = [k for k in src_ref if open(src_ref[k], 'rb').read() != open(src_wt[k], 'rb').read()]
            self.assertEqual(differ, [], 'source files that differ: %s' % differ[:10])
            print('equivalence: %d files of app/src compared, identical' % len(src_ref))
            # a second run on the tool's own output changes nothing (the stamp), and without the stamp every edit but i297 (which
            # would lower i412's merged cards: see apply()) leaves the text as it is
            once = snapshot(os.path.join(got, 'generated'))
            self.assertEqual(cb.apply(os.path.join(got, 'generated'), verbose=False), {})
            self.assertEqual(snapshot(os.path.join(got, 'generated')), once)
            os.remove(os.path.join(got, 'generated', cb.STAMP))
            cb.apply(os.path.join(got, 'generated'), [e for e in cb.EDITS if e[0] != 297], verbose=False)
            after = snapshot(os.path.join(got, 'generated'))
            after.pop(cb.STAMP, None)
            once.pop(cb.STAMP, None)
            self.assertEqual(after, once)
            print('equivalence: a second run changes nothing')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
