// Port 1320 (PES18-NX, 2026-12-27): app/src/renut_engine/gpu/render/resolve_alias_rule.h: the written area against a map of texels,
// which resolves are copied back, and the texels of a scaled host image as the guest's words.
//   clang++ -std=c++20 -I app/src/renut_engine/gpu/render tools/tests/resolve_alias_rule_test.cpp -o t && ./t
#include <cstdio>
#include <random>
#include <vector>

#include "resolve_alias_rule.h"

using namespace renut::gpu;
static int g_failed = 0;
#define CHECK(x) ((x) ? void() : (void)(std::printf("line %d: %s\n", __LINE__, #x), ++g_failed))

static_assert(AliasSizeTaken(512, 512) && AliasSizeTaken(128, 2048) && !AliasSizeTaken(1024, 512) && !AliasSizeTaken(0, 4));
static_assert(!AliasSizeTaken(0x10000, 0x10000));
static_assert(AliasHostTexel(0, 256, 256) == 0 && AliasHostTexel(255, 256, 256) == 255);  // 1x: the same texel
static_assert(AliasHostTexel(0, 256, 384) == 0 && AliasHostTexel(1, 256, 384) == 2 && AliasHostTexel(255, 256, 384) == 383);

// Port 1322: released only when a resolve at least as large went to the same address since, or the memory has its content.
static_assert(ResolveReplaced(100, 100, false) && ResolveReplaced(100, 400, false) && !ResolveReplaced(100, 99, false));
static_assert(!ResolveReplaced(100, 0, false) && !ResolveReplaced(0, 0, false) && ResolveReplaced(100, 0, true));

int main() {
  // The area: never said to be whole while a texel of its box is not written; whole for strips and for one resolve over all.
  std::mt19937 rng(1);
  int whole = 0;
  for (int run = 0; run < 20000; ++run) {
    ResolvedArea area;
    bool map[8][8] = {};
    for (int n = 1 + int(rng() % 4); n; --n) {
      const uint32_t x1 = rng() % 8, y1 = rng() % 8, x2 = x1 + rng() % (9 - x1), y2 = y1 + rng() % (9 - y1);
      area.Add(x1, y1, x2, y2);
      for (uint32_t y = y1; y < y2; ++y)
        for (uint32_t x = x1; x < x2; ++x)
          map[y][x] = true;
      bool all = true, outside = false;
      for (uint32_t y = 0; y < 8; ++y)
        for (uint32_t x = 0; x < 8; ++x) {
          const bool in = x >= area.x1 && x < area.x2 && y >= area.y1 && y < area.y2;
          all &= !in || map[y][x];
          outside |= !in && map[y][x];
        }
      CHECK(!outside);
      CHECK(area.gaps || all);
      whole += !area.Empty() && !area.gaps;
    }
  }
  CHECK(whole > 10000);
  ResolvedArea strips;
  for (uint32_t x = 0; x < 256; x += 64)
    strips.Add(x, 0, x + 64, 256);
  CHECK(!strips.gaps && strips.Holds(0, 0, 256, 256));
  ResolvedArea parts;
  parts.Add(0, 0, 8, 8), parts.Add(32, 32, 40, 40);
  CHECK(parts.gaps);
  parts.Add(0, 0, 64, 64);
  CHECK(!parts.gaps && parts.x2 == 64);

  // A 512x512 destination: taken while it is made now and then, left on the host once it is made every frame, taken again after
  // a rest; a 256x256 one always.
  AliasFollow large, small;
  int taken = 0;
  for (uint64_t f = 100; f < 160; ++f)
    taken += large.Takes(f, 512 * 512 * 4), CHECK(small.Takes(f, 256 * 256 * 4));
  CHECK(taken == 7);
  CHECK(!large.Takes(270, 512 * 512 * 4));
  CHECK(large.Takes(400, 512 * 512 * 4));
  AliasFollow alternate;
  taken = 0;
  for (uint64_t f = 0; f < 600; f += 2)
    taken += alternate.Takes(f, 512 * 512 * 4);
  CHECK(taken == 24);
  AliasFollow seldom;
  taken = 0;
  for (uint64_t f = 0; f < 6000; f += 10)
    taken += seldom.Takes(f, 512 * 512 * 4);
  CHECK(taken == 600);

  // The words: a texel's bytes R G B A in each byte order, from each host format.
  const uint8_t rgba[4] = {0x11, 0x22, 0x33, 0x44}, bgra[4] = {0x33, 0x22, 0x11, 0x44};
  CHECK(AliasGuestWord(rgba, false, false, 0) == 0x44332211u);
  CHECK(AliasGuestWord(rgba, false, false, 1) == 0x33441122u);
  CHECK(AliasGuestWord(rgba, false, false, 2) == 0x11223344u);
  CHECK(AliasGuestWord(rgba, false, false, 3) == 0x22114433u);
  CHECK(AliasGuestWord(bgra, false, true, 2) == 0x11223344u);
  for (uint32_t v = 0; v < 256; ++v) {  // a block's byte kept through a 16-bit target
    const uint16_t wide[4] = {uint16_t(v * 257), 0, 65535, uint16_t((255 - v) * 257)};
    CHECK(AliasGuestWord(reinterpret_cast<const uint8_t *>(wide), true, false, 0) == (v | 0xFF0000u | (255 - v) << 24));
  }
  if (g_failed)
    return std::printf("%d FAILED\n", g_failed), 1;
  std::puts("all checks passed");
}
