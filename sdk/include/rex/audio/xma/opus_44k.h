// Port 1475 (host code round, 2026-12-27; was in xma_context.cpp): a 44.1 kHz sound's samples from its 48 kHz Opus stream.
//
// sasrt-nx (2026-11-21): Opus has no 44.1 kHz: output sample n is the 48 kHz stream at n x 160 / 147, through a 16-tap Blackman-windowed
// sinc low-passed at 22.05 kHz, one of 147 phases.
//
// Port 1475: the loop asked for every tap of every sample whether the stream has it (8,192 times a frame and channel, about 10
// instructions each) and added one product at a time, each waiting for the one before. Now it is asked once for four samples (a tap missing:
// the loop as it was), and four sums run side by side, each in the order it had: the same floats (-ffp-contract=off, no fused step). The
// position goes on by 160/147 without a division. Test: tools/tests/xma_opus_44k_test.cpp.
#pragma once

#include <cmath>
#include <cstddef>
#include <cstdint>

#if defined(__aarch64__) && !defined(REX_OPUS_44K_NEON)
#include <arm_neon.h>
#define REX_OPUS_44K_NEON
#endif

namespace rex::audio::xma {

constexpr int kResampleTaps = 8;  // a side
constexpr uint32_t kResampleUp = 160, kResampleDown = 147;  // 48000 / 44100

struct ResampleTable {
  float w[kResampleDown][2 * kResampleTaps];
  ResampleTable() {
    const double cutoff = double(kResampleDown) / double(kResampleUp);  // the output's Nyquist in input terms
    for (uint32_t ph = 0; ph < kResampleDown; ++ph) {
      const double frac = double(ph) / double(kResampleDown);
      double sum = 0;
      for (int k = 0; k < 2 * kResampleTaps; ++k) {
        const double t = double(k - (kResampleTaps - 1)) - frac;
        const double x = 3.14159265358979323846 * cutoff * t;
        const double sinc = std::abs(x) < 1e-9 ? 1.0 : std::sin(x) / x;
        const double u = t / double(kResampleTaps);  // -1..1 over the window
        const double win = std::abs(u) >= 1.0 ? 0.0
                                              : 0.42 + 0.5 * std::cos(3.14159265358979323846 * u) +
                                                    0.08 * std::cos(2.0 * 3.14159265358979323846 * u);
        w[ph][k] = float(sinc * win);
        sum += w[ph][k];
      }
      for (int k = 0; k < 2 * kResampleTaps; ++k) w[ph][k] = float(w[ph][k] / sum);  // unity gain at DC
    }
  }
};

// Four samples of which a tap may be missing: tap by tap.
[[gnu::cold, gnu::noinline]] inline void Resample44kEdge(const float* const* w, const int64_t* tap, const float* in, int64_t start, int64_t end,
                                                         int channels, float* left, float* right) {
  for (int j = 0; j < 4; ++j) {
    float acc0 = 0.0f, acc1 = 0.0f;
    for (int k = 0; k < 2 * kResampleTaps; ++k) {
      const int64_t a = tap[j] + k;
      if (a < start || a >= end) continue;  // before the stream, or past its end
      const float* f = in + size_t(a - start) * size_t(channels);
      acc0 += w[j][k] * f[0];
      if (channels == 2) acc1 += w[j][k] * f[1];
    }
    left[j] = acc0;
    if (channels == 2) right[j] = acc1;
  }
}

// Samples [n0, n0 + count) of the sound at 44.1 kHz (count: a multiple of 4). `in`: the stream's samples [start, end), the channels in
// turn; a tap outside them adds nothing. `skip`: the stream samples before the sound. One channel goes to `left` alone, two to both.
inline void Resample44k(const ResampleTable& table, const float* in, int64_t start, int64_t end, uint64_t n0, uint32_t skip, int channels,
                        size_t count, float* left, float* right) {
  constexpr int kTaps = 2 * kResampleTaps;
  int64_t at = int64_t(n0 * kResampleUp / kResampleDown) + skip - (kResampleTaps - 1);  // the first tap's stream sample
  uint32_t phase = uint32_t(n0 * kResampleUp % kResampleDown);
  for (size_t i = 0; i < count; i += 4) {
    const float* w[4];
    int64_t tap[4];
    for (int j = 0; j < 4; ++j) {
      w[j] = table.w[phase];
      tap[j] = at;
      phase += kResampleUp - kResampleDown;
      ++at;
      if (phase >= kResampleDown) {
        phase -= kResampleDown;
        ++at;
      }
    }
#if defined(REX_OPUS_44K_NEON)
    if (tap[0] >= start && tap[3] + kTaps <= end) [[likely]] {
      const float* f[4];
      for (int j = 0; j < 4; ++j) f[j] = in + size_t(tap[j] - start) * size_t(channels);
      float32x4_t sum = vdupq_n_f32(0.0f), sum2 = sum;
      if (channels == 1) {  // four samples' sums, tap by tap
        for (int k = 0; k < kTaps; k += 4) {
          const float32x4_t p0 = vmulq_f32(vld1q_f32(w[0] + k), vld1q_f32(f[0] + k)), p1 = vmulq_f32(vld1q_f32(w[1] + k), vld1q_f32(f[1] + k));
          const float32x4_t p2 = vmulq_f32(vld1q_f32(w[2] + k), vld1q_f32(f[2] + k)), p3 = vmulq_f32(vld1q_f32(w[3] + k), vld1q_f32(f[3] + k));
          const float64x2_t a = vreinterpretq_f64_f32(vtrn1q_f32(p0, p1)), b = vreinterpretq_f64_f32(vtrn2q_f32(p0, p1));
          const float64x2_t c = vreinterpretq_f64_f32(vtrn1q_f32(p2, p3)), d = vreinterpretq_f64_f32(vtrn2q_f32(p2, p3));
          sum = vaddq_f32(sum, vreinterpretq_f32_f64(vtrn1q_f64(a, c)));
          sum = vaddq_f32(sum, vreinterpretq_f32_f64(vtrn1q_f64(b, d)));
          sum = vaddq_f32(sum, vreinterpretq_f32_f64(vtrn2q_f64(a, c)));
          sum = vaddq_f32(sum, vreinterpretq_f32_f64(vtrn2q_f64(b, d)));
        }
        vst1q_f32(left + i, sum);
      } else {  // `sum`: samples 0 and 1, `sum2`: 2 and 3, left and right each
        const auto add = [](float32x4_t to, const float* wa, const float* fa, const float* wb, const float* fb) {
          const float32x4_t a = vld1q_f32(wa), b = vld1q_f32(wb);
          const float64x2_t a0 = vreinterpretq_f64_f32(vmulq_f32(vzip1q_f32(a, a), vld1q_f32(fa)));
          const float64x2_t a2 = vreinterpretq_f64_f32(vmulq_f32(vzip2q_f32(a, a), vld1q_f32(fa + 4)));
          const float64x2_t b0 = vreinterpretq_f64_f32(vmulq_f32(vzip1q_f32(b, b), vld1q_f32(fb)));
          const float64x2_t b2 = vreinterpretq_f64_f32(vmulq_f32(vzip2q_f32(b, b), vld1q_f32(fb + 4)));
          to = vaddq_f32(to, vreinterpretq_f32_f64(vtrn1q_f64(a0, b0)));
          to = vaddq_f32(to, vreinterpretq_f32_f64(vtrn2q_f64(a0, b0)));
          to = vaddq_f32(to, vreinterpretq_f32_f64(vtrn1q_f64(a2, b2)));
          return vaddq_f32(to, vreinterpretq_f32_f64(vtrn2q_f64(a2, b2)));
        };
        for (int k = 0; k < kTaps; k += 4) {
          sum = add(sum, w[0] + k, f[0] + 2 * k, w[1] + k, f[1] + 2 * k);
          sum2 = add(sum2, w[2] + k, f[2] + 2 * k, w[3] + k, f[3] + 2 * k);
        }
        vst1q_f32(left + i, vuzp1q_f32(sum, sum2));
        vst1q_f32(right + i, vuzp2q_f32(sum, sum2));
      }
      continue;
    }
#endif
    Resample44kEdge(w, tap, in, start, end, channels, left + i, right + i);
  }
}

}  // namespace rex::audio::xma
