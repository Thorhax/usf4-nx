// Port 1215 (fh1-nx, KazekiKitten): render/dynamic_budget.h, frame generation's part of dynamic resolution's budget.
//   clang++ -std=c++20 -O2 -static -I app/src tools/tests/dynamic_budget_test.cpp -o t && ./t
#include "renut_engine/gpu/render/dynamic_budget.h"

#include <cmath>
#include <cstdio>
#include <limits>

using namespace renut::dynamic_budget;
static int bad = 0;
static void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAILED: %s\n", what);
    ++bad;
  }
}
static bool Near(double a, double b) { return std::fabs(a - b) < 1e-6; }

int main() {
  // Off: the budget to the bit, whatever it is.
  for (const double b : {5.0, 10.0, 16.6, 34.5, 60.0, 200.0})
    for (const int fps : {0, 20, 25, 30})
      for (const double ms : {0.0, -1.0, std::numeric_limits<double>::quiet_NaN()})
        Check(BudgetLess(b, fps, ms) == b, "no time: the budget as it is");
  Check(Near(BudgetLess(34.5, 30, 5.13), 29.37), "30 x 2: the base's budget less the chain");
  Check(Near(BudgetLess(34.5, 25, 5.0), 35.0), "25 x 2: the longer frame's");
  Check(Near(BudgetLess(34.5, 20, 5.0), 45.0), "20 x 2");
  Check(Near(BudgetLess(16.0, 30, 5.0), 1000.0 / 30.0 - 5.0), "a 60 fps game held at 30");
  Check(Near(BudgetLess(48.0, 30, 6.0), 42.0), "a CPU side longer than the held frame");
  Check(Near(BudgetLess(34.5, 0, 5.0), 29.5), "no pace known");
  // More generation never gives more, and it stays usable.
  for (double b = 5.0; b < 80.0; b += 0.7)
    for (const int fps : {0, 20, 25, 30}) {
      double last = 1e9;
      for (double ms = 0.1; ms < 60.0; ms += 0.3) {
        const double v = BudgetLess(b, fps, ms);
        Check(v <= last && v >= std::min(b, 10.0), "falls, never under 10 ms or a lower budget");
        last = v;
      }
    }
  // The averages: a time that cannot be one is left out.
  Check(Smooth(0.0f, 5.0) == 5.0f, "the first is the average");
  Check(Smooth(4.0f, 0.0) == 4.0f && Smooth(4.0f, 80.0) == 4.0f && Smooth(4.0f, std::nan("")) == 4.0f, "left out");
  float v = 2.0f;
  for (int i = 0; i < 60; ++i)
    v = Smooth(v, 6.0);
  Check(std::fabs(v - 6.0f) < 0.01f, "follows within two seconds");
  // Running: a real frame lately, and the chain measured.
  FrameGeneration g;
  const int64_t t = 1'000'000'000'000;
  Check(RunningMs(g, t) == 0.0, "never ran");
  g.shown_ms = 0.8f;
  g.last_ns = t;
  Check(RunningMs(g, t) == 0.0, "not measured yet");
  g.chain_ms = 4.0f;
  Check(Near(RunningMs(g, t + 40'000'000), 4.8) || std::fabs(RunningMs(g, t + 40'000'000) - 4.8) < 1e-5, "running");
  Check(RunningMs(g, t + 300'000'000) == 0.0, "stopped a quarter of a second ago");
  g.last_ns = 0;
  Check(RunningMs(g, t) == 0.0, "no generator");

  // Port 1224. All of it: the same number, to the bit, as the governor's own product.
  for (const double r : {0.5, 540.0 / 720.0, 612.0 / 576.0, 1.0, 4.0 / 3.0})
    for (const double ms : {8.3, 28.7, 46.1})
      Check(Predicted(ms, r, 1.0) == ms * r * r, "share 100 %: as before");
  Check(Near(Predicted(43.6, 0.7, 0.35), 43.6 * (0.65 + 0.35 * 0.49)), "35 %");
  Check(Near(Predicted(30.0, 0.5, 0.0), 30.0), "nothing follows the pixels");
  for (const double r : {0.75, 0.9, 1.2})
    for (const double share : {0.05, 0.35, 0.8, 1.0})
      Check(std::fabs(MeasuredShare(30.0, Predicted(30.0, r, share), r) - share) < 1e-9, "the share measured back");
  Check(MeasuredShare(30.0, 31.0, 0.75) < 0.0 && MeasuredShare(30.0, 10.0, 0.75) < 0.0, "another scene: not told");
  Check(MeasuredShare(30.0, 29.9, 0.99) < 0.0 && MeasuredShare(0.0, 10.0, 0.5) < 0.0, "too small a change, no time");

  Check(Near(TargetFrameMs(34.5, 0, false), 100.0 / 3) && Near(TargetFrameMs(32.0, 0, false), 100.0 / 3) &&
            Near(TargetFrameMs(15.5, 0, false), 50.0 / 3) && Near(TargetFrameMs(48.0, 0, false), 50.0), "whole refreshes");
  Check(Near(TargetFrameMs(15.5, 25, true), 40.0) && Near(TargetFrameMs(32.0, 25, false), 100.0 / 3), "frame generation's");
  const double t30 = 1000.0 / 30.0;
  // Their log: 31.7 ms busy and 5.8 ms of gaps, a budget of 32: the frame was 37.7 ms and nothing was done.
  const double b = FrameAwareBudget(32.0, t30, 37.7, 31.7, 20.0);
  Check(b < 31.7 && b > 26.0, "their case: the GPU's time is over it now");
  Check(FrameAwareBudget(32.0, t30, 33.4, 31.7, 20.0) == 32.0, "the refresh is met: as it is");
  Check(FrameAwareBudget(32.0, t30, 45.0, 31.7, 44.0) == 32.0, "the CPU holds the frame: as it is");
  Check(FrameAwareBudget(32.0, t30, 400.0, 31.7, 20.0) == 32.0, "a loading screen: as it is");
  for (const double target : {50.0 / 3, t30, 50.0})
    for (double budget = target * 0.6; budget < target * 1.5; budget += 0.9) {
      double last = budget;
      for (double frame = target; frame < 119.0; frame += 0.25) {
        const double v = FrameAwareBudget(budget, target, frame, frame - 2.0, 0.0);  // (the gap stays 2 ms)
        Check(v <= last + 1e-9 && v >= std::min(budget, 0.54 * target) - 1e-9, "falls with the miss, to its floor");
        Check(last - v < 0.25 * budget, "no cliff");
        last = v;
      }
    }
  StepUpWait w;
  Check(w.wait_s == 0.0, "no wait before the first");
  w.WentDown(100.0);
  Check(w.wait_s == 30.0, "30 s after a step down");
  double at = 100.0;
  for (const double want : {60.0, 120.0, 240.0, 240.0}) {
    at += w.wait_s;
    w.WentUp(at);
    w.WentDown(at + 5.0);
    Check(w.wait_s == want, "twice as long after a wrong step up, 240 s at most");
  }
  w.WentUp(at + 300.0);
  w.WentDown(at + 400.0);
  Check(w.wait_s == 30.0, "a step up that held: from the start");
  // Port 1766: a budget of its own while the game presents at every refresh.
  Check(KeyBudget(31.0, 15.4, 1) == 15.4, "60 frames a second: its own");
  for (const uint32_t interval : {0u, 2u, 4u, 0x80000000u})
    Check(KeyBudget(31.0, 15.4, interval) == 31.0, "any other pace, or none given: the key's");
  for (const uint32_t interval : {0u, 1u, 2u})
    Check(KeyBudget(34.5, 0.0, interval) == 34.5, "none set: as before");
  std::printf(bad ? "%d failed\n" : "dynamic_budget_test: OK\n", bad);
  return bad != 0;
}
