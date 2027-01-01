// Port 1021: rex/input/switch/latch_rule.h, the presses between two of the game's reads (Street12-NX's finding).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/latch_rule_test.cpp -o lrt && ./lrt
#include "rex/input/switch/latch_rule.h"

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
constexpr uint64_t kA = 1, kB = 2;
constexpr bool kRead = true, kOther = false;
}  // namespace

int main() {
  {
    ButtonLatch l;
    Check(l.Poll(0, 0, kRead, 1, 1000) == 0, "nothing pressed");
    Check(l.Poll(kA, 0, kRead, 2, 1033) == kA && l.new_taps() == kA, "a 20 ms tap between two reads");
    Check(l.Poll(0, 0, kRead, 2, 1035) == kA && l.new_taps() == 0, "the frame's second read has it too, counted once");
    Check(l.Poll(0, 0, kOther, 2, 1036) == kA, "and its key events");
    Check(l.Poll(0, 0, kRead, 3, 1066) == 0, "let go with the next frame");
  }
  {
    ButtonLatch l;
    l.Poll(0, 0, kRead, 1, 1000);
    Check(l.Poll(kA, kA, kOther, 1, 1005) == 0, "a poll of another kind sees it down");
    Check(l.Poll(0, 0, kOther, 2, 1015) == 0, "and up, in a new frame");
    Check(l.Poll(0, 0, kRead, 2, 1020) == kA, "the read still gets it (port 695 lost it)");
    Check(l.Poll(0, 0, kRead, 3, 1040) == 0, "once");
  }
  {
    ButtonLatch l;
    Check(l.Poll(kA, kA, kRead, 1, 1000) == 0, "held at the read: no latch");
    Check(l.Poll(0, 0, kRead, 2, 1033) == 0, "let go after a read that saw it: no tap");
    Check(l.Poll(kA | kB, kB, kRead, 3, 1066) == kA, "a tap beside a held button");
  }
  {
    ButtonLatch l;
    l.Poll(0, 0, kRead, 1, 1000);
    l.Poll(kA, 0, kOther, 1, 1010);
    for (int64_t t = 1020; t < 2000; t += 16) l.Poll(kB, kB, kOther, 1, t);  // the game does not read; B is held
    Check(l.Poll(kB, kB, kRead, 1, 2000) == 0, "an old tap is forgotten, whatever else was held since");
    l.Poll(kA, 0, kOther, 1, 2010);
    Check(l.Poll(0, kB, kRead, 2, 2090) == kA, "one of 80 ms ago (12 frames a second) is not");
    Check(l.Poll(0, kB, kRead, 2, 2195) == 0, "the frame stands still (loading): let go after 100 ms");
    l.Poll(kA, 0, kOther, 3, 2200);
    l.Clear(kB);
    Check(l.Poll(0, 0, kRead, 3, 2201) == 0, "nothing after Clear");
  }
  {
    FlickLatch f;
    int32_t x = 0, y = 0;
    f.Sample(30000, 0, 1000), f.Sample(25000, 0, 1005);
    Check(!f.Poll(x, y, kOther, 1, 1010) && x == 0, "another poll shows no flick yet");
    Check(f.Poll(x, y, kRead, 2, 1020) && x == 30000 && y == 0 && f.new_flick(), "the read gets its furthest point");
    x = 100, y = 0;
    Check(f.Poll(x, y, kRead, 2, 1022) && x == 30000 && !f.new_flick(), "also the frame's second read");
    x = 100;
    Check(!f.Poll(x, y, kRead, 3, 1050) && x == 100, "gone with the next frame");
    f.Sample(20000, 0, 1060);
    Check(!f.Poll(x, y, kRead, 4, 1066), "61 % is no flick");
    f.Sample(0, 32000, 1070);
    x = 0, y = 32000;
    Check(!f.Poll(x, y, kRead, 5, 1080) && y == 32000, "still held out: the stick as it is");
    x = 0, y = 0;
    f.Sample(0, 32000, 1085);
    Check(!f.Poll(x, y, kRead, 6, 1100), "back from a push the game saw: no flick");
    f.Sample(-32000, 0, 1110);
    Check(!f.Poll(x, y, kRead, 7, 1300), "an old one is forgotten");
    f.Sample(-32000, 0, 1310);
    Check(f.Poll(x, y, kRead, 8, 1320) && x == -32000, "a new one is not");
    x = 32767, y = 0;
    Check(!f.Poll(x, y, kRead, 8, 1325) && x == 32767, "a real push in the same frame wins");
  }
  if (failures == 0) std::printf("latch_rule_test: ok\n");
  return failures ? 1 : 0;
}
