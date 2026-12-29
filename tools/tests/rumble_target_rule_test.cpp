// Port 1022: rex/input/rumble_target_rule.h (smwos-nx: only the controller in hand; gracemeria-nx: the strength).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/rumble_target_rule_test.cpp -o rtr && ./rtr
#include "rex/input/rumble_target_rule.h"

#include <cstdio>

using namespace rex::input;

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
  Check(PadRumbles(true, 1, false, false) && PadRumbles(true, 1, true, true), "one controller always rumbles");
  Check(PadRumbles(true, 2, true, true) && !PadRumbles(true, 2, true, false), "of two only the one in hand");
  Check(PadRumbles(true, 2, false, false), "nobody pressed anything yet: all");
  Check(PadRumbles(false, 3, true, false), "the key off: all, as before");
  bool same = true;
  for (uint32_t v = 0; v <= 0xFFFF; ++v) same &= ScaleMotor(uint16_t(v), 100) == v;
  Check(same, "100 %: every value as it is");
  Check(ScaleMotor(0xFFFF, 50) == 32767 && ScaleMotor(0xFFFF, 0) == 0 && ScaleMotor(0, 50) == 0, "50 % and 0 %");
  Check(ScaleMotor(1000, 250) == 1000 && ScaleMotor(1000, -5) == 0, "out of range stays in the motor's range");
  if (failures == 0) std::printf("rumble_target_rule_test: ok\n");
  return failures ? 1 : 0;
}
