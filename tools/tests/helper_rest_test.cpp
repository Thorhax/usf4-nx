// Port 1733, driven by helper_rest_test.py: sdk/src/core/runahead.cpp and trail.cpp whole, as they stand (their prefetches and the look at a guest
// word taken out), on this PC with a small Switch in front of them: real threads, the clock, a futex. The game's threads here post, wait
// inside helper_rest::Blocked and come back, as xthread.cpp and xobject.cpp have them.
#include <malloc.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <random>
#include <string>
#include <thread>
#include <vector>

// ---- the small Switch
namespace rex { uint32_t g_core_mhz = 1963; }  // (port 1851: what rex::CoreMhz says)
using u32 = uint32_t; using u64 = uint64_t; using s64 = int64_t; using s32 = int32_t; using Handle = uint32_t; using Result = uint32_t;
struct Thread { Handle handle = 0; void (*main)(void*) = nullptr; void* arg = nullptr; std::atomic<uint64_t> slow{0}; };
#define R_SUCCEEDED(r) ((r) == 0)
#define R_FAILED(r) ((r) != 0)
enum { InfoType_ThreadTickCount = 25 };
constexpr Handle CUR_THREAD_HANDLE = 0xFFFF8000u;
static thread_local u64 t_clock = 0;  // what this thread read on the clock last
static u64 armGetSystemTick() { return t_clock = u64(std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch()).count()); }
static u64 g_second = 1000000000u;  // (port 1846's run: a tenth of it, so that every "second" of the helpers is one of these)
static u64 armGetSystemTickFreq() { return g_second; }
static u64 armTicksToNs(u64 t) { return t; }
static u64 armNsToTicks(u64 ns) { return ns; }
static std::atomic<uint64_t> g_quick{0};  // (port 1849's run: sleeps of 70 us, which nothing else asks for)
static std::atomic<uint64_t> g_naps{0}, g_long{0}, g_rings{0};  // sleeps by the clock, sleeps on a word, wake-ups asked of the kernel
static std::atomic<uint64_t> g_none{0};
static thread_local std::atomic<uint64_t>* t_slow = &g_none;  // a helper's sleeps in its slow rhythms (200 us or 400, then a millisecond; in the other 50, 70 or 100)
static void svcSleepThread(s64 ns) {
  g_naps.fetch_add(1);
  if (ns > 120000 && ns <= 1000000) t_slow->fetch_add(1);
  if (ns == 70000) g_quick.fetch_add(1);
  if (ns >= 3000000) return std::this_thread::sleep_for(std::chrono::nanoseconds(ns));
  const u64 until = armGetSystemTick() + u64(ns);
  while (armGetSystemTick() < until) std::this_thread::yield();
}
static Result threadCreate(Thread* t, void (*main)(void*), void* arg, void*, size_t, int, int) { t->main = main, t->arg = arg; return 0; }
static Result threadStart(Thread* t) { std::thread([t] { t_slow = &t->slow, t->main(t->arg); }).detach(); return 0; }
static Handle threadGetCurHandle() { static std::atomic<Handle> next{1}; thread_local Handle mine = next++; return mine; }
static Result svcSetThreadCoreMask(Handle, int, unsigned) { return 0; }
static std::mutex g_use;
static u64 g_used = 0, g_used_at = 0;
static u64 g_per_mille = 500;
// (under g_use) A game thread's time so far, as of the moment the asking thread read on the clock last; it never goes back. Not as of a clock read here:
// the helper reads the clock, then asks for the threads' times, and where the PC runs something else in between, a time read here is some ms too long. A
// "second" is 100 ms in port 1846's run and 56 % stands 4 below the mark there: 7 ms were enough for "a little below the mark they go on standing still" to fail.
static u64 Used() {
  if (t_clock > g_used_at) g_used += (t_clock - g_used_at) * g_per_mille / 1000, g_used_at = t_clock;
  return g_used;
}
static void EachUses(u64 per_mille) { armGetSystemTick(); std::lock_guard lock(g_use); Used(), g_per_mille = per_mille; }
static std::atomic<u64> g_helper_per_mille{0};  // (port 1900's run: what the trail's helper is said to use)
static u64 g_helper_used = 0, g_helper_at = 0;
static Result svcGetInfo(u64* out, int, Handle h, u64) {  // (every game thread uses half a core: the trail follows all it may)
  std::lock_guard lock(g_use);
  if (h == CUR_THREAD_HANDLE) {
    if (t_clock > g_helper_at) g_helper_used += (t_clock - g_helper_at) * g_helper_per_mille / 1000, g_helper_at = t_clock;
    *out = 1 + g_helper_used;  // (never 0: for that the run-ahead helper takes its passes by the clock, which on a busy PC are above its limit now and then)
    return 0;
  }
  *out = Used();
  return 0;
}
static unsigned RexSwitchProcessCoreMask() { return 15; }
static unsigned RexSwitchAppCoreMask() { return 7; }
static std::mutex g_futex;
static std::condition_variable g_futex_cv;
static uint32_t g_wakes = 0;  // (which wake it was: a sleeper leaves at any wake after it lay down)
static bool RexSwitchWaitIfEqual(volatile uint32_t* word, uint32_t value, int64_t ns) {
  std::unique_lock lock(g_futex);
  if (*word != value) return true;
  g_long.fetch_add(1);
  const uint32_t at = g_wakes;
  return g_futex_cv.wait_for(lock, std::chrono::nanoseconds(ns), [&] { return g_wakes != at; });
}
static void RexSwitchWakeAddress(volatile uint32_t*, int32_t) {
  g_rings.fetch_add(1);
  std::lock_guard lock(g_futex);
  ++g_wakes;
  g_futex_cv.notify_all();
}
static void* memalign(size_t align, size_t bytes) { return _aligned_malloc(bytes, align); }
static uint8_t g_memory[4096];
static const uint8_t* RexGmBase() { return g_memory; }
// ---- the settings and the log
struct Setting { template <typename... A> Setting& lifecycle(A...) { return *this; } };
namespace rex::cvar { enum class Lifecycle { kInitOnly }; }
#define REXCVAR_DEFINE_BOOL(n, v, ...) static bool FLAG_##n = v; static Setting set_##n = Setting()
#define REXCVAR_DEFINE_INT32(n, v, ...) int FLAG_##n = v; static Setting set_##n = Setting()
#define REXCVAR_DEFINE_STRING(n, v, ...) static std::string FLAG_##n = v; static Setting set_##n = Setting()
#define REXCVAR_DECLARE(t, n) extern int FLAG_##n
#define REXCVAR_GET(n) FLAG_##n
static std::atomic<uint32_t> g_verdicts{0};
template <typename... A> static void Said(const char* what, A&&...) { if (!std::strncmp(what, "[trail] judged", 14)) ++g_verdicts; }
#define REXLOG_INFO(...) Said(__VA_ARGS__)
#define REXLOG_WARN(...) Said(__VA_ARGS__)
namespace fmt { template <typename... A> std::string format(A&&...) { return {}; } }
struct PPCContext { uint32_t* trail; uint64_t* run_box; };
static void RexSwitchPerfSetThreadName(Handle, const char*) {}
extern "C" { int rex_runahead_ab_off_ = 0; uint32_t* rex_trail_idle_ring(void) noexcept; uint64_t* rex_runahead_idle_box(void) noexcept; }

#include "runahead.inc"
#include "trail.inc"

namespace hr = rex::helper_rest;
static int g_bad = 0;
static void Check(bool ok, const char* what) {
  if (!ok) ++g_bad, std::printf("WRONG: %s\n", what), std::fflush(stdout);
}
static u64 Us() { return armGetSystemTick() / 1000; }

// A guest thread: starts as XThread::Execute, does one piece of work at a time and waits for the next one, told or untold, ends as XThread::Exit.
struct Guest {
  PPCContext ctx{};
  std::mutex m;
  std::condition_variable cv;
  std::function<void(Guest&)> work;
  bool quit = false, busy = true, told = true;
  std::thread t;
  uint32_t ea = 0xA0000000u;
  explicit Guest(bool tells = true) : told(tells) {
    ctx.trail = rex_trail_idle_ring(), ctx.run_box = rex_runahead_idle_box();
    t = std::thread([this] {
      hr::ThreadStarts(&ctx);
      rex::trail::ThreadStarts(&ctx, "guest", g_memory);
      rex::runahead::ThreadStarts(&ctx, "guest");
      for (std::unique_lock lock(m);;) {
        busy = false;
        cv.notify_all();
        {
          const hr::Blocked blocked(told);
          cv.wait(lock, [&] { return busy || quit; });
        }
        if (quit) break;
        lock.unlock();
        work(*this);
        lock.lock();
      }
      rex::trail::ThreadEnds(&ctx);
      rex::runahead::ThreadEnds(&ctx);
      hr::ThreadEnds(&ctx);
    });
    Wait();
  }
  void Wait() { std::unique_lock lock(m); cv.wait(lock, [&] { return !busy; }); }
  void Do(std::function<void(Guest&)> f) { { std::lock_guard lock(m); work = std::move(f), busy = true; } cv.notify_all(); }
  ~Guest() { { std::lock_guard lock(m); quit = true; } cv.notify_all(); t.join(); }
  // One post (REX_PF_RUN) and one visit (REX_TRAIL): the word, then the place moved on.
  uint64_t* Post() {
    uint64_t* at = ctx.run_box;
    std::atomic_ref<uint64_t>(*at).store(uint64_t(1) << 32 | (ea += 64), std::memory_order_relaxed);
    std::atomic_ref<uint64_t*>(ctx.run_box).store(reinterpret_cast<uint64_t*>(reinterpret_cast<uintptr_t>(at + 1) & ~uintptr_t(rex::runahead::kRingBytes)), std::memory_order_relaxed);
    return at;
  }
  void Visit() {
    uint32_t* at = std::atomic_ref<uint32_t*>(ctx.trail).load(std::memory_order_relaxed);
    *at = (ea += 64) >> 6;
    std::atomic_ref<uint32_t*>(ctx.trail).store(reinterpret_cast<uint32_t*>(reinterpret_cast<uintptr_t>(at + 1) & ~(uintptr_t(rex::trail::kSize) * 4)), std::memory_order_release);
  }
};
static void Work(u64 us) { for (const u64 from = Us(); Us() - from < us;) std::this_thread::yield(); }
// Posts, and waits until the helper has read the post: how long that took, in us.
static u64 PostAndSee(Guest& g) {
  const u64 from = Us();
  uint64_t* const at = g.Post();
  while (std::atomic_ref<uint64_t>(*at).load(std::memory_order_acquire) && Us() - from < 400000) std::this_thread::yield();
  return Us() - from;
}
static void Sleep(int ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }
// A thread is back after a wait, works for 230 us and lets the helper hear of it (`see`: how long that took): whether the helper has kept its quick rhythm
// until then, a hundred times over, the middle one. By the sleeps it asks for, not by how long the thread waited for it: that was the check until the 28th
// of December (below 130 us), which a PC whose cores are all busy does not keep, whatever the helper does. Where the thread itself came late the helper may
// be slow again by right (300 us without a word): such a round is left out.
template <typename See>
static bool Awake(Guest& g, const Thread& helper, const See& see) {
  std::vector<u64> t, slow;
  for (int k = 0; k < 400 && t.size() < 100; ++k) {
    Sleep(2);
    u64 took = 0, late = 0, naps = 0;
    g.Do([&](Guest& me) {
      const u64 back = Us(), before = helper.slow;
      Work(230), late = Us() - back;
      took = see(me), naps = helper.slow - before;
    });
    g.Wait();
    if (late < 280) t.push_back(took), slow.push_back(naps);
  }
  const size_t kept = t.size();
  if (kept < 20) return false;
  std::sort(t.begin(), t.end()), std::sort(slow.begin(), slow.end());
  std::printf("230 us after the wait, %u rounds: found after %u us, %u slow sleeps (the middle ones)\n", unsigned(kept), unsigned(t[kept / 2]), unsigned(slow[kept / 2]));
  return !slow[kept / 2];
}

// The word itself, a hundred thousand times over: a helper that rests as soon as it may, and threads whose waits are a few instructions long.
static void Hammer() {
  static hr::Poster poster[2];
  hr::Bell& bell = hr::g_bells[hr::kTrail];
  std::atomic<bool> end{false};
  std::atomic<uint64_t> looks{0};
  for (hr::Poster& p : poster) hr::Wants(&p, hr::kTrail, true);
  uint32_t slept = 0;
  std::thread helper([&] {
    const auto now = [&] { hr::Still s; for (hr::Poster& p : poster) s.Add(&p); return s.Sum(); };
    while (!end.load()) {
      const uint64_t still = now();
      looks.fetch_add(1);
      if (still) hr::Rest(bell, still, now, [&](std::atomic<uint32_t>& word, uint32_t seen) {
        ++slept;
        const u64 from = Us();
        while (word.load(std::memory_order_relaxed) == seen && Us() - from < 300000) {}
      });
    }
  });
  std::atomic<uint32_t> late{0};
  std::vector<std::thread> game;
  for (hr::Poster& p : poster)
    game.emplace_back([&, me = &p] {
      hr::t_poster = me;
      std::mt19937 rng(uint32_t(me - poster) + 1);
      for (int k = 0; k < 60000 && late < 3; ++k) {
        { const hr::Blocked blocked; for (uint32_t n = rng() % (rng() % 4 ? 200 : 20000); n; --n) __asm__ volatile("" : : "r"(n)); }
        // back: the helper must look within a moment, whatever it was doing (while the other thread waits too, or not)
        const uint64_t seen = looks.load();
        const u64 from = Us();
        while (looks.load() == seen)
          if (Us() - from > 100000) { ++late; break; }
      }
      const hr::Blocked last;  // (it waits from here on)
      hr::t_poster = nullptr;
    });
  for (auto& t : game) t.join();
  end = true;
  hr::Ring(bell);
  helper.join();
  std::printf("the word: %u sleeps, %u wake-ups lost\n", slept, late.load());
  Check(late == 0, "a thread is back and the helper sleeps on");
  Check(slept > 200, "the helper sleeps between the waits' ends");  // (how many depends on what else the PC does)
}

// Port 1846: both helpers stand still while the game's threads together use less than memory_helpers_busy_pct of a core.
// Port 1852: somebody else's work, due every 7 ms, three steps each time.
static std::atomic<uint64_t> g_side_calls{0}, g_side_steps{0};
static std::vector<u64> g_side_late;
static u64 g_side_due = 0;
static uint64_t Side(uint64_t now) noexcept {
  static int steps = 0;
  g_side_calls.fetch_add(1);
  if (!g_side_due) g_side_due = now + 7000000;
  if (s64(g_side_due - now) > 0) return g_side_due - now;
  if (!steps) g_side_late.push_back(now - g_side_due);
  g_side_steps.fetch_add(1);
  if (++steps < 3) return 0;
  steps = 0, g_side_due = now + 7000000;
  return 7000000;
}

static void Spare() {
  const auto spare = [] { return hr::g_spare.load(); };
  {
    hr::Slack s;
    const auto say = [&](u64 used, uint32_t pct = 60) { return s.Second(used, 1000, pct); };
    Check(!say(100) && !say(100) && say(100) && say(100), "calm for three seconds");
    Check(say(560) && say(599), "a little below the mark: it stays as it is");
    Check(!say(600) && !say(100) && !say(560) && !say(100) && !say(100) && say(100), "busy at once, calm three in a row");
    Check(!say(100, 0) && !say(100) && !say(100) && say(100) && !s.Second(0, 0, 60), "no mark, no clock: never");
  }
  g_second = 100000000u;
  FLAG_memory_helpers_rest_us = 5000, FLAG_memory_helpers_busy_pct = 60;
  FLAG_memory_trail_ahead_by_clock = false;  // (port 1851)
  FLAG_memory_trail_judge_ms = 100, FLAG_memory_trail_judge_pairs = 4, FLAG_memory_trail_judge_every_s = 10;
  static rex::runahead::Rule rule;
  rule.step = 64, rule.count = 4, rule.offsets = 1, rule.mode = 0;
  rex::runahead::Rules(&rule, 1);
  rex::trail::GameWrites(nullptr, 0);
  EachUses(100);
  Guest a, b;
  const auto round = [&](Guest& g, int visits) { g.Do([=](Guest& me) { me.ea = 0xA0000000u; for (int i = 0; i < visits; ++i) me.Visit(); }), g.Wait(); };
  const auto trail_of = [&](Guest& g) -> rex::trail::One* { for (auto* one : rex::trail::g_trails) if (one && one->ctx.load() == &g.ctx) return one; return nullptr; };
  const auto play = [&](int ms) { for (int k = 0; k < ms; k += 20) round(a, 1000), a.Do([](Guest& me) { for (int i = 0; i < 20; ++i) me.Post(); }), a.Wait(), Sleep(20); };
  const auto until = [&](bool want, int ms) { for (int k = 0; k < ms && spare() != want; k += 10) Sleep(10); return spare() == want; };
  const auto counts = [&] { return trail_of(a)->follower.counts; };
  const auto asks = [&] { return rex::runahead::g_h.work[1].asks; };
  play(1500);
  Check(!spare() && trail_of(a) && counts().same > 1000 && asks() > 0, "before the judge's first look they work");
  Check(trail_of(a) && trail_of(a)->follower.ahead == 1500, "memory_trail_ahead_by_clock off: the same distance at any clock");
  play(1200);
  Check(until(true, 5000), "calm: they stand still");
  Check(g_verdicts >= 1, "the first look came first");
  Sleep(150);
  // They stand still: whatever the threads do nothing is read, nobody is woken, and they hardly look.
  const uint64_t entries = counts().entries, asked = asks();
  const uint32_t verdicts = g_verdicts;
  const uint64_t looks = g_naps + g_long, rings = g_rings;
  rex::trail::Beside(&Side);
  play(2500);
  a.Do([](Guest&) { Work(400000); }), a.Wait();  // (nor while one of them runs)
  Check(g_side_calls == 0, "nor is anybody else's work done");
  rex::trail::Beside(nullptr);
  std::printf("time to spare, 2.5 s: %u looks of both, %u wake-ups, %u visits read, %u verdicts\n", unsigned(g_naps + g_long - looks), unsigned(g_rings - rings),
              unsigned(counts().entries - entries), unsigned(g_verdicts - verdicts));
  Check(spare() && g_naps + g_long - looks < 200, "they hardly look");
  Check(g_rings - rings <= 2, "nobody wakes them");
  Check(counts().entries == entries && asks() == asked, "nothing is read or asked for");
  Check(g_verdicts == verdicts, "nothing is judged");
  {  // a thread's end does not wait for them
    EachUses(40);  // (there are seven of them now: at 10 % each they were busy together, for good at the 56 % below, if two of the helper's seconds ended in here)
    std::vector<std::unique_ptr<Guest>> more(5);
    for (auto& e : more) e = std::make_unique<Guest>();
    Sleep(120);
    std::vector<u64> ends;
    for (auto& e : more) { Sleep(20); const u64 from = Us(); e.reset(); ends.push_back(Us() - from); }
    std::sort(ends.begin(), ends.end());
    std::printf("a thread's end meanwhile: %u us (the middle one)\n", unsigned(ends[2]));
    Check(ends[2] < 15000, "a thread's end does not wait for a helper that stands still");
  }
  EachUses(280);  // (56 % together)
  Sleep(600);
  Check(spare(), "a little below the mark they go on standing still");
  // Busy: at once. What was written meanwhile is dropped, what comes now is read.
  const uint64_t before = counts().entries, asked_before = asks();
  EachUses(450);
  Check(until(false, 1000), "busy: they work again");
  Sleep(200);
  std::printf("busy again: %u old visits read, %u lines asked for by old posts\n", unsigned(counts().entries - before), unsigned(asks() - asked_before));
  Check(counts().entries == before && asks() == asked_before, "what was written meanwhile is not gone over");
  for (int k = 0; k < 4; ++k) round(a, 1000), Sleep(30);
  const uint64_t same = counts().same;
  round(a, 1000), Sleep(60);
  Check(counts().same - same > 900, "the round is known again");
  play(200);
  Check(asks() > asked_before, "posts are asked for again");
  EachUses(280);
  Sleep(900);
  Check(!spare(), "a little below the mark they go on working");
  // The A/B's off half: they work whatever the game's threads use.
  EachUses(100);
  Check(until(true, 4000), "calm again");
  Sleep(150);
  uint64_t at = counts().entries, as = asks();
  rex_runahead_ab_off_ = 5;
  Sleep(120), play(200);
  Check(counts().entries > at && asks() > as, "the A/B's off half: they work");
  Check(spare(), "(and the game has time to spare)");
  rex_runahead_ab_off_ = 0;
  Sleep(150);
  at = counts().entries, as = asks();
  play(200);
  Check(counts().entries == at && asks() == as, "its on half: they stand still");
}

// Port 1900: above its limit the trail's helper leaves the threads alone it asks nothing for: the first is followed as long as there is room for one, the
// other comes back behind a whole second below the limit, and each knows its place at once when it is followed again.
static void Held() {
  g_second = 100000000u;  // (a tenth: the limit's parts are 10 ms)
  FLAG_memory_helpers_rest_us = 5000, FLAG_memory_trail_judge = false;
  rex::trail::GameWrites(nullptr, 0);
  EachUses(300);
  Guest a, b;
  const auto trail_of = [&](Guest& g) -> rex::trail::One* { for (auto* one : rex::trail::g_trails) if (one && one->ctx.load() == &g.ctx) return one; return nullptr; };
  const auto round = [&](Guest& g, int visits) { g.Do([=](Guest& me) { me.ea = 0xA0000000u; for (int i = 0; i < visits; ++i) me.Visit(); }), g.Wait(); };
  // (each is said to use the same share of a core, and which one a little more turns round with every choice: the first is the one with twice the visits)
  uint64_t visits = 0;  // the first one's
  int of_a = 1000, of_b = 500, turned = 0;
  rex::trail::One* stays = nullptr;
  const auto play = [&](int ms) {
    for (const u64 until = Us() + u64(ms) * 1000; Us() < until; Sleep(2)) {
      round(a, of_a), round(b, of_b), visits += of_a;
      turned += stays && !std::atomic_ref<bool>(stays->first).load();
    }
  };
  play(900);
  Check(trail_of(a) && trail_of(b), "both have a trail");
  if (!trail_of(a) || !trail_of(b)) return;
  for (const u64 from = Us(); !trail_of(a)->first && Us() - from < 10000000;) play(100);  // (the first choice may have met them half started)
  Check(trail_of(a)->first, "the one with more visits is the first");
  stays = trail_of(a);
  rex::trail::One &one = *trail_of(a), &two = *trail_of(b);
  struct Now { uint64_t entries[2], asked[2], unseen[2], found[2]; };
  const auto now = [&] { Now n; int k = 0; for (rex::trail::One* o : {&one, &two}) n.entries[k] = o->follower.counts.entries, n.asked[k] = o->follower.counts.asked, n.unseen[k] = o->unseen, n.found[k++] = o->follower.counts.lost; return n; };
  const auto over = [&](int ms, const char* what) {
    const Now was = now();
    play(ms);
    Now is = now();
    for (int k = 0; k < 2; ++k) is.entries[k] -= was.entries[k], is.asked[k] -= was.asked[k], is.unseen[k] -= std::min(is.unseen[k], was.unseen[k]), is.found[k] -= was.found[k];
    std::printf("%s: the first: %u visits followed, %u not, %u new; the other: %u, %u, %u\n", what, unsigned(is.entries[0]), unsigned(is.unseen[0]), unsigned(is.found[0]),
                unsigned(is.entries[1]), unsigned(is.unseen[1]), unsigned(is.found[1]));
    return is;
  };
  Now n = over(300, "below the limit");
  Check(n.entries[0] > 2000 && n.entries[1] > 1000 && !n.unseen[0] && !n.unseen[1], "below the limit both are followed");
  g_helper_per_mille = 300;
  play(250);
  n = over(300, "far above it");
  Check(!n.entries[0] && !n.entries[1] && n.unseen[0] > 2000 && n.unseen[1] > 1000, "above the limit nobody is followed");
  const uint64_t looks = g_naps + g_long;
  a.Do([](Guest& g) { for (int k = 0; k < 200; ++k) g.Visit(), Work(1000); }), a.Wait();
  std::printf("a thread that runs for 200 ms meanwhile: %u looks of both\n", unsigned(g_naps + g_long - looks));
  g_helper_per_mille = 60;  // (the second above its limit goes by, then a second below it)
  // (watched from beside: this PC may take longer for a round than the limit for its parts)
  const uint64_t lost = one.follower.counts.lost, read = one.follower.counts.entries, made = visits;
  u64 first_at = 0, other_at = 0;
  std::atomic<bool> seen{false};
  std::thread watch([&] {
    for (const u64 from = Us(); !seen && Us() - from < 5000000; std::this_thread::yield()) {
      if (!first_at && !std::atomic_ref<bool>(one.held).load()) first_at = Us();
      if (!std::atomic_ref<bool>(two.held).load()) other_at = Us(), seen = true;
    }
    seen = true;
  });
  while (!seen) play(5);
  watch.join();
  std::printf("below the limit again: the other followed %d ms behind the first\n", int(s64(other_at - first_at) / 1000));
  Check(first_at && other_at && other_at >= first_at + 80000, "back below it the first thread comes first, the other a whole second later");
  play(40);
  Check(one.follower.counts.lost - lost < 200 && one.follower.counts.entries - read <= visits - made + 3000, "and its place is known at once, without what went by");
  n = over(300, "below the limit again");
  Check(n.entries[0] > 2000 && n.entries[1] > 1000 && !n.unseen[0] && !n.unseen[1] && n.found[0] < 100 && n.found[1] < 100, "and both as before");
  g_helper_per_mille = 300;
  play(900);
  Check(!turned, "the first stays the first");
  stays = nullptr;
  rex_runahead_ab_off_ = 10;
  play(250);
  n = over(300, "far above it, the A/B's off half");
  Check(n.entries[0] > 2000 && n.entries[1] > 1000 && !n.unseen[0] && !n.unseen[1] && !n.asked[0] && !n.asked[1], "in the off half they are followed all the same, and nothing is asked for");
  rex_runahead_ab_off_ = 0;
  // nobody is followed, and the other one is the busier now: its visits count all the same
  play(300);
  of_a = 300, of_b = 3000;
  for (const u64 from = Us(); !two.first && Us() - from < 10000000;) play(100);
  Check(two.first && !one.first, "a thread that is not followed can become the first");
}

int main(int argc, char** argv) {
  g_used_at = g_helper_at = armGetSystemTick();
  if (argc > 1 && !std::strcmp(argv[1], "held")) { Held(); std::fflush(stdout); std::_Exit(g_bad != 0); }
  if (argc > 1 && !std::strcmp(argv[1], "word")) { Hammer(); return g_bad != 0; }
  if (argc > 1 && !std::strcmp(argv[1], "spare")) { Spare(); std::fflush(stdout); std::_Exit(g_bad != 0); }
  FLAG_memory_helpers_rest_us = 50000;
  FLAG_memory_trail_quick_us = 70;
  FLAG_memory_trail_ahead_by_clock = true;  // (port 1851: off by default since the console, 28 December 2026)
  static rex::runahead::Rule rule;
  rule.step = 64, rule.count = 4, rule.offsets = 1;
  rex::runahead::Rules(&rule, 1);
  const bool trail = argc > 1 && !std::strcmp(argv[1], "trail");
  if (trail) rex::trail::GameWrites(nullptr, 0);
  {
    Guest a, b;
    const auto rounds = [&](Guest& g, int n, bool settle) {
      std::vector<u64> t;
      for (int k = 0; k < n; ++k) {
        if (settle) Sleep(2);
        u64 took = 0;
        g.Do([&](Guest& me) { took = PostAndSee(me); for (int i = 0; i < 9; ++i) me.Post(); });  // (ten: enough to be waited for, at any timer)
        g.Wait();
        t.push_back(took);
      }
      std::sort(t.begin(), t.end());
      return t;
    };
    if (!trail) {
      // Both wait: the helper sleeps, all but once in 50 ms.
      a.Do([](Guest& g) { for (int k = 0; k < 20; ++k) g.Post(); }), a.Wait();
      Sleep(30);
      uint64_t naps = g_naps, longs = g_long;
      Sleep(400);
      std::printf("all wait, 400 ms: %u looks by the clock, %u sleeps\n", unsigned(g_naps - naps), unsigned(g_long - longs));
      Check(g_naps - naps <= 4 && g_long - longs >= 4 && g_long - longs <= 20, "the helper sleeps while all wait");
      // One is back: its first post is found at once (it has 50 ms to sleep).
      std::vector<u64> t = rounds(a, 200, true);
      std::printf("back after a wait: found after %u us (the middle one), %u us (195 of 200)\n", unsigned(t[100]), unsigned(t[195]));
      Check(t[100] < 5000, "a thread that is back wakes the helper");
      t = rounds(b, 200, true);
      Check(t[100] < 5000, "so does another one");
      // It posts only a while after it is back: the helper has looked once by then, and must not have gone back to its slow rhythm.
      Check(Awake(b, rex::runahead::g_helper, [](Guest& g) { const u64 took = PostAndSee(g); for (int i = 0; i < 9; ++i) g.Post(); return took; }),
            "after a wake-up the helper looks as often as while posts come");
      // One runs on without a post: the helper looks by the clock, and finds a post that comes late.
      rounds(a, 30, true);  // (b's rounds took more than a second: a has to be heard again first)
      u64 took = 0;
      bool looks = false;
      for (int k = 0; k < 5 && !looks; ++k) {  // (more than once: it is a matter of time, and this PC may have its cores full; a helper that sleeps does so every time)
        naps = g_naps;
        a.Do([&](Guest& g) { Work(100000); took = PostAndSee(g); }), a.Wait();
        std::printf("one runs for 100 ms: %u looks by the clock, its post found after %u us\n", unsigned(g_naps - naps), unsigned(took));
        looks = g_naps - naps >= 20 && took < 25000;
      }
      Check(looks, "it looks by the clock while a thread runs");
      // A thread that never posts wakes nobody once a second has gone by; its first posts are found at the latest after the longest sleep.
      {
        Guest c;
        Sleep(1400);
        const uint64_t rings = g_rings;
        for (int k = 0; k < 100; ++k) Sleep(1), c.Do([](Guest&) {}), c.Wait();
        std::printf("a thread without posts, 100 waits: %u wake-ups\n", unsigned(g_rings - rings));
        Check(g_rings - rings <= 3, "a thread without posts wakes nobody");
        u64 first = 0;
        c.Do([&](Guest& g) { first = PostAndSee(g); }), c.Wait();
        Check(first < 120000, "its first post is found");
        c.Do([&](Guest& g) { for (int k = 0; k < 40; ++k) PostAndSee(g); }), c.Wait();
        Sleep(200);  // (a tenth of a second ends)
        t = rounds(c, 40, true);
        Check(t[20] < 5000, "and from then on it wakes the helper");
      }
      // A thread's end: the helper must let go of it, though it sleeps (the middle one of seven: this PC has other work too). They have been quiet
      // for more than a second, so their last wait's end woke nobody.
      {
        std::vector<std::unique_ptr<Guest>> quiet(7);
        for (auto& e : quiet) e = std::make_unique<Guest>();
        Sleep(1400);
        std::vector<u64> ends;
        const uint64_t rings = g_rings;
        for (auto& e : quiet) {
          Sleep(70);
          const u64 from = Us();
          e.reset();
          ends.push_back(Us() - from);
        }
        const unsigned rung = unsigned(g_rings - rings);
        std::sort(ends.begin(), ends.end());
        std::printf("a thread's end: %u us (the middle one), %u wake-ups for seven\n", unsigned(ends[3]), rung);
        Check(ends[3] < 12000 || rung >= 7, "a thread's end does not wait for the helper's sleep");  // (woken every time, but late: that is this PC, its cores all busy)
      }
      const auto by_clock = [&] { for (int k = 0; k < 20 && (!k || g_naps - naps < 20); ++k) Sleep(200); };  // (on a PC whose cores are full 200 ms are not always enough for 20)
      // A thread nobody can tell of (its waits are not said): by the clock.
      {
        Guest d(false);
        Sleep(30);
        naps = g_naps, longs = g_long;
        by_clock();
        Check(g_naps - naps >= 20 && g_long - longs <= 1, "a wait that is not said counts as running");
      }
      // The A/B's off half: by the clock, whatever they do.
      rex_runahead_ab_off_ = 4;
      Sleep(80);
      naps = g_naps, longs = g_long;
      by_clock();
      Check(g_naps - naps >= 20 && g_long == longs, "the A/B's off half looks by the clock");
      rex_runahead_ab_off_ = 0;
    } else {
      // The trail: after two seconds both are followed; each visit is read by the follower.
      for (int k = 0; k < 25; ++k) for (Guest* g : {&a, &b}) g->Do([](Guest& me) { for (int i = 0; i < 100; ++i) me.Visit(); }), g->Wait(), Sleep(100);
      int followed = 0;
      for (const auto* one : rex::trail::g_trails) followed += one && one->follow.load();
      Check(followed == 2, "both threads are followed");
      Sleep(30);
      uint64_t longs = g_long, naps = g_naps;
      const uint32_t rung = rex::trail::g_rung.n;
      Sleep(400);
      Check(rex::trail::g_rung.n - rung <= 1, "a sleep that ends by itself is no ring");  // (port 1853)
      std::printf("the trail's helper, all wait, 400 ms: %u looks by the clock (the run-ahead's too), %u sleeps\n", unsigned(g_naps - naps), unsigned(g_long - longs));
      Check(g_naps - naps <= 6, "both helpers sleep while all wait");
      std::vector<u64> t;
      const auto visit_and_see = [](Guest& g) -> u64 {
        const rex::trail::One* mine = nullptr;
        for (const auto* one : rex::trail::g_trails) if (one && one->ctx.load() == &g.ctx) mine = one;
        if (!mine) return 0;
        uint64_t& read = const_cast<uint64_t&>(mine->follower.counts.entries);
        const u64 before = std::atomic_ref<uint64_t>(read).load(), from = Us();
        g.Visit();
        while (std::atomic_ref<uint64_t>(read).load() == before && Us() - from < 400000) std::this_thread::yield();
        return Us() - from;
      };
      for (int k = 0; k < 200; ++k) {
        Sleep(2);
        u64 took = 0;
        a.Do([&](Guest& g) { took = visit_and_see(g); });
        a.Wait();
        t.push_back(took);
      }
      std::sort(t.begin(), t.end());
      std::printf("a visit after a wait: found after %u us (the middle one), %u us (195 of 200)\n", unsigned(t[100]), unsigned(t[195]));
      Check(t[100] < 5000, "a followed thread that is back wakes the trail's helper");
      Check(Awake(a, rex::trail::g_helper, visit_and_see), "after a wake-up the trail's helper looks as often as while visits come");
      {  // Port 1853: how long the helper took to come, and how much its sleeps took beyond what was asked for (since the last report, so at most half a minute)
        const rex::trail::Over rung = rex::trail::g_rung, over = rex::trail::g_overslept;
        std::printf("from the bell to the helper: %.1f us in the mean of %u, the longest %.1f; its sleeps: %.1f us late in the mean of %u\n", rung.n ? rung.sum / 1e3 / rung.n : 0,
                    rung.n, rung.most / 1e3, over.n ? over.sum / 1e3 / over.n : 0, over.n);
        Check(rung.n >= 100 && rung.sum / rung.n < 5000000 && rung.most >= rung.sum / rung.n, "the time from the bell to the helper");
        Check(over.n >= 20 && over.sum / over.n < 60000, "what its sleeps take beyond their length");  // (they are 70 us and more, and end by the clock here)
      }
      // Port 1849: a look that found visits is followed by the short sleep, one that found none by the usual one; none is short in the off half.
      const auto runs = [&](bool visits) {
        a.Wait(), Sleep(20);
        const uint64_t quick = g_quick, all = g_naps;
        a.Do([&](Guest& g) { for (int k = 0; k < 100; ++k) { if (visits) g.Visit(); Work(1000); } }), a.Wait();
        std::printf("a thread that runs for 100 ms %s visits: %u short sleeps of %u\n", visits ? "with" : "without", unsigned(g_quick - quick), unsigned(g_naps - all));
        return unsigned(g_quick - quick);
      };
      Check(runs(true) >= 30, "a look that found visits is followed by the short sleep");
      Check(runs(false) == 0, "one that found none is not");
      rex_runahead_ab_off_ = 7;
      Check(runs(true) == 0, "no short sleeps in the A/B's off half");
      rex_runahead_ab_off_ = 0;
      // Port 1852: somebody else's work comes in its time though every thread waits (the helper would sleep 50 ms), and the helper does not run for it in between.
      {
        a.Wait(), b.Wait(), Sleep(60);
        const uint64_t looks = g_naps + g_long;
        rex::trail::Beside(&Side);
        a.Do([](Guest&) { Work(1000); }), a.Wait();
        Sleep(700);
        const uint64_t steps = g_side_steps, calls = g_side_calls, slept = g_naps + g_long - looks;
        rex::trail::Beside(nullptr);
        Sleep(30);
        std::vector<u64> late = g_side_late;
        std::sort(late.begin(), late.end());
        std::printf("work beside, every 7 ms for 700 ms: %u steps, %u calls, %u us late (the middle one), %u sleeps of both\n", unsigned(steps), unsigned(calls),
                    late.empty() ? 0 : unsigned(late[late.size() / 2] / 1000), unsigned(slept));
        Check(steps >= 66 && steps <= 312 && calls <= steps * 3 + 60 && slept <= calls + 60, "work beside comes in its time, and no more often");
        Check(!late.empty() && late[late.size() / 2] < 20000000, "and not late");  // (this PC's sleeps end at its clock's next tick, 15.6 ms)
      }
      // Port 1851: how far ahead the followers ask, by the clock; looked at once a second, and memory_trail_ahead itself in the off half.
      const auto ahead = [&](uint32_t mhz, int off, int ms) {
        rex::g_core_mhz = mhz, rex_runahead_ab_off_ = off;
        const u64 until = Us() + u64(ms) * 1000;
        while (Us() < until) for (Guest* g : {&a, &b}) g->Do([](Guest& me) { for (int i = 0; i < 50; ++i) me.Visit(); }), g->Wait(), Sleep(20);
        uint32_t least = ~0u, most = 0;
        for (const auto* one : rex::trail::g_trails)
          if (one && one->follow.load()) least = std::min(least, one->follower.ahead), most = std::max(most, one->follower.ahead);
        std::printf("a core at %u MHz%s: %u to %u visits ahead\n", mhz, off ? ", the off half" : "", least, most);
        return least == most ? most : 0;
      };
      Check(ahead(1963, 0, 100) == 2887, "further ahead on a faster core, from the start");
      Check(ahead(1963, 9, 100) == 1500, "not in the A/B's off half");
      Check(ahead(1020, 0, 2500) == 1500, "the clock goes down, and the helper hears of it");
      Check(ahead(1785, 0, 2500) == 2625, "and up again");
    }
  }
  std::fflush(stdout);
  std::_Exit(g_bad != 0);  // (the helpers go on for good)
}
