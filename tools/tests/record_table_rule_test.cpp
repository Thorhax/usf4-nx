// Port 1439: an address's place in the record heap's table (guest/record_table_rule.h) against the tests it replaced.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/record_table_rule_test.cpp -o t && ./t
#include "renut_engine/gpu/guest/record_table_rule.h"

#include <cstdio>
#include <random>

using namespace renut::gpu::records;

int main() {
  int bad = 0;
  long n = 0;
  const auto check = [&](uint32_t va, uint32_t base) {
    const uint32_t off = va - base;
    const bool outside = off >= kTableHeapSize || (off & 15u);
    const uint32_t g = TableGranule(va, base);
    ++n;
    bad += outside != (g >= kTableGranules);
    if (!outside)
      bad += TablePage(g) != off >> 16 || TableEntry(g) != (off & 0xFFFFu) >> 4 || TablePage(g) >= (kTableHeapSize >> 16);
  };
  std::mt19937 rng(1439);
  for (const uint32_t base : {0xA0000000u, 0xBC000000u, 0xFC000000u, 0x00010000u, kNoTableBase}) {
    for (uint32_t d = 0; d < 0x30000u; ++d) {
      check(base + d, base);
      check(base - d, base);
      check(base + kTableHeapSize - 0x18000u + d, base);
    }
    for (int i = 0; i < 4000000; ++i) {
      check(rng(), base);
      check(base + rng() % (kTableHeapSize * 2u), base);
    }
  }
  // the base of a table that does not answer: no resource's address (all on 4 bytes) stands in it
  for (uint32_t va = 0; va < 0x08000000u; va += 4)
    bad += TableGranule(va, kNoTableBase) < kTableGranules;
  std::printf("%s: %ld addresses, %d wrong\n", bad ? "FAILED" : "ok", n, bad);
  return bad != 0;
}
