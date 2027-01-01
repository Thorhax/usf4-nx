// Port 960 (renut-ultimate, 2026-12-19): the exception handler's commit-on-first-touch step (sdk/src/core/
// commit_first_touch_rule.h). Build and run:
//   clang++ -std=c++20 -Wall -Isdk/src/core tools/tests/commit_first_touch_rule_test.cpp -o t && ./t
#include <cstdio>
#include "commit_first_touch_rule.h"

int main() {
  using rex::switch_fault::CommitStepTakes;
  int bad = 0;
  // every combination against the rule written out: the step runs when the query found nothing, or (key on) when it
  // answered no access for a page with nothing committed behind it
  for (int m = 0; m < 16; ++m) {
    const bool has = m & 1, none = m & 2, committed = m & 4, on = m & 8;
    const bool want = !has || (on && none && !committed);
    if (CommitStepTakes(has, none, committed, on) != want) {
      std::printf("FAIL has=%d none=%d committed=%d on=%d\n", has, none, committed, on);
      ++bad;
    }
  }
  std::printf(bad ? "commit_first_touch_rule_test: FAILED\n" : "commit_first_touch_rule_test: OK\n");
  return bad != 0;
}
