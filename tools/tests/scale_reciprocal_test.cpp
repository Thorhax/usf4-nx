// Port 1438: RenderScale::Coord by a reciprocal (render/render_scale.h) gives the division's answer for every ratio the scales can
// have (heights of 360 to 2160 lines over 720, the fixed codes) and every guest size.
//   clang++ -std=c++20 -O2 -DPLUME_DEKO3D -I app/src tools/tests/scale_reciprocal_test.cpp -o t && ./t
#ifndef PLUME_DEKO3D
#define PLUME_DEKO3D 1  // (the Switch's table; the PC divides by its constant one)
#endif
#include "renut_engine/gpu/render/render_scale.h"

#include <cstdio>
#include <numeric>
#include <random>

using renut::gpu::RenderScale;

static int32_t Divided(int32_t guest, int64_t n, int64_t d) {  // port 93's text
  const int64_t a = (guest < 0 ? -int64_t(guest) : int64_t(guest)) * n;
  const int64_t q = (2 * a + d) / (2 * d);
  return int32_t(guest < 0 ? -q : q);
}

int main() {
  uint64_t bad = 0, looked = 0;
  std::mt19937 rng(1438);
  auto look = [&](uint32_t code, int32_t guest) {
    const RenderScale s{code};
    ++looked;
    bad += s.Coord(guest) != Divided(guest, RenderScale::kNumerators[code], RenderScale::kDenominators[code]);
    bad += s.Size(uint32_t(guest)) !=
           std::max<uint32_t>(uint32_t(Divided(guest, RenderScale::kNumerators[code], RenderScale::kDenominators[code])), 1u);
  };
  auto edges = [&](uint32_t code) {
    for (int32_t v : {INT32_MIN, INT32_MIN + 1, INT32_MAX, INT32_MAX - 1})
      look(code, v);
    for (int i = 0; i < 400; ++i)
      look(code, int32_t(rng()));
    // the values next to a half: where rounding could go the other way
    const uint32_t d = RenderScale::kDenominators[code];
    for (int i = 0; i < 200; ++i) {
      const int64_t near = int64_t(rng() >> 1) / d * d + d / 2;
      for (int64_t v = near - 1; v <= near + 1; ++v)
        if (v <= INT32_MAX)
          look(code, int32_t(v)), look(code, int32_t(-v));
    }
  };
  for (uint32_t c = 0; c < RenderScale::kCount; ++c) {  // the ratios of the start
    const uint32_t n = RenderScale::kNumerators[c], d = RenderScale::kDenominators[c];
    bad += RenderScale{c}.Factor() != float(n) / float(d);
    edges(c);
    for (int32_t v = -9000; v <= 9000; ++v)
      look(c, v);
  }
  for (uint32_t h = 1; h <= 2160; ++h) {  // any height over 720, reduced (surfaces.cpp) and not
    const uint32_t g = std::gcd(h, 720u);
    for (int whole = 0; whole < 2; ++whole) {
      const uint32_t n = whole ? h : h / g, d = whole ? 720u : 720u / g;
      RenderScale::SetRatio(RenderScale::kHandheldCode, n, d);
      const RenderScale s{RenderScale::kHandheldCode};
      bad += s.Ratio() != (uint64_t(n) << 32 | d) || s.Factor() != float(n) / float(d);
      edges(RenderScale::kHandheldCode);
      for (int32_t v = -16; v <= 4096; ++v)
        look(RenderScale::kHandheldCode, v);
    }
  }
  // the proof's own terms: M * D = 2^64 + e with 1 <= e <= D, for every denominator there can be and some large ones
  for (uint32_t d = 1; d < 70000; ++d) {
    const unsigned __int128 product = static_cast<unsigned __int128>(renut::gpu::ScaleFigures::HalfReciprocal(d)) * (uint64_t(d) * 2);
    const uint64_t e = uint64_t(product);
    bad += uint64_t(product >> 64) != 1 || e < 1 || e > uint64_t(d) * 2;
  }
  std::printf("%s: %llu sizes, %llu wrong\n", bad ? "FAILED" : "ok", (unsigned long long)looked, (unsigned long long)bad);
  return bad != 0;
}
