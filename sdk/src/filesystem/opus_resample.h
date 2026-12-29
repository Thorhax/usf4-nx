// Port 607 (kanelynch-nx, de2a0c1, 2026-12-05): the .opcm resampler's inner loop (opus_pcm.cpp), in a header of its own so
// tools/opcm_resample_test.cpp checks the code the decoder runs against the loop it replaced, bit for bit.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace rex::filesystem::opus_resample {

constexpr int kHalf = 32;
constexpr int kTaps = 2 * kHalf;

// One sample as 16 bits: times 32768, held inside them, rounded as the thread rounds. Port 1478 (host code round, 2026-12-27): rint and a
// conversion, two instructions in line; std::lrint is a call here, with the filter's sums saved around it, for every sample.
inline int16_t SampleToS16(float v) { return int16_t(int32_t(std::rint(std::clamp(v * 32768.0f, -32768.0f, 32767.0f)))); }

// One frame's sums as samples (one after the other: a frame is 1 to 8 of them, not worth a vector loop and its ends).
template <int CH>
inline void PutFrame(const float* sums, int16_t* out) {
#if defined(__GNUC__) && !defined(__clang__)
  _Pragma("GCC unroll 1") _Pragma("GCC novector")
#endif
  for (int c = 0; c < CH; ++c) out[c] = SampleToS16(sums[c]);
}

// kanelynch-nx: the resampler's inner loop for CH channels (1, 2, 4, 6, 8), the channel count known to the compiler
// (the 4-8 channel music took a generic per-tap, per-channel loop: more than half the console's Opus cost). Two
// output frames are made side by side (two independent sums: the mono sum is one chain of 64 dependent adds).
// Every sum is the same products added in the same order as before, so the samples are bit for bit the same.
// Frames whose taps reach outside the decoded samples go to `edge(f, out)`.
template <int CH, typename F, typename Edge>
void ResampleFrames(const F& filt, const float* buf, int64_t have, int64_t base, uint64_t f0, uint64_t f1,
                    int16_t* out, Edge edge) {
  // A frame's place among the decoded samples: f * M / L and what is left of it (port 1478: stepped, not divided for each frame).
  struct At {
    uint64_t whole, rest;
  };
  const uint64_t step_whole = filt.M / filt.L, step_rest = filt.M % filt.L, first = f0 * filt.M;
  auto after = [&](At at) {
    at.whole += step_whole;
    at.rest += step_rest;
    if (at.rest >= filt.L) {
      at.rest -= filt.L;
      ++at.whole;
    }
    return at;
  };
  // Its coefficients and first input sample (relative to buf), and whether all its taps lie in buf.
  auto place = [&](At at, const float** h, int64_t* k0) {
    *h = filt.h.data() + size_t(at.rest) * kTaps;
    *k0 = int64_t(at.whole) - kHalf + 1 + base;
    return *k0 >= 0 && *k0 + kTaps <= have;
  };
  uint64_t f = f0;
  At here{first / filt.L, first % filt.L};
  while (f < f1) {
    const float* ha;
    int64_t ka;
    const At next = after(here);
    if (!place(here, &ha, &ka)) {
      edge(f, out);
      out += CH;
      ++f;
      here = next;
      continue;
    }
    const float* hb;
    int64_t kb;
    if (f + 1 < f1 && place(next, &hb, &kb)) {
      const float* xa = buf + size_t(ka) * CH;
      const float* xb = buf + size_t(kb) * CH;
      float a[CH] = {}, b[CH] = {};
      for (int t = 0; t < kTaps; ++t)
        for (int c = 0; c < CH; ++c) {
          a[c] += ha[t] * xa[t * CH + c];
          b[c] += hb[t] * xb[t * CH + c];
        }
      PutFrame<CH>(a, out);
      PutFrame<CH>(b, out + CH);
      out += 2 * CH;
      f += 2;
      here = after(next);
      continue;
    }
    const float* xa = buf + size_t(ka) * CH;
    float a[CH] = {};
    for (int t = 0; t < kTaps; ++t)
      for (int c = 0; c < CH; ++c) a[c] += ha[t] * xa[t * CH + c];
    PutFrame<CH>(a, out);
    out += CH;
    ++f;
    here = next;
  }
}

}  // namespace rex::filesystem::opus_resample
