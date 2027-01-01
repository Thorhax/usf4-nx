// Port 1765 (svr2007-nx, 2026-12-27), the real header app/src/renut_engine/step_keeper_rule.h, with a console played by numbers: a step
// with its picture takes 'seen' ms, one without 'bare' ms, and the limiter waits until a step's time is up.
// Build: clang++ -std=c++20 -O2 -I app/src tools/tests/step_keeper_rule_test.cpp && ./a.out
#include "renut_engine/step_keeper_rule.h"

#include <cstdio>
#include <functional>

namespace {
int g_bad = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++g_bad;
  }
}
struct Run {
  double speed = 0;  // the steps' own time over the clock's
  int unseen = 0, twice = 0;
};
Run Play(double fps, double limiter_ms, int steps, const std::function<double(int, bool)>& work) {
  renut::StepKeeper k;
  const double step = 1000.0 / fps;
  double clock = 0, last = 0;
  bool unseen = false;
  Run r;
  for (int i = 0; i < steps; ++i) {
    clock += work(i, unseen);
    if (!k.Late(clock - last, step) && clock - last < limiter_ms)
      clock = last + limiter_ms;  // renutFrameLimit, or the display's refresh
    const bool next = k.Release(clock - last, step);
    last = clock;
    r.unseen += next;
    r.twice += next && unseen;
    unseen = next;
  }
  r.speed = steps * step / clock;
  return r;
}
}  // namespace

int main() {
  const double k60 = 1000.0 / 60.0;
  // On time: never a step without its picture, whatever the display's exact rate.
  for (const double refresh : {k60, 1000.0 / 59.94, 1000.0 / 59.96, 1000.0 / 60.05}) {
    const Run r = Play(60, refresh, 100000, [](int, bool) { return 9.0; });
    Check(r.unseen == 0 && r.speed > 0.998 && r.speed < 1.002, "a console in time shows every step");
  }
  // 45 frames a second: the game keeps its speed, never two unseen in a row.
  const Run slow = Play(60, k60, 20000, [](int, bool unseen) { return unseen ? 8.0 : 22.0; });
  Check(slow.speed > 0.99 && slow.speed < 1.005 && slow.unseen > 5000 && slow.twice == 0, "22 ms a picture: full speed");
  // A rare late step is made up for by the steps after it, without leaving one out.
  const Run late = Play(60, k60, 20000, [](int i, bool) { return i % 100 == 50 ? 26.0 : 10.0; });
  Check(late.unseen == 0 && late.speed > 0.995, "one late step in a hundred");
  // Too slow for one in two: as fast as that gives, no more.
  const Run heavy = Play(60, k60, 5000, [](int, bool unseen) { return unseen ? 10.0 : 40.0; });
  Check(heavy.twice == 0 && heavy.speed > 0.6 && heavy.speed < 0.75, "40 ms a picture: every second step");
  // Loading: a hitch is not made up for, and the steps after it are all shown.
  int shown_after = 0;
  {
    renut::StepKeeper k;
    for (int i = 0; i < 100; ++i)
      k.Release(i % 2 ? 30.0 : 20.0, k60);
    k.Release(500.0, k60);
    Check(k.behind_ms() == 0.0, "a hitch is forgotten");
    while (shown_after < 100 && !k.Release(30.0, k60))
      ++shown_after;
  }
  Check(shown_after >= renut::StepKeeper::kCalmSteps - 2 && shown_after < 100, "the steps after a hitch are shown");
  // At 30 steps a second a step of 60 ms is late, not a hitch.
  const Run thirty = Play(30, 1000.0 / 30.0, 5000, [](int, bool unseen) { return unseen ? 15.0 : 45.0; });
  Check(thirty.speed > 0.99 && thirty.twice == 0 && thirty.unseen > 0, "30 steps a second");
  {
    renut::StepKeeper k;
    Check(!k.Release(-1.0, k60) && k.behind_ms() == 0.0, "a clock that went back");
  }
  std::printf("step_keeper_rule_test: %s (22 ms: speed %.3f, %d of 20000 unseen)\n", g_bad ? "FAIL" : "PASS", slow.speed, slow.unseen);
  return g_bad ? 1 : 0;
}
