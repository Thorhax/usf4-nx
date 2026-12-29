// Port 1121 (2026-12-26): renut_engine/frame_schedule.h.
//  - the rules: places a whole number of refreshes apart; a frame late by no more than catch_up goes at once and the next keeps its
//    place; a later one gives up whole refreshes; never before now, never held longer than a frame and a refresh; a moved
//    release (the queue drain), another cap, a grid that moves or jumps;
//  - a display that shows the images in order, one a refresh, fed by games with uneven frames: the limiter's own rule, the two
//    peers' (Enslaved-NX's schedule, Street12-NX's debt) and this one. This one repeats no more images than the limiter's and
//    Enslaved's, and at most one more in 10 s than Street12's at one refresh; well inside the cap all four are the same.
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/frame_schedule_test.cpp -o fst && ./fst
#include "renut_engine/frame_schedule.h"

#include <cstdio>
#include <functional>
#include <random>
#include <vector>

namespace ds = banjo::display_sync;

static int g_failures = 0;
#define CHECK(x) \
  do { \
    if (!(x)) { \
      std::printf("FAILED line %d: %s\n", __LINE__, #x); \
      ++g_failures; \
    } \
  } while (0)

constexpr uint64_t kMs = 1'000'000, kPeriod = 16'666'667, kStart = 1'000 * kPeriod;

static void Rules() {
  const ds::FrameSchedule::Grid grid{kStart, kPeriod};
  bool late = false;
  for (const uint64_t refreshes : {1ull, 2ull, 3ull}) {
    const uint64_t frame = refreshes * kPeriod;
    ds::FrameSchedule s;
    uint64_t at = s.Next(kStart + kMs, 0, refreshes, 12 * kMs, grid, &late);
    CHECK(at == kStart + kMs && late);  // the nearest place is just behind it
    at = s.Next(kStart + 5 * kMs, at, refreshes, 12 * kMs, grid, &late);
    CHECK(at == kStart + frame && !late);
    // 4 ms late: at once; the next one at its own place.
    at = s.Next(kStart + 2 * frame + 4 * kMs, at, refreshes, 12 * kMs, grid, &late);
    CHECK(at == kStart + 2 * frame + 4 * kMs && late);
    at = s.Next(at + 6 * kMs, at, refreshes, 12 * kMs, grid, &late);
    CHECK(at == kStart + 3 * frame && !late);
    // 14 ms late with 12 allowed: at once, from the refresh before it (its place still, nothing nearer is behind it).
    at = s.Next(kStart + 4 * frame + 14 * kMs, at, refreshes, 12 * kMs, grid, &late);
    CHECK(at == kStart + 4 * frame + 14 * kMs && late);
    // A load of 40 frames: at once, and the next one a frame after the last refresh before it.
    const uint64_t load = kStart + 44 * frame + 3 * kMs;
    at = s.Next(load, at, refreshes, 12 * kMs, grid, &late);
    CHECK(at == load && late);
    at = s.Next(load + kMs, at, refreshes, 12 * kMs, grid, &late);
    CHECK(at == kStart + 45 * frame && !late);
    // The queue drain released it a refresh later than told: the places move with it.
    at = s.Next(at + kPeriod + kMs, at + kPeriod, refreshes, 12 * kMs, grid, &late);
    CHECK(at == kStart + 46 * frame + kPeriod && !late);
    // Another cap: from now.
    at = s.Next(at + 2 * kMs, at, refreshes + 1, 12 * kMs, grid, &late);
    CHECK(at <= kStart + 46 * frame + kPeriod + 2 * kMs);
    // The grid 2 ms earlier (the phase's step back): the places move with it.
    const ds::FrameSchedule::Grid earlier{kStart - 2 * kMs, kPeriod};
    ds::FrameSchedule t;
    at = t.Next(kStart, 0, refreshes, 12 * kMs, grid, &late);
    at = t.Next(kStart + kMs, at, refreshes, 12 * kMs, earlier, &late);
    CHECK(at == kStart - 2 * kMs + frame);
    t.Reset();
    CHECK(t.Next(kStart + 100 * frame, at, refreshes, 12 * kMs, grid, &late) == kStart + 100 * frame);
  }
  // Whatever comes in: never before now, never more than a frame and a refresh later, on the grid unless late.
  std::mt19937_64 random(1121);
  ds::FrameSchedule s;
  uint64_t now = kStart, previous = 0;
  for (int i = 0; i < 200000; ++i) {
    const uint64_t refreshes = i / 1000 % 3 + 1, period = kPeriod + random() % 20000 - 10000;
    const ds::FrameSchedule::Grid g{now - random() % (3 * kPeriod), period};
    const uint64_t at = s.Next(now, previous, refreshes, random() % (34 * kMs), g, &late);
    CHECK(at >= now && at <= now + (refreshes + 1) * period);
    CHECK(late ? at == now : (at - g.point) % period == 0);
    if (g_failures > 5)
      return;
    previous = random() % 50 ? at + (random() % 30 ? 0 : kPeriod) : 0;
    now = std::max(at, previous) + random() % (random() % 100 ? 40 * kMs : 900 * kMs);
  }
}

// ---- The four rules in a game --------------------------------------------------------------------------------------
using Rule = std::function<uint64_t(uint64_t now, uint64_t previous, uint64_t refreshes)>;
constexpr ds::FrameSchedule::Grid kGrid{kStart, kPeriod};

// NextRelease as it is with the key off (banjo_display_sync_no_late_snap on, _multi off).
static uint64_t TodaysRule(uint64_t now, uint64_t previous, uint64_t refreshes) {
  const uint64_t frame = refreshes * kPeriod;
  if (previous && now >= previous + frame)
    return now;
  const uint64_t earliest = std::max(now, previous ? previous + frame - kPeriod / 2 : now);
  const uint64_t release = kStart + (earliest - kStart + kPeriod - 1) / kPeriod * kPeriod;
  if (previous && refreshes == 1 && release > previous + frame)
    return std::max(now, previous + frame);
  return release;
}
static Rule Street12(uint64_t cap) {  // its FrameDebt, at one refresh
  return [cap, owed = uint64_t(0)](uint64_t now, uint64_t previous, uint64_t refreshes) mutable {
    const uint64_t due = previous + refreshes * kPeriod;
    if (previous && now >= due) {
      owed = std::min(owed + std::min(now - due, cap), cap);
      return now;
    }
    if (previous && owed) {
      const uint64_t back = std::min({owed, due - now, kPeriod / 2});
      owed -= back;
      return due - back;
    }
    return TodaysRule(now, previous, refreshes);
  };
}
static Rule Enslaved(uint64_t cap) {
  return [cap, due = uint64_t(0)](uint64_t now, uint64_t previous, uint64_t refreshes) mutable {
    const auto grid = [](uint64_t t) { return kStart + (t - kStart + kPeriod / 2) / kPeriod * kPeriod; };
    due = grid(previous && due ? due + refreshes * kPeriod : now);
    if (now > due + cap)
      due = grid(now - kPeriod / 2);
    return std::max(now, due);
  };
}
static Rule Here(uint64_t cap) {
  return [cap, s = ds::FrameSchedule()](uint64_t now, uint64_t previous, uint64_t refreshes) mutable {
    bool late;
    return s.Next(now, previous, refreshes, cap, kGrid, &late);
  };
}

struct Result {
  double fps = 0, repeats = 0, uneven = 0;  // repeated and unevenly shown images, per 10 s
};
// 'seconds' of a game whose frames take 'work' ms +- 'spread', one in 'spike_every' 'spike' ms more. Its images are done
// 'after' ms past their frame's end and shown in order, one a refresh, three at most waiting (the game then waits).
static Result Play(const Rule &rule, uint64_t refreshes, double work, double spread, int spike_every, double spike) {
  std::mt19937 random(7);
  std::normal_distribution<double> normal(work, spread);
  constexpr uint64_t kSeconds = 600, kAfter = 5 * kMs;
  uint64_t now = kStart + 20 * kPeriod, previous = 0;
  std::vector<uint64_t> shown;  // the refresh each image was first shown at
  uint64_t last = 0;
  while (now < kStart + kSeconds * 1000 * kMs) {
    const uint64_t ready = (now + kAfter - kStart) / kPeriod + 1;
    last = std::max(last + 1, ready);
    shown.push_back(last);
    if (last > ready + 2)
      now = std::max(now, kStart + (last - 2) * kPeriod);
    previous = rule(now, previous, refreshes);
    double ms = std::max(2.0, normal(random));
    if (spike_every && random() % spike_every == 0)
      ms += spike;
    now = previous + uint64_t(ms * 1e6);
  }
  Result r;
  for (size_t i = 1; i < shown.size(); ++i) {
    const uint64_t gap = shown[i] - shown[i - 1];
    r.uneven += gap != refreshes;
    r.repeats += gap > refreshes ? gap - refreshes : 0;
  }
  r.fps = double(shown.size()) / double(kSeconds);
  r.repeats *= 10.0 / kSeconds;
  r.uneven *= 10.0 / kSeconds;
  return r;
}

static void Compare() {
  struct Case {
    const char *name;
    uint64_t refreshes;
    double work, spread;
    int spike_every;
    double spike;
  };
  const Case cases[] = {
      {"60 cap, light", 1, 11.0, 0.8, 0, 0},      {"60 cap, 15.5 +- 1.5", 1, 15.5, 1.5, 0, 0},
      {"60 cap, 16.3 +- 1.5", 1, 16.3, 1.5, 0, 0}, {"60 cap, 14 and spikes", 1, 14.0, 1.0, 20, 9},
      {"60 cap, 17.5 +- 1.5", 1, 17.5, 1.5, 0, 0}, {"30 cap, light", 2, 25.0, 1.5, 0, 0},
      {"30 cap, 32.5 +- 1.5", 2, 32.5, 1.5, 0, 0}, {"30 cap, 33.2 +- 1", 2, 33.2, 1.0, 0, 0},
      {"30 cap, 29 and spikes", 2, 29.0, 1.5, 20, 9}, {"30 cap, 36 +- 2", 2, 36.0, 2.0, 0, 0},
  };
  std::printf("%-24s %-22s %-22s %-22s %-22s\n", "fps / repeats / uneven", "today", "Enslaved 12", "Street12 16", "here 16");
  for (const Case &c : cases) {
    const auto play = [&](const Rule &rule) { return Play(rule, c.refreshes, c.work, c.spread, c.spike_every, c.spike); };
    const Result today = play(TodaysRule), enslaved = play(Enslaved(12 * kMs)), street = play(Street12(16 * kMs)),
                 here = play(Here(16 * kMs));
    std::printf("%-24s", c.name);
    for (const Result &r : {today, enslaved, street, here})
      std::printf(" %5.2f %6.1f %6.1f  ", r.fps, r.repeats, r.uneven);
    std::printf("\n");
    CHECK(here.fps >= today.fps - 0.05 && here.repeats <= today.repeats + 0.5);
    CHECK(here.repeats <= enslaved.repeats + 0.5);
    if (c.refreshes == 1)  // a game over the cap's time: the debt stays at its most, a place gives up a whole refresh (29.4, 28.8)
      CHECK(here.repeats <= street.repeats + 1.0);
    if (c.name[8] == 'l')
      CHECK(here.uneven == today.uneven && here.fps == today.fps);
  }
}

static void InOrder() {
  ds::InOrderCount count;
  for (const uint64_t finished : {1, 1, 0, 2, 0, 0, 9})
    count.Refresh(finished);
  CHECK(count.repeats == 2 && count.deepest == 3 && count.waiting == 2);
  count.NewReport();
  CHECK(count.repeats == 0 && count.deepest == 0 && count.waiting == 2);
}

int main() {
  Rules();
  InOrder();
  Compare();
  std::printf(g_failures ? "frame_schedule_test: %d FAILED\n" : "frame_schedule_test: PASS\n", g_failures);
  return g_failures != 0;
}
