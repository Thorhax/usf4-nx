// Port 1252: which texture Swap shows when its header is not the one the frame was resolved through
// (renut_engine/gpu/render/present_alias_rule.h; the textures are render/textures.cpp's).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/present_alias_rule_test.cpp -o present_alias_rule_test && ./present_alias_rule_test
#include "renut_engine/gpu/render/present_alias_rule.h"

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
  constexpr uint32_t kSwap = 0x4000C340, kResolved = 0x4000C380;
  const PresentLatest all{kResolved, true, false, true, true};
  expect(PresentTextureVa(true, kSwap, all) == kResolved, "another header over the same memory");
  expect(PresentTextureVa(false, kSwap, all) == kSwap, "the key off");
  expect(PresentTextureVa(true, kSwap, {}) == kSwap, "nothing resolved there");
  PresentLatest own = all;
  own.guest_va = kSwap;
  expect(PresentTextureVa(true, kSwap, own) == kSwap, "its own header");
  for (int i = 0; i < 4; ++i) {
    PresentLatest l = all;
    (i == 0 ? l.image : i == 1 ? l.depth : i == 2 ? l.same_data : l.registered) ^= true;
    expect(PresentTextureVa(true, kSwap, l) == kSwap, "one condition short");
  }
  // two headers over one front buffer, resolved in turn, each frame shown through either: always the last one written
  uint32_t latest = 0;
  for (uint32_t frame = 0; frame < 64; ++frame) {
    latest = frame & 1 ? kResolved : kSwap;
    PresentLatest l = all;
    l.guest_va = latest;
    const uint32_t shown = frame & 2 ? kSwap : kResolved;
    expect(PresentTextureVa(true, shown, l) == latest, "the last one written");
  }
  std::printf(bad ? "present_alias_rule_test: %d failed\n" : "present_alias_rule_test: ok\n", bad);
  return bad != 0;
}
