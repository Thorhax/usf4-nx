// Port 1020: rex/input/keystroke_repeat_rule.h in the shape both drivers use it (torchlight-nx): a button let go between two
// XInputGetKeystroke calls gives its KEYUP, never a repeat; one still held repeats as before.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/keystroke_repeat_rule_test.cpp -o krr && ./krr
#include "rex/input/keystroke_repeat_rule.h"

#include <cstdio>

using rex::input::RepeatButtonHeld;

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
enum class Repeat { kIdle, kWaiting, kRepeating };
enum class Event { kNone, kDown, kUp, kRepeat };
// The drivers' GetDeviceKeystroke, one button (400 ms, then every 100 ms).
struct Keys {
  Repeat state = Repeat::kIdle;
  uint32_t index = 0, time = 0;
  uint64_t known = 0;
  Event Ask(uint64_t held, uint32_t now) {
    if (state != Repeat::kIdle && !RepeatButtonHeld(held, index)) state = Repeat::kIdle;
    if (state == Repeat::kWaiting && time + 400 < now) state = Repeat::kRepeating;
    if (state == Repeat::kRepeating && time + 100 < now) {
      time = now;
      return Event::kRepeat;
    }
    const uint64_t changed = held ^ known;
    for (uint32_t i = 0; i < 64; ++i) {
      const uint64_t bit = uint64_t(1) << i;
      if (!(changed & bit)) continue;
      known ^= bit;
      state = (held & bit) ? Repeat::kWaiting : Repeat::kIdle;
      index = i, time = now;
      return (held & bit) ? Event::kDown : Event::kUp;
    }
    return Event::kNone;
  }
};
}  // namespace

int main() {
  constexpr uint64_t kA = 1 << 12;
  Keys k;
  Check(k.Ask(kA, 1000) == Event::kDown, "pressed");
  Check(k.Ask(0, 9000) == Event::kUp, "let go during a loading screen: KEYUP, no repeat");
  Check(k.Ask(0, 9001) == Event::kNone && k.Ask(0, 20000) == Event::kNone, "and nothing after it");
  Check(k.Ask(kA, 30000) == Event::kDown && k.Ask(kA, 30300) == Event::kNone, "held: the wait");
  Check(k.Ask(kA, 30401) == Event::kRepeat && k.Ask(kA, 30450) == Event::kNone && k.Ask(kA, 30502) == Event::kRepeat,
        "then the repeats, as before");
  Check(k.Ask(0, 30700) == Event::kUp, "let go while repeating");
  Check(!RepeatButtonHeld(~uint64_t(0), 64) && RepeatButtonHeld(uint64_t(1) << 63, 63), "the index stays in the mask");
  if (failures == 0) std::printf("keystroke_repeat_rule_test: ok\n");
  return failures ? 1 : 0;
}
