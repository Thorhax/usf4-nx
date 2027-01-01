// Port 1488 (2026-12-27): sdk/src/core/page_runs.h against a std::map by page, as guest_memory_switch.cpp kept the protections before it: random
// ranges set and cleared, every look-up it makes, and that the runs stay sorted, whole and joined.
//
//   clang++ -std=c++20 -O2 -Isdk/src/core tools/tests/page_runs_test.cpp -o page_runs_test && ./page_runs_test
#include "page_runs.h"

#include <cstdio>
#include <map>
#include <random>

int main() {
  using rex::memory::PageRuns;
  constexpr size_t kPage = 0x1000, kPages = 96;
  std::mt19937_64 rng(1488);
  size_t wrong = 0, most = 0;
  static constinit PageRuns at_start;  // (made by the compiler: no code at the start, no guard)
  if (!at_start.empty()) ++wrong;
  for (int round = 0; round < 3000; ++round) {
    PageRuns runs;
    std::map<size_t, unsigned> pages;
    const unsigned values = 1 + round % 3;
    for (int op = 0; op < 60; ++op) {
      const size_t a = rng() % (kPages + 1), length = rng() % 4 ? rng() % 6 : rng() % kPages, b = std::min(kPages, a + length);
      const unsigned value = unsigned(rng() % values) * (round & 4 ? 0x7FF : 1);
      if (rng() % 3) {
        runs.Set(a * kPage, b * kPage, value);
        for (size_t p = a; p < b; ++p) pages[p] = value;
      } else {
        runs.Clear(a * kPage, b * kPage);
        for (size_t p = a; p < b; ++p) pages.erase(p);
      }
      const PageRuns::Run* before = nullptr;
      for (const PageRuns::Run& r : runs) {
        if (r.begin >= r.end() || (r.begin | r.end()) % kPage) ++wrong;
        if (before && (before->end() > r.begin || (before->end() == r.begin && before->value() == r.value()))) ++wrong;
        before = &r;
      }
      size_t held = 0;
      for (const PageRuns::Run& r : runs) held += (r.end() - r.begin) / kPage;
      wrong += held != pages.size();
      most = std::max(most, runs.size());
      for (size_t p = 0; p <= kPages; ++p) {
        const size_t where = p * kPage + rng() % kPage;
        const PageRuns::Run* const r = runs.From(where);
        const auto next = pages.lower_bound(p);
        if (next == pages.end()) {
          wrong += r != runs.end();
        } else {
          wrong += r == runs.end() || std::max(r->begin, p * kPage) != next->first * kPage || r->value() != next->second;
        }
        wrong += runs.Has(where) != (pages.count(p) != 0);
      }
      const size_t x = rng() % kPages, y = x + 1 + rng() % (kPages - x);
      const auto first = pages.lower_bound(x);
      wrong += runs.Any(x * kPage, y * kPage) != (first != pages.end() && first->first < y);
    }
    runs.clear();
    if (!runs.empty() || runs.From(0) != runs.end() || runs.Any(0, ~size_t(0) - kPage)) ++wrong;
  }
  std::printf("page_runs_test: %s (%zu wrong, up to %zu runs)\n", wrong || most < 10 ? "FAIL" : "PASS", wrong, most);
  return wrong || most < 10;
}
