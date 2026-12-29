// Port 540 (pgr3-nx): rex/input/right_stick_throttle_rule.h, the right stick pushed right as the right trigger.
//  - 0 up to a 6 % dead zone (1966 of 32767), then linear to 255 at the end; left of the centre is 0.
//  - ZR (255) or any larger current value is kept: the trigger is the larger of the two.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/right_stick_throttle_test.cpp -o rst && ./rst
#include "rex/input/right_stick_throttle_rule.h"

#include <cstdio>

using rex::input::kThrottleDeadZone;
using rex::input::ThrottleFromStickX;
using rex::input::ThrottleTrigger;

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
  Check(kThrottleDeadZone == 1966, "the dead zone is 6 % of 32767");
  Check(ThrottleFromStickX(0) == 0 && ThrottleFromStickX(-32768) == 0 && ThrottleFromStickX(-1) == 0, "centre and left: 0");
  Check(ThrottleFromStickX(kThrottleDeadZone) == 0, "at the dead zone's edge: 0");
  Check(ThrottleFromStickX(kThrottleDeadZone + 1) == 0, "one past the edge: still 0 (rounds down)");
  Check(ThrottleFromStickX(32767) == 255, "all the way: 255");
  Check(ThrottleFromStickX(40000) == 255 && ThrottleFromStickX(2000000000) == 255, "out of range: 255");
  const int mid = ThrottleFromStickX((kThrottleDeadZone + 32767) / 2);
  Check(mid >= 126 && mid <= 128, "halfway: half the trigger");
  bool mono = true;
  int last = 0;
  for (int x = -32768; x <= 32767; ++x) {
    const int t = ThrottleFromStickX(x);
    mono = mono && t >= last;
    last = t;
  }
  Check(mono, "never falls as the stick goes right");
  Check(ThrottleTrigger(255, 0) == 255, "ZR held, stick centred: the whole trigger");
  Check(ThrottleTrigger(255, 32767) == 255, "ZR and the stick: 255");
  Check(ThrottleTrigger(0, 32767) == 255 && ThrottleTrigger(0, 0) == 0, "stick alone: its own value");
  Check(ThrottleTrigger(100, 16383) >= 100, "the larger of the two");
  if (failures == 0)
    std::printf("all pass\n");
  return failures == 0 ? 0 : 1;
}
