#!/usr/bin/env python3
"""Port 1622, second part: the order of the EDRAM writes (render/draw.cpp EsNoteColour, renut_edram_stencil) keeps its entry of a base in the
target that writes there. The renderer's own text of it over draws and clears of many targets, against the plain form it replaced (an
array by the base): the same target and the same order at every base, after every step.

    python tools/tests/edram_order_test.py [--mutants]"""
import re
import sys

import handover_share_test as h

PRELUDE = r'''
#include <cstdint>
#include <cstdio>
#include <memory>
#include <random>
#include <vector>
using u32 = uint32_t;
static bool FLAGS_renut_es_last_entry = false;
#define REXCVAR_GET(n) FLAGS_##n
namespace banjo::renut_gpu { static int g_ab_off_plain = 0; }
struct HostSurface { u32 color_info_word = 0; bool depth = false; uint8_t es_slot = 0; uint64_t generation = 0, es_stencil_generation = 0, es_stencil_order = 0; };
struct EsLast { uint64_t now = 0; const HostSurface *colour = nullptr; uint64_t generation = 0, order = 0; const HostSurface *stencil = nullptr; uint64_t stencil_order = 0; };
static EsLast g_es_last;
'''
MAIN = r'''
struct Plain { uint64_t generation = 0, order = 0; };
int main() {
  uint64_t notes = 0, repeats = 0, unknown = 0;
  for (uint32_t seed = 1; seed <= 200; ++seed) {
    std::mt19937 r(seed);
    for (EsColour &e : g_es_colour) e = {};
    for (uint16_t &s : g_es_slot) s = 0;
    g_es_slots = 0; g_es_last = {}; g_es_last_entry = nullptr;
    static Plain plain[0x1000]; for (Plain &p : plain) p = {};
    EsLast last; uint64_t generation = 0;
    const int n = 1 + r() % 60, bases = seed % 5 == 0 ? 0x1000 : 1 + r() % 40;
    std::vector<HostSurface> s(n);
    const auto make = [&](HostSurface &x, bool all) { if (all) x = {}; x.color_info_word = (r() % bases * (bases == 0x1000 ? 1 : 97) & 0xFFF) | r() << 12; x.depth = r() % 5 == 0; x.generation = ++generation; };
    for (HostSurface &x : s) make(x, true);
    for (int step = 0; step < 4000; ++step) {
      HostSurface &x = s[r() % n];
      switch (r() % 24) {
      case 0: make(x, r() % 2); break;                           // built again, over another base
      case 1: x.generation = ++generation; break;                // its image exchanged
      case 2: case 3: if (x.depth) { EsNoteStencil(&x); ++last.now; if (x.es_stencil_order != last.now) { std::printf("run %u: another order of a stencil\n", seed); return 1; } } break;
      default:
        for (int k = 1 + r() % 3; k; --k) {
          ++notes; unknown += !x.depth && !x.es_slot;
          EsNoteColour(&x);
          if (x.depth) continue;
          if (last.colour == &x && last.generation == x.generation && last.now == last.order) { ++repeats; continue; }
          plain[x.color_info_word & 0xFFF] = {x.generation, ++last.now};
          last.colour = &x; last.generation = x.generation; last.order = last.now;
        }
      }
      if (g_es_last.now != last.now || g_es_last.order != last.order || g_es_last.colour != last.colour || g_es_last.generation != last.generation) { std::printf("run %u, step %d: another last colour\n", seed, step); return 1; }
      const u32 b = x.color_info_word & 0xFFF; const EsColour &e = g_es_colour[g_es_slot[b]];
      if (e.generation != plain[b].generation || e.order() != plain[b].order) { std::printf("run %u, step %d: another entry of base %u\n", seed, step, b); return 1; }
    }
    for (u32 b = 0; b < 0x1000; ++b) { const EsColour &e = g_es_colour[g_es_slot[b]]; if (e.generation != plain[b].generation || e.order() != plain[b].order) { std::printf("run %u: another entry of base %u\n", seed, b); return 1; } }
  }
  std::printf("%llu notes, %llu of them repeats, %llu of a target that did not know its entry; the same orders\n", (unsigned long long)notes, (unsigned long long)repeats, (unsigned long long)unknown);
  return notes < 100000 || repeats < 1000 || unknown < 1000;
}
'''
MUTANTS = [
    ('|| (e->order_base & 0xFFFu) != base)', ')'),
    ('  if (!c->es_slot || (e->order_base', '  if ((e->order_base'),
    ('    slot = uint16_t(++g_es_slots);\n', '    slot = 1;\n'),
    ('generation == g_es_last.generation && now == g_es_last.order)', 'now == g_es_last.order)'),
    ('generation == g_es_last.generation && now == g_es_last.order)', 'generation == g_es_last.generation)'),
    ('  *e = {generation, ++now << 12 | base};\n', '  *e = {generation, ++now << 12};\n'),
]


def code(source):
    struct = source[source.index('struct EsColour {'):source.index('uint64_t g_es_done = 0')]
    entries = source[source.index('EsColour *g_es_last_entry = nullptr;'):source.index('void EsNoteStencil(HostSurface *d)')]
    base = re.search(r'u32 EsBase\(const HostSurface \*s\) \{[^\n]*\n', source).group(0)
    return PRELUDE + struct + base + entries + h.function(source, 'void EsNoteStencil(HostSurface *d)') + MAIN


def main():
    source = h.read('draw.cpp')
    status, out = h.program(code(source), {})
    print(out.strip()[:2000])
    if status:
        sys.exit('edram_order_test: failed')
    if '--mutants' in sys.argv:
        for i, (a, b) in enumerate(MUTANTS):
            assert source.count(a) == 1, (i, source.count(a))
            status, out = h.program(code(source.replace(a, b)), {})
            print('mutant %d: %s' % (i, 'does not compile: ' + out[:300] if status == 2 else 'seen' if status else 'NOT SEEN'), flush=True)
    print('edram_order_test: ok')


if __name__ == '__main__':
    main()
