// Port 1311 (PES18-NX, 2026-12-27): app/src/renut_engine/pacing_margin.h: a display of 60 Hz, a game that releases a frame a refresh and
// presents it after a time with some jitter, and a late frame that left the releases at every place in the refresh. Counted: images never
// shown (a newer one was ready at the same refresh) and refreshes that had none, once the steering had its time.
//   clang++ -std=c++20 -I app/src/renut_engine tools/tests/pacing_margin_test.cpp -o t && ./t
#include <algorithm>
#include <cstdio>
#include <limits>
#include <random>

#include "pacing_margin.h"

static int failed = 0;
#define CHECK(x) \
  do { if (!(x)) { ++failed; std::printf("FAILED line %d: %s\n", __LINE__, #x); } } while (0)

using banjo::display_sync::PacingMargin;
constexpr double kPeriod = 16.6667;

struct Result {
  int lost = 0, repeats = 0;
  uint64_t moves = 0;
  double margin = 0;
};

// 'place': where in the refresh the releases stand at the start (ms). target 0: not steered.
static Result Run(double place, double work_ms, double jitter_ms, double target_ms, uint32_t seed, int frames = 6000) {
  std::mt19937 rng(seed);
  std::uniform_real_distribution<double> jitter(-jitter_ms, jitter_ms);
  PacingMargin margin;
  Result r;
  double release = place, step = 0, last_present = 0;
  double pending[8];
  int waiting = 0;
  for (int refresh = 1; refresh < frames; ++refresh) {
    const double now = refresh * kPeriod;
    while (release + work_ms - jitter_ms <= now && waiting < 8) {  // the frames that may be ready by this refresh
      const double present = std::max(release + work_ms + jitter(rng), last_present);
      last_present = present;
      pending[waiting++] = present;
      release += kPeriod + step;
    }
    int ready = 0;
    while (ready < waiting && pending[ready] <= now) ++ready;
    if (refresh > 1500) {
      r.lost += std::max(ready - 1, 0);
      r.repeats += ready == 0;
    }
    if (ready && target_ms > 0) step = double(margin.AtRefresh(now - pending[ready - 1], kPeriod, target_ms)) / 1e6;
    std::copy(pending + ready, pending + waiting, pending);
    waiting -= ready;
  }
  r.moves = margin.moves();
  r.margin = margin.ms();
  return r;
}

int main() {
  int old_bad = 0, old_worst = 0, new_worst = 0;
  for (int place = 0; place < 17; ++place) {
    for (const double work : {3.0, 9.0, 14.0, 22.0}) {
      const Result before = Run(place, work, 1.5, 0, 7 + place);
      const Result after = Run(place, work, 1.5, 8.0, 7 + place);
      old_bad += before.lost > 100;
      old_worst = std::max(old_worst, before.lost);
      // None, but for a place at the edge of what is left alone whose one move came late: crossing the refresh mixes a few.
      CHECK(after.lost <= (after.moves ? 10 : 0) && after.repeats <= after.lost + 1);
      new_worst = std::max(new_worst, after.lost);
      CHECK(after.moves <= 2);
      const double off = std::abs(std::remainder(after.margin - 8.0, kPeriod));
      CHECK(off <= PacingMargin::kStartMs + 0.5);
    }
  }
  std::printf("without the steering %d of 68 places lose over 100 of 4500 images, the worst %d; with it the worst loses %d\n", old_bad, old_worst,
              new_worst);
  CHECK(old_bad >= 8 && old_worst > 800);

  {  // a game slower than the display (its presents at any place): nothing is steered for long
    PacingMargin m;
    std::mt19937 rng(3);
    std::uniform_real_distribution<double> any(0, kPeriod);
    int moving = 0;
    for (int i = 0; i < 20000; ++i) moving += m.AtRefresh(any(rng), kPeriod, 8.0) != 0;
    CHECK(moving < 200);
  }
  {  // a place that cannot be moved (the releases are not followed): it gives up after two refreshes' worth and stays
    PacingMargin m;
    int moving = 0;
    for (int i = 0; i < 5000; ++i) moving += m.AtRefresh(1.0, kPeriod, 8.0) != 0;
    CHECK(moving > 300 && moving < 340 && m.moves() == 1 && !m.moving());
    // A new target is asked for: it tries again.
    for (int i = 0; i < 5000; ++i) moving += m.AtRefresh(1.0, kPeriod, 9.0) != 0;
    CHECK(m.moves() == 2);
  }
  {  // what makes no sense changes nothing
    PacingMargin m;
    CHECK(m.AtRefresh(5, 0, 8) == 0 && m.AtRefresh(5, -1, 8) == 0 && m.AtRefresh(5, kPeriod, -1) == 0);
    CHECK(m.AtRefresh(std::numeric_limits<double>::quiet_NaN(), kPeriod, 8) == 0);
    CHECK(m.AtRefresh(8, kPeriod, 8) == 0 && std::isfinite(m.ms()));
  }
  std::printf(failed ? "%d FAILED\n" : "all checks passed\n", failed);
  return failed != 0;
}
