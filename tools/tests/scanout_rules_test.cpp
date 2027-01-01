// Ports 1064 and 1065: the scan-out's ramp and shape (backend/scanout_rules.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/scanout_rules_test.cpp -o t && ./t
#include "renut_engine/gpu/backend/scanout_rules.h"

#include <cstdio>

using namespace renut::gpu;

int main() {
  int bad = 0;
  const auto expect = [&](bool ok, const char *what) {
    if (!ok) {
      std::printf("FAIL: %s\n", what);
      ++bad;
    }
  };
  for (int step = -5; step <= 3; ++step) {
    expect(ScanOutRampFor(true, 7, step) == ScanOutRamp::Game, "the game's ramp, as before, at every step");
    const ScanOutRamp none = step ? ScanOutRamp::Straight : ScanOutRamp::None;
    expect(ScanOutRampFor(false, 0, step) == none && ScanOutRampFor(false, 7, step) == none, "the key off: straight, none at 0");
    expect(ScanOutRampFor(true, 0, step) == none, "a game that loaded no ramp: the same");
    uint16_t last = 0;
    for (uint32_t i = 0; i < 1024; ++i) {
      const uint16_t e = BrightnessEntry(uint16_t(i), step);
      expect(e <= 1023 && e >= last, "a ramp that never goes down");
      expect(step != 0 || e == i, "step 0 is the entry itself");
      expect(step <= 0 || e >= i, "up is brighter");
      expect(step >= 0 || e <= i, "down is darker");
      last = e;
    }
    expect(BrightnessEntry(0, step) == 0 && BrightnessEntry(1023, step) == 1023 && BrightnessEntry(2000, step) == 1023,
           "black and white stay, an entry past the end is white");
  }
  // a straight ramp at step 0 would be the 8-bit value itself (present_ps.hlsl's index, the texel's level): why 'none' is exact
  for (uint32_t n = 0; n < 256; ++n) {
    const uint32_t v = (n * 2046u + 255u) / 510u;
    expect((v * 510u + 1023u) / 2046u == n, "a straight ramp gives every 8-bit value back");
  }
  expect((kStraightRampVersion & 0xFF000000u) == 0 && kStraightRampVersion > 0x7FFFFFu, "clear of the step's bits");

  expect(!FrameShownWide(false, false, 1024, 720, 1280, 720), "the key off: by the frame's size");
  expect(FrameShownWide(true, false, 1024, 720, 1280, 720) && FrameShownWide(true, false, 1024, 720, 1920, 1080), "wide");
  expect(!FrameShownWide(true, true, 1024, 720, 1280, 720), "not a diagnostic view");
  expect(!FrameShownWide(true, false, 1024, 720, 1024, 720), "not a capture of the frame's own size");
  expect(!FrameShownWide(true, false, 0, 0, 1280, 720), "no frame");
  for (uint32_t h = 360; h <= 1080; h += 9)
    expect(FrameSizeIsWide(h * 16 / 9, h), "every scale of 1280x720");
  expect(!FrameSizeIsWide(1024, 720) && !FrameSizeIsWide(960, 720) && !FrameSizeIsWide(1152, 720) && !FrameSizeIsWide(640, 480) &&
             !FrameSizeIsWide(1280, 800), "the others");
  std::printf(bad ? "FAILED: %d\n" : "ALL OK\n", bad);
  return bad != 0;
}
