// Port 588: rex/system/util/object_slot_scan.h, the handle table's free-slot hint (ds2-nx).
//  - the rank is the order FindFreeSlot walks: last_free..end, then 0..last_free-1;
//  - a hinted search finds the same slot as the full walk, over random add / remove runs (a model of FindFreeSlot);
//  - a freed slot before the hint moves it; one after leaves it; nonsense gives 0 (walk from last_free).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/object_slot_scan_test.cpp -o oss && ./oss
#include "rex/system/util/object_slot_scan.h"

#include <cstdio>
#include <cstdlib>
#include <vector>

using namespace rex::system::util;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

// The old FindFreeSlot: from last_free, wrapping, skipping slot 0; -1 when full.
int64_t FullWalk(const std::vector<bool> &taken, uint32_t last_free) {
  const uint32_t cap = uint32_t(taken.size());
  uint32_t slot = last_free, n = 0;
  while (n < cap) {
    if (!taken[slot])
      return slot;
    ++n;
    slot = (slot + 1) % cap;
    if (slot == 0) {
      ++n;
      ++slot;
    }
  }
  return -1;
}

// The hinted one, as ObjectTable::FindFreeSlot uses the header.
int64_t HintedWalk(const std::vector<bool> &taken, uint32_t last_free, uint32_t &hint) {
  const uint32_t cap = uint32_t(taken.size());
  uint32_t slot = ObjectSlotScanStart(hint, last_free, cap);
  uint32_t n = ObjectSlotScanRank(slot, last_free, cap);
  if (n == UINT32_MAX)
    return -2;
  while (n < cap) {
    if (!taken[slot]) {
      hint = slot;
      return slot;
    }
    ++n;
    slot = (slot + 1) % cap;
    if (slot == 0) {
      ++n;
      ++slot;
    }
  }
  return -1;
}

}  // namespace

int main() {
  Check(ObjectSlotScanRank(10, 10, 32) == 0 && ObjectSlotScanRank(31, 10, 32) == 21, "rank: last_free first, end of table");
  Check(ObjectSlotScanRank(0, 10, 32) == 22 && ObjectSlotScanRank(9, 10, 32) == 31, "rank: then from 0");
  Check(ObjectSlotScanRank(32, 10, 32) == UINT32_MAX && ObjectSlotScanRank(1, 10, 0) == UINT32_MAX, "rank: no place outside the table");
  Check(ObjectSlotScanStart(0, 10, 32) == 10 && ObjectSlotScanStart(20, 10, 32) == 20, "start: hint or last_free");
  Check(ObjectSlotScanStart(40, 10, 32) == 10, "start: a hint outside the table is ignored");
  Check(ObjectSlotScanHintAfterFree(20, 15, 10, 32) == 15, "free before the hint moves it");
  Check(ObjectSlotScanHintAfterFree(20, 25, 10, 32) == 20, "free after the hint leaves it");
  Check(ObjectSlotScanHintAfterFree(20, 3, 10, 32) == 20, "free behind the wrap (later in the order) leaves it");
  Check(ObjectSlotScanHintAfterFree(5, 12, 10, 32) == 12, "a hint behind the wrap, a free before it in the order moves it");
  Check(ObjectSlotScanHintAfterFree(0, 12, 10, 32) == 0, "no hint stays no hint");
  Check(ObjectSlotScanHintAfterFree(20, 0, 10, 32) == 0 && ObjectSlotScanHintAfterFree(20, 99, 10, 32) == 0,
        "slot 0 or outside the table: hint dropped");

  // Random runs: the hinted walk always agrees with the full one.
  std::srand(12345);
  for (int run = 0; run < 200; ++run) {
    const uint32_t cap = 8 + std::rand() % 120;
    uint32_t last_free = 1 + std::rand() % (cap - 1);
    std::vector<bool> taken(cap, false);
    uint32_t hint = 0;
    bool same = true;
    for (int step = 0; step < 4000 && same; ++step) {
      if (std::rand() % 3 != 0) {  // add
        const int64_t a = FullWalk(taken, last_free);
        const int64_t b = HintedWalk(taken, last_free, hint);
        if (a != b)
          same = false;
        if (a >= 0)
          taken[size_t(a)] = true;
      } else {  // remove a random taken slot (not 0)
        const uint32_t s = 1 + std::rand() % (cap - 1);
        if (taken[s]) {
          taken[s] = false;
          hint = ObjectSlotScanHintAfterFree(hint, s, last_free, cap);
        }
      }
    }
    Check(same, "random run: hinted walk = full walk");
  }

  if (failures)
    return 1;
  std::printf("object_slot_scan: all pass\n");
  return 0;
}
