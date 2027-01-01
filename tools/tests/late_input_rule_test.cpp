// Port 2041: rex/late_input_rule.h, whether the thread that reads the pad keeps a clock of its own, and with it the delay banjo_late_input
// gives (backend/render_thread.cpp LateInputDelay: the least slack of 16 frames less 2 ms, at most 80 % of a frame). A model of both kinds of
// game: 2014 FIFA World Cup Brazil's input thread (60 ticks a second, a tick missed is forgotten, a step every second tick) and a game whose
// thread reads, works and hands over the frame.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/late_input_rule_test.cpp -o lir && ./lir
#include "rex/late_input_rule.h"

#include <algorithm>
#include <cstdio>
#include <random>

using rex::latency::OwnClockRule;

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  failures += !ok;
}

struct Delay {  // render_thread.cpp
  uint64_t slack[16] = {};
  uint32_t at = 0, count = 0;
  void Note(uint64_t us) { slack[at++ % 16] = us, count = std::min(count + 1, 16u); }
  uint32_t Of(uint64_t interval) const {
    if (count < 16) return 0;
    const uint64_t least = *std::min_element(slack, slack + 16);
    return least > 2000 ? uint32_t(std::min(least - 2000, interval * 4 / 5)) : 0;
  }
};

struct Result {
  double steps_a_second = 0;
  uint64_t delayed = 0, frames = 0;
};
// A renderer that takes 'long_us' a frame from the sixth second on (16.7 ms before), with 6 ms of game work, and the ticking input thread.
Result Ticker(uint32_t long_us, bool rule_on, uint32_t seed) {
  std::mt19937 rng(seed);
  OwnClockRule rule;
  Delay delay;
  Result r;
  uint64_t swap = 0, tick = 5000, last = 0, until = 0, ticks = 0;
  uint32_t visits = 0, slept = 0;
  bool first = true, own = false;
  constexpr uint64_t kStart = 6'000'000, kEnd = 26'000'000;
  while (swap < kEnd) {
    const uint64_t frame = (swap < kStart ? 16'667 : long_us) + rng() % 400;
    const uint64_t next = swap + frame;
    while (tick < next) {
      visits += OwnClockRule::NewVisit(uint32_t(tick), uint32_t(last), uint32_t(until));
      last = tick;
      uint64_t t = tick;
      if (first) {
        first = false;
        const uint32_t us = rule_on && own ? 0 : delay.Of(frame);
        r.delayed += us > 0;
        slept = us, t += us;
        if (us) until = t;
      }
      if (tick >= kStart) ++ticks;
      tick = t + 16'667 - (t - 5000) % 16'667;  // the ticks missed are forgotten
    }
    delay.Note(frame > 6000 ? frame - 6000 : 0);
    own = rule.Frame(visits, slept);
    visits = slept = 0, first = true, swap = next, ++r.frames;
  }
  r.steps_a_second = double(ticks) / 2 / (double(kEnd - kStart) / 1e6);
  return r;
}
// The thread that makes the frames: one visit a frame, whatever the delay.
bool Maker(uint32_t frame_us, uint32_t seed, bool loading) {
  std::mt19937 rng(seed);
  OwnClockRule rule;
  bool own = false;
  for (int i = 0; i < 20'000; ++i) own |= rule.Frame(loading && i % 700 < 300 ? 0 : 1 + (i % 97 == 0), rng() % 3 ? rng() % frame_us : 0);
  return own;
}
}  // namespace

int main() {
  for (uint32_t us : {22'000u, 27'000u, 33'333u, 40'000u, 55'000u}) {
    const Result before = Ticker(us, false, us), now = Ticker(us, true, us);
    std::printf("     %u us a frame: %.1f steps a second put off as before, %.1f with the rule\n", us, before.steps_a_second, now.steps_a_second);
    Check(now.steps_a_second > 29.5, "a reader with a clock of its own keeps its steps");
    if (us >= 27'000) Check(before.steps_a_second < 27, "  (and lost them before: the model shows the fault)");
  }
  for (uint32_t us : {16'667u, 33'333u, 40'000u}) {
    Check(!Maker(us, us, false), "the thread that makes the frames is put off as before");
    Check(!Maker(us, us, true), "  with loading screens in between too");
  }
  {
    OwnClockRule rule;
    bool own = false;
    for (int i = 0; i < 16; ++i) own = rule.Frame(2, 0);
    Check(own, "two visits a frame over 16 frames: its own clock");
    int n = 0;
    while (rule.Frame(1, 0)) ++n;
    Check(n >= 599 && n < 620, "ten seconds with one a frame: trusted again");
    for (int i = 0; i < 100; ++i) own = rule.Frame(3, 9000);
    Check(own, "many visits speak for themselves, slept or not");
    for (int i = 0; i < 2000; ++i) own = rule.Frame(1, 0);
    for (int i = 0; i < 100; ++i) own = rule.Frame(1, 30'000);
    Check(!own, "frames slept through say nothing");
    Check(!OwnClockRule::NewVisit(30'500, 0, 30'000) && OwnClockRule::NewVisit(8000, 0, 0xFFFFFF00u) && !OwnClockRule::NewVisit(7999, 0, 0), "the other pads right behind a delay are the same visit");
    for (int i = 0; i < 40; ++i) own = rule.Frame(4'000'000'000u, 0);
    Check(own, "a visit count past a byte does not turn it round");
    for (int i = 0; i < 2000; ++i) own = rule.Frame(0, 0);
    Check(!own, "and back");
  }
  std::printf("late_input_rule_test: %s\n", failures ? "FAILED" : "all hold");
  return failures != 0;
}
