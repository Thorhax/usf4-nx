// Port 1073: the polygon offset's slope term at a render scale; port 1254: which face's words a draw takes
// (renut_engine/gpu/render/depth_bias_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/depth_bias_rule_test.cpp -o depth_bias_rule_test && ./depth_bias_rule_test
#include "renut_engine/gpu/render/depth_bias_rule.h"

#include <bit>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <initializer_list>
#include <limits>

int main() {
  using namespace renut::gpu;
  int bad = 0;
  const auto expect = [&](bool ok, const char *what) {
    if (!ok) {
      std::printf("FAIL: %s\n", what);
      ++bad;
    }
  };
  // at 720 lines the very word it was before, for registers of every exponent and sign
  for (uint32_t w = 0; w < 0xFF000000u; w += 0x00010F1Du) {
    const float reg = std::bit_cast<float>(w);
    if (std::isnan(reg))
      continue;
    expect(std::bit_cast<uint32_t>(DepthBiasSlope(reg, 1.0f)) == std::bit_cast<uint32_t>(reg * (1.0f / 16.0f)),
           "identical at 1x");
  }
  // a plane's bias is the same at every scale: its depth changes by guest_slope / s from one host pixel to the next
  const float scales[] = {2.0f / 3.0f, 0.75f, 0.9f, 1.25f, 4.0f / 3.0f, 1.5f, 2.0f, 4.0f};
  for (const float s : scales)
    for (const float reg : {16.0f, 24.0f, -40.0f, 0.5f}) {
      const float guest_slope = 0.00037f;
      const float guest_bias = reg / 16.0f * guest_slope;
      const float host_bias = DepthBiasSlope(reg, DepthBiasRenderScale(true, s)) * (guest_slope / s);
      expect(std::fabs(host_bias - guest_bias) <= std::fabs(guest_bias) * 1e-6f, "the same bias at every scale");
    }
  expect(DepthBiasRenderScale(false, 1.5f) == 1.0f, "key off");
  expect(DepthBiasRenderScale(true, 0.0f) == 1.0f && DepthBiasRenderScale(true, -1.0f) == 1.0f &&
             DepthBiasRenderScale(true, 100.0f) == 1.0f &&
             DepthBiasRenderScale(true, std::numeric_limits<float>::quiet_NaN()) == 1.0f,
         "no scale: as before");
  // port 1254: against the SDK's rule written out as it is there (floats, one flag a bit), for every mode and kind
  const uint32_t values[] = {0u, 0x80000000u, 0x41800000u, 0xBF000000u};
  for (uint32_t mode = 0; mode < 0x4000; mode = (mode | 0x7FC) + 1)  // (bits 0-1 and 11-13)
    for (uint32_t v = 0; v < 256; ++v) {
      const DepthBiasWords front{values[v & 3], values[v >> 2 & 3]}, back{values[v >> 4 & 3], values[v >> 6]};
      const bool cull_front = mode & 1, cull_back = mode & 2, front_on = mode >> 11 & 1, back_on = mode >> 12 & 1,
                 para_on = mode >> 13 & 1;
      for (const bool polygonal : {true, false}) {
        float scale = 0.0f, offset = 0.0f;
        const auto take = [&](const DepthBiasWords &w) {
          scale = std::bit_cast<float>(w.scale);
          offset = std::bit_cast<float>(w.offset);
        };
        if (polygonal) {
          if (front_on && !cull_front)
            take(front);
          if (back_on && !cull_back && !scale && !offset)
            take(back);
        } else if (para_on) {
          take(front);
        }
        const DepthBiasWords got =
            DepthBiasFaceWords(true, polygonal ? DepthBiasKind::Polygon : DepthBiasKind::LineOrPoint, mode, front, back);
        expect(std::bit_cast<float>(got.scale) == scale && std::bit_cast<float>(got.offset) == offset, "the SDK's rule");
      }
      const DepthBiasWords before = mode & 0x1800 ? front : DepthBiasWords{};
      expect(DepthBiasFaceWords(true, DepthBiasKind::Rectangle, mode, front, back) == before, "rectangles as before");
      expect(DepthBiasFaceWords(false, DepthBiasKind::LineOrPoint, mode, front, back) == before &&
                 DepthBiasFaceWords(false, DepthBiasKind::Polygon, mode, front, back) == before, "the key off");
      // the setters: both faces alike, both enables when either word is not 0, never bit 13: a polygon that is drawn at all
      // keeps its bias
      const uint32_t set = (mode & 3) | (front == DepthBiasWords{} ? 0u : 0x1800u);
      if ((set & 3) != 3)
        expect(DepthBiasFaceWords(true, DepthBiasKind::Polygon, set, front, front) == (set & 0x1800 ? front : DepthBiasWords{}),
               "a game's setters: polygons as before");
      expect(DepthBiasFaceWords(true, DepthBiasKind::LineOrPoint, set, front, front) == DepthBiasWords{},
             "a game's setters: lines and points have none");
    }
  for (uint32_t p = 0; p < 64; ++p)
    expect(DepthBiasKindOf(p) == (p == 1 || p == 2 || p == 3 || p == 12 ? DepthBiasKind::LineOrPoint
                                  : p == 8                              ? DepthBiasKind::Rectangle
                                                                        : DepthBiasKind::Polygon), "the kinds");
  std::printf(bad ? "depth_bias_rule_test: %d failed\n" : "depth_bias_rule_test: ALL OK\n", bad);
  return bad != 0;
}
