// Port 1102: the store cards' group spans (renut_engine/gpu/render/card_group_spans.h) against the cards themselves: every
// group that holds a card of the pages, no other, the views in the same order as before.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/card_group_spans_test.cpp -o t && ./t
#include "renut_engine/gpu/render/card_group_spans.h"

#include <cstdio>
#include <random>
#include <vector>

static std::vector<uint32_t> Spans(uint32_t first, uint32_t last) {
  std::vector<uint32_t> out;
  renut::gpu::ForCardGroupSpans(first, last, [&](uint32_t lo, uint32_t hi) {
    for (uint32_t g = lo; g <= hi; ++g)
      out.push_back(g);
    return true;
  });
  return out;
}
static std::vector<uint32_t> Cards(uint32_t first, uint32_t last) {
  std::vector<uint32_t> out;
  for (int view = 0; view < 4; ++view) {
    bool any = false;  // (two views' spans can meet in no group: each starts its own)
    for (uint32_t p = first; p <= last; ++p) {
      if ((view == 2 && p == 0) || (view == 3 && p >= 0x1000u))
        continue;
      const uint32_t card = view == 0 ? 0xA0000u + p : view == 1 ? 0xC0000u + p : view == 2 ? 0xE0000u + p - 1 : 0x7F000u + p;
      if (!any || out.back() != card >> 6)
        out.push_back(card >> 6);
      any = true;
    }
  }
  return out;
}

int main() {
  int failed = 0;
  const auto check = [&](uint32_t first, uint32_t last) {
    if (Spans(first, last) != Cards(first, last)) {
      std::printf("FAIL: pages %X-%X\n", first, last);
      ++failed;
    }
  };
  const uint32_t edges[] = {0, 1, 2, 63, 64, 65, 127, 128, 0xFBF, 0xFC0, 0xFFE, 0xFFF, 0x1000, 0x1001, 0x103F, 0x1040, 0x1FFFE, 0x1FFFF};
  for (uint32_t a : edges)
    for (uint32_t b : edges)
      if (a <= b)
        check(a, b);
  std::mt19937 rng(3);
  for (int i = 0; i < 3000; ++i) {
    const uint32_t first = rng() % (i & 1 ? 0x20000u : 0x1100u);
    check(first, std::min(0x1FFFFu, first + rng() % 700));
  }
  int calls = 0;  // a span that answers false ends it
  const bool all = renut::gpu::ForCardGroupSpans(5, 9, [&](uint32_t, uint32_t) { return ++calls < 2; });
  if (all || calls != 2) {
    std::printf("FAIL: not stopped\n");
    ++failed;
  }
  std::printf(failed ? "%d failed\n" : "card_group_spans_test: all passed\n", failed);
  return failed != 0;
}
