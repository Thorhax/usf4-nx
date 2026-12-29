// Port 1475 (host code round, 2026-12-27): sdk/include/rex/audio/xma/frame_pcm.h (its NEON through simde's) against its rule for one sample, which is
// the scalar loop of XmaContext::ConvertFrame, and against the NEON that stood there. Any bit pattern goes in: NaNs (quiet and signalling),
// infinities, -0, denormals, values at and beside full scale.
//
//   export PATH=/c/devkitPro/msys2/clang64/bin:$PATH
//   clang++ -std=c++20 -O2 -ffp-contract=off -I sdk/thirdparty/simde -I sdk/include tools/tests/xma_frame_pcm_test.cpp -o out/xma_frame_pcm_test.exe
#define SIMDE_ARM_NEON_A32V7_ENABLE_NATIVE_ALIASES
#define SIMDE_ARM_NEON_A64V8_ENABLE_NATIVE_ALIASES
#include <simde/arm/neon.h>

#include <cmath>
#include <cstdint>
#include <cstring>
// Arm's rules, where simde's follow the host's: fcvtzs stops at int32's ends and makes a NaN 0; fmaxnm takes the number beside a quiet NaN
// and hands a signalling one on as a quiet one.
static int32x4_t Fcvtzs(float32x4_t v) {
  float f[4];
  int32_t n[4];
  vst1q_f32(f, v);
  for (int i = 0; i < 4; ++i) n[i] = std::isnan(f[i]) ? 0 : f[i] >= 2147483648.0f ? INT32_MAX : f[i] <= -2147483648.0f ? INT32_MIN : int32_t(f[i]);
  return vld1q_s32(n);
}
static float32x4_t Fmaxnm(float32x4_t x, float32x4_t y) {
  uint32_t a[4], b[4], r[4];
  std::memcpy(a, &x, 16);
  std::memcpy(b, &y, 16);
  const auto nan = [](uint32_t v) { return (v & 0x7FFFFFFFu) > 0x7F800000u; };
  const auto quiet = [](uint32_t v) { return (v & 0x00400000u) != 0; };
  for (int i = 0; i < 4; ++i) {
    if (nan(a[i]) && !quiet(a[i])) r[i] = a[i] | 0x00400000u;
    else if (nan(b[i]) && !quiet(b[i])) r[i] = b[i] | 0x00400000u;
    else if (nan(a[i])) r[i] = b[i];
    else if (nan(b[i])) r[i] = a[i];
    else {
      float fa, fb;
      std::memcpy(&fa, a + i, 4);
      std::memcpy(&fb, b + i, 4);
      r[i] = fa > fb ? a[i] : b[i];
    }
  }
  float32x4_t out;
  std::memcpy(&out, r, 16);
  return out;
}
#undef vcvtq_s32_f32
#define vcvtq_s32_f32 Fcvtzs
#undef vmaxnmq_f32
#define vmaxnmq_f32 Fmaxnm
#define REX_FRAME_PCM_NEON
#include <rex/audio/xma/frame_pcm.h>

#include <cstdio>
#include <random>

namespace {
namespace xma = rex::audio::xma;
uint16_t Swap(int16_t v) { return uint16_t(uint16_t(v) << 8 | uint16_t(v) >> 8); }
// ConvertFrame's NEON before port 1475
int16x4_t Convert4(const float* in) {
  const float32x4_t lo = vdupq_n_f32(-1.0f), hi = vdupq_n_f32(1.0f);
  float32x4_t x = vld1q_f32(in);
  x = vbslq_f32(vcgtq_f32(x, lo), x, lo);
  x = vbslq_f32(vcltq_f32(x, hi), x, hi);
  return vmovn_s32(vcvtq_s32_f32(vmulq_f32(x, vdupq_n_f32(32767.0f))));
}
}  // namespace

int main() {
  std::mt19937_64 rng(1475);
  int bad = 0;
  float in[2][64];
  uint16_t got[128];
  uint64_t samples = 0;
  const float edges[] = {0.0f, -0.0f, 1.0f, -1.0f, std::nextafter(1.0f, 2.0f), std::nextafter(1.0f, 0.0f), std::nextafter(-1.0f, -2.0f),
                         std::nextafter(-1.0f, 0.0f), INFINITY, -INFINITY, 1.095f, 70000.0f, -70000.0f, 3e9f, -3e9f, 3e38f, -3e38f, 1e-44f};
  for (int round = 0; round < 400000 && bad < 10; ++round) {
    for (auto& channel : in)
      for (float& x : channel) {
        const uint64_t r = rng();
        if (r % 7 == 0) {
          const uint32_t b = uint32_t(r >> 32);
          std::memcpy(&x, &b, 4);  // anything
        } else if (r % 7 == 1) {
          const uint32_t b = 0x7F800001u | uint32_t(r >> 32);  // a NaN of any kind
          std::memcpy(&x, &b, 4);
        } else if (r % 7 == 2) {
          x = edges[(r >> 32) % (sizeof(edges) / 4)];
        } else {
          x = float(int64_t(r >> 32) - (int64_t(1) << 31)) / float(1u << 31) * 1.1f;
        }
      }
    const auto check = [&](const char* what, size_t at, float x) {
      const int16_t want = xma::FrameSampleRule(x);
      ++samples;
      if (got[at] == Swap(want)) return;
      uint32_t b;
      std::memcpy(&b, &x, 4);
      std::printf("%s: %08X gives %04X, not %04X\n", what, b, got[at], Swap(want));
      ++bad;
    };
    xma::FramePcm(in[0], reinterpret_cast<uint8_t*>(got), 64);
    for (size_t i = 0; i < 64 && bad < 10; ++i) check("one", i, in[0][i]);
    xma::FramePcmPairs(in[0], in[1], reinterpret_cast<uint8_t*>(got), 64);
    for (size_t i = 0; i < 128 && bad < 10; ++i) check("pairs", i, in[i & 1][i >> 1]);
    int16_t old[4];
    for (size_t i = 0; i < 64 && bad < 10; i += 4) {
      vst1_s16(old, Convert4(in[0] + i));
      for (size_t k = 0; k < 4; ++k)
        if (old[k] != xma::FrameSampleRule(in[0][i + k])) {
          std::printf("the rule is not what stood there: %g\n", double(in[0][i + k]));
          ++bad;
        }
    }
  }
  std::printf("%s: %llu samples\n", bad ? "FAIL" : "ok", static_cast<unsigned long long>(samples));
  return bad ? 1 : 0;
}
