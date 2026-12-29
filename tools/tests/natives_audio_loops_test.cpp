// Port 1161: natives/web-of-shadows/smwos_audio_loops.h against a model of the three guest loops, one instruction at a
// time (the registers after the loop too). Random calls: lengths, positions, steps, gains, denormals, and the calls each
// must refuse. Built twice: as it is, and with the NEON forms through simde (tools/ppc_tests/host/neon).
//   clang++ -O2 -std=c++23 -ffp-contract=off -DREX_VMX_FUSED_MADD -mfma tools/tests/natives_audio_loops_test.cpp
//           -o out/tools/natives_audio_loops_test.exe
//   the NEON form: add -DNATIVES_TEST_NEON -Itools/ppc_tests/host/neon -Isdk/include -Isdk/thirdparty/simde
//           -Isdk/thirdparty/simde/simde -Isdk/thirdparty/spdlog/include -Isdk/thirdparty/fmt/include -msse4.1
#include <bit>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

namespace banjo::hot {
inline uint8_t* Raw(uint8_t* base, uint32_t a) { return base + a; }
static uint64_t cards;
inline void Card(uint8_t*, uint32_t, uint32_t n) { cards += n; }
}  // namespace banjo::hot

#if defined(NATIVES_TEST_NEON)
#include "../ppc_tests/host/neon_forms.h"  // simde's NEON, fmla rounded once; __aarch64__ from here on
#endif
#include "../../natives/web-of-shadows/smwos_audio_loops.h"

namespace {
struct G {
  union {
    uint64_t u64;
    uint32_t u32;
  };
};
struct F {
  double f64;
};
struct V {
  float f32[4];
};
struct Fpscr {
  int mode = -1;
  void disableFlushMode() { mode = 0; }
  void enableFlushMode() { mode = 1; }
};

std::mt19937_64 rng(20261226);
uint32_t R(uint32_t n) { return uint32_t(rng() % n); }
float RandF() {
  switch (R(12)) {
    case 0: return 0.0f;
    case 1: return -0.0f;
    case 2: return std::bit_cast<float>(uint32_t(R(0x7FFFFF)) | R(2) << 31);  // a denormal
    default: return (float(R(2000001)) - 1000000.0f) / 500000.0f;
  }
}
constexpr uint32_t kSize = 1 << 16;
std::vector<uint8_t> a(kSize), b(kSize);

void PutF(std::vector<uint8_t>& m, uint32_t at, float f) { xaudio_loops::StoreF(m.data() + at, f); }
float GetF(const std::vector<uint8_t>& m, uint32_t at) { return xaudio_loops::LoadF(m.data() + at); }
int bad = 0;
void Fail(const char* what, int i) {
  if (++bad < 10) std::printf("  %s differs at call %d\n", what, i);
}
bool Same(float x, float y) { return std::bit_cast<uint32_t>(x) == std::bit_cast<uint32_t>(y); }
bool Same(double x, double y) { return std::bit_cast<uint64_t>(x) == std::bit_cast<uint64_t>(y); }

void Biquad(int i) {
  const uint32_t n = 1 + R(300), at = 0x1000 + 4 * R(64), coef = 0x400, end_at = 0x500;
  for (uint32_t k = 0; k < n; ++k) PutF(a, at + 4 * k, RandF());
  for (uint32_t k = 0; k < 4; ++k) PutF(a, coef + 4 * k, RandF() * 0.5f);
  b = a;
  F f0{RandF()}, f11{RandF()}, f13{RandF()}, f10{RandF()}, f12{9.0};
  F m0 = f0, m11 = f11, m13 = f13, m10 = f10, m12 = f12;
  G r11{at}, r6{n}, r4{coef}, r5{end_at};
  Fpscr s;
  // lfs f12; fmuls t = c1 f0; fadds x + f11; fmadds; fmadds; fmr; fmadds; stfs; stw the pointer
  uint32_t p = at;
  for (uint32_t k = 0; k < n; ++k) {
    m12.f64 = double(GetF(b, p));
    const float t1 = float(double(GetF(b, coef + 4)) * m0.f64);
    const float t2 = float(m12.f64 + m11.f64);
    m11.f64 = m0.f64;
    const float t3 = std::fma(t2, GetF(b, coef), t1);
    const float t4 = std::fma(float(m10.f64), GetF(b, coef + 12), t3);
    m10.f64 = m13.f64;
    m0.f64 = m12.f64;
    m13.f64 = double(std::fma(GetF(b, coef + 8), float(m13.f64), t4));
    PutF(b, p, float(m13.f64));
    p += 4;
  }
  const uint32_t be = __builtin_bswap32(p);
  std::memcpy(b.data() + end_at, &be, 4);
  if (!xaudio_loops::Biquad(a.data(), s, r11, r6, r4, r5, f0, f11, f13, f10, f12) || s.mode != 0) return Fail("biquad: refused", i);
  if (a != b || r11.u64 != p || !Same(f0.f64, m0.f64) || !Same(f11.f64, m11.f64) || !Same(f13.f64, m13.f64) ||
      !Same(f10.f64, m10.f64) || !Same(f12.f64, m12.f64))
    Fail("biquad", i);
}

void Mix(int i, bool ramp) {
  const uint32_t turns = 1 + R(20), src = 0x1000 + 16 * R(8), dst = 0x4000 + 16 * R(8);
  // the end anywhere inside the last turn; or not past the source at all: one turn
  const uint32_t end = turns == 1 && R(2) ? src - 16 * R(3) : src + 64 * turns - R(16) * 4;
  for (uint32_t k = 0; k < 64 * turns + 64; k += 4) {
    PutF(a, src + k, RandF());
    PutF(a, dst + k, RandF());
  }
  b = a;
  V g[4], inc;
  for (auto& v : g)
    for (auto& f : v.f32) f = RandF();
  for (auto& f : inc.f32) f = RandF() * 0.01f;
  if (!ramp) g[1] = g[2] = g[3] = g[0];
  V m[4] = {g[0], g[1], g[2], g[3]};
  uint32_t p = src, q = dst;
  do {
    for (int v = 0; v < 4; ++v)
      for (int k = 0; k < 4; ++k) {
        const uint32_t o = 16 * v + 4 * k;
        PutF(b, q + o, std::fma(GetF(b, p + o), m[v].f32[3 - k], GetF(b, q + o)));
      }
    if (ramp)
      for (auto& v : m)
        for (int k = 0; k < 4; ++k) v.f32[k] += inc.f32[k];
    p += 64;
    q += 64;
  } while (p < end);
  G r11{src + 32}, r10{dst + 48}, r3{end};
  Fpscr s;
  const bool ok = ramp ? xaudio_loops::MixRamp(a.data(), s, r11, r10, r3, g[0], g[1], g[2], g[3], inc)
                       : xaudio_loops::Mix(a.data(), s, r11, r10, r3, g[0]);
  if (!ok || s.mode != 1) return Fail("mix: refused", i);
  bool same = a == b && r11.u64 == p + 32 && r10.u64 == q + 48;
  for (int v = 0; v < 4; ++v)
    for (int k = 0; k < 4; ++k) same &= Same(g[v].f32[k], m[v].f32[k]);
  if (!same) Fail(ramp ? "ramp" : "mix", i);
}

void Resample(int i) {
  const uint32_t turns = R(40), step = R(4) ? R(0x30000) : 0x10000u, pos = R(3) ? R(0x40000) : R(4) << 16;
  const uint32_t src = 0x1000 + 2 * R(16), out = 0x8000 + 4 * R(16);
  for (uint32_t k = 0; k < 0x1000; ++k) a[src + k] = uint8_t(R(256));
  b = a;
  uint32_t p = pos, q = out;
  for (uint32_t k = 0; k < turns * 4; ++k) {
    const auto at = [&](uint32_t n) { return float(int16_t(uint16_t(b[src + 2 * n] << 8 | b[src + 2 * n + 1]))) / 32768.0f; };
    const float x0 = at(p >> 16), x1 = at((p >> 16) + 1), f = float(p & 0xFFFF) / 65536.0f;
    PutF(b, q, std::fma(x1 - x0, f, x0));
    p += step;
    q += 4;
  }
  G r11{pos}, r9{step}, r8{src}, r10{out}, r7{turns};
  Fpscr s;
  if (!xaudio_loops::Resample(a.data(), s, r11, r9, r8, r10, r7)) return Fail("resample: refused", i);
  if (a != b || r11.u64 != p || r10.u64 != q || r7.u64 != 0) Fail("resample", i);
}

void Refusals() {
  Fpscr s;
  F f{};
  b = a;
  G at{0x1000}, n0{0}, n{16}, coef{0x1010}, end{0x500}, big{0xFFFFFFF0u};
  if (xaudio_loops::Biquad(a.data(), s, at, n0, end, end, f, f, f, f, f)) Fail("biquad: no samples taken", 0);
  if (xaudio_loops::Biquad(a.data(), s, at, n, coef, end, f, f, f, f, f)) Fail("biquad: coefficients inside", 0);
  if (xaudio_loops::Biquad(a.data(), s, big, n, end, end, f, f, f, f, f)) Fail("biquad: past 4 GB", 0);
  V g{};
  G s1{0x1020}, d1{0x1040}, e1{0x1100}, s2{0x1024}, d2{0x2030};
  if (xaudio_loops::Mix(a.data(), s, s1, d1, e1, g)) Fail("mix: overlap", 0);
  if (xaudio_loops::Mix(a.data(), s, s2, d2, e1, g)) Fail("mix: unaligned", 0);
  G pos{0xFFFF0000u}, step{0x10000}, src{0x1000}, out{0x8000}, turns{4}, none{0};
  if (xaudio_loops::Resample(a.data(), s, pos, step, src, out, turns)) Fail("resample: the position wraps", 0);
  if (!xaudio_loops::Resample(a.data(), s, pos, step, src, out, none) || pos.u32 != 0xFFFF0000u) Fail("resample: no turns", 0);
  if (a != b) Fail("a refused call wrote", 0);
}
}  // namespace

int main() {
  for (auto& x : a) x = uint8_t(rng());
  for (int i = 0; i < 15000; ++i) {
    Biquad(i);
    Mix(i, false);
    Mix(i, true);
    Resample(i);
  }
  Refusals();
#if defined(NATIVES_TEST_NEON)
  const char* form = "NEON";
#else
  const char* form = "plain";
#endif
  std::printf("natives_audio_loops_test (%s form): 60000 calls, %s\n", form, bad ? "FAIL" : "PASS");
  return bad != 0;
}
