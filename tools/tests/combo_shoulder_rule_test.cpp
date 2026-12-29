// Port 1024: rex/input/switch/combo_shoulder_rule.h, the shoulder that completes the menu's combo (nfsmw-nx).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/combo_shoulder_rule_test.cpp -o csr && ./csr
#include "rex/input/switch/combo_shoulder_rule.h"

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
constexpr uint64_t kL = 1, kR = 2, kA = 4;
}  // namespace

int main() {
  ComboShoulders s;
  Check(HideLastShoulder(s, kL, kL | kR) == kL, "L alone is the game's");
  Check(HideLastShoulder(s, kL | kR, kL | kR) == kL, "R completes them: not the game's");
  Check(HideLastShoulder(s, kL | kR, kL | kR) == kL, "nor while both are held");
  Check(HideLastShoulder(s, kR, kL | kR) == 0, "nor with L let go first");
  Check(HideLastShoulder(s, 0, kL | kR) == 0 && HideLastShoulder(s, kR, kL | kR) == kR, "pressed anew it is the game's");
  s = {};
  Check(HideLastShoulder(s, kL | kR | kA, kL | kR) == kA, "both in one poll: neither");
  s = {};
  Check(HideLastShoulder(s, kL | kA, kL) == (kL | kA) && HideLastShoulder(s, kL | kA, 0) == (kL | kA),
        "a combo with one shoulder or none changes nothing");
  if (failures == 0) std::printf("combo_shoulder_rule_test: ok\n");
  return failures ? 1 : 0;
}
