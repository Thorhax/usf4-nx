// Port 993: sdk/src/core/lazy_ranges.h against a plain array of flags (a page each), with random adds and removes; and port 994's margins
// (rex/system/alloc_range_rule.h): the case that asked for them.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include -I sdk/src/core tools/tests/lazy_ranges_test.cpp -o lr && ./lr
#include "lazy_ranges.h"
#include "rex/system/alloc_range_rule.h"

#include <cstdio>
#include <random>
#include <vector>

static int failures = 0;
static void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

int main() {
  constexpr size_t kN = 64, kPage = 0x1000;
  std::mt19937 rng(990);
  for (int round = 0; round < 2000 && !failures; ++round) {
    rex::memory::LazyRanges r;
    std::vector<bool> f(kN, false);
    for (int op = 0; op < 40 && !failures; ++op) {
      size_t a = rng() % (kN + 1), b = rng() % (kN + 1);
      const bool add = rng() & 1;
      add ? r.Add(a * kPage, b * kPage) : r.Remove(a * kPage, b * kPage);
      for (size_t i = a; i < b; ++i) f[i] = add;
      size_t runs = 0, bytes = 0;
      for (size_t i = 0; i < kN; ++i) {
        bytes += f[i];
        runs += f[i] && (i == 0 || !f[i - 1]);
        size_t lo = 99, hi = 99;
        const bool in = r.At(i * kPage + rng() % kPage, &lo, &hi);
        Check(in == f[i], "At finds what is in a range");
        if (in) {
          Check(lo % kPage == 0 && hi % kPage == 0, "whole pages");
          lo /= kPage;
          hi /= kPage;
          Check(lo <= i && i < hi && (lo == 0 || !f[lo - 1]) && (hi == kN || !f[hi]), "At gives the whole range");
        }
      }
      Check(r.bytes() == bytes * kPage && r.count() == runs, "joined where they touch, cut where they are not");
      a = rng() % kN;
      b = a + 1 + rng() % (kN - a);
      bool any = false, all = true;
      for (size_t i = a; i < b; ++i) { any |= f[i]; all &= f[i]; }
      Check(r.Any(a * kPage, b * kPage) == any && r.All(a * kPage, b * kPage) == all, "Any and All");
      Check(!r.Any(a, a) && !r.All(a, a), "an empty question");
    }
  }

  // Port 994: Transformers' block of 0x37080000 bytes in the 64 KB heap (0x40000000, 0x3F000000 bytes).
  using namespace rex::memory;
  const uint32_t base = 0x40000000u, size = 0x3F000000u, block = 0x37080000u >> 16, table = size >> 16;
  const auto pages = [&](uint32_t margin) {
    const auto p = AllocRangePagesOf(base, size, 16, table, base, base + (size - 1) - margin, 0x10000, true);
    return p.ok ? p.high_page - p.low_page + 1 : 0u;
  };
  Check(AllocTopMargin(true, 0x10000) == 0x0F000000u && AllocTopMargin(true, 0x1000) == 0x10000000u, "the margins as they were");
  Check(pages(AllocTopMargin(true, 0x10000)) == 768 * 16, "the first try's room as it was");
  Check(pages(AllocTopMargin(true, 0x10000)) < block, "the first try has no room for the block");
  Check(pages(AllocTopMarginSecondTry(true, 0x10000)) >= block, "the second has");
  for (uint32_t page : {0x1000u, 0x10000u}) {
    Check(AllocTopMarginSecondTry(true, page) >= 0x02000000u && AllocTopMarginSecondTry(true, page) < AllocTopMargin(true, page),
          "the second try leaves something for stacks");
    Check(AllocTopMargin(false, page) == 0 && AllocTopMarginSecondTry(false, page) == 0, "no margin in the other heaps");
  }

  std::printf(failures ? "%d FAILED\n" : "lazy_ranges_test: ok\n", failures);
  return failures != 0;
}
