#!/usr/bin/env python3
"""Port 1832 (renut_mesh_two_pages): a mesh object's parts proven unwritten by one or two ranges of pages.

render/mesh_pages.h and render/card_group_quick.h as they are and PageSerialsOlder of render/draw.cpp are compiled for this PC and set
against a model that looks at every page of every part by itself: parts of any size at any place (near each other, far apart, at the ends of
physical memory, outside of it), store cards written in any of the four views, page serials of any age. Never may the words say 'unwritten'
where a part's page was written or its serial is not older than the proof; and where they cover the parts and every page around is old, they
must say it. And in the sources: the object's word is left out of its key in both compares and written by MeshObjectKeep alone.

    python tools/tests/mesh_pages_test.py        (needs a host C++ compiler; skipped without)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu/'


def read(p):
    return open(GPU + p, encoding='utf-8').read().replace('\r\n', '\n')


def block(t, start):
    assert t.count(start) == 1, (t.count(start), start)
    i = t.index(start)
    k = t.index('{', i)
    n = 0
    while True:
        n += {'{': 1, '}': -1}.get(t[k], 0)
        k += 1
        if not n:
            return t[i:k] + '\n'


MAIN = r'''
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>
#include "mesh_pages.h"
using u8 = uint8_t; using u32 = uint32_t; using u64 = uint64_t;
u32 g_page_serial[0x20000], g_page_serial_group[0x20000 / 16], g_page_serial_super[0x20000 / 256];
@OLDER@
using namespace renut::gpu;
// The cards (a byte a page of the 4 GB, 0: written) and their groups of 64 (1: no card of it written), as render/draw.cpp has them.
std::vector<u8> g_cards(0x100000, 1), g_groups(0x100000 / 64 + 16, 1);
void Write(u32 card) { g_cards[card] = 0; g_groups[card >> 6] = 0; }
// Every card of one page of physical memory: the 0xA, 0xC and 0xE views (that one lies a page lower) and the first 16 MB's at 0x7F000000.
bool PageWritten(u32 page) {
  return !g_cards[0xA0000 + page] || !g_cards[0xC0000 + page] || (page && !g_cards[0xE0000 + page - 1]) || (page < 0x1000 && !g_cards[0x7F000 + page]);
}
void Serial(u32 page, u32 value) {
  auto up = [&](u32 &x) { x = std::max(x, value); };
  g_page_serial[page] = value;
  up(g_page_serial_group[page >> 4]);
  up(g_page_serial_super[page >> 8]);
}
struct Part { u32 offset, bytes; };
int main() {
  std::mt19937_64 rng(1832);
  auto r = [&](u32 n) { return u32(rng() % n); };
  u64 yes = 0, no = 0, one = 0, two = 0, none = 0, missed = 0, cases = 0, bad = 0, serial_way = 0;
  for (u32 round = 0; round < 4000; ++round) {
    const u32 kProven = 1000;
    std::vector<u32> cards, pages;
    // Parts: around one or two places, now and then outside of physical memory or at its ends.
    const u32 home = r(8) == 0 ? r(0x40000) : r(8) == 0 ? 0x20000000u - r(0x400000) - 1 : r(0x20000000);
    const u32 away = r(3) == 0 ? home : r(0x20000000);
    const auto part = [&](u32 at) {
      const u32 size = r(12) == 0 ? r(0x300000) : r(4) == 0 ? r(0x60000) : r(0x3000);
      u32 o = (at + r(0x20000)) & 0x1FFFFFFFu;
      Part p{o & ~3u, size};
      if (r(60) == 0) p.offset = UINT32_MAX;
      if (r(60) == 0) p.bytes = 0;
      return p;
    };
    std::vector<Part> streams(1 + r(3));
    for (Part &p : streams) p = part(r(12) == 0 ? away : home);
    const bool indexed = r(4) != 0;
    const Part index = part(away);
    // Written cards and young serials, near the parts and anywhere.
    const auto near = [&]() -> u32 {
      const Part &p = indexed && r(2) ? index : streams[r(u32(streams.size()))];
      if (p.offset == UINT32_MAX) return r(0x20000);
      const int64_t page = int64_t(p.offset >> 12) + int64_t(r((p.bytes >> 12) + (r(3) ? 1 : 150))) - (r(3) ? 0 : int64_t(r(70)));
      return u32(std::min<int64_t>(std::max<int64_t>(page, 0), 0x1FFFF));
    };
    for (u32 n = r(3); n--;) {
      static const u32 view[] = {0xA0000, 0xC0000, 0xE0000, 0x7F000};
      const u32 page = near(), v = r(4);
      if (v == 3 && page >= 0x1000) continue;
      cards.push_back(view[v] + page - (v == 2 && page));
      Write(cards.back());
    }
    for (u32 n = r(6); n--;) { pages.push_back(near()); Serial(pages.back(), r(2) ? kProven - 1 - r(50) : kProven + r(3)); }

    mesh_pages::Span s, x;
    for (const Part &p : streams) s.Add(p.offset, p.bytes);
    if (indexed) x.Add(index.offset, index.bytes);
    const mesh_pages::Words w = mesh_pages::Make(s, indexed ? &x : nullptr);
    if (w.index && !w.all) { std::printf("WRONG: an index word without the streams'\n"); ++bad; }
    if (w.index && !indexed) { std::printf("WRONG: an index word without indices\n"); ++bad; }
    (w.index ? two : w.all ? one : none)++;
    const auto stand = [&](u32 word) {
      return mesh_pages::Stand(word, g_groups.data(), g_page_serial_super, kProven, [&](u32 a, u32 b) { ++serial_way; return PageSerialsOlder(a, b, kProven); });
    };
    const bool said = stand(w.all) && (!w.index || stand(w.index));
    bool clean = true, groups = true;  // every page of every part by itself; and every page of the groups around
    std::vector<Part> all = streams;
    if (indexed) all.push_back(index);
    for (const Part &p : all) {
      if (p.offset == UINT32_MAX || !p.bytes || p.bytes > 0x20000000u - p.offset) { clean = groups = false; break; }
      for (u32 page = p.offset >> 12; page <= (p.offset + p.bytes - 1) >> 12; ++page) clean &= !PageWritten(page) && g_page_serial[page] < kProven;
    }
    if (said && !clean) { ++bad; std::printf("WRONG: proven though written (%u streams, indexed %d)\n", u32(streams.size()), indexed); }
    if (cards.empty() && pages.empty() && w.all && !said) {
      // (nothing written at all: only the ends the short form leaves out may say no)
      const auto edge = [](u32 word) { const u32 f = word & 0x1FFFF, l = f + (word >> 17); return f >= 0x1FE00 || (f < 0x1000 && l >= 0x1000); };
      if (!edge(w.all) && !(w.index && edge(w.index))) { ++bad; std::printf("WRONG: nothing written and not proven\n"); } else ++missed;
    }
    said ? ++yes : ++no;
    ++cases;
    for (u32 c : cards) { g_cards[c] = 1; g_groups[c >> 6] = 1; }
    for (u32 p : pages) g_page_serial[p] = g_page_serial_group[p >> 4] = g_page_serial_super[p >> 8] = 0;
    if (bad > 10) break;
  }
  // The words themselves: Katamari's case, vertices here and indices there.
  mesh_pages::Span v, i;
  v.Add(0x01234000, 0x5000);
  i.Add(0x0A000100, 0x800);
  const mesh_pages::Words w = mesh_pages::Make(v, &i);
  if ((w.all & 0x1FFFF) != 0x1233 || w.all >> 17 != 5 || (w.index & 0x1FFFF) != 0x9FFF || w.index >> 17 != 1) { ++bad; std::printf("WRONG: the two words %x %x\n", w.all, w.index); }
  std::printf("%llu meshes: %llu by one word, %llu by two, %llu without; %llu proven, %llu not (%llu by the pages' own serials)\n",
              (unsigned long long)cases, (unsigned long long)one, (unsigned long long)two, (unsigned long long)none, (unsigned long long)yes,
              (unsigned long long)no, (unsigned long long)serial_way);
  if (one < 100 || two < 100 || none < 100 || yes < 100 || no < 100 || serial_way < 100) { ++bad; std::printf("WRONG: the made-up meshes leave a way out\n"); }
  return bad ? 1 : 0;
}
'''


def sources():
    d = read('render/draw.cpp')
    hit = block(d, 'bool MeshObjectHit(')
    assert hit.index('p.ib[3] = e.ib[3];') < hit.index('SameBytes<64>(e.words, p.words)'), 'the long way compares the object\'s own word'
    quick = block(d, 'bool WholeGeometryLocked(const GuestDevice &device')
    assert 'compare(e->ib' not in quick and 'key.ib[3]' not in quick, 'the short way compares the object\'s own word'
    assert all('e->ib[%d] ^ key.ib[%d]' % (k, k) in quick for k in (0, 1, 2)), 'the short way leaves a word of the key out'
    assert 'for (u32 pages = index_pages && !two ? 0u : e->pages;; pages = std::exchange(index_pages, 0u)) {' in quick and \
        'if (!stands || !index_pages)\n        break;' in quick, 'an index buffer\'s own word is not asked'
    keep = block(d, 'void MeshObjectKeep(')
    assert keep.index('e.index_bytes =') < keep.index('MeshPagesKeep(e, p.count, call.indexed)'), 'the words are made before the ranges'
    assert len(re.findall(r'(?:e\.|e->)ib\[3\] = ', d)) == 1, 'the word is written in more than one place'
    print('sources all right')


def main():
    sources()
    cxx = shutil.which('clang++') or shutil.which('g++')
    if not cxx:
        print('no host C++ compiler: skipped')
        return 0
    older = block(read('render/draw.cpp'), '[[gnu::noinline]] bool PageSerialsOlder(u32 first, u32 last, u32 pr) {')
    with tempfile.TemporaryDirectory() as t:
        gpu = t + '/renut_engine/gpu/render'
        os.makedirs(gpu)
        for h in ('mesh_pages.h', 'card_group_quick.h'):
            open(gpu + '/' + h, 'w', encoding='utf-8').write(read('render/' + h))
        open(t + '/t.cpp', 'w', encoding='utf-8').write(MAIN.replace('@OLDER@', older).replace('"mesh_pages.h"', '"renut_engine/gpu/render/mesh_pages.h"'))
        exe = t + '/t.exe'
        r = subprocess.run([cxx, '-std=c++20', '-O1', '-w', '-I', t, t + '/t.cpp', '-o', exe], capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[:3000])
            return 1
        return subprocess.run([exe]).returncode


if __name__ == '__main__':
    sys.exit(main())
