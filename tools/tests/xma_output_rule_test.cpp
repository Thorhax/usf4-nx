// Port 1029: rex/audio/xma/output_rule.h, an XMA context's output at the start and the end of a sound (nfsmw-nx).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/xma_output_rule_test.cpp -o xor && ./xor
#include "rex/audio/xma/output_rule.h"

#include <array>
#include <cstdio>

using namespace rex::audio;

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
  // Every pair of places in a ring of 8 blocks of 4 bytes: the unread part stays, the rest is 0, nothing past the ring.
  bool good = true;
  for (uint32_t read = 0; read < 32; read += 4) {
    for (uint32_t write = 0; write < 32; write += 4) {
      std::array<uint8_t, 40> ring;
      ring.fill(7);
      ZeroFreePart(ring.data(), 32, read, write);
      for (uint32_t i = 0; i < 32; ++i) {
        const bool unread = read < write ? i >= read && i < write : read > write && (i >= read || i < write);
        good &= ring[i] == (unread ? 7 : 0);
      }
      for (uint32_t i = 32; i < 40; ++i) good &= ring[i] == 7;
    }
  }
  Check(good, "only the free part of the ring");
  std::array<uint8_t, 8> ring;
  ring.fill(7);
  ZeroFreePart(ring.data(), 8, 8, 0), ZeroFreePart(ring.data(), 8, 0, 9), ZeroFreePart(nullptr, 8, 0, 0);
  Check(ring[0] == 7 && ring[7] == 7, "a place outside the ring: nothing");

  StalledVoice v;
  Check(!v.Stuck(64, 1, 2, true, false, 1000, 250) && !v.Stuck(64, 1, 2, true, false, 1249, 250), "not yet");
  Check(v.Stuck(64, 1, 2, true, false, 1250, 250), "250 ms with nothing moving");
  Check(!v.Stuck(64, 1, 2, true, false, 1260, 250), "told once");
  Check(!v.Stuck(64, 1, 3, true, false, 2000, 250) && !v.Stuck(64, 2, 3, true, false, 2240, 250) &&
            !v.Stuck(64, 2, 3, true, false, 2489, 250),
        "a place that moves starts the time again");
  Check(!v.Stuck(64, 2, 3, true, true, 2600, 250) && !v.Stuck(64, 2, 3, true, false, 2849, 250), "input: also");
  Check(!v.Stuck(64, 2, 3, false, false, 5000, 250), "an output that is not valid: the game knows");
  Check(!v.Stuck(128, 2, 3, true, false, 6000, 250), "another context has its own time");
  StalledVoice e;
  e.Stuck(64, 2, 2, true, false, 0, 250);
  Check(!e.Stuck(64, 2, 2, true, false, 9000, 250), "nothing left to read: nothing to tell");
  Check(!v.Stuck(128, 2, 3, true, false, 60000, 0), "0: off");
  if (failures == 0) std::printf("xma_output_rule_test: ok\n");
  return failures ? 1 : 0;
}
