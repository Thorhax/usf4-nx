#!/usr/bin/env python3
"""codegen_batch9_first_bytes_test.py: idea 5566 (an lvlx of whose value only the first 2 or 4 bytes are read loads those alone), module cc23 (tools/batch9): text cases; made-up copies side by side with
the real shuffles (simde), the PC's macros and the Switch's (their neon calls through simde's own), any address, the ends of pages too; planted faults."""
import os, random, re, shutil, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.environ.get('RENUT_TOOLS') or os.path.join(HERE, '..'); sys.path[:0] = [os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9'), TOOLS]
import cc23
SDK = os.environ.get('RENUT_SDK') or os.path.join(HERE, '..', '..', 'sdk'); CLANG = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None); QUIET = frozenset(('REX_LOOP_BARRIER',))
new = lambda t, m=cc23: m._file66(t, QUIET)
HEAD = 'template <class S> static inline void f_sub_82000000(PPCContext& ctx, uint8_t* base, S& s%s) {\n'
V = lambda v, f='u8': 'simde_mm_load_si128((simde__m128i*)%s.%s)' % (v, f)
LV = lambda v, r: '\ttemp.u32 = %s.u32;\n\tsimde_mm_store_si128((simde__m128i*)%s.u8, REX_SHUFFLE_TABLE(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(temp.u32 & ~0xF)), &VectorMaskL[(temp.u32 & 0xF) * 16]));\n' % (r, v)
AL = lambda d, a, b, n: '\tsimde_mm_store_si128((simde__m128i*)%s.u8, simde_mm_alignr_epi8(%s, %s, %d));\n' % (d, V(a), V(b), n)
CV = lambda d, a: '\tsimde_mm_store_si128((simde__m128i*)%s.s32, simde_mm_cvtepi16_epi32(simde_mm_unpackhi_epi64(%s, %s)));\n' % (d, V(a, 's16'), V(a, 's16'))
CF = lambda d, a: '\tsimde_mm_store_ps(%s.f32, REX_VCFSX_N(%s, 15));\n' % (d, V(a, 'u32'))
SP = lambda d, a: '\tsimde_mm_store_si128((simde__m128i*)%s.u32, REX_SHUF_DONE(simde_mm_shuffle_epi32(%s, 0xFF)));\n' % (d, V(a, 'u32'))
BL = lambda d, a, b: '\tsimde_mm_store_ps(%s.f32, simde_mm_blend_ps(simde_mm_load_ps(%s.f32), simde_mm_permute_ps(simde_mm_load_ps(%s.f32), 228), 8));\n' % (d, a, b)
one = lambda body, par='': HEAD % par + '\tPPCVRegister l_v0{}, l_v1{}, l_v2{}, l_v3{};\n' + body + '\treturn;\n}\n'
SAY = '\tREX_SAY(l_v0);\n'

class TestFirstBytes(unittest.TestCase):
    def test_taken(self):
        s, n, g = new(one(LV('l_v1', 'l_r3') + AL('l_v0', 'l_v0', 'l_v1', 14) + SAY)); self.assertEqual((n, g), (1, 0)); self.assertIn('if (REX_FRONT_FITS(temp.u32, 2)) [[likely]] simde_mm_store_si128((simde__m128i*)l_v1.u8, REX_FRONT2(REX_RAW_ADDR(temp.u32)));\n\telse [[unlikely]] simde_mm_store_si128(', s)
        self.assertIn('REX_FRONT_FITS(temp.u32, 4)', new(one(LV('l_v1', 'l_r3') + AL('l_v0', 'l_v0', 'l_v1', 14) + AL('l_v0', 'l_v0', 'l_v1', 12) + SAY))[0])
        self.assertIn('REX_FRONT_FITS(temp.u32, 2)', new(one(LV('l_v1', 'l_r3') + CV('l_v1', 'l_v1') + CF('l_v2', 'l_v1') + SP('l_v0', 'l_v2') + '\tl_v2 = l_v3;\n' + SAY).replace('\tl_v2 = l_v3;\n', AL('l_v2', 'l_v0', 'l_v0', 8)))[0])
        s, n, g = new(one('\tr11.u64 = REX_ONE_SUM(l_r3.s64 + 2);\n' + LV('l_v1', 'r11') + AL('l_v0', 'l_v0', 'l_v1', 14) + LV('l_v2', 'l_r3') + AL('l_v0', 'l_v0', 'l_v2', 14) + SAY)); self.assertEqual((n, g), (2, 1))
        self.assertIn('if (REX_FRONT_ROW_FITS((u32)(temp.u32 - 2u), 2)) [[likely]] {', s); self.assertIn('l_v1.u8, REX_FRONT_OF2(rex_fh_, 1)', s); self.assertIn('l_v2.u8, REX_FRONT_OF2(rex_fh_, 0)', s)
        self.assertEqual(new(one(LV('l_v1', 'l_r3') + AL('l_v0', 'l_v0', 'l_v1', 14) + '\tl_r3.u64 = l_r4.u64;\n' + LV('l_v2', 'l_r3') + AL('l_v0', 'l_v0', 'l_v2', 14) + SAY))[1:], (2, 0))        # (the register is another one by then)

    def test_left_alone(self):
        a = LV('l_v1', 'l_r3') + AL('l_v0', 'l_v0', 'l_v1', 14)
        for x in (a + AL('l_v0', 'l_v0', 'l_v1', 8) + SAY, a + AL('l_v0', 'l_v1', 'l_v0', 14) + SAY, a + '\tREX_SAY(l_v1);\n', a + '\tREX_LOOP_OUT(l_v1, ll_v1);\n', a + '\t{ f_sub_82000100(ctx, base, s, l_v1); }\n', 'loc_82000010:\n' + AL('l_v0', 'l_v0', 'l_v1', 8) + a + '\tif (l_r3.u32) goto loc_82000010;\n' + SAY,
                  a + '\tif (l_r3.u32) goto loc_82000010;\n\treturn;\nloc_82000010:\n\tREX_SAY(l_v1);\n', LV('l_v1', 'l_r3') + CV('l_v2', 'l_v1') + '\tREX_SAY(l_v2);\n', LV('l_v1', 'l_r3') + CV('l_v2', 'l_v1') + CF('l_v2', 'l_v2') + AL('l_v0', 'l_v2', 'l_v0', 8) + SAY):
            self.assertEqual(new(one(x)), (one(x), 0, 0), x)
        c = HEAD % ', PPCVRegister& l_v1' + '\tPPCVRegister l_v0{};\n' + a + SAY + '\treturn;\n}\n'; self.assertEqual(new(c), (c, 0, 0))                            # (the caller sees it)
        c = HEAD % '' + '\tPPCVRegister l_v0{};\n\tPPCVRegister& l_v1 = ctx.v1;\n' + a + SAY + '\treturn;\n}\n'; self.assertEqual(new(c), (c, 0, 0))                        # (the context's own: a call or the caller sees it)

    def test_through_the_step(self):
        """as tools/codegen_batch9.py runs it: a macro of cc22 to cc24 that tools/line_reader.py does not know would have the rule taken back (5566 was, unseen by the tests that call the rule alone)"""
        import codegen_batch9 as step, line_reader
        both = '\tr11.u64 = REX_ONE_SUM(l_r3.s64 + 2);\n' + LV('l_v1', 'r11') + AL('l_v0', 'l_v0', 'l_v1', 14) + LV('l_v2', 'l_r3') + AL('l_v0', 'l_v0', 'l_v2', 14) + 'loc_82000010:\n' + LV('l_v1', 'l_r3') + AL('l_v0', 'l_v0', 'l_v1', 14) + '\tl_v3 = l_v0;\n'
        d = tempfile.mkdtemp(prefix='b9t_').replace('\\', '/'); hot = d + '/app/generated/hot'
        try:
            os.makedirs(hot)
            with open(d + '/app/generated/renut_pch.h', 'w', newline='') as f: f.write('#pragma once\n')
            with open(hot + '/n_82000000.h', 'w', newline='') as f: f.write(one(both))
            t = step.Tree(d); out, shared, error, k = step._run_rule(t, {}, 'i5566', 'cc23'); self.assertEqual((error, k), ('', 1), out); self.assertEqual(len(shared), 1)
            new_pch = next(v for v in (t.now[x] for x in shared)).decode(); self.assertIn('#define REX_FRONT_ROW2(', new_pch); self.assertIn('REX_FRONT_ROW_FITS(', t.read(hot + '/n_82000000.h').decode())
        finally: shutil.rmtree(d, ignore_errors=True)
        for m in ('cc22', 'cc23', 'cc24'):
            with open(os.path.join(os.path.dirname(cc23.__file__), m + '.py'), encoding='utf-8') as f: mac = re.findall(r'#define (REX_\w+)\([^\n]*', f.read())
            self.assertTrue(mac, m); self.assertEqual([x for x in mac if line_reader._kind(x) == '?'], [], m)

    def copy(self, R):
        T = []; H = ['l_v0', 'l_v1', 'l_v2']; W = ['l_v3', 'l_v4', 'l_v5', 'l_v6']; A = ['l_r3', 'l_r4', 'r11', 'r10', 'r9']; lab = iter(range(1, 99)); wait = []
        T.append('\tl_r6.s64 = %d;\nloc_82000000:\n' % R.randrange(2, 6))
        for _ in range(R.randrange(3, 9)):
            x = R.random()
            if x < 0.55:
                b = R.choice(A[:3]); k = R.choice((14, 14, 12)); ds = R.sample((0, 2, 4, 6, 3), R.randrange(1, 5)); regs = {}
                for d in ds:
                    if R.random() < 0.15: T.append('\t%s.u64 = %s.u64 ^ %d;\n' % (b, b, R.choice((2, 4, 64))))
                    r = R.choice(A[2:]); T.append('\t%s.u64 = REX_ONE_SUM(%s.s64 + %d);\n' % (r, b, d) if r != b else ''); v = R.choice(W); T.append(LV(v, r if r != b else b)); y = R.random()
                    if y < 0.7: T.append(AL(R.choice(H), R.choice(H), v, k))
                    elif y < 0.8: T.append(CV(v, v) + CF(v, v) + SP(v, v) + BL(R.choice(H), R.choice(H), v))
                    elif y < 0.9: T.append(CV('l_v7', v) + CF('l_v7', 'l_v7') + BL(R.choice(H), R.choice(H), 'l_v7'))
                    else: T.append(AL(R.choice(H), R.choice(H), v, 8))
            elif x < 0.7: T.append('\tl_r3.u64 = l_r3.u64 + %d;\n' % R.choice((2, 2, 4, 1, 14)))
            elif x < 0.78: T.append('\tREX_SAY(%s);\n' % R.choice(H + W[:1]))
            elif x < 0.88: g = next(lab); wait.append(g); T.append('\tif ((l_r5.u64 >> %d) & 1) goto loc_820001%02X;\n' % (R.randrange(40), g))
            elif x < 0.94 and wait: T.append('loc_820001%02X:\n' % wait.pop())
            else: T.append('\tl_r5.u64 = l_r5.u64 * 5 + 1;\n')
        T += ['loc_820001%02X:\n' % g for g in wait] + ['\tl_r6.s64 = l_r6.s64 + -1;\n\tif (l_r6.s32 > 0) goto loc_82000000;\n'] + ['\tREX_SAY(%s);\n' % h for h in H]
        dec = '\tPPCRegister temp{}, r11{}, r10{}, r9{}, l_r6{};\n\tPPCRegister l_r3 = ctx.r3, l_r4 = ctx.r4, l_r5 = ctx.r5;\n\tPPCVRegister l_v0{}, l_v1{}, l_v2{}, l_v3{}, l_v4{}, l_v5{}, l_v6{}, l_v7{};\n\tr11 = l_r3; r10 = l_r4; r9 = l_r4;\n'
        return HEAD % '' + dec + ''.join(T) + '\treturn;\n}\n'

    def differ(self, seed, count, m=cc23, both=True):
        R = random.Random(seed); T = []; n = g = 0
        while len(T) < count:
            old = self.copy(R); t, a, b = new(old, m)
            if a: T.append((old, t)); n += a; g += b
        i = m._PCH66.index('#else'); neon = [x for x in m._PCH66[5:i]]; plain = m._PCH66[i + 1:-1]; b = len(m._PCH66[1:4]); out = []
        for lines in (plain, neon) if both else (neon,):
            t = SHIM + '\n'.join(m._PCH66[1:4] + lines) + '\n' + ''.join('namespace a%d {\n%s}\nnamespace b%d {\n%s}\n' % (i, o, i, w) for i, (o, w) in enumerate(T)) + 'static void (*F[][2])(PPCContext&, uint8_t*, Fast&) = {%s};\n' % ', '.join('{a%d::f_sub_82000000<Fast>, b%d::f_sub_82000000<Fast>}' % (i, i) for i in range(len(T))) + MAIN
            d = tempfile.mkdtemp(prefix='b9t_')
            try:
                with open(d + '/t.cpp', 'w') as f: f.write(t)
                p = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', '-msse4.1', '-fno-strict-aliasing', '-static', '-I' + SDK + '/thirdparty/simde', d + '/t.cpp', '-o', d + '/t.exe'], capture_output=True, text=True); self.assertEqual(p.returncode, 0, p.stderr[:3000])
                out.append(int(subprocess.run([d + '/t.exe'], capture_output=True, text=True, check=True).stdout))
            finally: shutil.rmtree(d, ignore_errors=True)
        return out, n, g

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_side_by_side(self):
        bad, n, g = self.differ(5566, 300); print('300 copies, %d places, %d rows; differ with the PC macros %d, with the Switch macros %d' % (n, g, *bad)); self.assertEqual(bad, [0, 0]); self.assertGreater(n, 600); self.assertGreater(g, 80)

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_faults_are_found(self):
        with open(cc23.__file__, encoding='utf-8') as f: code = f.read()
        for what, a, b in (('no look at the address', "(!((uint32_t)(a) & ((k) - 1)))", "(true)"), ('a row over the end of a page', "<= 0xFF8)", "<= 0xFFF)"), ('neighbours in the wrong order', "(d - lo) // k) for q, u, d", "(d - lo) // k ^ 1) for q, u, d"),
                           ('four bytes taken for two', "lambda q: of(16 - int(q[2])) + q[1]", "lambda q: of(2) + q[1]"), ('a jump is not followed', "        todo += [q for q, _ in web.todo]\n", "        todo += [q for q, _ in web.todo if q == j + 1]\n"),
                           ('a changed register keeps its name', "t += 1; val[y] = ('#%d' % t, 0)\n", "pass\n"), ('a byte order forgotten', "simde__m128i_from_neon_u8(vrev16q_u8(vreinterpretq_u8_u16(vld1q_dup_u16(reinterpret_cast<const uint16_t*>(p)))))", "simde__m128i_from_neon_u8(vreinterpretq_u8_u16(vld1q_dup_u16(reinterpret_cast<const uint16_t*>(p))))")):
            self.assertEqual(code.count(a), 1, what); m = type(sys)('cc23_fault'); m.__file__ = cc23.__file__; exec(compile(code.replace(a, b), 'cc23', 'exec'), m.__dict__)
            bad, n, g = self.differ(77, 150, m, both=False); print('%s: %d of 150 copies differ' % (what, *bad)); self.assertGreater(sum(bad), 0, what)


# the odd half of the memory lies one page further, as the console's window of physical memory does: a row over the seam reads other bytes
SHIM = r'''#define SIMDE_ENABLE_NATIVE_ALIASES
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>
#include "simde/x86/sse4.1.h"
#include "simde/arm/neon.h"
template <class T> static simde__m128i as_m128i(T v) { simde__m128i r; static_assert(sizeof r == sizeof v); memcpy(&r, &v, sizeof r); return r; }
#define simde__m128i_from_neon_u8 as_m128i
#define simde__m128i_from_neon_u16 as_m128i
#define simde__m128i_from_neon_u32 as_m128i
#define simde_mm_permute_ps(a, i) simde_mm_shuffle_ps(a, a, i)
typedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64;
union PPCRegister { ::u64 u64; int64_t s64; uint32_t u32; int32_t s32; };
union alignas(16) PPCVRegister { uint8_t u8[16]; uint16_t u16[8]; int16_t s16[8]; uint32_t u32[4]; int32_t s32[4]; float f32[4]; };
struct PPCContext { PPCRegister r3, r4, r5; };
struct Fast {}; static std::vector<u64> said;
#define REX_RAW_ADDR(x) (base + (u32)(x) + ((u32)(x) >= 0x4000 ? 0x1000 : 0))
#define REX_ONE_SUM(x) (x)
#define REX_SHUF_DONE(x) (x)
#define REX_VCFSX_N(v, n) simde_mm_mul_ps(simde_mm_cvtepi32_ps(v), simde_mm_set1_ps(1.0f / (1u << (n))))
#define REX_SHUFFLE_TABLE(v, row) simde_mm_shuffle_epi8((v), simde_mm_load_si128((simde__m128i*)(row)))
#define REX_SAY(v) (said.push_back(((u64*)(v).u8)[0]), said.push_back(((u64*)(v).u8)[1]))
alignas(16) static uint8_t VectorMaskL[256];
'''
MAIN = r'''
int main() { u64 X = 88172645463325252ull; auto rnd = [&] { X ^= X << 13; X ^= X >> 7; X ^= X << 17; return X; }; int bad = 0; alignas(16) static uint8_t mem[0xA000]; for (auto& b : mem) b = (uint8_t)(rnd() >> 24);
  for (int r = 0; r < 16; ++r) for (int i = 0; i < 16; ++i) VectorMaskL[r * 16 + i] = i < r ? 0xFF : 15 - (i - r);
  for (auto& f : F) { bool d = false; for (int k = 0; k < 600 && !d; ++k) { PPCContext c{}; auto at = [&] { u32 a = 0x2000 + (u32)(rnd() % 0x4000); int w = rnd() & 7; return w == 0 ? a : w < 3 ? 0x4000u - 2 * (u32)(rnd() % 12) : a & ~1u; }; c.r3.u64 = at(); c.r4.u64 = at(); c.r5.u64 = rnd(); std::vector<u64> v[2]; Fast s;
      for (int w = 0; w < 2; ++w) { said.clear(); PPCContext e = c; f[w](e, mem, s); v[w] = said; }
      d = v[0] != v[1]; } bad += d; } printf("%d\n", bad); }
'''

if __name__ == '__main__': unittest.main(verbosity=2)
