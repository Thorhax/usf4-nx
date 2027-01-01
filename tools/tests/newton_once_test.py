"""Port 2043 (brazuca-nx's finding): tools/newton_once.py, the last round of Newton of a game's 1 / x left out.

The shapes it takes and leaves (text), and the fact it rests on, worked out with the PC's fused multiply-adds from the Arm manual's definition of
the estimate (its table is the architecture's: every core gives the same 8 bits), in the flush mode the game's vector code runs in: the second round
changes no number. Every 5th number; NEWTON_ALL=1: all 2^32."""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
sys.path.insert(0, ROOT + '/tools')
import newton_once as N

bad = 0


def check(ok, what):
    global bad
    print('%s  %s' % ('ok  ' if ok else 'FAIL', what))
    bad += not ok


L = lambda r: 'simde_mm_load_ps(%s.f32)' % r
ref = lambda d, x: '\tsimde_mm_store_ps(%s.f32, REX_VREFP(%s));' % (d, L(x))
mul = lambda k, d, a, b, c: '\tsimde_mm_store_ps(%s.f32, REX_%s(%s, %s, %s));' % (d, k, L(a), L(b), L(c))
nms = lambda *a: mul('VNMSUBFP', *a)
mad = lambda *a: mul('VMADDFP', *a)
copy = lambda d, a: '\tsimde_mm_store_si128((simde__m128i*)%s.u8, simde_mm_load_si128((simde__m128i*)%s.u8));' % (d, a)
splat = lambda d, v: '\tsimde_mm_store_si128((simde__m128i*)%s.u32, simde_mm_set1_epi32(int(0x%X)));' % (d, v)
spread = lambda d, a: '\tsimde_mm_store_si128((simde__m128i*)%s.u32, simde_mm_shuffle_epi32(simde_mm_load_si128((simde__m128i*)%s.u32), 0x0));' % (d, a)
floats = lambda d, a: '\tsimde_mm_store_ps(%s.f32, simde_mm_cvtepi32_ps(simde_mm_load_si128((simde__m128i*)%s.u32)));' % (d, a)
x, r, e, one = 'ctx.v9', 'ctx.v0', 'ctx.v11', 'ctx.v13'
ONE = [splat(one, 0x3F800000)]
CHAIN = [ref(r, x), nms(e, x, r, one), mad(r, r, e, r), nms(e, x, r, one), mad(r, r, e, r)]


def run(body):
    lines = ['DEFINE_REX_FUNC(sub_82000000) {', '\tREX_FUNC_PROLOGUE();', *body, '\treturn;', '}']
    old = list(lines)
    n = N.rewrite(lines)
    if [l.replace('REX_NEWTON_LAST(', 'REX_VMADDFP(') for l in lines] != old or N.rewrite(list(lines)) != 0:
        return -1
    return [i - 2 for i, l in enumerate(lines) if 'REX_NEWTON_LAST' in l] if n else []


TAKEN = {
    'the plain chain': (ONE + CHAIN, [5]),
    '1.0 out of vupkd3d128, copies, the factors turned round': (
        [splat('v30', 0), ref(r, x), '\tREX_VUPKD3D_SHORT2(vTemp, temp, v30);', '\tctx.v13 = vTemp;', spread(one, one), nms(e, r, x, one), copy('ctx.v5', r),
         mad(r, e, r, r), copy('ctx.v6', x), nms(one, 'ctx.v6', r, one), mad('ctx.v2', one, r, r)], [10]),
    '1.0 out of vspltisw and vcfsx, made in front of a loop': (
        [splat('v31', 1), floats('v31', 'v31'), 'loc_82000010:', *[l.replace(one + '.', 'v31.') for l in CHAIN], '\tif (!cr0.eq) goto loc_82000010;'], [7]),
    'kept over a call (v14-v31, v64-v127)': ([splat('l_v127', 0x3F800000), '\tsub_82100000(ctx, base);', *[l.replace(one + '.', 'l_v127.') for l in CHAIN]], [6]),
    "a loop's own names": ([splat('v13', 0x3F800000), '\tREX_LOOP_IN(ll_v13, v13);', *[l.replace('ctx.', 'll_') for l in CHAIN]], [6]),
}
for what, (body, want) in TAKEN.items():
    got = run(body)
    check(got == want, 'taken: %s %s' % (what, got if got != want else ''))
LEFT = {
    'a constant nobody knows': CHAIN,
    'another constant': [splat(one, 0x3F000000)] + CHAIN,
    'one round only': ONE + CHAIN[:3],
    'the first of two rounds stays': ONE + CHAIN[:3] + ['loc_82000010:'] + CHAIN[3:],
    'x written in between': ONE + CHAIN[:3] + ['\tctx.v9 = vTemp;'] + CHAIN[3:],
    'the constant changed in a loop': ONE + ['loc_82000010:', *CHAIN, splat(one, 0), '\tif (!cr0.eq) goto loc_82000010;'],
    'changed on the line that jumps': ONE + ['\tif (cr6.eq) { ctx.v13 = vTemp; goto loc_82000010; }', '\treturn;', 'loc_82000010:', *CHAIN],
    'a call in between': ONE + CHAIN[:4] + ['\tsub_82100000(ctx, base);'] + CHAIN[4:],
    'a call of a kind this step does not know': ONE + ['\tbanjo::hand::n_82100000::Native(ctx, base);'] + CHAIN,
    'an indirect call': ONE + ['\tREX_CALL_INDIRECT_FUNC(ctx.ctr.u32);'] + CHAIN,
    'the registers brought back': [splat('v31', 0x3F800000), '\t__restvmx_14(ctx, base);', *[l.replace(one + '.', 'v31.') for l in CHAIN]],
    'the error of another number': ONE + [ref(r, x), nms(e, 'ctx.v8', r, one), mad(r, r, e, r), nms(e, 'ctx.v8', r, one), mad(r, r, e, r)],
    'a square root': ONE + [CHAIN[0].replace('REX_VREFP', 'REX_VRSQRTEFP'), *CHAIN[1:], ref('ctx.v1', 'ctx.v2')],
}
for what, body in LEFT.items():
    got = run(body)
    check(got == [], 'left: %s %s' % (what, got or ''))

with tempfile.TemporaryDirectory() as tmp:
    os.makedirs(tmp + '/hot')
    text = '\r\n'.join(['DEFINE_REX_FUNC(sub_82000000) {', *ONE, *CHAIN, '}', ''])
    files = {'/renut_recomp.0.cpp': text, '/hot/n_1.h': text.replace('\r\n', '\n'), '/renut_pch.h': '#pragma once\r\n'}
    for n, t in files.items():
        open(tmp + n, 'w', encoding='utf-8', newline='').write(t)
    read = lambda n: open(tmp + n, encoding='utf-8', newline='').read()
    tool = lambda *a: subprocess.run([sys.executable, ROOT + '/tools/newton_once.py', '--gen', tmp, *a], capture_output=True, text=True, check=True).stdout.strip()
    said = tool()
    check('2 last rounds of 2' in said and read('/renut_pch.h').count('#define REX_NEWTON_LAST') == 2, said)
    once = {n: read(n) for n in files}
    tool()
    check({n: read(n) for n in files} == once, 'a second run changes nothing')
    tool('--restore')
    check(all(read(n) == t for n, t in files.items()), '--restore: the same bytes')

post = open(ROOT + '/tools/post_codegen.py', encoding='utf-8').read()
calls = [m.start() for m in re.finditer(r"run\(tool\('newton_once\.py'\)", post)]
check(len(calls) == 2 and "'--restore'" in post[calls[0]:calls[0] + 70] and calls[1] > post.index("run(tool('codegen_batch9.py')"), 'post_codegen.py: out before the others, in behind them')
macro = open(ROOT + '/tools/vmx_float_macros.py', encoding='utf-8').read()
check(macro.count('e = REX_EST_MUL_(e, vrecpsq_f32(v, e));') == 2, "this base's vrefp still has the two steps the proof is about")

SRC = r'''
#include <immintrin.h>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <thread>
#include <vector>
using F = __m256;
using I = __m256i;
alignas(32) static int g_table[256];
static F Est(F x) {  // FRECPE
  const I u = _mm256_castps_si256(x), sign = _mm256_and_si256(u, _mm256_set1_epi32(int(0x80000000u)));
  const I e = _mm256_and_si256(_mm256_srli_epi32(u, 23), _mm256_set1_epi32(255));
  I r = _mm256_or_si256(_mm256_i32gather_epi32(g_table, _mm256_and_si256(_mm256_srli_epi32(u, 15), _mm256_set1_epi32(255)), 4), _mm256_slli_epi32(_mm256_sub_epi32(_mm256_set1_epi32(253), e), 23));
  r = _mm256_andnot_si256(_mm256_cmpgt_epi32(e, _mm256_set1_epi32(252)), r);                                // from 2^126 on: 0
  r = _mm256_blendv_epi8(r, _mm256_set1_epi32(0x7F800000), _mm256_cmpeq_epi32(e, _mm256_setzero_si256()));  // 0, and denormals read as 0: infinity
  return _mm256_blendv_ps(_mm256_castsi256_ps(_mm256_or_si256(r, sign)), _mm256_add_ps(x, x), _mm256_cmp_ps(x, x, _CMP_UNORD_Q));
}
static F ZeroInf(F a, F b) {
  const F z = _mm256_setzero_ps(), inf = _mm256_set1_ps(__builtin_inff()), m = _mm256_set1_ps(-0.0f), aa = _mm256_andnot_ps(m, a), bb = _mm256_andnot_ps(m, b);
  return _mm256_or_ps(_mm256_and_ps(_mm256_cmp_ps(aa, z, _CMP_EQ_OQ), _mm256_cmp_ps(bb, inf, _CMP_EQ_OQ)), _mm256_and_ps(_mm256_cmp_ps(bb, z, _CMP_EQ_OQ), _mm256_cmp_ps(aa, inf, _CMP_EQ_OQ)));
}
static F Recps(F a, F b) { return _mm256_blendv_ps(_mm256_fnmadd_ps(a, b, _mm256_set1_ps(2)), _mm256_set1_ps(2), ZeroInf(a, b)); }
static F Mulx(F a, F b) { return _mm256_blendv_ps(_mm256_mul_ps(a, b), _mm256_or_ps(_mm256_set1_ps(2), _mm256_and_ps(_mm256_xor_ps(a, b), _mm256_set1_ps(-0.0f))), ZeroInf(a, b)); }
static F Round(F r, F x) { return _mm256_fmadd_ps(r, _mm256_xor_ps(_mm256_fmsub_ps(x, r, _mm256_set1_ps(1)), _mm256_set1_ps(-0.0f)), r); }
int main() {
  for (uint32_t k = 0; k < 256; ++k) {
    const uint32_t b = (1u << 19) / ((256 + k) * 2 + 1);
    g_table[k] = int(((b + 1) / 2 & 255) << 15);
  }
  std::atomic<uint64_t> next{0}, second{0}, first{0};
  std::vector<std::thread> all;
  for (int t = 0; t < 4; ++t)
    all.emplace_back([&] {
      _mm_setcsr(_mm_getcsr() | 0x8040);  // the flush mode
      for (uint64_t c; (c = next.fetch_add(1)) < 4096;) {
        uint64_t s = 0, f = 0;
        for (uint64_t u = (c << 20) + c %% STEP; u < (c + 1) << 20; u += 8 * STEP) {
          const F x = _mm256_castsi256_ps(_mm256_add_epi32(_mm256_set1_epi32(int(uint32_t(u))), _mm256_mullo_epi32(_mm256_setr_epi32(0, 1, 2, 3, 4, 5, 6, 7), _mm256_set1_epi32(STEP))));
          F r = Est(x);
          r = Mulx(r, Recps(x, r));
          r = Mulx(r, Recps(x, r));
          const F r1 = Round(r, x), r2 = Round(r1, x);
          // A NaN: the addend's comes out of FMLA first, so r2 is r1's to the bit there; here its being one is enough.
          const auto differ = [](F a, F b) {
            return __builtin_popcount(~(_mm256_movemask_ps(_mm256_castsi256_ps(_mm256_cmpeq_epi32(_mm256_castps_si256(a), _mm256_castps_si256(b)))) | (_mm256_movemask_ps(_mm256_cmp_ps(a, a, _CMP_UNORD_Q)) & _mm256_movemask_ps(_mm256_cmp_ps(b, b, _CMP_UNORD_Q)))) & 255);
          };
          s += differ(r1, r2), f += differ(r, r1);
        }
        second += s, first += f;
      }
    });
  for (auto& t : all) t.join();
  std::printf("the first round changes %%llu numbers, the second %%llu", (unsigned long long)first, (unsigned long long)second);
  return second || !first;
}
'''.replace('%%', '%')
clang = shutil.which('clang++')
if clang:
    with tempfile.TemporaryDirectory() as tmp:
        open(tmp + '/t.cpp', 'w').write(SRC)
        subprocess.run([clang, '-std=c++20', '-O2', '-static', '-mavx2', '-mfma', '-ffp-contract=off', '-DSTEP=%s' % ('1' if os.environ.get('NEWTON_ALL') == '1' else '5'),
                        tmp + '/t.cpp', '-o', tmp + '/t.exe'], check=True)
        r = subprocess.run([tmp + '/t.exe'], capture_output=True, text=True)
        check(r.returncode == 0, r.stdout)
print('newton_once_test: ' + ('%d FAILED' % bad if bad else 'all hold'))
sys.exit(1 if bad else 0)
