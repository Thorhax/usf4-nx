// Port 2081: which copy of a frame the anti-aliasing follows (app/src/renut_engine/gpu/render/whole_picture_rule.h).
//   clang++ -std=c++20 -I app/src tools/tests/whole_picture_rule_test.cpp -o t && ./t
#include "renut_engine/gpu/render/whole_picture_rule.h"

#include <cstdio>

using banjo::renut_gpu::AaTurn;
using banjo::renut_gpu::WholePicture;

static int g_bad = 0;
static void Is(const char *what, bool ok) {
  if (!ok)
    ++g_bad, std::printf("WRONG: %s\n", what);
}

int main() {
  WholePicture w;
  // Play at the display's own size: the scene's copy waits, the last one is smoothed, once a frame.
  for (uint64_t f = 1; f < 200; ++f) {
    Is("play: the scene's copy waits", w.Take(f, true, false, false) == AaTurn::kWait);
    Is("play: the last copy now", w.Take(f, true, false, false) == AaTurn::kLast);
    Is("play: a third one as before", w.Take(f, true, false, false) == AaTurn::kAsBefore);
  }
  Is("nothing lost", w.lost == 0);
  // A menu's frame: its one copy, and a further one not.
  Is("menu", w.Take(200, false, false, false) == AaTurn::kLast);
  Is("menu, a second copy", w.Take(200, false, false, false) == AaTurn::kAsBefore);
  Is("back to play", w.Take(201, true, false, false) == AaTurn::kWait && w.Take(201, true, false, false) == AaTurn::kLast);
  // With an upscale: before it as before, and the last copy too.
  Is("scaled: first", w.Take(202, true, true, false) == AaTurn::kAsBefore);
  Is("scaled: last", w.Take(202, true, false, false) == AaTurn::kLastAgain);
  // TAA and FSR 3.1 do the scene themselves; a menu under them has a stand-in.
  Is("temporal", w.Take(203, true, false, true) == AaTurn::kAsBefore && w.Take(203, true, false, true) == AaTurn::kAsBefore);
  Is("temporal menu", w.Take(204, false, false, true) == AaTurn::kLast);
  // A frame whose last copy does not come: at most one frame without smoothing in 60.
  uint32_t without = 0;
  for (uint64_t f = 300; f < 900; ++f)
    without += w.Take(f, true, false, false) == AaTurn::kWait;
  Is("no last copy: as before nearly always", without <= 11 && w.lost >= 9);
  // It comes again: the last copy again, for good.
  uint32_t last = 0;
  for (uint64_t f = 1000; f < 1200; ++f) {
    const AaTurn a = w.Take(f, true, false, false), b = w.Take(f, true, false, false);
    Is("one of the two in every frame", (a == AaTurn::kAsBefore) != (b == AaTurn::kLast));
    last += b == AaTurn::kLast;
  }
  Is("found again", last > 130);
  std::printf(g_bad ? "%d wrong\n" : "whole_picture_rule_test: ok\n", g_bad);
  return g_bad != 0;
}
