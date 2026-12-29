#!/usr/bin/env python3
"""Port 1620, second part: a kept surface (render/surfaces.cpp SurfaceMemo) asks for the tiles' extent itself, and SetTilingExtentLocked no
longer empties the memo. The renderer's own text of both, over surfaces, extents, trims and targets at random: a kept answer must be the
target the whole look-up would give (the key's target, when it covers the surface and the extent), and what a draw keeps of its targets
(g_surface_epoch) must stand only while each of them does.

    python tools/tests/tiling_extent_test.py [--mutants]"""
import sys

import handover_share_test as h

PRELUDE = r'''
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>
using u8 = uint8_t; using u32 = uint32_t;
namespace banjo::renut_gpu { static int g_ab_off_plain = 0; }
namespace d3d { struct SurfaceDesc { u32 SurfaceInfo, ColorInfo, pad, Size, Format; }; }
struct HostSurface { uint32_t width = 0, height = 0; };
static uint64_t g_lookup_epoch = 1, g_surface_epoch = 1; static uint32_t g_tiling_width, g_tiling_height, g_tiling_extent;
static void LookupsChangedLocked() { ++g_surface_epoch; ++g_lookup_epoch; }
static uint32_t TrimSurfaceSizeLocked(uint32_t size, bool rows) { return !rows && size == 1440 ? 1280 : size; }
'''
MAIN = r'''
int main() {
  uint64_t held = 0, whole = 0, grown = 0, drawn = 0;
  for (uint32_t seed = 1; seed <= 300; ++seed) {
    std::mt19937 r(seed);
    banjo::renut_gpu::g_ab_off_plain = seed % 10 == 0 ? 1123 : 0;
    const bool huge = seed % 7 == 0;
    static const uint32_t kW[] = {64, 320, 640, 1280, 1440}, kH[] = {32, 180, 360, 720, 800};
    const int n = 1 + r() % 12;
    std::vector<HostSurface> targets(n); std::vector<d3d::SurfaceDesc> desc(n); std::vector<SurfaceMemo> memo(n);
    for (int i = 0; i < n; ++i) { desc[i] = {r(), r(), 0, kW[r() % 5] | kH[r() % 5] << 16, r() % 60}; }
    std::vector<int> kept; uint64_t kept_epoch = 0;
    for (int step = 0; step < 3000; ++step) {
      if (r() % 6 == 0) {
        const uint32_t w = r() % 2 ? 0 : kW[r() % 5], t = w ? kH[r() % 5] : 0;
        SetTilingExtentLocked(huge && r() % 9 == 0 ? 0x8000 + r() % 4 * 0x800 : w, huge && r() % 9 == 0 ? 0x8001 : t);
        continue;
      }
      const auto look = [&](int i) {
        const uint32_t w = std::max(g_tiling_width, TrimSurfaceSizeLocked(desc[i].Size & 0xFFFF, false)), t = std::max(g_tiling_height, TrimSurfaceSizeLocked(desc[i].Size >> 16, true));
        const bool fits = targets[i].width >= w && targets[i].height >= t;
        if (memo[i].Holds(i + 1, HeaderWords::Of(&desc[i]))) { ++held; if (!fits) { std::printf("run %u, step %d: a kept target of %u x %u for %u x %u\n", seed, step, targets[i].width, targets[i].height, w, t); std::exit(1); } return; }
        ++whole;
        if (!fits) { ++grown; targets[i].width = std::max(targets[i].width, w); targets[i].height = std::max(targets[i].height, t); LookupsChangedLocked(); }
        memo[i] = {.words = HeaderWords::Of(&desc[i]), .epoch = g_lookup_epoch, .surface = &targets[i], .va = u32(i + 1), .size = SurfaceMemo::ExtentWord(targets[i].width, targets[i].height)};
      };
      if (kept_epoch == g_surface_epoch) {  // a draw behind another: its targets as they were
        ++drawn;
        for (int i : kept) if (targets[i].width < g_tiling_width || targets[i].height < g_tiling_height) { std::printf("run %u, step %d: a draw keeps a target smaller than the tiles\n", seed, step); return 1; }
      }
      if (r() % 3 == 0) { kept.clear(); for (int k = 1 + r() % 3; k; --k) kept.push_back(r() % n); for (int i : kept) look(i); for (int i : kept) look(i); kept_epoch = g_surface_epoch; }
    }
  }
  std::printf("%llu look-ups answered by the kept surface, %llu whole, %llu targets grown, %llu draws behind another\n", (unsigned long long)held, (unsigned long long)whole, (unsigned long long)grown, (unsigned long long)drawn);
  return held < 10 * whole || !grown || drawn < 1000;
}
'''
MUTANTS = [
    (' &&\n           (((size | 0x80008000u) - g_tiling_extent) & 0x80008000u) == 0x80008000u;', ';'),
    ('& 0x80008000u) == 0x80008000u;', '& 0x80008000u) != 0;'),
    ('    else if ((width | height) != 0)\n      ++g_surface_epoch;\n', ''),
    ('(width | height | g_tiling_width | g_tiling_height) > 0x7FFF || ', ''),
    ('  g_tiling_extent = SurfaceMemo::ExtentWord(width, height);\n', ''),
]


def code(source):
    words = source[source.index('struct HeaderWords {'):source.index('// banjo-nx (2026-10-19, render-thread proposal 8): 64,')]
    return PRELUDE + words + h.function(source, 'void SetTilingExtentLocked(uint32_t width, uint32_t height)') + MAIN


def main():
    source = h.read('surfaces.cpp')
    status, out = h.program(code(source), {})
    print(out.strip()[:2000])
    if status:
        sys.exit('tiling_extent_test: failed')
    if '--mutants' in sys.argv:
        for i, (a, b) in enumerate(MUTANTS):
            assert source.count(a) == 1, (i, source.count(a))
            status, out = h.program(code(source.replace(a, b)), {})
            print('mutant %d: %s' % (i, 'does not compile: ' + out[:300] if status == 2 else 'seen' if status else 'NOT SEEN'), flush=True)
    print('tiling_extent_test: ok')


if __name__ == '__main__':
    main()
