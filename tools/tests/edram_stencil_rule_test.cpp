// Port 550 (fnxf_xiii-2): app/src/renut_engine/gpu/render/edram_stencil_rule.h, a depth target's stencil from the colour
// drawn over its EDRAM.
//  - DrawWritesStencil: the test on, a non-KEEP front op (or back op with back faces on), a write mask; else not.
//  - StencilFromColourWanted: a depth target, the test on, no colour target.
//  - StencilFromColourDue: the colour written after the stencil; never with no colour write (order 0).
//  - StencilFromColourFits: every shape condition, each one alone failing it.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/edram_stencil_rule_test.cpp -o esr && ./esr (exit 0: all pass)
#include "renut_engine/gpu/render/edram_stencil_rule.h"

#include <cstdio>

using namespace renut::gpu;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

}  // namespace

int main() {
  constexpr uint32_t kTest = 1u, kBack = 0x80u;
  constexpr uint32_t kFrontReplace = 2u << 14;  // ZPASS: REPLACE
  constexpr uint32_t kBackReplace = 2u << 26;
  constexpr uint32_t kWriteMask = 0xFFu << 16;
  Check(DrawWritesStencil(kTest | kFrontReplace, kWriteMask), "test on, a front op, a write mask: writes");
  Check(!DrawWritesStencil(kFrontReplace, kWriteMask), "test off: not");
  Check(!DrawWritesStencil(kTest, kWriteMask), "every op KEEP: not");
  Check(!DrawWritesStencil(kTest | kFrontReplace, 0x0000FFFFu), "no write mask: not");
  Check(DrawWritesStencil(kTest | kBack | kBackReplace, kWriteMask), "a back op with back faces on: writes");
  Check(!DrawWritesStencil(kTest | kBackReplace, kWriteMask), "a back op with back faces off: not");

  Check(StencilFromColourWanted(true, kTest, 0), "a depth target, the test on, no colour: wanted");
  Check(!StencilFromColourWanted(true, kTest, 1), "a colour target too: not");
  Check(!StencilFromColourWanted(true, 0, 0), "the test off: not");
  Check(!StencilFromColourWanted(false, kTest, 0), "no depth target: not");

  Check(StencilFromColourDue(5, 3), "colour written after the stencil: due");
  Check(!StencilFromColourDue(3, 5), "stencil written after the colour: not");
  Check(!StencilFromColourDue(4, 4), "the same order: not");
  Check(!StencilFromColourDue(0, 0), "no colour write: not");

  const StencilFromColourShapes all{true, true, true, true, true, true, true};
  Check(StencilFromColourFits(all), "every condition: fits");
  bool each = true;
  for (int i = 0; i < 7; ++i) {
    StencilFromColourShapes s = all;
    bool *fields[] = {&s.other_target, &s.same_width, &s.same_scale, &s.same_host_size, &s.colour_single_sample,
                      &s.colour_rgba8, &s.depth_with_stencil};
    *fields[i] = false;
    each = each && !StencilFromColourFits(s);
  }
  Check(each, "any one condition missing: does not fit");
  if (failures) {
    std::printf("edram_stencil_rule: %d failed\n", failures);
    return 1;
  }
  std::printf("edram_stencil_rule: all pass\n");
  return 0;
}
