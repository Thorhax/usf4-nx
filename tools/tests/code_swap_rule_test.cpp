// Port 1275: sdk/src/ui/code_swap_rule.h.
// Build: clang++ -std=c++20 -O2 -I sdk/src tools/tests/code_swap_rule_test.cpp -o csr && ./csr
#include "ui/code_swap_rule.h"

#include <cstdio>
#include <vector>

using namespace rex::switch_swap;

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  std::vector<Block> map = {{0x0000, 0x4000, 0, true}, {0x4000, 0x5000, 0, false}, {0x5000, 0x8000, 0, true}};
  auto query = [&](uint64_t at, Block* out) {
    for (const Block& b : map)
      if (at >= b.begin && at < b.end) { *out = b; return true; }
    return false;
  };
  check(CanMove(0x1000, 0x8000, query), "nothing lent out: movable, a page that cannot be read among them");
  check(!CanMove(0x1000, 0x9000, query), "past what the kernel answers for");
  for (uint32_t attribute : std::vector<uint32_t>{1, 2, 4, 8, 3, 18}) {
    map[2].attributes = attribute;
    check(!CanMove(0x1000, 0x8000, query) && CanMove(0x1000, 0x5000, query), "an attribute in the way, and one outside");
  }
  map[2].attributes = kHarmless;
  check(CanMove(0x1000, 0x8000, query), "a fixed permission is no hindrance");
  check(!CanTake(0x5000, 0x8000, query), "but the pages to go back to must be plain");
  map[2].attributes = 0;
  check(CanTake(0x5000, 0x8000, query) && CanTake(0x1000, 0x4000, query), "plain pages");
  check(!CanTake(0x1000, 0x8000, query) && !CanTake(0x5000, 0x9000, query), "one that cannot be read, or past the map");
  map[2].attributes = 1;
  check(!CanTake(0x5000, 0x6000, query), "a page lent out");
  std::vector<std::pair<uint64_t, uint64_t>> copied;
  ForReadable(0x1000, 0x7000, query, [&](uint64_t at, uint64_t size) { copied.push_back({at, size}); });
  check(copied == std::vector<std::pair<uint64_t, uint64_t>>{{0x1000, 0x3000}, {0x5000, 0x2000}}, "the readable parts, cut to the range");
  if (failures) return 1;
  std::printf("code_swap_rule_test: ok\n");
  return 0;
}
