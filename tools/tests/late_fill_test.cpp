// Port 1030: rex/audio/late_fill.h (Street12-NX): the output buffers that wait for the game's frames, and the kick thread.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/late_fill_test.cpp -o lft && ./lft
#include "rex/audio/late_fill.h"

#include <cstdio>
#include <vector>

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
  size_t index = 99;
  {
    LateBuffers<3> l;
    Check(!l.Hold(0, 100, 0, false) && l.count() == 0, "0 ms: filled at once, as before");
    Check(!l.Hold(0, 100, 32, true), "its frames are there: at once");
    Check(l.Hold(0, 100, 32, false) && !l.Take(131, 32, false, &index), "not there: it waits");
    Check(l.Take(120, 32, true, &index) && index == 0 && l.count() == 0, "until they come");
    Check(l.Hold(1, 200, 32, false) && l.Take(232, 32, false, &index) && index == 1, "or 32 ms are over");
    Check(!l.Take(300, 32, true, &index), "none waits: none to fill");
  }
  {
    LateBuffers<3> l;
    Check(l.Hold(2, 100, 32, false) && l.Hold(0, 110, 32, true), "behind one that waits the next waits too");
    Check(l.Take(111, 32, true, &index) && index == 2 && l.Take(111, 32, true, &index) && index == 0, "oldest first");
  }
  {
    LateBuffers<3> l;
    l.Hold(0, 100, 32, false), l.Hold(1, 100, 32, false), l.Hold(2, 100, 32, false);
    Check(l.count() == 3 && !l.Hold(0, 100, 32, false), "never more than there are");
    Check(l.Take(100, 32, false, &index) && index == 0 && !l.Take(100, 32, false, &index),
          "all wait: the device is silent, the oldest goes out as it is");
  }
  // A device of three buffers of 20 ms, a mixer that makes a frame every 5 ms, stops for a while and then catches up.
  for (int limit : {0, 32}) {
    for (int stall = 0; stall <= 30; stall += 5) {
      LateBuffers<3> l;
      std::vector<int> ends = {20, 40, 60};  // when the device is done with each
      int silent = 0, made = 0, used = 0;
      size_t next = 0;
      for (int now = 1; now < 2000; ++now) {
        if (now < 1000 || now >= 1000 + stall) made = now / 5;
        const auto ready = [&] { return made >= used + 4; };
        const auto fill = [&] {
          if (ready()) used += 4;
          else ++silent;
          ends.push_back((ends.empty() || ends.back() < now ? now : ends.back()) + 20);
        };
        while (l.Take(uint64_t(now), uint64_t(limit), ready(), &index)) fill();
        while (!ends.empty() && ends.front() <= now) {
          ends.erase(ends.begin());
          if (!l.Hold(next++ % 3, uint64_t(now), uint64_t(limit), ready())) fill();
        }
      }
      if (limit) Check(silent == 0, "a mixer up to 30 ms late leaves no hole");
      else if (stall == 30) Check(silent > 0, "without the wait it does");
    }
  }
  Check(ClientReady(4, 0, 4) && !ClientReady(3, 0, 4) && !ClientReady(3, 7, 4), "a client that plays needs a whole buffer");
  Check(ClientReady(0, 8, 4), "one that gave nothing for two buffers holds nobody up");
  Check(KickThreadPriority(0x2D, 0x3B, 7) == 0x2D, "raised");
  Check(KickThreadPriority(0x32, 0x2D, 7) == 0 && KickThreadPriority(0x32, 0x32, 7) == 0, "never lowered");
  Check(KickThreadPriority(0, 0x3B, 7) == 0 && KickThreadPriority(0x10, 0x3B, 7) == 0, "0, or out of the range: as it is");
  Check(KickThreadPriority(0x2D, 0x3B, 8) == 0 && KickThreadPriority(0x2D, -1, 7) == 0, "not on the system core, nor unknown");
  if (failures == 0) std::printf("late_fill_test: ok\n");
  return failures ? 1 : 0;
}
