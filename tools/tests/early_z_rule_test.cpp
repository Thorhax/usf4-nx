// Port 1253: when a pixel shader that may discard has its depth tested before it, inside and outside an occlusion query
// (renut_engine/gpu/render/early_z_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/early_z_rule_test.cpp -o early_z_rule_test && ./early_z_rule_test
#include "renut_engine/gpu/render/early_z_rule.h"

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
  // a model of the pixels: the sample passes the depth test or not, the shader discards it or not. Testing first must leave the
  // same depth and colour, and inside a query the same count as testing after (the 360's).
  for (int i = 0; i < 32; ++i) {
    const bool writes = i & 1, query = i & 2, passes = i & 4, discards = i & 8, ps = i & 16;
    const uint32_t word = LateDepthTestDraw(true, query, ps) ? kLateDepthTestBit : 0u;
    const bool cannot_discard = !discards && writes;  // (the listed shaders: only asked where the draw writes depth)
    const bool early = ps && EarlyDepthTestAllowed(writes, cannot_discard, word);
    const bool dropped = ps && discards;
    const bool late_counted = passes && !dropped, late_depth = writes && passes && !dropped;
    const bool early_counted = passes, early_depth = writes && passes;  // the test and its writes come before the shader
    if (early) {
      expect(early_depth == late_depth, "the same depth written");
      expect(!query || early_counted == late_counted, "the same samples counted");
    }
    if (!query && !writes && ps)
      expect(early, "outside a query as before");
  }
  expect(LateDepthTestDraw(false, true, true) == false, "the key off");
  expect(LateDepthTestDraw(true, true, false) == false, "no pixel shader: no pipeline of its own");
  expect(EarlyDepthTestAllowed(true, true, kLateDepthTestBit), "a shader that cannot discard counts the same");
  // the key word's other users, and the fast path's word (the A/B's number from bit 16 up, port 751 at bit 30)
  expect(!(kLateDepthTestBit & (1u | 4u | 0x20u | 0xFFFFFF00u)), "a bit of its own in word 34");
  expect(!(kFastMiscLateDepthTest & (1u << 30 | 0x3FFFu << 16 | 0xFFFFu)), "a bit of its own in misc");
  std::printf(bad ? "early_z_rule_test: %d failed\n" : "early_z_rule_test: ok\n", bad);
  return bad != 0;
}
