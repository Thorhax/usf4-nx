// Port 1023: rex/input/switch/grace_rule.h, a pad absent for a moment (spongebob-nx, kanelynch-nx).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/grace_rule_test.cpp -o grt && ./grt
#include "rex/input/switch/grace_rule.h"

#include <cstdio>

using namespace rex::input::switchpad;

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
}  // namespace

int main() {
  Check(AbsentPad(0, 1000, 100, false) == Absent::kLastState && AbsentPad(99, 1000, 100, false) == Absent::kLastState,
        "a hiccup is not felt");
  Check(AbsentPad(100, 1000, 100, false) == Absent::kNeutral && AbsentPad(999, 1000, 100, false) == Absent::kNeutral,
        "then nobody touches it");
  Check(AbsentPad(1000, 1000, 100, false) == Absent::kGone, "then it is gone");
  Check(AbsentPad(5, 1000, 100, true) == Absent::kGone, "another pad ends it at once");
  Check(AbsentPad(0, 0, 100, false) == Absent::kGone, "no grace: gone at once");
  Check(AbsentPad(0, 1000, 0, false) == Absent::kNeutral, "no hold: untouched at once");
  Check(AbsentPad(999, 1000, 10000, false) == Absent::kLastState && AbsentPad(1000, 1000, 10000, false) == Absent::kGone,
        "a hold past the grace: as before this port");
  if (failures == 0) std::printf("grace_rule_test: ok\n");
  return failures ? 1 : 0;
}
