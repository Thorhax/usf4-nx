// tabletennis-nx (2026-12-29): backend/late_slack.h (tt_late_input_frames), alone and in a model of a 60 Hz game with a long frame at every hit.
// Build: clang++ -std=c++20 -O2 -static -w -I app/src tools/tests/late_slack_test.cpp -o late_slack_test && ./late_slack_test
#include "renut_engine/gpu/backend/late_slack.h"

#include <cstdio>
#include <deque>
#include <random>

using renut::gpu::LateSlack;
static int faults = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAULT line %d: %s\n", __LINE__, #c); ++faults; } } while (0)

constexpr uint64_t kRefresh = 16667, kMargin = 2000, kCeiling = 13333;

// The rule as it was: the least of 16 frames' wait and delay.
struct Old {
  uint64_t s[16] = {}; unsigned at = 0, n = 0;
  void Frame(uint64_t w, uint64_t d, uint64_t, uint64_t) { s[at] = w + d; at = (at + 1) % 16; n += n < 16; }
  uint64_t Delay(uint64_t m, uint64_t c) const { uint64_t l = UINT64_MAX; for (auto x : s) l = std::min(l, x); return n < 16 ? 0 : l > m ? std::min(l - m, c) : 0; }
};
struct Told { unsigned late = 0; uint64_t delay = 0; };
// A game whose frame takes 'work', and 'hit' more every 'every' frames; a frame is shown at the refresh after it is done.
template <typename Rule> Told Play(Rule &rule, uint64_t work, uint64_t hit, unsigned every, unsigned frames) {
  Told t; uint64_t now = 0, last = 0, usual = 0;
  for (unsigned n = 0; n < frames; ++n) {
    const uint64_t delay = rule.Delay(kMargin, kCeiling);
    const uint64_t done = now + delay + work + (every && n % every == every - 1 ? hit : 0);
    const uint64_t shown = (done + kRefresh - 1) / kRefresh * kRefresh;
    const uint64_t took = shown - last;
    if (n >= 1200) { t.late += took > kRefresh + 1000; t.delay += delay; }
    rule.Frame(shown - done, delay, took, usual);
    usual = usual ? usual + (int64_t(took) - int64_t(usual)) / 16 : took;
    last = now = shown;
  }
  t.delay /= frames - 1200;
  return t;
}

int main() {
  // The least of the last frames, whole parts at a time, against every frame kept.
  std::mt19937 r(7);
  for (uint32_t keep : {16u, 160u, 600u, 1000u}) {
    LateSlack s; s.Remember(keep); std::deque<uint64_t> all; const uint32_t part = keep / 16;
    for (uint32_t n = 0; n < 20000; ++n) {
      const uint64_t w = r() % 9000, d = r() % 5000, took = kRefresh + r() % 12000, usual = r() % 8 ? kRefresh : 0;
      s.Frame(w, d, took, usual);
      const uint64_t late = usual && took > usual + 1000 ? took - usual : 0;
      all.push_back(w + d > late ? w + d - late : 0);
      const uint32_t have = 15 * part + n % part + 1; while (all.size() > have) all.pop_front();
      const uint64_t least = *std::min_element(all.begin(), all.end());
      const uint64_t want = n + 1 < 16 ? 0 : least > 100 ? std::min<uint64_t>(least - 100, 3000) : 0;
      if (s.Delay(100, 3000) != want) { CHECK(!"the least of what is remembered"); break; }
    }
  }
  // Calm: the delay is all the time there is, less the margin, as before.
  { Old o; LateSlack s; s.Remember(600);
    const Told a = Play(o, 8000, 0, 0, 6000), b = Play(s, 8000, 0, 0, 6000);
    CHECK(a.late == 0 && b.late == 0); CHECK(a.delay == b.delay && b.delay == kRefresh - 8000 - kMargin); }
  // A hit every 90 frames that would fit without a delay: the old rule makes it late each time, this one never.
  { Old o; LateSlack s; s.Remember(600);
    const Told a = Play(o, 8000, 7000, 90, 6000), b = Play(s, 8000, 7000, 90, 6000);
    std::printf("hits that fit:      old %u late, delay %llu us; new %u late, delay %llu us\n", a.late, (unsigned long long)a.delay, b.late, (unsigned long long)b.delay);
    CHECK(a.late > 40); CHECK(b.late == 0); }
  // Hits that fit in part: some of the delay is left.
  { LateSlack s; s.Remember(600); const Told b = Play(s, 6000, 4000, 90, 6000);
    CHECK(b.late == 0 && b.delay == kRefresh - 10000 - kMargin); }
  // A long frame every 5 s that never fits: late once each time, whatever the rule, and no delay is given beside it.
  { LateSlack s; s.Remember(600); const Told b = Play(s, 8000, 12000, 300, 6000);
    std::printf("cuts that never fit: new %u late, delay %llu us\n", b.late, (unsigned long long)b.delay); CHECK(b.late == 16 && b.delay == 0); }
  // Forgotten after the time remembered.
  { LateSlack s; s.Remember(160); for (int i = 0; i < 200; ++i) s.Frame(9000, 0, kRefresh, kRefresh);
    CHECK(s.Delay(kMargin, kCeiling) == 7000); s.Frame(0, 7000, kRefresh + 9000, kRefresh); CHECK(s.Delay(kMargin, kCeiling) == 0);
    for (int i = 0; i < 149; ++i) s.Frame(9000, 0, kRefresh, kRefresh); CHECK(s.Delay(kMargin, kCeiling) == 0);
    for (int i = 0; i < 12; ++i) s.Frame(9000, 0, kRefresh, kRefresh); CHECK(s.Delay(kMargin, kCeiling) == 7000); }
  std::printf(faults ? "%d FAULTS\n" : "late_slack_test: ok\n", faults);
  return faults != 0;
}
