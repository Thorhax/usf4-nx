// Port 1305 (PES18-NX, 2026-12-27): app/src/renut_engine/gpu/render/clear_cover_rule.h, against a count of the pixels.
//   clang++ -std=c++20 -I app/src/renut_engine/gpu/render tools/tests/clear_cover_rule_test.cpp -o t && ./t
#include <climits>
#include <cstdio>
#include <random>

#include "clear_cover_rule.h"

int main() {
  using namespace renut::gpu;
  std::mt19937 rng(1305);
  int failed = 0, kinds[3] = {};
  for (int i = 0; i < 300000; ++i) {
    const uint32_t w = 1 + rng() % 12, h = 1 + rng() % 12;
    const int l = int(rng() % 5) - 2, t = int(rng() % 5) - 2, r = int(rng() % 18) - 2, b = int(rng() % 18) - 2;
    uint32_t in = 0;
    for (int y = 0; y < int(h); ++y)
      for (int x = 0; x < int(w); ++x) in += x >= l && x < r && y >= t && y < b;
    const ClearCover want = in == w * h ? ClearCover::Whole : in * 4 >= w * h * 3 && in ? ClearCover::Most : ClearCover::Little;
    const ClearCover got = ClearCoverOf(l, t, r, b, w, h);
    ++kinds[int(got)];
    failed += got != want;
  }
  failed += !kinds[0] || !kinds[1] || !kinds[2];
  failed += ClearCoverOf(INT_MIN, INT_MIN, INT_MAX, INT_MAX, 1280, 720) != ClearCover::Whole;
  failed += ClearCoverOf(0, 0, 1280, 720, 1280, 832) != ClearCover::Most;
  failed += ClearCoverOf(0, 0, 640, 720, 1280, 720) != ClearCover::Little;
  failed += ClearCoverOf(0, 0, 10, 10, 0, 720) != ClearCover::Little;
  std::printf(failed ? "%d FAILED\n" : "all checks passed\n", failed);
  return failed != 0;
}
