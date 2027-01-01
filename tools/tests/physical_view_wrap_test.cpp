// Port 892: rex/memory/physical_view_wrap.h. The 0xE0000000 view of physical memory (file offset 0x100001000, 0x20000000
// bytes) runs 4 KB past the end of physical memory and wraps to physical page 0; every other view is left alone.
//
// Build: clang++ -std=c++20 -O2 -I sdk/include tools/tests/physical_view_wrap_test.cpp -o pvw && ./pvw
#include "rex/memory/physical_view_wrap.h"

#include <cstdio>

using rex::memory::PhysicalViewSplit;
using rex::memory::SplitPhysicalView;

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
  // xmemory.cpp map_info: the E0 view, 0x20000000 bytes from 0x100001000.
  PhysicalViewSplit s = SplitPhysicalView(0x100001000ull, 0x20000000u);
  Check(s.wraps && s.first == 0x1FFFF000u && s.second == 0x1000u, "the E0 view wraps its last page");
  // The A0 and C0 views start at the physical start and fit.
  s = SplitPhysicalView(0x100000000ull, 0x20000000u);
  Check(!s.wraps && s.first == 0x20000000u && s.second == 0, "a view that fits is left alone");
  // The ordinary views (virtual memory below physical's file range) are left alone.
  s = SplitPhysicalView(0x0ull, 0x40000000u);
  Check(!s.wraps && s.first == 0x40000000u, "a view outside physical memory");
  s = SplitPhysicalView(0x120000000ull, 0x1000u);
  Check(!s.wraps, "a view starting at the end");
  s = SplitPhysicalView(0x100001000ull, 0);
  Check(!s.wraps && s.first == 0, "a zero length");
  s = SplitPhysicalView(0xFFFFFFFFFFFFF000ull, 0x2000u);
  Check(!s.wraps, "an offset + length that overflows");
  // A view past the end by more than physical memory is not wrapped (never twice).
  s = SplitPhysicalView(0x11FFFF000ull, 0x30000000u);
  Check(!s.wraps, "an overhang larger than physical memory");
  // A one-page overhang at the very end.
  s = SplitPhysicalView(0x11FFFF000ull, 0x2000u);
  Check(s.wraps && s.first == 0x1000u && s.second == 0x1000u, "two pages across the end");
  std::printf("physical_view_wrap_test: %s\n", failures ? "FAILED" : "ok");
  return failures ? 1 : 0;
}
