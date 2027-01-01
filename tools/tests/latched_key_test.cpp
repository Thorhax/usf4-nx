// Ports 1441 and 1447 (2026-12-27): app/src/renut_engine/gpu/latched_key.h (a switch latched at its first read, for keys that are
// usually on and usually off) and small_sort.h (against std::stable_sort).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/latched_key_test.cpp -o lk.exe && ./lk.exe
#include "renut_engine/gpu/latched_key.h"
#include "renut_engine/gpu/small_sort.h"

#include <algorithm>
#include <cstdio>
#include <functional>
#include <random>
#include <string>

namespace {
long g_checks = 0, g_bad = 0;
void Check(bool ok, const char *what) {
  ++g_checks;
  if (!ok) {
    ++g_bad;
    std::printf("  FAIL: %s\n", what);
  }
}
void LatchSwitches();
struct Switches {
  renut::gpu::LatchedKey<LatchSwitches, true> on_on, on_off;     // usually on: a key at true, one at false
  renut::gpu::LatchedKey<LatchSwitches, false> off_on, off_off;  // usually off: the same
  int threads = 0;
};
constinit Switches g_switches;
int g_latches = 0;
void LatchSwitches() {
  ++g_latches;
  g_switches.on_on = true;
  g_switches.on_off = false;
  g_switches.off_on = true;
  g_switches.off_off = false;
  g_switches.threads = 3;
}
}  // namespace

int main() {
  for (int first = 0; first < 4; ++first) {
    g_switches.on_on.v = g_switches.on_off.v = g_switches.off_on.v = g_switches.off_off.v = 0;
    g_latches = 0;
    Check(g_switches.on_off.MaybeOn() && g_switches.off_off.MaybeOn() && g_latches == 0, "not latched: maybe on, and nothing asked");
    const auto read = [&](int i) -> bool {
      return i == 0 ? bool(g_switches.on_on) : i == 1 ? bool(g_switches.on_off) : i == 2 ? bool(g_switches.off_on) : bool(g_switches.off_off);
    };
    for (int n = 0; n < 8; ++n) {
      const int i = (first + n) % 4;
      Check(read(i) == (i == 0 || i == 2), "a switch says its key");
      Check(g_latches == 1, "latched once, at the first read");
    }
    Check(g_switches.on_on.MaybeOn() && !g_switches.on_off.MaybeOn() && !g_switches.off_off.MaybeOn(), "latched: as the switch");
    const auto copy = g_switches.off_on;
    Check(copy.v == 2 && copy, "a copy is latched");
    g_switches.off_on = false;  // a menu's change
    Check(!g_switches.off_on && copy, "written again; the copy keeps its value");
    Check(sizeof(g_switches.on_on) == 1, "one byte");
  }
  {
    renut::gpu::LatchedKey<LatchSwitches, true> a;
    g_latches = 0;
    const renut::gpu::LatchedKey<LatchSwitches, true> b = g_switches.on_off;
    Check(b.v == 1 && g_latches == 0, "a copy of a latched switch asks nothing");
    a = b;
    Check(a.v == 1, "assigned");
  }
  std::mt19937 rng(1447);
  for (int round = 0; round < 400; ++round) {
    std::vector<std::pair<uint64_t, std::string>> list;
    for (size_t n = rng() % 70; n > 0; --n)
      list.emplace_back(rng() % 12, std::to_string(n));
    auto want = list;
    const auto more = [](const auto &a, const auto &b) { return a.first > b.first; };
    std::stable_sort(want.begin(), want.end(), more);
    auto whole = list;
    renut::gpu::SortShortList(list, more);
    Check(list == want, "in order, equal ones as they stood");
    std::sort(want.begin(), want.end(), std::greater<>());
    renut::gpu::SortShortList(whole, std::greater<>());
    Check(whole == want, "by the whole pair");
  }
  std::printf("latched_key_test: %ld checks, %ld bad\n", g_checks, g_bad);
  return g_bad != 0;
}
