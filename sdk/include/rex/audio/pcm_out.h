// Port 1473 (host code round, 2026-12-27): the last step of the Switch's sound output: the float mix as 16-bit samples, with what the
// counters want to know of it. Eight samples in 17 instructions on AArch64 (the scalar loop: 15 a sample, 2,048 samples a buffer, 47 buffers
// a second; it was most of FillAndAppend).
//
// The same values as the scalar form, which stays for a mix with a NaN or an infinity:
//   - the largest magnitude is found on the bits (finite magnitudes are in the order of their bits, and NaN and infinity lie above
//     them all), so one look at the end says whether a sample was not finite or above full scale;
//   - instead of a clamp to -1..1 before the product, the narrowing stops at 32767 and a maximum at -32767: the same number for every
//     finite sample, since the product and the rounding never go down where the sample goes up;
//   - lrint follows the thread's rounding mode, fcvtns rounds to the nearest (even): the output thread's mode, which nobody changes.
// Test: tools/tests/pcm_out_test.cpp holds it against the loop that was in FillAndAppend.
#pragma once

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstddef>
#include <cstdint>

#if defined(__aarch64__) && !defined(REX_PCM_OUT_NEON)
#include <arm_neon.h>
#define REX_PCM_OUT_NEON
#endif

namespace rex::audio {

struct MixSeen {
  float peak = 0.0f;        // the largest magnitude of a finite sample
  uint32_t saturated = 0;   // samples above full scale
  uint32_t non_finite = 0;  // NaN or infinite: 0 is played
  bool sounding = false;    // a sample that is not 0 went out
};

[[gnu::cold, gnu::noinline]] inline void MixToPcmScalar(const float* mix, int16_t* pcm, size_t count, MixSeen& seen) {
  for (size_t i = 0; i < count; ++i) {
    float value = mix[i];
    if (!std::isfinite(value)) {
      ++seen.non_finite;
      value = 0.0f;
    }
    const float magnitude = std::fabs(value);
    seen.peak = std::max(seen.peak, magnitude);
    seen.saturated += magnitude > 1.0f ? 1 : 0;
    pcm[i] = static_cast<int16_t>(std::lrint(std::clamp(value, -1.0f, 1.0f) * 32767.0f));
    seen.sounding |= pcm[i] != 0;
  }
}

// `count`: a multiple of 8.
inline void MixToPcm(const float* mix, int16_t* pcm, size_t count, MixSeen& seen) {
#if defined(REX_PCM_OUT_NEON)
  const float32x4_t full = vdupq_n_f32(32767.0f);
  const int16x8_t lowest = vdupq_n_s16(-32767);
  uint32x4_t largest = vdupq_n_u32(0);
  int16x8_t any = vdupq_n_s16(0);
  for (size_t i = 0; i < count; i += 8) {
    const float32x4_t a = vld1q_f32(mix + i), b = vld1q_f32(mix + i + 4);
    largest = vmaxq_u32(vmaxq_u32(largest, vreinterpretq_u32_f32(vabsq_f32(a))), vreinterpretq_u32_f32(vabsq_f32(b)));
    const int16x8_t samples = vmaxq_s16(vqmovn_high_s32(vqmovn_s32(vcvtnq_s32_f32(vmulq_f32(a, full))), vcvtnq_s32_f32(vmulq_f32(b, full))), lowest);
    vst1q_s16(pcm + i, samples);
    any = vorrq_s16(any, samples);
  }
  const uint32_t top = vmaxvq_u32(largest);
  if (top > 0x3F800000u) [[unlikely]] {  // above 1
    if (top >= 0x7F800000u) return MixToPcmScalar(mix, pcm, count, seen);
    uint32x4_t above = vdupq_n_u32(0);  // counted down: a mask is -1
    for (size_t i = 0; i < count; i += 4) above = vaddq_u32(above, vcgtq_f32(vabsq_f32(vld1q_f32(mix + i)), vdupq_n_f32(1.0f)));
    seen.saturated -= vaddvq_u32(above);
  }
  seen.peak = std::max(seen.peak, std::bit_cast<float>(top));
  seen.sounding |= vmaxvq_u32(vreinterpretq_u32_s16(any)) != 0;
#else
  MixToPcmScalar(mix, pcm, count, seen);
#endif
}

}  // namespace rex::audio
