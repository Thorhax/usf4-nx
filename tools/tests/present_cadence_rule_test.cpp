// Port 957 (hydro-thunder-nx): present_cadence_rule.h, street12_present_after_submit.
//  - key off: port 697's targets exactly (start = the release, target half a refresh before the last refresh, the last refresh the deadline);
//  - key on, a cap of two refreshes with an anchor: start = the anchor, the target 1 ms after the second refresh, the third refresh the
//    deadline, and never past the deadline (a refresh of a millisecond or less);
//  - key on with another cap, or without an anchor: port 697's targets.
// Every case is a static_assert, so a syntax-only compile runs them.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/present_cadence_rule_test.cpp -o pc && ./pc
#include "renut_engine/present_cadence_rule.h"

#include <cstdio>

using namespace banjo::display_sync;

constexpr uint64_t P = 16'666'667;       // a refresh at 60 Hz
constexpr uint64_t AT = 5'000'000'000;   // a release
constexpr uint64_t ANCHOR = AT - 2'000'000;  // the release less the display's phase

// port 697, whatever the key says for a cap that is not two refreshes
static_assert(CadenceFor(false, 2, P, AT, ANCHOR).start == AT);
static_assert(CadenceFor(false, 2, P, AT, ANCHOR).deadline == AT + 2 * P);
static_assert(CadenceFor(false, 2, P, AT, ANCHOR).target == AT + 2 * P - P / 2);
static_assert(CadenceFor(false, 4, P, AT, ANCHOR).target == AT + 4 * P - P / 2);
static_assert(CadenceFor(true, 3, P, AT, ANCHOR).start == AT);
static_assert(CadenceFor(true, 3, P, AT, ANCHOR).deadline == AT + 3 * P);
static_assert(CadenceFor(true, 3, P, AT, ANCHOR).target == AT + 3 * P - P / 2);
static_assert(CadenceFor(true, 4, P, AT, ANCHOR).target == AT + 4 * P - P / 2);
// no anchor: nothing to count from
static_assert(CadenceFor(true, 2, P, AT, 0).start == AT);
static_assert(CadenceFor(true, 2, P, AT, 0).target == AT + 2 * P - P / 2);
// the third refresh
static_assert(CadenceFor(true, 2, P, AT, ANCHOR).start == ANCHOR);
static_assert(CadenceFor(true, 2, P, AT, ANCHOR).deadline == ANCHOR + 3 * P);
static_assert(CadenceFor(true, 2, P, AT, ANCHOR).target == ANCHOR + 2 * P + kCadenceQueueSlackNs);
static_assert(CadenceFor(true, 2, P, AT, ANCHOR).target < CadenceFor(true, 2, P, AT, ANCHOR).deadline);
static_assert(CadenceFor(true, 2, P, AT, ANCHOR).target > CadenceFor(true, 2, P, AT, ANCHOR).start + 2 * P);
// a refresh of 1 ms or less: the target is held at the deadline
static_assert(CadenceFor(true, 2, 1'000'000, AT, ANCHOR).target <= CadenceFor(true, 2, 1'000'000, AT, ANCHOR).deadline);
static_assert(CadenceFor(true, 2, 100'000, AT, ANCHOR).target == CadenceFor(true, 2, 100'000, AT, ANCHOR).deadline);
// the target is never after the deadline, whatever the numbers
static_assert([] {
  for (uint64_t refreshes = 2; refreshes <= 6; ++refreshes)
    for (uint64_t period : {100'000ull, 8'333'333ull, 16'666'667ull, 33'333'333ull})
      for (bool after : {false, true}) {
        const auto t = CadenceFor(after, refreshes, period, AT, ANCHOR);
        if (t.target > t.deadline || t.deadline <= t.start)
          return false;
      }
  return true;
}());

int main() {
  std::printf("present_cadence_rule_test: OK\n");
  return 0;
}
