// Port 1439: the EDRAM spans of render/surfaces.cpp (renut_engine/gpu/render/edram_wipe_rule.h) against the forms they
// replace: the span of every pitch, sample count and format, and the tiles of one target inside a clear, tile by tile.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/edram_wipe_rule_test.cpp -o t && ./t
#include "renut_engine/gpu/render/edram_wipe_rule.h"

#include <cstdio>
#include <random>

using namespace renut::gpu;
using u32 = uint32_t;

static EdramSpan OldSpan(u32 info, u32 color_info, u32 height) {
  EdramSpan e;
  const u32 msaa = (info >> 16) & 3;
  e.samples_x = msaa >= 2 ? 2 : 1;
  e.samples_y = msaa >= 1 ? 2 : 1;
  const u32 format = (color_info >> 16) & 0xF;
  e.tile_samples_x = (format == 5 || format == 7 || format == 15) ? 40 : 80;
  e.base = color_info & 0xFFF;
  e.columns = ((info & 0x3FFF) * e.samples_x + e.tile_samples_x - 1) / e.tile_samples_x;
  e.rows = (height * e.samples_y + 15) / 16;
  return e;
}
static bool OldInside(const EdramSpan &c, const EdramSpan &t, u32 c0, u32 c1, u32 r0, u32 r1) {
  const auto filled = [&](u32 tile) {
    const u32 offset = (tile - c.base) & 2047u;
    const u32 row = offset / c.columns, column = offset % c.columns;
    return row >= r0 && row < r1 && column >= c0 && column < c1;
  };
  bool all = true;
  for (u32 i = 0; i < t.count() && all; ++i)
    all = filled((t.base + i) & 2047u);
  return all;
}

int main() {
  int bad = 0;
  std::mt19937 rng(1439);
  for (u32 pitch = 0; pitch < 0x4000; ++pitch)
    for (u32 msaa = 0; msaa < 4; ++msaa)
      for (u32 format = 0; format < 16; ++format) {
        const u32 info = pitch | msaa << 16 | (rng() & 0xFFF0C000u & ~0x30000u), color = format << 16 | (rng() & 0xFFF00FFFu);
        const u32 height = rng() % 8193;
        const EdramSpan a = OldSpan(info, color, height), b = EdramSpanFor(info, color, height);
        bad += a.base != b.base || a.columns != b.columns || a.rows != b.rows || a.samples_x != b.samples_x ||
               a.samples_y != b.samples_y || a.tile_samples_x != b.tile_samples_x;
      }
  size_t yes = 0;
  for (int i = 0; i < 3000000; ++i) {
    EdramSpan c, t;
    c.columns = 1 + rng() % (i % 4 ? 40 : 220);
    c.rows = 1 + rng() % (i % 5 ? 90 : 600);
    c.base = i % 3 ? rng() % 64 : rng() % 4096;
    t.columns = rng() % (i % 7 ? 24 : 60);
    t.rows = rng() % (i % 7 ? 16 : 80);
    t.base = i % 3 ? c.base + rng() % (c.count() + 1) : rng() % 4096;
    const bool whole = i % 2;
    const u32 c0 = whole ? 0 : rng() % c.columns, c1 = whole ? c.columns : c0 + 1 + rng() % (c.columns - c0);
    const u32 r0 = i % 8 ? 0 : rng() % c.rows, r1 = r0 + 1 + rng() % (c.rows - r0);
    const bool a = OldInside(c, t, c0, c1, r0, r1);
    yes += a;
    bad += a != EdramTilesInside(c, t, c0, c1, r0, r1);
  }
  bad += yes < 100000;  // (both answers are met often)
  std::printf("edram_wipe_rule_test: %s (%zu inside)\n", bad ? "FAILED" : "ok", yes);
  return bad != 0;
}
