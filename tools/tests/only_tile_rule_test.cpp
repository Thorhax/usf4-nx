// Port 1427 (host code round): render/only_tile_rule.h against the loop PredicatedTile went through.
//
// Build: clang++ -std=c++20 -O2 -I app/src tools/tests/only_tile_rule_test.cpp -o t && ./t
#include "renut_engine/gpu/render/only_tile_rule.h"

#include <cstdio>
#include <random>

static int32_t Loop(uint32_t mask, uint32_t count) {
  int32_t tile = -1;
  for (uint32_t i = 0; i < count && i < 16; ++i) {
    if (!(mask & (3u << (2 * i))))
      continue;
    if (tile >= 0)
      return -1;
    tile = int32_t(i);
  }
  return tile;
}

int main() {
  uint64_t cases = 0, wrong = 0, one = 0;
  const auto check = [&](uint32_t mask) {
    for (uint32_t count = 0; count <= 16; ++count, ++cases) {
      const int32_t a = renut::gpu::OnlyTile(mask, count), b = Loop(mask, count);
      one += b >= 0;
      wrong += a != b;
    }
  };
  for (uint32_t mask = 0; mask < 0x10000u; ++mask) {
    check(mask);
    check(mask << 16);
  }
  for (uint32_t i = 0; i < 32; ++i)
    for (uint32_t j = 0; j < 32; ++j)
      check(1u << i | 1u << j);
  std::mt19937 rng(1427);
  for (int i = 0; i < 200000; ++i)
    check(rng() & rng() & rng());
  check(~0u);
  std::printf("%llu cases, %llu with one tile, %llu wrong\n", (unsigned long long)cases, (unsigned long long)one,
              (unsigned long long)wrong);
  return wrong || !one ? 1 : 0;
}
