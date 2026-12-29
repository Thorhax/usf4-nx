// Port 474 (2026-12-01): rex/system/page_bits.h's FindFreeRun against BaseHeap::AllocRange's page-table scan (copied
// below from sdk/src/system/xmemory.cpp, with port 56's region skips), on random allocations and releases of a page
// table with regions, both directions, strides 1-256, counts 1-600, low pages on and off the stride.
// Port 1692: and with the row of open words above the bits (UsedPages), on heaps of up to 131,072 pages too.
// Port 616: both forms (heap_used_bitmap_skip_runs on and off), and strides that are not powers of two (3, 5, 48).
//
//   clang++ -O2 -std=c++20 -I sdk/include tools/tests/heap_used_bitmap_test.cpp -o heap_used_bitmap_test && ./heap_used_bitmap_test
#include <rex/system/page_bits.h>

#include <climits>
#include <cstdint>
#include <cstdio>
#include <random>
#include <vector>

namespace {

struct Page {
  uint32_t state = 0, base = 0, count = 0;
};

uint64_t RoundUp(uint64_t v, uint64_t m) { return (v + m - 1) / m * m; }

// xmemory.cpp's AllocRange search (the pages only).
uint32_t Scan(const std::vector<Page>& t, uint32_t low, uint32_t high, uint32_t count, uint32_t stride, bool top_down) {
  uint32_t start = UINT_MAX;
  uint32_t max_base = high + 1 - count;
  if (top_down) {
    max_base -= max_base % stride;
    for (int64_t base = max_base; base >= low; base -= stride) {
      if (t[base].state != 0) {
        const Page& used = t[base];
        if (used.count && used.base <= base && base < int64_t(used.base) + used.count) {
          int64_t next = int64_t(used.base) - int64_t(count);
          if (next < int64_t(low)) break;
          next -= next % stride;
          base = next + stride;
        }
        continue;
      }
      start = uint32_t(base);
      const uint32_t end = uint32_t(base) + count - 1;
      bool taken = false;
      for (uint32_t p = uint32_t(base); !taken && p <= end; ++p) {
        if (t[p].state != 0) {
          taken = true;
          if (count > p) {
            base = -1;
          } else {
            base = p - count;
            base -= base % stride;
            base += stride;
          }
          break;
        }
      }
      if (!taken) return start;
      start = UINT_MAX;
    }
  } else {
    for (uint32_t base = low; base <= max_base; base += stride) {
      if (t[base].state != 0) {
        const Page& used = t[base];
        if (used.count && used.base <= base && base < used.base + used.count) {
          const uint64_t next = RoundUp(uint64_t(used.base) + used.count, stride);
          if (next > max_base) break;
          base = uint32_t(next) - stride;
        }
        continue;
      }
      start = base;
      const uint32_t end = base + count - 1;
      bool taken = false;
      for (uint32_t p = base; !taken && p <= end; ++p) {
        if (t[p].state != 0) {
          taken = true;
          base = uint32_t(RoundUp(p + 1, stride));
          base -= stride;
          break;
        }
      }
      if (!taken) return start;
      start = UINT_MAX;
    }
  }
  return UINT_MAX;
}

}  // namespace

int main() {
  namespace pb = rex::memory::page_bits;
  std::mt19937 rng(474);
  int bad = 0;
  uint64_t checks = 0, scans = 0, found = 0;
  for (const uint32_t pages : {1u, 63u, 64u, 65u, 1000u, 4096u, 4097u, 16383u, 131072u}) {
    std::vector<Page> t(pages);
    std::vector<uint64_t> bits((pages + 63) / 64, 0);
    if (pages & 63) bits.back() |= ~0ull << (pages & 63);  // as BaseHeap::RebuildUsedBits
    pb::UsedPages rows{bits, {}};
    rows.CountOpen();
    std::vector<std::pair<uint32_t, uint32_t>> regions;
    for (int step = 0; step < (pages > 100000 ? 1500 : 4000); ++step) {
      if (pages > 100000 && step == 0) {  // a packed heap: all but some holes
        for (uint32_t p = 0; p < pages;) {
          const uint32_t n = std::min(pages - p, 1 + uint32_t(rng() % 9000));
          for (uint32_t q = p; q < p + n; ++q) t[q] = {1, p, n};
          pb::Mark(bits, p, n, true), pb::Mark(rows, p, n, true);
          regions.push_back({p, n});
          p += n + rng() % 5;
        }
      }
      // A query, checked against the scan.
      const uint32_t low = rng() % pages;
      const uint32_t high = low + rng() % (pages - low);
      const uint32_t strides[] = {1, 2, 3, 4, 5, 16, 48, 64, 256};  // port 616: 3, 5 and 48 too
      const uint32_t stride = strides[rng() % 9];
      const uint32_t count = 1 + rng() % std::min<uint32_t>(600, high - low + 1);
      const bool top_down = rng() & 1;
      const uint32_t want = Scan(t, low, high, count, stride, top_down);
      const uint32_t got = pb::FindFreeRun(bits, low, high, count, stride, top_down);
      // Port 616: the form without the run skips gives the same answer.
      if (const uint32_t steps = pb::FindFreeRun(bits, low, high, count, stride, top_down, false); steps != got) {
        if (bad++ < 10)
          std::printf("FAIL: pages %u, low %u high %u count %u stride %u %s: skip_used_runs %u, steps %u\n", pages, low,
                      high, count, stride, top_down ? "down" : "up", got, steps);
      }
      for (const bool skip : {true, false}) {
        if (const uint32_t row = pb::FindFreeRun(rows, low, high, count, stride, top_down, skip); row != got) {
          if (bad++ < 10)
            std::printf("FAIL: pages %u, low %u high %u count %u stride %u %s: bits %u, with the row above %u\n", pages, low, high, count, stride,
                        top_down ? "down" : "up", got, row);
        }
      }
      if (pb::FirstFree(bits, low, high) != pb::FirstFree(rows, low, high) || pb::LastFree(bits, low, high) != pb::LastFree(rows, low, high) ||
          pb::LastFree(bits, low, high + 200) != pb::LastFree(rows, low, high + 200) ||
          pb::FirstFree(bits, low, high + 200) != pb::FirstFree(rows, low, high + 200)) {
        if (bad++ < 10) std::printf("FAIL: pages %u, the free page nearest to %u or %u\n", pages, low, high);
      }
      ++checks;
      if (got == pb::kScan) {
        ++scans;
        if (top_down || low % stride == 0) {
          if (bad++ < 10) std::printf("FAIL: kScan for low %u stride %u %s\n", low, stride, top_down ? "down" : "up");
        }
      } else if ((want == UINT_MAX ? pb::kNone : want) != got) {
        if (bad++ < 10)
          std::printf("FAIL: pages %u, low %u high %u count %u stride %u %s: scan %u, bits %u\n", pages, low, high,
                      count, stride, top_down ? "down" : "up", want, got);
      } else if (got != pb::kNone) {
        ++found;
      }
      // Allocate the scan's pages (as AllocRange), or release a region (as Release).
      if (want != UINT_MAX && (rng() % 3 != 0 || regions.empty())) {
        for (uint32_t p = want; p < want + count; ++p) t[p] = {1, want, count};
        pb::Mark(bits, want, count, true), pb::Mark(rows, want, count, true);
        regions.push_back({want, count});
      } else if (!regions.empty()) {
        const size_t i = rng() % regions.size();
        for (uint32_t p = regions[i].first; p < regions[i].first + regions[i].second; ++p) t[p] = {};
        pb::Mark(bits, regions[i].first, regions[i].second, false), pb::Mark(rows, regions[i].first, regions[i].second, false);
        regions.erase(regions.begin() + i);
      }
      pb::UsedPages again{rows.bits, {}};
      again.CountOpen();
      if (again.open != rows.open || rows.bits != bits) {
        if (bad++ < 10) std::printf("FAIL: the row above the bits, pages %u\n", pages);
      }
      // The bits match the table.
      for (uint32_t p = 0; p < pages; ++p) {
        if (pb::Used(bits, p) != (t[p].state != 0)) {
          if (bad++ < 10) std::printf("FAIL: bit of page %u\n", p);
          break;
        }
      }
    }
  }
  std::printf("heap_used_bitmap_test: %llu searches (%llu found, %llu left to the scan: a low page off the stride), "
              "%s\n",
              (unsigned long long)checks, (unsigned long long)found, (unsigned long long)scans,
              bad ? "FAIL" : "PASS");
  return bad ? 1 : 0;
}
