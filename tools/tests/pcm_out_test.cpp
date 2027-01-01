// Port 1473 (host code round, 2026-12-27): sdk/include/rex/audio/pcm_out.h: MixToPcm (its NEON through simde's) against the
// loop that was in SwitchAudioSystem::FillAndAppend, value for value: samples, peak, counts, "sounding". And conversion.h's StorePairs (the fold
// that adds straight into the mix; copied here, its branch does not compile on the PC) against the old way: folded to a buffer, then added.
// Any bit pattern goes in: NaNs, infinities, -0, denormals, values above full scale, halves that show the rounding.
//
//   export PATH=/c/devkitPro/msys2/clang64/bin:$PATH
//   clang++ -std=c++20 -O2 -ffp-contract=off -I sdk/thirdparty/simde -I sdk/include tools/tests/pcm_out_test.cpp -o out/pcm_out_test.exe
#define SIMDE_ARM_NEON_A32V7_ENABLE_NATIVE_ALIASES
#define SIMDE_ARM_NEON_A64V8_ENABLE_NATIVE_ALIASES
#include <simde/arm/neon.h>

#include <cmath>
// (simde's own takes a value past int32's end for INT_MIN, as the x86 instruction does; fcvtns stops at the end, and a NaN is 0)
static int32x4_t Fcvtns(float32x4_t v) {
  float f[4];
  int32_t n[4];
  vst1q_f32(f, v);
  for (int i = 0; i < 4; ++i)
    n[i] = std::isnan(f[i]) ? 0 : f[i] >= 2147483648.0f ? INT32_MAX : f[i] <= -2147483648.0f ? INT32_MIN : int32_t(std::nearbyint(f[i]));
  return vld1q_s32(n);
}
#undef vcvtnq_s32_f32
#define vcvtnq_s32_f32 Fcvtns
#define REX_PCM_OUT_NEON
#include <rex/audio/pcm_out.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>

namespace {

// ---- FillAndAppend's loop before port 1473 (output_gain 1)
struct Old {
  float pico = 0.0f;
  uint32_t saturated = 0, extra_non_finite = 0;
  bool pcm_nonzero = false;
};
void OldLoop(const float* mix, int16_t* samples, size_t count, Old& o) {
  for (size_t i = 0; i < count; ++i) {
    float value = mix[i];
    if (!std::isfinite(value)) {
      ++o.extra_non_finite;
      value = 0.0f;
    }
    const float magnitude = std::fabs(value);
    o.pico = std::max(o.pico, magnitude);
    o.saturated += magnitude > 1.0f ? 1 : 0;
    samples[i] = static_cast<int16_t>(std::lrint(std::clamp(value, -1.0f, 1.0f) * 32767.0f));
    o.pcm_nonzero |= samples[i] != 0;
  }
}

// ---- conversion.h's (keep in step)
void StorePairs(float* output, float32x4x2_t pairs, bool add) {
  if (add) {
    const float32x4x2_t there = vld2q_f32(output);
    pairs.val[0] = vaddq_f32(there.val[0], pairs.val[0]);
    pairs.val[1] = vaddq_f32(there.val[1], pairs.val[1]);
  }
  vst2q_f32(output, pairs);
}

bool Same(const float* a, const float* b, size_t n) {  // a NaN is a NaN (its sign is the host's choice)
  for (size_t i = 0; i < n; ++i)
    if (std::memcmp(a + i, b + i, 4) != 0 && !(std::isnan(a[i]) && std::isnan(b[i]))) return false;
  return true;
}

}  // namespace

int main() {
  std::mt19937_64 rng(1473);
  int bad = 0;
  alignas(16) float mix[512], other[8], direct[8];
  int16_t a[512], b[512];
  for (int round = 0; round < 60000 && bad < 10; ++round) {
    const int kind = int(rng() % 7);
    for (float& v : mix) {
      const uint32_t bits = uint32_t(rng());
      if (kind == 0) std::memcpy(&v, &bits, 4);                                        // anything
      else if (kind == 1) v = float(int32_t(bits)) / 1.5e9f;                            // sound, a little above full scale
      else if (kind == 2) v = (float(int32_t(bits % 65540) - 32770) + 0.5f) / 32767.0f;  // halves, up to both ends and past them
      else if (kind == 3) v = (bits & 1) ? -0.0f : 0.0f;                               // silence
      else if (kind == 4) v = float(int32_t(bits)) / 1e20f;                             // next to nothing
      else if (kind == 5) v = std::bit_cast<float>(0x3F800000u + (bits & 0x80000000u) + uint32_t(int32_t(bits % 9) - 4));  // about +-1
      else v = std::bit_cast<float>((bits & 0xFFFFFFFFu) % 0x7F800000u | (bits & 0x80000000u));  // finite, any size
    }
    const size_t count = 8 * (1 + rng() % 64);
    Old old;
    rex::audio::MixSeen seen;
    for (int part = 0; part < 2; ++part) {  // two frames into one MixSeen
      OldLoop(mix, a, count, old);
      rex::audio::MixToPcm(mix, b, count, seen);
      if (std::memcmp(a, b, count * 2) != 0 || old.pico != seen.peak || old.saturated != seen.saturated ||
          old.extra_non_finite != seen.non_finite || old.pcm_nonzero != seen.sounding) {
        std::printf("round %d kind %d count %zu: differs\n", round, kind, count);
        ++bad;
        break;
      }
      std::swap(mix[rng() % count], mix[rng() % 512]);
    }
    // the fold's four pairs
    for (int i = 0; i < 8; ++i) other[i] = mix[8 + i];
    std::memcpy(direct, mix, sizeof(direct));
    float want[8];
    for (int i = 0; i < 8; ++i) want[i] = mix[i] + other[i];
    StorePairs(direct, vld2q_f32(other), true);
    if (!Same(direct, want, 8)) ++bad, std::printf("round %d: StorePairs add differs\n", round);
    StorePairs(direct, vld2q_f32(other), false);
    if (std::memcmp(direct, other, sizeof(direct)) != 0) ++bad, std::printf("round %d: StorePairs differs\n", round);
  }
  std::printf("pcm_out_test: %s\n", bad ? "FAILED" : "ok");
  return bad ? 1 : 0;
}
