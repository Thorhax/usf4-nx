// Port 544 (wwe2k14-nx's ee55418a): render/fetch_by_base.h, the rules of renut_fetch_by_base.
//  - FetchByBaseCandidate: only a slot with no header, a type other than 2, and a base page.
//  - FetchAsTextureWord0: the type bits become 2, the others stay.
//  - FetchByBaseHeaderHolds: a found header answers only while it is still a texture at the constant's page.
//  - HeaderByBaseMap: the last header noted for a page; page 0 and header 0 ignored; a repeat writes nothing new; past
//    4096 pages it starts again (a lookup then finds nothing, never a wrong header).
//  - ByBaseCensusDue: the counter's line, at most N, 10 s apart, only when something was counted.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/fetch_by_base_test.cpp -o fbb && ./fbb (exit 0: all pass)
#include "renut_engine/gpu/render/fetch_by_base.h"

#include <cstdio>

using namespace renut::gpu;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

}  // namespace

int main() {
  const uint32_t w1 = 0x00ABC000u | 0x14u;  // page 0xABC
  Check(FetchByBaseCandidate(0, 0x00000000u, w1), "type 0, no header, a page: a candidate");
  Check(FetchByBaseCandidate(0, 0x00000001u, w1) && FetchByBaseCandidate(0, 0x00000003u, w1), "types 1 and 3 too");
  Check(!FetchByBaseCandidate(0, 0x00000002u, w1), "type 2 (a texture): not");
  Check(!FetchByBaseCandidate(0x1000, 0x00000000u, w1), "a header in the slot: not");
  Check(!FetchByBaseCandidate(0, 0x00000000u, 0x00000FFFu), "no base page: not");
  Check(FetchByBaseCandidate(0, 0xFFFFFFFCu, 0x00001000u), "page 1 and other bits set: yes");

  Check(FetchAsTextureWord0(0) == 2u && FetchAsTextureWord0(0xFFFFFFFDu) == 0xFFFFFFFEu &&
            FetchAsTextureWord0(0x80400001u) == 0x80400002u,
        "type bits 2, the rest kept");

  Check(FetchByBaseHeaderHolds(w1, 0x00000002u | 0x1234u << 2, w1 ^ 0x3Fu), "a texture header at the page: holds");
  Check(!FetchByBaseHeaderHolds(w1, 0x00000000u, w1), "the header's type is not 2: no");
  Check(!FetchByBaseHeaderHolds(w1, 0x00000003u, w1), "a vertex fetch's words: no");
  Check(!FetchByBaseHeaderHolds(w1, 0x00000002u, 0x00ABD000u), "a header at another page (reused): no");
  Check(!FetchByBaseHeaderHolds(0x00000014u, 0x00000002u, 0x00000014u), "page 0 never");

  HeaderByBaseMap map;
  Check(map.Find(0xABC) == 0 && map.size() == 0, "empty: none");
  map.Note(0xABC, 0x40001000u);
  Check(map.Find(0xABC) == 0x40001000u && map.size() == 1, "noted");
  map.Note(0xABC, 0x40001000u);
  Check(map.size() == 1, "a repeat: the same");
  map.Note(0xABC, 0x40002000u);
  Check(map.Find(0xABC) == 0x40002000u && map.size() == 1, "a new header for the page replaces the old (the last wins)");
  map.Note(0xABC, 0x40001000u);
  Check(map.Find(0xABC) == 0x40001000u, "and back (the mirror does not hide a change)");
  map.Note(0xABC + 256, 0x40003000u);  // the same mirror entry, another page
  map.Note(0xABC, 0x40001000u);
  Check(map.Find(0xABC) == 0x40001000u && map.Find(0xABC + 256) == 0x40003000u && map.size() == 2,
        "two pages on one mirror entry: both kept");
  map.Note(0, 0x40004000u);
  map.Note(0x555, 0);
  Check(map.size() == 2 && map.Find(0) == 0 && map.Find(0x555) == 0, "page 0 and header 0 ignored");

  HeaderByBaseMap big;
  for (uint32_t p = 1; p <= HeaderByBaseMap::kMax; ++p)
    big.Note(p, 0x10000000u + p * 4);
  Check(big.size() == HeaderByBaseMap::kMax && big.clears() == 0, "up to the cap: all kept");
  big.Note(5, 0x20000000u);
  Check(big.size() == HeaderByBaseMap::kMax && big.clears() == 0 && big.Find(5) == 0x20000000u,
        "a known page at the cap: replaced, no clear");
  big.Note(HeaderByBaseMap::kMax + 1, 0x30000000u);
  Check(big.clears() == 1 && big.size() == 1 && big.Find(HeaderByBaseMap::kMax + 1) == 0x30000000u && big.Find(7) == 0,
        "a new page past the cap: starts again with it, the old pages gone");
  big.Note(7, 0x10000000u + 7 * 4);
  Check(big.Find(7) == 0x10000000u + 7 * 4, "and takes new notes after the clear (the mirror was cleared too)");

  Check(!ByBaseCensusDue(1000, 0, 0, 12, 0, 0), "nothing counted: no line");
  Check(ByBaseCensusDue(1000, 0, 0, 12, 5, 0), "the first line at once");
  Check(!ByBaseCensusDue(5000, 1000, 1, 12, 9, 5), "4 s after the last: no");
  Check(ByBaseCensusDue(11000, 1000, 1, 12, 9, 5), "10 s after: yes");
  Check(!ByBaseCensusDue(11000, 1000, 1, 12, 5, 5), "10 s after but nothing new: no");
  Check(!ByBaseCensusDue(99000, 1000, 12, 12, 9, 5), "past the line cap: no");

  if (failures)
    return 1;
  std::printf("fetch_by_base: all pass\n");
  return 0;
}
