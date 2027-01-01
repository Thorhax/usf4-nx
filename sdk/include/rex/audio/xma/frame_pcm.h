// Port 1475 (host code round, 2026-12-27): a decoded XMA frame's float samples as the game's: 16 bits, big-endian. The rule for one sample:
// not above -1 (or a NaN) is -1, not below 1 is 1, times 32767, cut off toward zero.
//
// AArch64, eight samples at a time: times 32767 first, then a maximum with -32767 that takes a NaN for the smaller one (the product of any NaN
// is a quiet one, which is what fmaxnm looks for), the cut stops at the ends of 32 bits and the narrowing at 32767. The same number as
// with the two compares and two selects before the product, since the product never goes down where the sample goes up. 15 instructions
// for eight samples of one channel, 26 for eight pairs (they were 27 and 48).
// Test: tools/tests/xma_frame_pcm_test.cpp.
#pragma once

#include <cmath>
#include <cstddef>
#include <cstdint>

#if defined(__aarch64__) && !defined(REX_FRAME_PCM_NEON)
#include <arm_neon.h>
#define REX_FRAME_PCM_NEON
#endif

namespace rex::audio::xma {

inline int16_t FrameSampleRule(float x) {
  x = std::isgreater(x, -1.0f) ? x : -1.0f;
  x = std::isless(x, 1.0f) ? x : 1.0f;
  return int16_t(x * 32767.0f);
}

#if defined(REX_FRAME_PCM_NEON)
inline uint8x16_t FramePcm8(const float* in) {  // eight samples, big-endian
  const float32x4_t full = vdupq_n_f32(32767.0f), lowest = vdupq_n_f32(-32767.0f);
  const int32x4_t a = vcvtq_s32_f32(vmaxnmq_f32(vmulq_f32(vld1q_f32(in), full), lowest));
  const int32x4_t b = vcvtq_s32_f32(vmaxnmq_f32(vmulq_f32(vld1q_f32(in + 4), full), lowest));
  return vrev16q_u8(vreinterpretq_u8_s16(vqmovn_high_s32(vqmovn_s32(a), b)));
}

// `count` samples (a multiple of 8) of one channel, or of channels that lie as they go out.
inline void FramePcm(const float* in, uint8_t* out, size_t count) {
  for (const float* const end = in + count; in != end; in += 8, out += 16) vst1q_u8(out, FramePcm8(in));
}

// `count` samples (a multiple of 8) of each of two channels, taken in turn.
inline void FramePcmPairs(const float* left, const float* right, uint8_t* out, size_t count) {
  for (size_t i = 0; i < count; i += 8, out += 32) {
    const uint16x8x2_t both = {{vreinterpretq_u16_u8(FramePcm8(left + i)), vreinterpretq_u16_u8(FramePcm8(right + i))}};
    vst2q_u16(reinterpret_cast<uint16_t*>(out), both);
  }
}
#endif

}  // namespace rex::audio::xma
