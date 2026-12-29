// render/bound_words.h: the words made against the loops they replace (render/draw.cpp BoundSpecWords and FetchSpecWords as they were), and "are they the
// same" against words made anew: never yes for others, never no for the same.   clang++ -O2 -std=c++20 tools/tests/bound_words_test.cpp -o t.exe -static
#include "../../app/src/renut_engine/gpu/render/bound_words.h"
#include <cstdio>
#include <cstring>
#include <random>
using namespace renut::gpu::bound_words;
using u32 = uint32_t;
struct Block { u32 e[16][4], slots[96], set; };
struct Made { u32 bound[16], hi[12]; };
static Made Old(const Block &b, u32 how, u32 typed) {
  Made m{};
  for (u32 k = 0; k < 16; ++k) {
    const u32 *e = b.e[k];
    if (e[0] < 64 || e[0] > 95) continue;
    u32 w = 0;
    if (how & kIndex) w |= 32u | (e[0] - 64);
    if ((how & kLayout) && e[1] < 256 && e[2] < 256) w |= 64u | (e[1] << 8) | (e[2] << 16);
    if (how & kOrder) w |= 128u | ((b.slots[e[0]] & 3u) << 24) | ((how & kSelect) ? 1u << 27 : 0u);
    m.bound[k] = w;
    if (k >= 4 && (how & kTypes)) m.hi[k - 4] = e[3] + 1;
  }
  for (u32 k = 4; k < typed; ++k) m.hi[k - 4] = b.e[k][3] + 1;
  return m;
}
int main() {
  std::mt19937 r(29);
  auto entry = [&](Block &b, u32 k) {
    b.set |= 1u << k;
    b.e[k][0] = r() % 16 ? 64 + r() % 3 : r() % 100;  // (an index no slot has: not by the renderer, but asked)
    b.e[k][1] = r() % 12 ? r() % 4 : 250 + r() % 10, b.e[k][2] = r() % 12 ? 8 + r() % 2 : 250 + r() % 10;
    b.e[k][3] = r() % 40 ? 0x79AA23B0u + r() % 3 : u32(-1);
  };
  unsigned long long same = 0, other = 0, wrong = 0, old_no = 0;
  for (u32 n = 0; n < 6000000; ++n) {
    static Block a, b;
    if (n % 8 == 0) {
      a = {};
      for (u32 k = 0; k < 16; ++k) if (r() % 3 == 0) entry(a, k);
      for (u32 &s : a.slots) s = r();
    }
    b = a;
    switch (r() % 6) {
    case 0: break;
    case 1: entry(b, r() % 16); break;
    case 2: { const u32 k = r() % 16; std::memset(b.e[k], 0, 16), b.set &= ~(1u << k); break; }
    case 3: { const u32 k = r() % 16; if (b.set >> k & 1) b.e[k][r() % 4] ^= 1u << r() % 9; break; }
    case 4: b.slots[64 + r() % 4] ^= 1u << r() % 4; break;
    default: b.slots[r() % 96] += 4;
    }
    const u32 how = r() % 3 ? 31 : r() % 32, typed = r() % 3 ? 9 : r() % 2 ? 0 : 4 + r() % 6;
    const Made was = Old(a, how, typed), now = Old(b, how, typed);
    Made made{};
    Words(b.e, b.slots, b.set, how, made.bound, made.hi);
    const Made plain = Old(b, how, 0);
    wrong += std::memcmp(&made, &plain, sizeof(made)) != 0;
    const bool is = std::memcmp(&was, &now, sizeof(was)) == 0;
    const bool says = Same(b.e, b.slots, b.set, a.set, how, typed, was.bound, was.hi);
    // (Another set of entries may have the same words only when an entry's words say nothing of it: then "others" costs a making, no more.)
    wrong += says && !is;
    wrong += !says && is && a.set == b.set;
    (is ? same : other)++;
    old_no += is && std::memcmp(&plain.hi, &was.hi, sizeof(was.hi)) != 0;
  }
  std::printf("%llu the same (%llu of them said to be others by the compare this replaces), %llu others: %llu wrong\n", same, old_no, other, wrong);
  std::puts(wrong || same < 1000000 || other < 1000000 ? "WRONG" : "ALL OK");
  return wrong != 0;
}
