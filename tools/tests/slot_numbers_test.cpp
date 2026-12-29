// Port 806: rex/input/switch/slot_numbers.h, input_handheld_player_one (tekken6-nx).
//  - default: handheld and No1 are both player 0, No2 1, No3 2, No4 3 (what the driver always did);
//  - handheld first: handheld 0, No1 1, No2 2, No3 3, No4 none (a game has four users).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/slot_numbers_test.cpp -o snt && ./snt
#include "rex/input/switch/slot_numbers.h"

#include <cstdio>

using rex::input::switchpad::PlayerNumberOfSlot;
using rex::input::switchpad::kNoNumber;

int main() {
  int failures = 0;
  const uint32_t def[5] = {0, 0, 1, 2, 3};
  const uint32_t first[5] = {0, 1, 2, 3, kNoNumber};
  for (size_t i = 0; i < 5; ++i) {
    if (PlayerNumberOfSlot(i, false) != def[i]) { std::printf("FAIL: default slot %zu\n", i); ++failures; }
    if (PlayerNumberOfSlot(i, true) != first[i]) { std::printf("FAIL: handheld first slot %zu\n", i); ++failures; }
  }
  if (PlayerNumberOfSlot(9, false) != kNoNumber) { std::printf("FAIL: a slot past the pads\n"); ++failures; }
  if (failures == 0) std::printf("slot_numbers_test: ok\n");
  return failures ? 1 : 0;
}
