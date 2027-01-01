// Ports 1070-1071: which target's size bounds a depth-only clear and a draw without colour writes.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/target_size_rule_test.cpp -o target_size_rule_test && ./target_size_rule_test
#include "renut_engine/gpu/render/target_size_rule.h"

#include <algorithm>
#include <cstdio>

using namespace renut::gpu;

static int g_bad = 0;
static void Expect(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++g_bad;
  }
}

int main() {
  // the finding: a 1024x1024 shadow map under a 1280x720 scene target
  Expect(ClearTakesDepthSize(true, 0x30, 1, true, 1280, 720, 1024, 1024), "depth and stencil clear of the shadow map");
  Expect(ClearTakesDepthSize(true, 0x10, 1, true, 1280, 720, 1024, 1024), "depth clear of the shadow map");
  Expect(ClearTakesDepthSize(true, 0x20, 1, true, 640, 720, 1280, 720), "wider with the height equal (the peer left it out)");
  Expect(!ClearTakesDepthSize(false, 0x30, 1, true, 1280, 720, 1024, 1024), "key off");
  Expect(!ClearTakesDepthSize(true, 0x31, 1, true, 1280, 720, 1024, 1024), "a clear of colour too");
  Expect(!ClearTakesDepthSize(true, 0x0, 1, true, 1280, 720, 1024, 1024), "a clear of nothing");
  Expect(!ClearTakesDepthSize(true, 0x30, 0, true, 1024, 1024, 1024, 1024), "no colour target");
  Expect(!ClearTakesDepthSize(true, 0x30, 1, false, 1280, 720, 0, 0), "no depth target");
  Expect(!ClearTakesDepthSize(true, 0x30, 1, true, 1280, 720, 1280, 720), "the same size");
  Expect(!ClearTakesDepthSize(true, 0x30, 1, true, 1440, 800, 1280, 720), "a smaller depth target (port 465's case)");

  // A clear's pixels, for every small pair of sizes and viewports: with the rule, all of the depth target's pixels inside the
  // viewport; without it, those inside the colour target too. Where the rule does not act the two are the same.
  for (uint32_t cw = 1; cw <= 5; ++cw)
    for (uint32_t ch = 1; ch <= 5; ++ch)
      for (uint32_t dw = 1; dw <= 5; ++dw)
        for (uint32_t dh = 1; dh <= 5; ++dh)
          for (uint32_t vw = 1; vw <= 6; ++vw)
            for (uint32_t vh = 1; vh <= 6; ++vh) {
              const bool own = ClearTakesDepthSize(true, 0x30, 1, true, cw, ch, dw, dh);
              const uint32_t w = std::min({vw, dw, own ? dw : cw}), h = std::min({vh, dh, own ? dh : ch});
              Expect(w == std::min(vw, dw) && h == std::min(vh, dh), "every depth pixel inside the viewport is cleared");
            }

  Expect(ColoursUnwritten(0x0000, 1) && ColoursUnwritten(0xFFF0, 1) && ColoursUnwritten(0x0F00, 2), "masks off");
  Expect(!ColoursUnwritten(0x0001, 1) && !ColoursUnwritten(0x00F0, 2) && !ColoursUnwritten(0x8000, 4), "masks on");
  Expect(ColoursUnwritten(0xFFFF, 0), "no colour target");

  Expect(DepthLargerThanColour(1280, 720, 1280, 1024), "taller");
  Expect(DepthLargerThanColour(640, 720, 1280, 720), "wider");
  Expect(!DepthLargerThanColour(1280, 720, 1280, 720), "equal");
  Expect(!DepthLargerThanColour(1280, 720, 1024, 1024), "narrower: the colour target stays");
  Expect(ScissorPastColour(1024, 1024, 1280, 720) && ScissorPastColour(1281, 10, 1280, 720), "past the colour target");
  Expect(!ScissorPastColour(1280, 720, 1280, 720) && !ScissorPastColour(0, 0, 1280, 720), "inside it");

  std::printf(g_bad ? "target_size_rule_test: %d failed\n" : "target_size_rule_test: ALL OK\n", g_bad);
  return g_bad != 0;
}
