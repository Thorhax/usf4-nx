// Port 1031: rex/kernel/xam/apps/xmp_state_rule.h (burnout-nx): a pause or a continue that changes nothing says nothing.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/xmp_state_rule_test.cpp -o xsr && ./xsr
#include "rex/kernel/xam/apps/xmp_state_rule.h"

#include <cstdio>
#include <initializer_list>

using namespace rex::kernel::xam::apps;

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
bool Is(XmpChange c, XmpState state, bool notify) { return c.state == state && c.notify == notify; }
}  // namespace

int main() {
  using enum XmpState;
  Check(Is(PauseOrContinue(kPlaying, true, true), kPaused, true), "a pause of what plays");
  Check(Is(PauseOrContinue(kPaused, false, true), kPlaying, true), "a continue of what is paused");
  Check(Is(PauseOrContinue(kIdle, false, true), kIdle, false), "a continue of nothing: no idle notice (Burnout Revenge)");
  Check(Is(PauseOrContinue(kPlaying, false, true), kPlaying, false), "a continue of what plays");
  Check(Is(PauseOrContinue(kPaused, true, true), kPaused, false) && Is(PauseOrContinue(kIdle, true, true), kIdle, false),
        "a pause of what is paused, or of nothing");
  for (XmpState s : {kIdle, kPlaying, kPaused}) {
    for (bool pause : {false, true}) {
      Check(PauseOrContinue(s, pause, false).notify, "xmp_notify_on_change=false: every call is told");
      Check(PauseOrContinue(s, pause, false).state == PauseOrContinue(s, pause, true).state, "and the state is the same");
    }
  }
  if (failures == 0) std::printf("xmp_state_rule_test: ok\n");
  return failures ? 1 : 0;
}
