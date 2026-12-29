// Port 741: which frame caps the refresh grid holds and which the limiter's timer does (renut_engine/frame_cap_grid.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/frame_cap_grid_test.cpp -o frame_cap_grid_test && ./frame_cap_grid_test
#include "renut_engine/frame_cap_grid.h"

#include <cstdio>

int main() {
  using banjo::display_sync::CapRefreshes;
  int bad = 0;
  const auto check = [&](double hz, int cap, uint64_t timed, uint64_t before) {
    const uint64_t period = uint64_t(1e9 / hz), frame = 1'000'000'000ull / uint64_t(cap);
    const uint64_t got = CapRefreshes(frame, period, true), old = CapRefreshes(frame, period, false);
    if (got != timed || old != before) {
      std::printf("FAIL: cap %d at %.2f Hz: %llu (want %llu), key off %llu (want %llu)\n", cap, hz,
                  (unsigned long long)got, (unsigned long long)timed, (unsigned long long)old,
                  (unsigned long long)before);
      ++bad;
    }
  };
  for (const double hz : {60.0, 59.94, 59.9, 60.1}) {
    check(hz, 60, 1, 1);
    check(hz, 30, 2, 2);
    check(hz, 20, 3, 3);
    check(hz, 15, 4, 4);
    check(hz, 55, 0, 1);  // the menu's other steps: the timer, not 60 or 30
    check(hz, 50, 0, 1);
    check(hz, 45, 0, 1);
    check(hz, 35, 0, 2);
    check(hz, 25, 0, 2);
    check(hz, 120, 1, 1);  // faster than the display: the grid, as before
  }
  check(59.94, 40, 0, 1);  // 1.4985 refreshes
  check(60.0, 40, 0, 2);   // 1.5: rounded up to two refreshes, 30 frames a second
  check(120.0, 60, 2, 2);
  check(120.0, 40, 3, 3);
  check(120.0, 50, 0, 2);
  // Port 1761: the game's presentation interval as frames a second; one refresh only where it is asked for.
  using banjo::display_sync::IntervalFps;
  const struct {
    uint32_t interval;
    int off, on;
  } intervals[] = {{0, 0, 0}, {1, 0, 60}, {2, 30, 30}, {4, 20, 20}, {8, 15, 15}, {0x80000000u, 0, 0}, {3, 0, 0}};
  for (const auto &i : intervals)
    if (IntervalFps(i.interval, false) != i.off || IntervalFps(i.interval, true) != i.on) {
      std::printf("FAIL: interval %08X: %d and %d\n", i.interval, IntervalFps(i.interval, false), IntervalFps(i.interval, true));
      ++bad;
    }
  std::printf("frame_cap_grid_test: %s\n", bad ? "FAIL" : "PASS");
  return bad ? 1 : 0;
}
