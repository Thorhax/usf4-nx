"""Port 2044 (brazuca-nx's finding): vrsqrtefp with one Newton step (REX_RSQRT_ONE_STEP) or two, which is nearer to the 360?

The console's own estimate (rex/ppc/vmx_est360.h: its table) with no, one or two fused rounds of the game's behind it, against this base's forms
with the same rounds, for every mantissa and both parities. Holds what tools/vmx_float_macros.py says; the macro's special numbers by its text and,
where the Switch's compiler is there, by its instructions."""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
sys.path.insert(0, ROOT + '/tools')
import vmx_float_macros as V

bad = 0


def check(ok, what):
    global bad
    print('%s  %s' % ('ok  ' if ok else 'FAIL', what))
    bad += not ok


cmake = open(ROOT + '/app/CMakeLists.txt', encoding='utf-8').read()
check(re.search(r'option\(RENUT_RSQRT_ONE_STEP "[^"]*" ON\)', cmake) and 'add_compile_definitions(REX_RSQRT_ONE_STEP)' in cmake, 'the option is there and on')
check(re.search(r'option\(RENUT_RSQRT_AB "[^"]*" OFF\)', cmake), "the timing build's option is there and off")
SRC = r'''
#include <immintrin.h>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <thread>
#include <vector>
#include "rex/ppc/vmx_est360.h"
static float F(uint32_t u) { float f; std::memcpy(&f, &u, 4); return f; }
static uint32_t U(float f) { uint32_t u; std::memcpy(&u, &f, 4); return u; }
static float Fma(float a, float b, float c) { return _mm_cvtss_f32(_mm_fmadd_ss(_mm_set_ss(a), _mm_set_ss(b), _mm_set_ss(c))); }
static float Fnms(float a, float b, float c) { return _mm_cvtss_f32(_mm_fnmadd_ss(_mm_set_ss(a), _mm_set_ss(b), _mm_set_ss(c))); }
static uint32_t Est8(uint32_t a) {  // the Arm manual's RecipSqrtEstimate
  if (a < 256) a = a * 2 + 1;
  else a = ((a >> 1 << 1) + 1) * 2;
  uint32_t b = 512;
  while (uint64_t(a) * (b + 1) * (b + 1) < (1u << 28)) ++b;
  return (b + 1) / 2;
}
static uint32_t g_est[2][256];
static float Frsqrte(float x) {
  const uint32_t u = U(x), e = (u >> 23) & 255;
  return F(((380 - e) / 2 << 23) | ((g_est[e & 1][(u >> 15) & 255] & 255) << 15));
}
static float Rsqrts(float a, float b) { return float((3.0 - double(a) * double(b)) * 0.5); }
static float Two(float d, float x) { return x * Rsqrts(d * x, x); }
static float One(float d, float x) { return x * Rsqrts(x * x, d); }
static float Game(float d, float r) { return Fma(r, Fnms(d * 0.5f, r * r, 0.5f), r); }
int main() {
  double worst = 0;
  for (uint32_t m = 0; m < 256; ++m) g_est[1][m] = Est8(128 + (m >> 1)), g_est[0][m] = Est8(256 + m);
  for (uint32_t q = 0; q < 2u << 23; q += 97) worst = std::max(worst, std::fabs(Frsqrte(F((126u << 23) + q)) * std::sqrt(double(F((126u << 23) + q))) - 1));
  std::printf("%.6f", worst);
  for (int rounds = 0; rounds < 3; ++rounds) {
    std::atomic<uint64_t> same[2] = {}, off[2] = {};
    std::vector<std::thread> all;
    for (int t = 0; t < 4; ++t) all.emplace_back([&, t] {
      uint64_t s[2] = {}, o[2] = {};
      for (uint32_t q = t; q < 2u << 23; q += 4) {
        const float d = F((126u << 23) + q), e = Frsqrte(d);
        float r = F(rex::ppc::vmx_est360::RsqrteLane(U(d))), v[2] = {Two(d, Two(d, e)), One(d, e)};
        for (int k = 0; k < rounds; ++k) r = Game(d, r), v[0] = Game(d, v[0]), v[1] = Game(d, v[1]);
        for (int i = 0; i < 2; ++i) s[i] += U(v[i]) == U(r), o[i] += uint64_t(std::abs(int(U(v[i]) - U(r))));
      }
      for (int i = 0; i < 2; ++i) same[i] += s[i], off[i] += o[i];
    });
    for (auto& t : all) t.join();
    for (int i = 0; i < 2; ++i) std::printf(" %.4f %.4f", double(same[i]) / (2u << 23) * 100, double(off[i]) / (2u << 23));
  }
}
'''
clang = shutil.which('clang++')
if clang:
    with tempfile.TemporaryDirectory() as tmp:
        open(tmp + '/t.cpp', 'w').write(SRC)
        subprocess.run([clang, '-std=c++20', '-O2', '-w', '-static', '-march=haswell', '-ffp-contract=off', '-I' + ROOT + '/sdk/include', '-I' + ROOT + '/sdk/thirdparty/simde', tmp + '/t.cpp', '-o', tmp + '/t.exe'], check=True)
        n = [float(x) for x in subprocess.run([tmp + '/t.exe'], capture_output=True, text=True, check=True).stdout.split()]
        check(n[0] < 1 / 256, "FRSQRTE as modelled: the architecture's 8 bits (%.6f)" % n[0])
        for rounds in range(3):
            two, two_off, one, one_off = n[1 + 4 * rounds:5 + 4 * rounds]
            print("      %d rounds of the game's: the 360's bits %.3f %% with two steps, %.3f %% with one; %.3f and %.3f units off on average" % (rounds, two, one, two_off, one_off))
            check(one >= two - 0.001 and one_off <= two_off * (1.02 if not rounds else 1.0001), '  one step is as near or nearer')
gcc = 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe'
if os.path.isfile(gcc):
    with tempfile.TemporaryDirectory() as tmp:
        open(tmp + '/a.cpp', 'w').write('#include <simde/x86/sse4.1.h>\n#include <cmath>\n#include <cstdint>\n#define REX_VMX_FAST_ESTIMATES\n#define REX_VMX_FUSED_MADD\n' + V.MACROS + '\nsimde__m128 f(simde__m128 x) { return REX_VRSQRTEFP(x); }\n')
        for flag, want in ((), ['frsqrte', 'fmulx', 'frsqrts', 'fmulx', 'fmulx', 'frsqrts', 'fmulx']), (('-DREX_RSQRT_ONE_STEP',), ['frsqrte', 'fmul', 'frsqrts', 'fmulx']):
            subprocess.run([gcc, '-std=gnu++23', '-O3', '-w', '-march=armv8-a+crc+crypto', '-mtune=cortex-a57', *flag, '-I' + ROOT + '/sdk/thirdparty/simde', '-S', tmp + '/a.cpp', '-o', tmp + '/a.s'], check=True)
            ops = re.findall(r'^\t(f\w+)\t', open(tmp + '/a.s').read(), re.M)
            check(ops == want, 'the Switch%s: %s' % (' with one step' if flag else '', ' '.join(ops)))
print('rsqrt_steps_test: ' + ('%d FAILED' % bad if bad else 'all hold'))
sys.exit(1 if bad else 0)
