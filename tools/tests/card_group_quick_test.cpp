// Port 1610: the store cards' groups of a short range read as words (renut_engine/gpu/render/card_group_quick.h) against
// the spans the long form goes through (card_group_spans.h): the same answer for every range the short form takes, for one
// written group anywhere, and "no" for the ranges it leaves to the long form.
//   clang++ -std=c++20 -O2 -fsanitize=undefined -fsanitize-trap=undefined -I app/src tools/tests/card_group_quick_test.cpp -o t && ./t
#include "renut_engine/gpu/render/card_group_quick.h"
#include "renut_engine/gpu/render/card_group_spans.h"

#include <algorithm>
#include <cstdio>
#include <memory>
#include <random>
#include <vector>

static bool Long(const uint8_t *groups, uint32_t first, uint32_t last) {
  return renut::gpu::ForCardGroupSpans(first, last, [&](uint32_t lo, uint32_t hi) {
    for (uint32_t g = lo; g <= hi; ++g)
      if (!groups[g])
        return false;
    return true;
  });
}
static bool Taken(uint32_t first, uint32_t last) {
  return first != 0 && first < 0x1FE00u && (last >> 6) - (first >> 6) < 7 && (first >= 0x1000u || last < 0x1000u);
}

int main() {
  const std::unique_ptr<uint8_t[]> groups(new uint8_t[0x4000]);  // (its end is the heap block's)
  int failed = 0;
  uint64_t asked = 0, clean = 0, taken = 0;
  const auto check = [&](uint32_t first, uint32_t last) {
    const bool quick = renut::gpu::CardGroupsStandQuick(groups.get(), first, last), full = Long(groups.get(), first, last);
    const bool want = full && Taken(first, last);
    ++asked, clean += full, taken += quick;
    if (quick != want && failed++ < 10)
      std::printf("FAIL: pages %X-%X: quick %d, long %d\n", first, last, quick, full);
  };
  std::mt19937 rng(7);
  const uint32_t edges[] = {0, 1, 2, 63, 64, 65, 127, 128, 0xFBF, 0xFC0, 0xFC1, 0xFFE, 0xFFF, 0x1000, 0x1001, 0x103F, 0x1040, 0x1041,
                            0x1FDFE, 0x1FDFF, 0x1FE00, 0x1FE01, 0x1FFFE, 0x1FFFF};
  std::memset(groups.get(), 1, 0x4000);
  for (uint32_t a : edges)
    for (uint32_t b : edges)
      if (a <= b)
        check(a, b);
  // One group written, near the range: every view's groups and their neighbours.
  for (int i = 0; i < 400000; ++i) {
    const uint32_t first = (i & 7) == 0 ? edges[rng() % std::size(edges)] : rng() % ((i & 1) ? 0x20000u : 0x1100u);
    const uint32_t last = std::min(0x1FFFFu, first + rng() % ((i & 2) ? 20u : 520u));
    const uint32_t views[4] = {0xA0000u >> 6, 0xC0000u >> 6, 0xE0000u >> 6, 0x7F000u >> 6};
    const uint32_t g = std::min(0x3FFFu, views[rng() % 4] + (first >> 6) + rng() % 11 - 1);
    groups[g] = 0;
    check(first, last);
    groups[g] = 1;
  }
  if (!clean || clean == asked || !taken)
    std::printf("FAIL: the cases do not reach both answers\n"), ++failed;
  // The second part (CardsCleanWhereLeft): some groups do not stand; the cards written lie in those alone (a store takes
  // both bytes). Against every card of the four views as PagesCleanCards' loop reads them.
  const std::unique_ptr<uint8_t[]> cards(new uint8_t[0x100000]);
  std::memset(cards.get(), 1, 0x100000);
  uint64_t left_clean = 0, left_written = 0;
  for (int i = 0; i < 400000; ++i) {
    const uint32_t first = (i & 7) == 0 ? edges[rng() % std::size(edges)] : rng() % ((i & 1) ? 0x20000u : 0x1100u);
    const uint32_t last = std::min(0x1FFFFu, first + rng() % ((i & 2) ? 9u : 256u));
    const uint32_t views[4] = {0xA0000u, 0xC0000u, 0xE0000u, 0x7F000u};
    uint32_t card[3];
    const uint32_t n = rng() % 3;
    for (uint32_t k = 0; k < n; ++k) {
      card[k] = std::min(0xFFFFFu, views[rng() % 4] + first + rng() % (last - first + 9) - (first ? 1u : 0u));
      cards[card[k]] = (rng() & 1) ? 0 : 2;  // (bit 1 is the reset guard's: not this check's)
      groups[card[k] >> 6] = 0;
    }
    const uint32_t beside = std::min(0x3FFFu, (views[rng() % 4] + first) >> 6);  // (a group unset with no card of the range written)
    groups[beside] = 0;
    bool want = true;
    for (uint32_t p = first; p <= last; ++p) {
      const uint8_t a = cards[0xA0000u + p];
      want &= (a & cards[0xC0000u + p] & (p ? cards[0xE0000u + p - 1] : a) & (p < 0x1000u ? cards[0x7F000u + p] : a) & 1) != 0;
    }
    const bool got = renut::gpu::CardsCleanWhereLeft(cards.get(), groups.get(), first, last);
    (want ? left_clean : left_written)++;
    if (got != want && failed++ < 20)
      std::printf("FAIL: pages %X-%X by their cards: %d, the loop %d\n", first, last, got, want);
    if (first && last < 0x1FFFFu) {  // (the one pass that takes them: the same answer, bit 0 back in just the range's, each told with its page)
      std::vector<uint32_t> want_pages, told;
      for (uint32_t k = 0; k < n; ++k)
        for (uint32_t v = 0; v < 4; ++v) {
          const uint32_t base = views[v] - (v == 2), p = card[k] - base;
          if (card[k] >= base + first && p <= (v == 3 ? std::min(last, 0xFFFu) : last) && (v != 3 || first < 0x1000u) && !(cards[card[k]] & 4))
            want_pages.push_back(p), cards[card[k]] |= 4;  // (4: counted; two of the cards may be one)
        }
      const bool any = renut::gpu::CardsTakeWhereLeft(cards.get(), groups.get(), first, last, [&](uint32_t p) { told.push_back(p); });
      std::sort(want_pages.begin(), want_pages.end()), std::sort(told.begin(), told.end());
      bool bits = any != want && told == want_pages;
      for (uint32_t k = 0; k < n; ++k)
        bits &= (cards[card[k]] & 1) == (cards[card[k]] >> 2);
      if (!bits && failed++ < 20)
        std::printf("FAIL: pages %X-%X taken: %d, %zu told of %zu\n", first, last, any, told.size(), want_pages.size());
    }
    for (uint32_t k = 0; k < n; ++k)
      cards[card[k]] = 1, groups[card[k] >> 6] = 1;
    groups[beside] = 1;
  }
  if (!left_clean || !left_written)
    std::printf("FAIL: the cards' cases do not reach both answers\n"), ++failed;
  std::printf(failed ? "%d failed\n" : "card_group_quick_test: all passed\n", failed);
  return failed != 0;
}
