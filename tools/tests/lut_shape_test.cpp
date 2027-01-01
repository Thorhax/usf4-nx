// Port 971: which resolve destinations the LUT copy-back takes (renut_engine/gpu/render/lut_shape.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/lut_shape_test.cpp -o lut_shape_test && ./lut_shape_test
#include "renut_engine/gpu/render/lut_shape.h"

#include <cstdio>

int main() {
  using namespace renut::gpu;
  int bad = 0;
  const auto expect = [&](bool ok, const char *what, unsigned w = 0, unsigned h = 0) {
    if (!ok) {
      std::printf("FAIL: %s (%ux%u)\n", what, w, h);
      ++bad;
    }
  };
  // port 937's rule is `width <= 1024 && height <= 64`; the tall rule is the rest of the small ones with a width of 64 or less,
  // and the two never overlap (a texture has one answer) and never take anything past 1024 high or 64 wide
  for (unsigned w = 0; w <= 1100; ++w) {
    for (unsigned h = 0; h <= 1100; h += (h < 70 || h > 1020) ? 1 : 7) {
      const bool wide = w <= 1024 && h <= 64;
      const bool tall = LutTallShape(w, h);
      expect(!(wide && tall), "no texture is in both rules", w, h);
      if (tall) {
        expect(w >= 1 && w <= 64 && h > 64 && h <= 1024, "a tall one is at most 64 wide and 1024 high", w, h);
        expect(LutReadbackBytes(w, h) <= (1u << 18), "one fits a quarter of the 1 MB buffer", w, h);
      }
    }
  }
  expect(LutTallShape(32, 1024) == true, "Space Marine's 32x1024", 32, 1024);
  expect(LutTallShape(1024, 32) == false, "MUA2's strip stays with port 937", 1024, 32);
  expect(LutTallShape(32, 32) == false, "a small one stays with the old rules", 32, 32);
  expect(LutTallShape(0, 100) == false, "no width", 0, 100);
  std::printf("lut_shape_test: %s\n", bad ? "FAILED" : "OK");
  return bad ? 1 : 0;
}
