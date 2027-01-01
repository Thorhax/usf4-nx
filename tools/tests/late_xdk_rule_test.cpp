// Port 1273: app/src/renut_engine/gpu/d3d/late_xdk_rule.h, which words D3DResource_Destroy frees for the late XDK's types.
// Build: clang++ -std=c++20 -O2 -I app/src tools/tests/late_xdk_rule_test.cpp -o lxr && ./lxr
#include "renut_engine/gpu/d3d/late_xdk_rule.h"

#include <cstdio>

using renut::gpu::d3d::late::DestroyWordsOf;

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  for (uint32_t type = 0; type < 16; ++type) {
    const auto off = DestroyWordsOf(type, false), on = DestroyWordsOf(type, true);
    check(!off.physical && !off.header, "the base's constant: nothing more is freed");
    check(on.physical % 4 == 0 && on.header % 4 == 0 && (type >= 10 && type <= 12) == (on.physical != 0), "types 10 to 12 only");
  }
  check(DestroyWordsOf(10, true).physical == 108 && DestroyWordsOf(10, true).header == 132, "10");
  check(DestroyWordsOf(11, true).physical == 44 && !DestroyWordsOf(11, true).header, "11");
  check(DestroyWordsOf(12, true).physical == 40 && !DestroyWordsOf(12, true).header, "12");
  if (failures) return 1;
  std::printf("late_xdk_rule_test: ok\n");
  return 0;
}
