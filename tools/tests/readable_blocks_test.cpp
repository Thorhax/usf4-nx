// render/readable_blocks.h on a model: a physical heap of 4 KB pages, read through two views of it (the second a page off, as the console's
// 0xE0000000 one), whose pages lose and get access. The kept answers are never "readable" where a page of the range is not.
//   clang++ -std=c++20 -O2 -static -I app/src tools/tests/readable_blocks_test.cpp -o t && ./t
#include <cstdio>
#include <random>
#include <vector>

#include "renut_engine/gpu/render/readable_blocks.h"

using namespace renut::gpu::readable_blocks;

int main() {
  std::mt19937 rnd(7);
  constexpr uint32_t kPages = 2048, kSize = kPages * 4096u;  // 8 MB
  constexpr uint64_t kBase = uint64_t(1) << 32;              // the views: at kBase, and behind it, its first page the heap's second
  std::vector<bool> readable(kPages, true);
  uint64_t generation = 1, asked = 0, blocks = 0, had = 0;
  static Kept kept;
  const auto all = [&](uint64_t lo, uint64_t hi) {
    if (hi >= kSize)
      return false;
    for (uint64_t p = lo >> 12; p <= hi >> 12; ++p)
      if (!readable[p])
        return false;
    return true;
  };
  for (int step = 0; step < 3000000; ++step) {
    if (rnd() % 5000 == 0) {  // pages lose their access: the generation goes up; or get it: it does not
      const uint32_t first = rnd() % kPages, n = 1 + rnd() % 40;
      const bool lose = rnd() % 8 == 0;
      for (uint32_t p = first; p < std::min(first + n, kPages); ++p)
        readable[p] = !lose;
      generation += lose;
    }
    const bool second = rnd() & 1;
    static uint64_t near = 0;
    if (rnd() % 64 == 0)
      near = rnd() % kSize;
    const uint64_t len = 1 + rnd() % (rnd() % 32 ? 3000 : 200000);
    const uint64_t at = (near + rnd() % 40000) % (kSize - 0x40000);
    const uint64_t heap = second ? at + 0x1000 : at;
    const uint64_t own = (second ? kSize : 0) + at, p = kBase + own;
    const bool want = all(heap, heap + len - 1);
    if (kept.Has(p, len, generation)) {
      ++had;
      if (!want) {
        std::printf("WRONG: kept as readable: %llx + %llu\n", (unsigned long long)own, (unsigned long long)len);
        return 1;
      }
      continue;
    }
    ++asked;
    const Around a = AroundOf(own, heap, len);
    if (a.before > own % 65536 || a.behind >= 65536 || (own - a.before) / kSize != own / kSize || (own + len - 1 + a.behind) / kSize != own / kSize) {
      std::printf("WRONG: past the block or into another view\n");
      return 1;
    }
    if (all(heap - a.before, heap + len - 1 + a.behind))
      ++blocks, kept.Keep(p, len, a.before, a.behind, generation);
    else if (want)
      kept.Keep(p, len, 0, 0, generation);
  }
  std::printf("%llu had, %llu asked, %llu of them by their blocks: ok\n", (unsigned long long)had, (unsigned long long)asked, (unsigned long long)blocks);
  return had < asked / 3 || blocks < asked / 4;
}
