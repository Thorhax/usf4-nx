// Port 1308 (PES18-NX, 2026-12-27): app/thirdparty/plume/plume_row_alias_rule.h against the Tegra's block-linear layout: where
// the rule allows an alias, every texel of it has the address the image has it at, and the alias ends inside the image.
//   clang++ -std=c++20 -I app/thirdparty/plume tools/tests/row_alias_rule_test.cpp -o t && ./t
#include <cstdio>
#include <random>

#include "plume_row_alias_rule.h"

// GOBs of 64 bytes by 8 rows; a tile is one GOB wide and 'tile' GOBs high: 16, halved while the image fits in half of it.
static uint32_t TileGobs(uint32_t height) {
  const uint32_t gobs = (height + 7) / 8;
  uint32_t tile = 16;
  while (tile > 1 && gobs <= tile / 2) tile /= 2;
  return tile;
}
static uint64_t Address(uint32_t x_bytes, uint32_t y, uint32_t width_bytes, uint32_t height) {
  const uint64_t tile = TileGobs(height), across = (width_bytes + 63) / 64;
  const uint64_t tx = x_bytes / 64, ty = y / 8 / tile, gob = (y / 8) % tile;
  const uint32_t x = x_bytes % 64, in_y = y % 8;
  const uint32_t in = (x / 32) * 256 + (in_y / 4) * 0 + ((in_y / 2) % 4) * 64 + ((x % 32) / 16) * 32 + (in_y % 2) * 16 + x % 16;
  return ((ty * across + tx) * tile + gob) * 512 + in;
}
static uint64_t Size(uint32_t width_bytes, uint32_t height) {
  const uint64_t tile = TileGobs(height);
  return uint64_t((width_bytes + 63) / 64) * (((height + 7) / 8 + tile - 1) / tile) * tile * 512;
}

int main() {
  int failed = 0, any = 0, same = 0;
  std::mt19937 rng(1308);
  for (int i = 0; i < 200000; ++i) {
    const uint32_t rows = 1 + rng() % 1500, height = 1 + rng() % 1500, width = 4 * (1 + rng() % 2048);
    const bool fits = plume::RowAliasFits(rows, height, true);
    if (plume::RowAliasFits(rows, height, false)) {
      ++same;
      failed += !fits;  // the first rule's cases are among them
    }
    if (!fits) continue;
    ++any;
    failed += Size(width, rows) > Size(width, height);
    for (int k = 0; k < 8; ++k) {
      const uint32_t x = rng() % width, y = k ? rng() % rows : rows - 1;
      failed += Address(x, y, width, rows) != Address(x, y, width, height);
    }
  }
  failed += !plume::RowAliasFits(1080, 1248, true) || plume::RowAliasFits(1080, 1248, false);
  failed += !plume::RowAliasFits(1080, 1104, false) || plume::RowAliasFits(128, 1080, true) || plume::RowAliasFits(1080, 1080, true);
  failed += any < 20000 || same < 1000;
  std::printf(failed ? "%d FAILED\n" : "all checks passed (%d aliases, %d of the first rule's)\n", failed ? failed : any, same);
  return failed != 0;
}
