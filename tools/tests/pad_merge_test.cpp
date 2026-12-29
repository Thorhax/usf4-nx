// Port 1219 (fh1-nx, 2026-12-26): several controllers on one user (sdk/src/input/state_merge.cpp): a game that skips a state
// whose packet number did not change sees every change of every pad, whichever of them has counted further.
//   clang++ -std=c++23 -O1 -static -I sdk/include tools/tests/pad_merge_test.cpp sdk/src/input/state_merge.cpp -o pmt && ./pmt
#include <rex/input/state_merge.h>

#include <cstdio>
#include <random>
#include <vector>

using namespace rex::input;

int main() {
  int bad = 0;
  std::mt19937 rng(7);
  for (int run = 0; run < 200; ++run) {
    std::vector<X_INPUT_STATE> pads(1 + rng() % 4);
    for (auto &pad : pads) {
      pad = {};
      pad.packet_number = uint32_t(rng() % 100000);
    }
    const auto merged = [&] {
      X_INPUT_STATE m = pads[0];
      for (size_t i = 1; i < pads.size(); ++i)
        MergeInto(m, pads[i]);
      return m;
    };
    uint32_t seen = uint32_t(merged().packet_number);
    for (int press = 0; press < 50; ++press) {
      X_INPUT_STATE &pad = pads[rng() % pads.size()];
      const uint16_t buttons = uint16_t(uint16_t(pad.gamepad.buttons) ^ (1u << (rng() % 16)));
      pad.gamepad.buttons = buttons;
      pad.packet_number = uint32_t(pad.packet_number) + 1;
      const X_INPUT_STATE now = merged();
      uint16_t all = 0;
      for (const auto &p : pads)
        all |= uint16_t(p.gamepad.buttons);
      if (uint32_t(now.packet_number) == seen || uint16_t(now.gamepad.buttons) != all)
        ++bad;
      seen = uint32_t(now.packet_number);
    }
    // One goes: a change too (its count is not zero after 50 presses on a pad at random).
    if (pads.size() > 1 && uint32_t(pads.back().packet_number) != 0) {
      pads.pop_back();
      bad += uint32_t(merged().packet_number) == seen;
    }
  }
  std::printf("pad_merge_test: %s (%d)\n", bad ? "FAIL" : "PASS", bad);
  return bad != 0;
}
