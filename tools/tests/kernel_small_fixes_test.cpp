// Ports 1222 and 1223 (fh1-nx, 2026-12-26): what NetDll_select takes from a guest set, and a core's idle share.
//   clang++ -std=c++20 -O2 -static -I sdk/include -I sdk/src/kernel/xam tools/tests/kernel_small_fixes_test.cpp -o t && ./t
#include <cstdio>
#include <vector>

#include <rex/perf/core_idle.h>

#include "select_set.h"

using namespace rex::kernel::xam;

static int g_bad = 0;
static void Check(bool ok, const char* what) {
  std::printf("%s  %s\n", ok ? "ok  " : "FAIL", what);
  g_bad += !ok;
}

struct Set {
  int result = 0;
  std::vector<uint32_t> taken;
  uint32_t furthest = 0;
};
static Set Load(uint32_t count, const std::vector<uint32_t>& handles) {
  Set s;
  s.result = LoadSelectSet(
      count, [&](uint32_t i) { return handles.at(i); },
      [&](uint32_t i, uint32_t h) {
        if (h == 0xBAD) return false;
        s.furthest = i;
        s.taken.push_back(h);
        return true;
      });
  return s;
}

int main() {
  const std::vector<uint32_t> three{1, 2, 3};
  Check(Load(3, three).result == 3 && Load(3, three).taken == three, "three sockets");
  Check(Load(0, {}).result == 0, "an empty set");
  Check(Load(3, {1, kSelectNoSocket, 3}).result == 1, "INVALID_SOCKET ends the set, as before");
  Check(Load(3, {1, 0xBAD, 3}).result == -1, "no socket: an error, not a shorter set");
  std::vector<uint32_t> many(64);
  for (uint32_t i = 0; i < 64; ++i) many[i] = i + 1;
  Check(Load(64, many).result == 64, "a full set");
  // (at() throws past the guest's 64 handles)
  const Set over = Load(0xFFFFFFFFu, many);
  Check(over.result == 64 && over.furthest == 63, "a count above 64: neither array is left");
  Check(SelectOfNothing(0, 0, 0) && !SelectOfNothing(1, 0, 0) && !SelectOfNothing(0, 1, 0) && !SelectOfNothing(0, 0, 1),
        "port 2074: a select with no socket at all");

  rex::CoreIdle c;
  Check(c.Take(500, 1000) < 0.0, "the first reading gives no share");
  Check(c.Take(750, 2000) == 25.0, "a quarter idle");
  Check(c.Take(750, 2000) < 0.0, "the same reading again: none");
  Check(c.Take(750, 3000) == 0.0, "a full core");
  Check(c.Take(1755, 4000) == 100.0, "never above 100 %");
  Check(c.Take(100, 5000) < 0.0 && c.Take(600, 6000) == 50.0, "a counter that went back starts again");
  std::printf(g_bad ? "%d FAILED\n" : "PASS\n", g_bad);
  return g_bad != 0;
}
