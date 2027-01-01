// Port 1889 (2026-12-28): which lines of a pass's code are asked for, and when (gpu/backend/cold_start_rule.h PassCode). Random blocks: the lines
// asked for are the block's, each once; a block a build does not have, one too far from the first or too long is not asked for; none twice within
// 0.2 ms of the counter, also where its 32 bits begin anew; and nothing with the key off.
//   clang++ -std=c++20 -O1 -I sdk/include -I app/src (see the includes)
#include <cstdio>
#include <cstdlib>
#include <random>
#include <set>

#include "../../app/src/renut_engine/gpu/backend/cold_start_rule.h"

using namespace renut::gpu::cold_start;

static int g_bad = 0;
static void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("WRONG: %s\n", what);
    if (++g_bad > 20)
      std::exit(1);
  }
}

int main() {
  std::mt19937_64 rng(1889);
  uint64_t asked = 0, refused = 0;
  for (int round = 0; round < 200000; ++round) {
    const uintptr_t base = 0x8000000 + (rng() % 100000) * 64;
    const uintptr_t begin = base + (rng() % 40000) * 64, bytes = 64 * (1 + rng() % 500) - (rng() % 3 ? 0 : rng() % 64);
    const uint32_t at = PassCode::Place(base, {begin, begin + bytes});
    Check(at != 0, "a block is placed");
    static PassCode code;
    code.lines = code.times = 0;
    std::set<uintptr_t> lines;
    uint32_t n = 0;
    code.AskFor(base, at, [&](uintptr_t line) { lines.insert(line), ++n; });
    Check(n == lines.size() && n == (bytes + 63) / 64 && *lines.begin() == begin && *lines.rbegin() + 64 >= begin + bytes && *lines.rbegin() < begin + bytes,
          "its lines, each once");
    Check(code.times == 1 && code.lines == n, "counted");
    // When: against a clock of 64 bits.
    PassCode due;
    const uint32_t pass = uint32_t(rng() % uint32_t(Pass::kCount));
    uint64_t now = rng() % 4 ? rng() % (1ull << 40) : (1ull << 32) - 5000 + rng() % 10000, last = 0;
    bool ever = false;
    due.of[pass].at = at;
    for (int k = 0; k < 12; ++k) {
      now += rng() % 3 ? rng() % 6000 : rng() % 100000;
      const uint32_t got = due.Due(Pass(pass), uint32_t(now));
      const bool want = !ever ? uint32_t(now) >= PassCode::kFresh : now - last >= PassCode::kFresh;
      Check(got == (want ? at : 0), "asked for when it has been long enough, and only then");
      if (got)
        ever = true, last = now, ++asked;
      else
        ++refused;
      if (!ever)
        break;  // (the counter's first 0.2 ms)
      for (uint32_t other = 0; other < uint32_t(Pass::kCount); ++other)
        Check(other == pass || !due.Due(Pass(other), uint32_t(now)), "one that is off is not");
    }
    due.of[pass].at = 0;
    Check(!due.Due(Pass(pass), uint32_t(now + 1000000)), "nothing with the key off");
  }
  Check(!PassCode::Place(0x1000, {0, 0}) && !PassCode::Place(0x1000, {0x2000, 0x2000}) && !PassCode::Place(0x1000, {0x2000, 0x1fc0}), "a build without the block");
  Check(!PassCode::Place(0x2000, {0x1000, 0x1100}), "one before the first");
  Check(!PassCode::Place(0x1000, {0x1000, 0x1000 + 64 * 4096}) && PassCode::Place(0x1000, {0x1000, 0x1000 + 64 * 4095}), "one too long");
  Check(!PassCode::Place(0x1000, {0x1000 + (uintptr_t(64) << 20), 0x2000 + (uintptr_t(64) << 20)}) &&
            PassCode::Place(0x1000, {0x1000 + (uintptr_t(64) << 20) - 64, 0x1000 + (uintptr_t(64) << 20)}),
        "one too far");
  std::printf("pass_code_test: %llu asked for, %llu not yet\n", (unsigned long long)asked, (unsigned long long)refused);
  Check(asked > 100000 && refused > 100000, "both were met");
  std::printf(g_bad ? "%d WRONG\n" : "ALL OK\n", g_bad);
  return g_bad != 0;
}
