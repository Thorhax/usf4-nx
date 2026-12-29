// Port 1436: SwizzleMapping's table (renut_engine/gpu/render/swizzle_mapping_rule.h) against the form it replaces, for every
// swizzle, format class, exchange and X source.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/swizzle_mapping_rule_test.cpp -o t && ./t
#include "renut_engine/gpu/render/swizzle_mapping_rule.h"

#include <cstdio>

using namespace renut::gpu;

static uint32_t ViewSwizzle(uint32_t component) {
  switch (component) {
  case 0: return 3;  // R
  case 1: return 4;  // G
  case 2: return 5;  // B
  case 3: return 6;  // A
  case 4: return 1;  // ZERO
  default: return 2;  // ONE
  }
}
static uint32_t Old(uint32_t swizzle, bool single, bool two, bool swap_red_blue, uint32_t x_source, uint32_t c) {
  uint32_t source = (swizzle >> (c * 3)) & 7;
  if (single && source < 4)
    source = 0;
  else if (x_source && source == 0)
    source = x_source;
  else if (two && (source == 2 || source == 3))
    source = 1;
  else if (swap_red_blue && (source == 0 || source == 2))
    source ^= 2;
  return ViewSwizzle(source);
}

int main() {
  int bad = 0;
  for (uint32_t swizzle = 0; swizzle < 0x1000; ++swizzle)
    for (int kind = 0; kind < 3; ++kind)
      for (int swap = 0; swap < 2; ++swap)
        for (uint32_t x = 0; x < 8; ++x)
          for (uint32_t c = 0; c < 4; ++c)
            bad += Old(swizzle, kind == 1, kind == 2, swap, x, c) !=
                   SwizzleSourceOf(SwizzleSources(kind == 1, kind == 2, swap, x), swizzle, c);
  std::printf("swizzle_mapping_rule_test: %s\n", bad ? "FAILED" : "ok");
  return bad != 0;
}
