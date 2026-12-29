// Port 1680 (host code round 2, 2026-12-27): a game's 5.1 frame on its way to the Switch's stereo output, in as few cache lines as it
// needs. The console's samples of the output thread stood on this frame's loads: the game delivers 6 KB, they lie in the queue for about
// 50 ms, and come back from the memory line by line.
//
//   - The words of a frame are asked for while the ones before them are folded, those of the next frame at the end of this one: the
//     memory brings a line in 23 ns when five are on their way, in 121 to 230 when each is waited for (both measured on the console), and
//     a line of all channels takes about as long to fold as to come.
//   - A pair of channels whose words are all +-0 is seen when the frame is copied (CopyFrame) and neither stored nor read again. What it
//     would add to a sum is +-0: the same sample but for a zero's sign, and that is gone in the 16-bit samples (and in the float mix a
//     second client's frame is added to: x + -0 and x + +0 are both x, and -0 + -0 plays as 0).
//   - The LFE is not read while its weight is 0 (the default fold drops it): the product is +-0 for every finite word, and a NaN or an
//     infinity was taken as 0 before it was weighed. (Counter 59 no longer counts those: nothing of them is heard.)
//   - One client, no gain above the mix (the usual case): the fold's sums become the buffer's 16-bit samples at once, without a float mix
//     of 2 KB between them. No clamp: the product with 32767 grows with the sum, so the narrowing (and a maximum at -32767) stops the
//     same sums at the same samples.
//   - Whether a word was not finite is asked once a frame, of the largest magnitude of the sums: a NaN or an infinity in a channel that is
//     read makes one of its two sums one, whatever the weights (as port 1473 found), and both lie above every number as bits. Such a
//     frame is done again by the old way (conversion.h's FoldSanitized).
// Test: tools/tests/stereo_out_test.cpp, against conversion.h's folds and pcm_out.h's MixToPcm.
#pragma once

#include <algorithm>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstring>

#include <rex/audio/downmix.h>

#if defined(__aarch64__) && !defined(REX_STEREO_OUT_NEON)
#include <arm_neon.h>
#define REX_STEREO_OUT_NEON
#endif

namespace rex::audio {

// The channels of a frame that were kept, beside the front pair. (Channel order: fl fr fc lf bl br.)
enum class FrameParts : uint8_t { kFront = 0, kRears = 1, kAll = 2 };

#if defined(REX_STEREO_OUT_NEON)
namespace stereo_out {

inline constexpr size_t kSamples = 256;  // a channel's, in a frame

// The words are the game's: big-endian floats, so the sign of a +-0 is bit 7 here.
[[gnu::noinline]] inline bool AllZero(const float* channel) {
  const uint32_t* p = reinterpret_cast<const uint32_t*>(channel);
#pragma GCC unroll 1
  for (size_t i = 0; i < kSamples; i += 16) {
    const uint32x4_t a = vorrq_u32(vld1q_u32(p + i), vld1q_u32(p + i + 4)), b = vorrq_u32(vld1q_u32(p + i + 8), vld1q_u32(p + i + 12));
    const uint32x4_t any = vbicq_u32(vorrq_u32(a, b), vdupq_n_u32(0x80));
    if (vget_lane_u64(vreinterpret_u64_u32(vqmovn_u64(vreinterpretq_u64_u32(any))), 0) != 0) return false;
  }
  return true;
}

// The game's frame into the queue's. `whole`: every channel is stored (audio_stereo_direct = false).
inline FrameParts CopyFrame(float* to, const float* from, bool whole) {
  std::memcpy(to, from, 2 * kSamples * sizeof(float));
  if (!whole && AllZero(from + 2 * kSamples) && AllZero(from + 3 * kSamples)) {
    if (AllZero(from + 4 * kSamples) && AllZero(from + 5 * kSamples)) return FrameParts::kFront;
    std::memcpy(to + 4 * kSamples, from + 4 * kSamples, 2 * kSamples * sizeof(float));
    return FrameParts::kRears;
  }
  std::memcpy(to + 2 * kSamples, from + 2 * kSamples, 4 * kSamples * sizeof(float));
  return FrameParts::kAll;
}

inline float32x4_t Load(const float* p) { return vreinterpretq_f32_u8(vrev32q_u8(vld1q_u8(reinterpret_cast<const uint8_t*>(p)))); }

// Four samples of both sides. kKind: FrameParts, and 3: kAll with the LFE.
template <int kKind>
inline float32x4x2_t Sums(const float* in, float32x4_t weights, float scale) {
  float32x4x2_t out;
  float32x4_t left = Load(in), right = Load(in + kSamples);
  if constexpr (kKind >= 2) {
    float32x4_t mid = vmulq_laneq_f32(Load(in + 2 * kSamples), weights, 0);
    if constexpr (kKind == 3) mid = vaddq_f32(mid, vmulq_laneq_f32(Load(in + 3 * kSamples), weights, 2));
    left = vaddq_f32(left, mid);
    right = vaddq_f32(right, mid);
  }
  if constexpr (kKind >= 1) {
    left = vaddq_f32(left, vmulq_laneq_f32(Load(in + 4 * kSamples), weights, 1));
    right = vaddq_f32(right, vmulq_laneq_f32(Load(in + 5 * kSamples), weights, 1));
  }
  out.val[0] = vmulq_n_f32(left, scale);
  out.val[1] = vmulq_n_f32(right, scale);
  return out;
}

inline uint32x4_t Larger(uint32x4_t largest, const float32x4x2_t& v) {
  return vmaxq_u32(vmaxq_u32(largest, vreinterpretq_u32_f32(vabsq_f32(v.val[0]))), vreinterpretq_u32_f32(vabsq_f32(v.val[1])));
}

struct Folded {
  uint32_t top = 0;       // the bits of the largest magnitude of a sum: 0x7F800000 and above: not all finite, do it again
  bool sounding = false;  // a sample that is not 0 (FoldToPcm)
};

// Sixteen samples (a line) of each channel this kind reads. (L1: they are used about 0.4 us later.)
template <int kKind>
inline void Ask(const float* line) {
  __builtin_prefetch(line);
  __builtin_prefetch(line + kSamples);
  if constexpr (kKind >= 2) __builtin_prefetch(line + 2 * kSamples);
  if constexpr (kKind == 3) __builtin_prefetch(line + 3 * kSamples);
  if constexpr (kKind >= 1) {
    __builtin_prefetch(line + 4 * kSamples);
    __builtin_prefetch(line + 5 * kSamples);
  }
}
inline constexpr size_t kAheadLines = 4;

// `next`: the frame that comes after this one (its first lines are asked for at the end of this one), or this one again.
template <int kKind>
inline Folded FoldRun(const float* in, const float* next, float32x4_t weights, float scale, int16_t* pcm) {
  const float32x4_t full = vdupq_n_f32(32767.0f);
  const int16x8_t lowest = vdupq_n_s16(-32767);
  uint32x4_t largest = vdupq_n_u32(0);
  int16x8_t any = vdupq_n_s16(0);
  const float* ahead = in + kAheadLines * 16;
#pragma GCC unroll 1
  for (size_t i = 0; i < kSamples; i += 8) {
    if (i % 16 == 0) {
      if (i == kSamples - kAheadLines * 16) ahead = next;
      Ask<kKind>(ahead);
      ahead += 16;
    }
    const float32x4x2_t a = Sums<kKind>(in + i, weights, scale), b = Sums<kKind>(in + i + 4, weights, scale);
    largest = Larger(Larger(largest, a), b);
    int16x8x2_t out;
    for (int side = 0; side < 2; ++side)
      out.val[side] = vmaxq_s16(vqmovn_high_s32(vqmovn_s32(vcvtnq_s32_f32(vmulq_f32(a.val[side], full))),
                                                vcvtnq_s32_f32(vmulq_f32(b.val[side], full))), lowest);
    any = vorrq_s16(any, vorrq_s16(out.val[0], out.val[1]));
    vst1q_s16(pcm + 2 * i, vzip1q_s16(out.val[0], out.val[1]));
    vst1q_s16(pcm + 2 * i + 8, vzip2q_s16(out.val[0], out.val[1]));
  }
  return {vmaxvq_u32(largest), vmaxvq_u32(vreinterpretq_u32_s16(any)) != 0};
}

// One frame as the buffer's samples. `scale`: the fold's times the frame's gain.
inline Folded FoldToPcm(const float* in, const float* next, FrameParts parts, const StereoFold& fold, float scale, int16_t* pcm) {
  static_assert(offsetof(StereoFold, center) == 0 && offsetof(StereoFold, surround) == 4 && offsetof(StereoFold, lfe) == 8 &&
                sizeof(StereoFold) == 16);
  const float32x4_t weights = vld1q_f32(&fold.center);  // center, surround, lfe, scale
  if (parts == FrameParts::kFront) return FoldRun<0>(in, next, weights, scale, pcm);
  if (parts == FrameParts::kRears) return FoldRun<1>(in, next, weights, scale, pcm);
  return fold.lfe == 0.0f ? FoldRun<2>(in, next, weights, scale, pcm) : FoldRun<3>(in, next, weights, scale, pcm);
}

// The first lines of a frame that is folded next.
inline void AskFirst(const float* in, FrameParts parts, bool lfe_heard) {
  for (size_t line = 0; line < kAheadLines; ++line, in += 16) {
    if (parts == FrameParts::kFront) Ask<0>(in);
    else if (parts == FrameParts::kRears) Ask<1>(in);
    else if (!lfe_heard) Ask<2>(in);
    else Ask<3>(in);
  }
}

}  // namespace stereo_out
#endif

}  // namespace rex::audio
