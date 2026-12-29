// Port 834 (pes13-nx): app/src/renut_engine/gpu/backend/unmarked_groups.h.
//  - ParseMask: hex with or without 0x, spaces; garbage, empty and 17 digits turn the feature off (mask 0);
//  - CompareGroups: only the named groups are compared; a change in group g gives bit 63 - g and is remembered (the
//    second compare sees nothing); a change in a group that is not named is ignored; group 0 is bit 63, group 63 bit 0.
// Build: clang++ -std=c++20 -O2 -I app/src tools/tests/unmarked_groups_test.cpp -o ug && ./ug
#include "renut_engine/gpu/backend/unmarked_groups.h"

#include <cstdio>
#include <vector>

using namespace renut::gpu::unmarked;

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
  uint64_t m = 7;
  Check(ParseMask("8000000000000000", m) && m == 0x8000000000000000ull, "group 0");
  Check(ParseMask("0x1", m) && m == 1, "0x prefix");
  Check(ParseMask("  ff \t", m) && m == 0xFF, "spaces");
  Check(ParseMask("0", m) && m == 0, "zero is a valid, empty mask");
  Check(!ParseMask("", m) && m == 0, "empty");
  Check(!ParseMask("0x", m) && m == 0, "prefix only");
  Check(!ParseMask("12g4", m) && m == 0, "not hex");
  Check(!ParseMask("1 2", m) && m == 0, "a space inside");
  Check(!ParseMask("10000000000000000", m) && m == 0, "17 digits");
  Check(ParseMask("FFFFFFFFFFFFFFFF", m) && m == ~0ull, "16 digits");
  Check(!ParseMask(nullptr, m) && m == 0, "null");

  std::vector<uint8_t> seen(kStageBytes, 0), region(kStageBytes, 0);
  const uint64_t mask = (uint64_t(1) << 63) | (uint64_t(1) << 61) | 1;  // groups 0, 2, 63
  Check(CompareGroups(mask, seen.data(), region.data()) == 0, "nothing changed");
  region[3] = 9;  // group 0
  region[2 * 64 + 63] = 1;  // group 2
  region[10 * 64] = 5;  // group 10: not named
  region[63 * 64 + 17] = 4;  // group 63
  const uint64_t changed = CompareGroups(mask, seen.data(), region.data());
  Check(changed == mask, "groups 0, 2 and 63");
  Check(seen[3] == 9 && seen[2 * 64 + 63] == 1 && seen[63 * 64 + 17] == 4, "remembered");
  Check(seen[10 * 64] == 0, "the unnamed group is not copied");
  Check(CompareGroups(mask, seen.data(), region.data()) == 0, "the second look sees nothing");
  region[0] = 1;
  Check(CompareGroups(mask, seen.data(), region.data()) == (uint64_t(1) << 63), "group 0 again");
  Check(CompareGroups(0, seen.data(), region.data()) == 0, "mask 0 compares nothing");

  if (failures) return 1;
  std::printf("unmarked_groups_test: ok\n");
  return 0;
}
