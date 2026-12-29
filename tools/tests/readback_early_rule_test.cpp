// Port 1255: the resolve readbacks given to the guest early (renut_engine/gpu/backend/readback_early_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/readback_early_rule_test.cpp -o readback_early_rule_test && ./readback_early_rule_test
#include "renut_engine/gpu/backend/readback_early_rule.h"

#include <algorithm>
#include <cstdio>
#include <random>
#include <vector>

using namespace renut::gpu;

static int bad = 0;
static void expect(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++bad;
  }
}

// A renderer of 'Slots' frames in flight: every frame's readbacks must be written once, in the frames' order, and never before
// the GPU has finished that frame.
template <uint32_t Slots> void Run(uint32_t seed) {
  std::mt19937 rng(seed);
  EarlyReadbacks<Slots> early;
  uint32_t frame_of[Slots] = {}, frame = 1, gpu_done = 0, written = 0, published = 0, total = 0, made = 0;
  bool has[Slots] = {};
  uint32_t recording = 0;
  const auto write = [&](uint32_t slot) {  // (as CompleteResolveReadbacksLocked: an empty list writes nothing)
    if (!has[slot])
      return;
    expect(frame_of[slot] <= gpu_done, "written before the GPU was done");
    expect(frame_of[slot] > written, "out of order");
    written = frame_of[slot];
    ++total;
    has[slot] = false;
  };
  for (int step = 0; step < 20000; ++step) {
    switch (rng() % 4) {
    case 0:  // the GPU gets on
      if (gpu_done + 1 < frame)
        ++gpu_done;
      break;
    case 1:  // a present: the frame submitted, the next slot waited for
      frame_of[recording] = frame++;
      has[recording] = rng() % 4 != 0;
      made += has[recording];
      early.Submitted(recording, has[recording]);
      recording = (recording + 1) % Slots;
      if (has[recording] || frame_of[recording]) {
        gpu_done = std::max(gpu_done, frame_of[recording]);
        early.Waited(recording);
        write(recording);
      }
      break;
    default:
      published += early.Look(
          recording,
          [&](uint32_t slot) {
            expect(slot != recording, "the slot being recorded is not looked at");
            expect(has[slot], "a frame without readbacks is not asked about");
            return frame_of[slot] <= gpu_done;
          },
          write);
      break;
    }
  }
  uint32_t left = 0;
  for (const bool h : has)
    left += h;
  expect(total + left == made, "each written once");
  expect(published > 100, "some are early");
}

int main() {
  for (uint32_t seed = 1; seed <= 20; ++seed) {
    Run<2>(seed);
    Run<3>(seed);
  }
  std::printf(bad ? "readback_early_rule_test: %d failed\n" : "readback_early_rule_test: ok\n", bad);
  return bad != 0;
}
