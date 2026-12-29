// Port 524 (lp3-nx, 2026-11-25): rex/ui/input_block_rule.h, whether the game menu's block of the controllers holds.
//  - Not blocked: never.
//  - Blocked, a menu reporting draws: while the last draw (or the open) is within the limit, the limit's last
//    millisecond included; past it, no (the pads go back to the game).
//  - No limit (0, negative): always, as before. No menu has reported a draw (a port's own menu): always, as before.
//  - A clock that went back (drawn after now): holds.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/input_block_rule_test.cpp -o ibr && ./ibr (exit 0: all pass)
#include "rex/ui/input_block_rule.h"

#include <cstdio>

using rex::ui::GameInputBlockHolds;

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
  Check(!GameInputBlockHolds(false, true, 1000, 1000, 500), "not blocked");
  Check(!GameInputBlockHolds(false, false, 1000, 0, 0), "not blocked, no limit");
  Check(GameInputBlockHolds(true, true, 1000, 1000, 500), "drawn now");
  Check(GameInputBlockHolds(true, true, 1500, 1000, 500), "the limit's last millisecond");
  Check(!GameInputBlockHolds(true, true, 1501, 1000, 500), "one past the limit");
  Check(!GameInputBlockHolds(true, true, 61000, 1000, 500), "a minute without a draw");
  Check(GameInputBlockHolds(true, true, 61000, 1000, 0), "no limit (0): as before");
  Check(GameInputBlockHolds(true, true, 61000, 1000, -5), "a negative limit: as before");
  Check(GameInputBlockHolds(true, false, 61000, 1000, 500), "no menu reported a draw: as before");
  Check(GameInputBlockHolds(true, true, 900, 1000, 500), "the clock went back");
  if (failures)
    return 1;
  std::printf("input_block_rule: all pass\n");
  return 0;
}
