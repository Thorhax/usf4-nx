// Port 1145: render/seed_piece_rule.h, the pieces of a pending export's window fetch_copy_cs may copy, against the copy done byte by
// byte: a piece the rule takes gives the same bytes whatever order the threads run in, and stays inside both buffers.
//   clang++ -std=c++20 -I app/src tools/tests/seed_piece_rule_test.cpp -o t && ./t
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

#include "renut_engine/gpu/render/seed_piece_rule.h"

using namespace renut::gpu::seed_piece;

int main() {
  int bad = 0, taken = 0;
  const auto check = [&](bool ok, const char *what) {
    if (!ok && bad++ < 10)
      std::printf("FAILED: %s\n", what);
  };
  check(Groups(4) == 1 && Groups(256) == 1 && Groups(260) == 2, "groups");
  check(!Copyable(0, 64, 0, 64, 0, false) && !Copyable(2, 64, 0, 64, 8, false) && !Copyable(0, 64, 6, 64, 8, false) &&
            !Copyable(0, 64, 0, 64, 6, false),
        "whole words only");
  check(!Copyable(60, 64, 0, 64, 8, false) && !Copyable(0, 64, 60, 64, 8, false) && !Copyable(~7ull, 64, 0, 64, 8, false),
        "outside a buffer");
  constexpr uint64_t kMost = uint64_t(kMostGroups) * kWordsPerGroup * 4;
  check(Copyable(0, 1ull << 33, 0, 1ull << 33, uint32_t(kMost), false) &&
            !Copyable(0, 1ull << 33, 0, 1ull << 33, uint32_t(kMost + 4), false) && Groups(uint32_t(kMost)) == kMostGroups,
        "one dispatch's reach");
  check(!Copyable((1ull << 32) - 4, 1ull << 33, 0, 1ull << 33, 8, false), "offsets of 32 bits");
  std::mt19937 rng(3);
  for (int run = 0; run < 200000; ++run) {
    const bool same = rng() & 1;
    std::vector<uint8_t> dest(96), other(96);
    for (auto &b : dest)
      b = uint8_t(rng());
    for (auto &b : other)
      b = uint8_t(rng());
    const uint32_t source = rng() % 100, at = rng() % 100, bytes = rng() % 60;
    if (!Copyable(source, 96, at, 96, bytes, same))
      continue;
    ++taken;
    std::vector<uint8_t> want = dest;
    std::memcpy(want.data() + at, (same ? dest : other).data() + source, bytes);
    std::vector<uint32_t> order(bytes / 4);
    for (uint32_t i = 0; i < order.size(); ++i)
      order[i] = i;
    for (size_t i = order.size(); i > 1; --i)
      std::swap(order[i - 1], order[rng() % i]);
    for (const uint32_t w : order)
      std::memcpy(dest.data() + at + w * 4, (same ? dest : other).data() + source + w * 4, 4);
    check(dest == want, "a taken piece is copied whole");
  }
  check(taken > 1000, "pieces taken");
  std::printf("seed_piece_rule_test: %s (%d pieces)\n", bad ? "FAILED" : "ok", taken);
  return bad != 0;
}
