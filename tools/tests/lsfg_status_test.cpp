// Port 1118 (2026-12-26): backend/lsfg_status.h, the rates the FPS counter shows with frame generation: 60 shown and 30 real from
// alternate images, half-second windows; none while nothing is generated; a new start after a drain.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/lsfg_status_test.cpp -o lst && ./lst
#include "renut_engine/gpu/backend/lsfg_status.h"

#include <cmath>
#include <cstdio>

using renut::gpu::lsfg_status::RateWindow;

namespace {
int failures = 0;
void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
bool Near(float a, float b) { return std::fabs(a - b) < 0.6f; }
}  // namespace

int main() {
  constexpr uint64_t kFrame = 16'666'667;
  RateWindow w;
  uint64_t now = 5'000'000'000ull;
  int windows = 0;
  for (int i = 0; i < 600; ++i, now += kFrame)
    if (w.Add(now, i % 2 == 0)) {
      ++windows;
      Check(Near(w.shown(), 60.0f) && Near(w.real(), 30.0f), "30 x2: 60 shown, 30 real");
    }
  Check(windows >= 18 && windows <= 20, "a window every half second");
  windows = 0;
  for (int i = 0; i < 300; ++i, now += 2 * kFrame)
    if (w.Add(now, false) && ++windows > 1)  // (the first still holds the generated ones before it)
      Check(w.shown() == 0.0f && w.real() == 0.0f, "real frames only: the counter's own rate");
  // Port 2006: 24 real frames a second in 60 refreshes, every other real one left out for a picture nearer in time.
  windows = 0;
  for (int i = 0; i < 600; ++i, now += kFrame) {
    if (i % 5 == 0)
      w.LeftOut();
    if (w.Add(now, i % 5 != 4) && ++windows > 1)
      Check(Near(w.shown(), 60.0f) && Near(w.real(), 24.0f), "dynamic: the frames left out are the game's too");
  }
  w.Reset();
  Check(w.shown() == 0.0f && !w.Add(now, true), "after a drain the first image only starts a window");
  Check(!w.Add(now - 1, true), "a clock that went back starts again");
  now += 40'000'000'000ull;
  Check(w.Add(now, true) && w.shown() < 1.0f, "a pause of 40 s is no rate of 60");
  std::printf("lsfg_status_test: %s\n", failures ? "FAIL" : "PASS");
  return failures != 0;
}
