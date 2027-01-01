// Port 1257: app/src/renut_engine/fps_window.h, the frames an FPS counter averages. Port 1691: against the vector of lengths it was.
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/fps_window_test.cpp -o fwt && ./fwt
#include "renut_engine/fps_window.h"

#include <cmath>
#include <cstdio>
#include <random>
#include <vector>

static int failures = 0;
static void Check(bool ok, const char *what) {
  if (!ok)
    std::printf("FAIL: %s\n", what), ++failures;
}

// The counter up to port 1691: the lengths, the oldest dropped; what is left adds up to the returned milliseconds.
static double KeepLastSecond(std::vector<int64_t> &ns, size_t most) {
  int64_t total = 0;
  for (int64_t f : ns)
    total += f;
  size_t old = 0;
  while (ns.size() - old > 1 && (total - ns[old] >= 1'000'000'000 || ns.size() - old > most))
    total -= ns[old++];
  ns.erase(ns.begin(), ns.begin() + std::ptrdiff_t(old));
  return double(total) / 1e6;
}

int main() {
  int64_t now = 123456789012345;
  FrameTimes times(now);
  std::vector<int64_t> before;
  FrameTimes::Window w = times.LastSecond(100);
  Check(!w.frames && w.ms == 0.0, "no frames");
  const auto run = [&](int frames, double each) {
    for (int i = 0; i < frames; ++i) {
      const int64_t length = int64_t(each * 1e6);
      times.Add(now += length);
      before.push_back(length);
      const double total = KeepLastSecond(before, 100);
      w = times.LastSecond(100);
      if (w.frames != int(before.size()) || w.ms != total)
        Check(false, "the same frames as the vector's");
    }
  };
  const auto fps = [&] { return 1000.0 * w.frames / w.ms; };
  run(300, 1000.0 / 60.0);
  Check(std::fabs(fps() - 60.0) < 0.1 && w.frames >= 59 && w.frames <= 62, "60 fps: about 60 frames");
  run(23, 1000.0 / 22.0);
  Check(std::fabs(fps() - 22.0) < 0.1, "down to 22 fps: right after a second");
  run(300, 1000.0 / 240.0);
  Check(w.frames == 100 && std::fabs(fps() - 240.0) < 0.5, "240 fps: 100 frames");
  run(1, 3000.0);
  Check(w.frames == 1 && std::fabs(fps() - 1.0 / 3.0) < 0.01, "a pause of 3 s stands alone");
  run(1, 20.0);
  Check(w.frames == 2, "and stays while the frames after it are less than a second");
  run(60, 20.0);
  Check(std::fabs(fps() - 50.0) < 0.1, "and is gone after a second");
  std::mt19937 random(1);
  for (int i = 0; i < 20000; ++i)
    run(1, random() % 50 == 0 ? double(random() % 2000) : 2.0 + double(random() % 400) / 10.0);
  if (failures)
    return std::printf("fps_window: %d failed\n", failures), 1;
  std::printf("fps_window: all pass\n");
  return 0;
}
