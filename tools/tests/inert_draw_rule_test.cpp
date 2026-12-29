// Port 1304 (PES18-NX, 2026-12-27): app/src/renut_engine/gpu/render/inert_draw_rule.h against the Xenos stencil and depth unit,
// done value by value: a state the rule calls "writes nothing" changes neither depth nor stencil for any pixel.
//   clang++ -std=c++20 -I app/src/renut_engine/gpu/render tools/tests/inert_draw_rule_test.cpp -o t && ./t
#include <cstdio>
#include <random>

#include "inert_draw_rule.h"

static bool Compare(uint32_t func, uint32_t a, uint32_t b) {
  return ((func & 1) && a < b) || ((func & 2) && a == b) || ((func & 4) && a > b);
}
static uint32_t Operate(uint32_t op, uint32_t v, uint32_t ref) {
  switch (op) {
    case 0: return v;
    case 1: return 0;
    case 2: return ref;
    case 3: return v < 255 ? v + 1 : v;
    case 4: return v ? v - 1 : v;
    case 5: return ~v & 0xFF;
    case 6: return (v + 1) & 0xFF;
    default: return (v - 1) & 0xFF;
  }
}
// Whether one pixel's depth or stencil changes under the state.
static bool Changes(uint32_t dc, bool back, uint32_t depth, uint32_t z, uint32_t stencil, uint32_t ref) {
  const bool own = back && (dc & 0x80);
  const uint32_t func = own ? (dc >> 20) & 7 : (dc >> 8) & 7;
  const uint32_t ops = own ? (dc >> 23) & 0x1FF : (dc >> 11) & 0x1FF;
  const bool z_pass = !(dc & 2) || Compare((dc >> 4) & 7, z, depth);
  if (dc & 1) {
    const bool pass = Compare(func, ref, stencil);
    const uint32_t op = !pass ? ops & 7 : z_pass ? (ops >> 3) & 7 : (ops >> 6) & 7;
    if (Operate(op, stencil, ref) != stencil) return true;
    if (!pass) return false;
  }
  return z_pass && (dc & 2) && (dc & 4) && z != depth;
}

int main() {
  using namespace renut::gpu;
  int failed = 0;
  std::mt19937 rng(1304);
  uint64_t inert = 0;
  for (int i = 0; i < 2000000; ++i) {
    uint32_t dc = rng();
    if (i & 1) dc &= ~0x000FF800u;  // the front operations KEEP
    if (i & 2) dc &= ~0xFF800000u;  // the back ones
    if (i & 4) dc &= ~4u;
    if (!StateWritesNothing(dc, 0, true, false)) continue;
    ++inert;
    for (int k = 0; k < 24; ++k) {
      if (Changes(dc, k & 1, rng() & 3, rng() & 3, rng() & (k & 2 ? 3 : 255), rng() & (k & 2 ? 3 : 255))) {
        ++failed;
        std::printf("dc %08X writes\n", dc);
        break;
      }
    }
    if (failed > 5) break;
  }
  const auto check = [&](bool ok, const char *what) { if (!ok) { ++failed; std::printf("FAILED: %s\n", what); } };
  check(inert > 200000, "enough states");
  check(StateWritesNothing(0x00700211, 0xFFFF, false, true), "PES 2018's draw");
  check(!StateWritesNothing(0x00700211, 0xFFFF, false, false), "the key off");
  check(!StateWritesNothing(0x00700211, 0xF, true, true), "a pixel shader and a colour mask");
  check(StateWritesNothing(0x00700211, 0, true, true), "a back function is no operation");
  check(!StateWritesNothing(0x20000081, 0, true, true), "the back faces' depth-fail operation");
  check(!StateWritesNothing(0x6, 0, false, true), "a depth write");
  std::printf(failed ? "%d FAILED\n" : "all checks passed\n", failed);
  return failed != 0;
}
