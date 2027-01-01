// Port 554: rex/system/alloc_range_rule.h, the pages BaseHeap::AllocRange may use.
//  - exact: the last page lies wholly at or below the inclusive high address (no rounding up to the alignment);
//  - the old form kept for memory_alloc_range_exact = false (its rounding up, and its wrap near 4 GB);
//  - the errors: a range below the heap, a range ending inside the first page, an empty page table.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/alloc_range_rule_test.cpp -o arr && ./arr
#include "rex/system/alloc_range_rule.h"

#include <cstdio>

using rex::memory::AllocRangePagesOf;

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
  // A physical heap like the 360's 64 KB-page view: base A0000000, 512 MB, 64 KB pages (8192 of them).
  const uint32_t base = 0xA0000000u, size = 0x20000000u, shift = 16, pages = size >> shift;

  // The whole heap: both forms the same.
  auto e = AllocRangePagesOf(base, size, shift, pages, base, base + size - 1, 0x10000, true);
  auto o = AllocRangePagesOf(base, size, shift, pages, base, base + size - 1, 0x10000, false);
  Check(e.ok && o.ok && e.low_page == 0 && e.high_page == pages - 1 && o.high_page == pages - 1,
        "the whole heap: pages 0..8191 in both forms");

  // A 256 MB limit (inclusive 0x0FFFFFFF into the heap): exact stops at the page ending there; the old form took the
  // page at 0x10000000 too.
  e = AllocRangePagesOf(base, size, shift, pages, base, base + 0x0FFFFFFFu, 0x10000, true);
  o = AllocRangePagesOf(base, size, shift, pages, base, base + 0x0FFFFFFFu, 0x10000, false);
  Check(e.ok && e.high_page == 0x0FFF, "exact: the last page of a 256 MB limit is 0x0FFF");
  Check(o.ok && o.high_page == 0x1000, "old form: one page past the limit (0x1000)");

  // A limit in the middle of a page: exact leaves that page out (it does not lie wholly below); old form took it.
  e = AllocRangePagesOf(base, size, shift, pages, base, base + 0x18000u, 0x10000, true);
  o = AllocRangePagesOf(base, size, shift, pages, base, base + 0x18000u, 0x10000, false);
  Check(e.ok && e.high_page == 0, "exact: a limit inside page 1 ends at page 0");
  Check(o.ok && o.high_page == 2, "old form: rounded up to page 2");

  // A larger alignment than the page: only the high side changes; the low side is still rounded up.
  e = AllocRangePagesOf(base, size, shift, pages, base + 1, base + 0x3FFFFFu, 0x100000, true);
  Check(e.ok && e.low_page == 0x10 && e.high_page == 0x3F, "1 MB alignment: low rounded up, high not");

  // A range ending inside the heap's first page: no whole page.
  e = AllocRangePagesOf(base, size, shift, pages, base, base + 0x7FFFu, 0x10000, true);
  Check(!e.ok, "exact: a range ending inside the first page is refused");

  // Below the heap: refused in both forms ("range").
  e = AllocRangePagesOf(base, size, shift, pages, 0x10000000u, 0x1FFFFFFFu, 0x10000, true);
  Check(!e.ok && e.why && e.why[0] == 'r', "a range below the heap is refused");

  // A last byte near 4 GB: the old rounding wrapped to 0 and failed; exact takes the heap's last page.
  const uint32_t top_base = 0xE0000000u, top_size = 0x20000000u;
  e = AllocRangePagesOf(top_base, top_size, 12, top_size >> 12, top_base, 0xFFFFFFFFu, 0x10000, true);
  o = AllocRangePagesOf(top_base, top_size, 12, top_size >> 12, top_base, 0xFFFFFFFFu, 0x10000, false);
  Check(e.ok && e.high_page == (top_size >> 12) - 1, "exact: 0xFFFFFFFF ends at the heap's last page");
  Check(!o.ok, "old form: 0xFFFFFFFF wrapped to 0 and failed (as before)");

  // A page table shorter than the heap: clamped, as before.
  e = AllocRangePagesOf(base, size, shift, 100, base, base + size - 1, 0x10000, true);
  Check(e.ok && e.high_page == 99, "clamped to the page table");
  e = AllocRangePagesOf(base, size, shift, 0, base, base + size - 1, 0x10000, true);
  Check(!e.ok, "an empty page table is refused");

  // Port 1295: a fixed allocation's pages all lie in the heap's table. Against a walk over the pages, every start and
  // count over the edges of small tables and of the real heaps (page 0x3F00 is what follows the 64 KB heap's last).
  using rex::memory::FixedPagesFit;
  for (uint32_t table : {1u, 2u, 3u, 64u, 0x10u, 0x1000u, 0x3F00u, 0x10000u, 0x1FD00u, 0x20000u, 0x40000u}) {
    const uint32_t from = table > 80 ? table - 70 : 0;
    for (uint32_t start = from; start < table + 4; ++start) {
      for (uint32_t count = 1; count < 80; ++count) {
        bool inside = true;
        for (uint32_t i = 0; i < count; ++i) inside &= start + i < table;
        if (FixedPagesFit(start, count, table) != inside) {
          std::printf("FAIL: table %x start %x count %x\n", table, start, count);
          ++failures;
        }
      }
    }
  }
  Check(!FixedPagesFit(0x3FFFF, 2, 0x40000), "0x3FFFF000 + 8 KB: one page past the 4 KB heap is refused");
  Check(!FixedPagesFit(0x3EFF, 2, 0x3F00), "0x7EFF0000 + 128 KB: one page past the 64 KB heap is refused");
  Check(FixedPagesFit(0x1FFF0, 0x10, 0x20000), "the last 64 KB of physical memory (Memory::Initialize) is given");
  Check(FixedPagesFit(0, 1, 0x20), "the GPU's 16 MB page (Memory::Initialize) is given");
  Check(FixedPagesFit(5, 0, 0x20) && !FixedPagesFit(0, 0, 0x20), "no page at all: as before");
  Check(!FixedPagesFit(0xFFFF0000u, 4, 0x40000), "a base below the heap is refused");

  std::printf("alloc_range_rule_test: %s\n", failures ? "FAILED" : "all pass");
  return failures ? 1 : 0;
}
