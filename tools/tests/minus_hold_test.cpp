// Port 1124: rex/input/switch/minus_hold_rule.h, input_minus_hold_ms (smwos-nx).
//  - the key at 0 changes nothing;
//  - minus held alone: not the game's; the menu opens once, at hold_ms, and the rest of the hold is nobody's;
//  - a short press: the game's from when it is let go, for kMinusTapMs;
//  - with another button, before or during: the game's at once, and no menu however long;
//  - while a menu has the pad: nobody's, and no press reaches the game when it is let go.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/minus_hold_test.cpp -o mht && ./mht
#include "rex/input/switch/minus_hold_rule.h"

#include <cstdio>

using namespace rex::input::switchpad;

int main() {
  int failures = 0, opened = 0;
  auto check = [&](bool ok, const char* what) {
    if (!ok) {
      std::printf("FAIL: %s\n", what);
      ++failures;
    }
  };
  constexpr uint64_t MINUS = 1u << 11, A = 1u << 0, STICK = 1u << 16, OTHERS = 0xFFFF & ~MINUS;
  MinusHold s;
  int32_t hold = 600;
  bool blocked = false;
  const auto step = [&](uint64_t held, int64_t now) {
    bool open = false;
    const uint64_t out = ApplyMinusHold(s, held, MINUS, OTHERS, now, hold, blocked, &open);
    opened += open;
    return out;
  };
  hold = 0;
  check(step(MINUS | A, 1) == (MINUS | A) && step(0, 2) == 0 && !opened, "0: nothing changes");
  hold = 600;
  // The hold (a stick may move meanwhile).
  check(step(MINUS, 1000) == 0 && step(MINUS | STICK, 1599) == STICK && opened == 0, "held: not the game's, no menu yet");
  check(step(MINUS, 1600) == 0 && opened == 1, "the menu at the hold's time");
  check(step(MINUS, 5000) == 0 && step(MINUS | A, 5010) == A && opened == 1, "once, and the rest is nobody's");
  check(step(0, 5020) == 0 && step(0, 5030) == 0, "no press from a hold");
  // A short press.
  check(step(MINUS, 6000) == 0 && step(0, 6100) == MINUS && step(A, 6219) == (MINUS | A) && step(0, 6220) == 0 && opened == 1,
        "a short press reaches the game when it is let go");
  // Twice, the second inside the first's press: two presses with a gap between them.
  check(step(MINUS, 7000) == 0 && step(0, 7050) == MINUS && step(MINUS, 7100) == 0 && step(0, 7150) == MINUS && step(0, 7270) == 0,
        "pressed twice");
  // With another button.
  check(step(A, 8000) == A && step(MINUS | A, 8010) == (MINUS | A) && step(MINUS, 9900) == MINUS && step(0, 9910) == 0 && opened == 1,
        "with another button first: the game's");
  check(step(MINUS, 10000) == 0 && step(MINUS | A, 10100) == (MINUS | A) && step(MINUS | A, 12000) == (MINUS | A) &&
            step(0, 12010) == 0 && opened == 1,
        "another button meanwhile: the game's from then on");
  // A menu has the pad.
  blocked = true;
  check(step(MINUS, 13000) == 0 && step(MINUS, 14000) == 0 && step(0, 14010) == 0 && opened == 1, "a menu open: no menu again");
  blocked = false;
  check(step(0, 14020) == 0, "and no press after it");
  check(step(MINUS, 15000) == 0, "held alone again");
  hold = 0;
  check(step(MINUS, 15010) == MINUS && s.mode == 0, "the key set to 0 meanwhile");
  std::printf("minus_hold_test: %s\n", failures ? "FAIL" : "PASS");
  return failures != 0;
}
