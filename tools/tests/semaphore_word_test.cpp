// Game-code batch 4, idea 255 (2026-12-14): stress test of rex/thread/semaphore_word.h in the protocol of
// sdk/src/core/threading_posix.cpp (PosixConditionBase::Wait with its slow section, WaitMultiple's poll, the semaphore's
// FastRelease), which is built for the Switch only; the wait logic is repeated here around the real SemaphoreWord.
//   C:\devkitPro\msys2\clang64\bin\clang++.exe -O2 -std=c++20 -Isdk/include tools/tests/semaphore_word_test.cpp -o out/semaphore_word_test.exe
//   semaphore_word_test [seconds=4]
// rules    the word alone: take, give, limit, empty, a slow section's refusals, against a plain model.
// units    4 producers release 1-3 units at a time (and retry at the limit), 6 consumers take them by infinite waits, timed waits,
//          polls, WaitAny {semaphore, one nobody releases} and WaitAll {two semaphores}: every unit given is taken once or
//          left at the end, the count never passes the limit, and nobody sleeps while there is a unit (no progress for 2 s).
// pingpong two threads hand one unit to and fro through two semaphores: a lost wake-up stops them.
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <random>
#include <thread>
#include <vector>

#include <rex/thread/semaphore_word.h>

using rex::thread::SemaphoreWord;
using Clock = std::chrono::steady_clock;
using ms = std::chrono::milliseconds;
static int g_bad = 0;
#define CHECK(x) do { if (!(x)) { std::printf("FAILED %s:%d %s\n", __FILE__, __LINE__, #x); ++g_bad; } } while (0)

struct Sem {
  std::mutex m;
  std::condition_variable cv;
  uint32_t waiters = 0;
  SemaphoreWord word;
  std::atomic<uint32_t> multi{0};
  static std::mutex mm;
  static std::condition_variable mcv;
  static std::atomic<uint64_t> mseq;
  Sem(uint32_t c, uint32_t max) : word(c, max) {}

  bool Wait(ms timeout) {
    if (word.TryTake()) return true;
    if (timeout.count() == 0 && word.Empty()) return false;
    word.Enter();
    struct L { Sem* s; ~L() { s->word.Leave(); } } leave{this};
    std::unique_lock<std::mutex> lock(m);
    auto ready = [&] { return word.Count() > 0; };
    bool ok = ready();
    if (!ok) {
      ++waiters;
      if (timeout == ms::max()) { cv.wait(lock, ready); ok = true; } else ok = cv.wait_for(lock, timeout, ready);
      --waiters;
    }
    if (!ok) return false;
    if (word.TakeLocked() > 0 && waiters > 0) cv.notify_one();
    return true;
  }
  bool Release(uint32_t n, int32_t* prev) {
    switch (word.TryGive(n, prev)) {
      case SemaphoreWord::Give::kDone: return true;
      case SemaphoreWord::Give::kLimit: return false;
      case SemaphoreWord::Give::kSlow: break;
    }
    uint32_t w;
    int32_t asleep;  // (port 1677: on the word itself, which nobody here does: tools/tests/semaphore_sleep_test.py)
    { std::lock_guard<std::mutex> lock(m); if (!word.GiveLocked(n, prev, &asleep)) return false; w = waiters; }
    CHECK(asleep == 0);
    for (uint32_t i = 0; i < n && i < w; ++i) cv.notify_one();
    if (multi.load(std::memory_order_seq_cst)) { std::lock_guard<std::mutex> l(mm); ++mseq; mcv.notify_all(); }
    return true;
  }
  // the index taken (any), 0 (all), or -1
  static int Multi(Sem** s, int n, bool all, ms timeout) {
    const auto end = Clock::now() + timeout;
    for (int i = 0; i < n; ++i) s[i]->multi.fetch_add(1, std::memory_order_seq_cst);
    for (int i = 0; i < n; ++i) s[i]->word.Enter();
    int got = -1;
    for (;;) {
      const uint64_t seen = mseq.load(std::memory_order_seq_cst);
      {
        std::vector<std::unique_lock<std::mutex>> locks;
        bool locked = true;
        for (int i = 0; i < n && locked; ++i) { locks.emplace_back(s[i]->m, std::try_to_lock); locked = locks.back().owns_lock(); }
        if (!locked) { locks.clear(); std::this_thread::yield(); if (Clock::now() >= end) break; continue; }
        int ready = 0, first = -1;
        for (int i = 0; i < n; ++i) if (s[i]->word.Count() > 0) { ++ready; if (first < 0) first = i; }
        if (all ? ready == n : ready > 0) {
          for (int i = 0; i < n; ++i) if (all || i == first) {
            const uint32_t before = s[i]->word.Count();
            if (before == 0) { std::printf("FAILED: a unit went between the test and the take\n"); ++g_bad; }
            if (s[i]->word.TakeLocked() > 0 && s[i]->waiters > 0) s[i]->cv.notify_one();
          }
          got = all ? 0 : first;
          break;
        }
      }
      if (Clock::now() >= end) break;
      std::unique_lock<std::mutex> l(mm);
      mcv.wait_for(l, ms(20), [&] { return mseq.load() != seen; });
    }
    for (int i = 0; i < n; ++i) s[i]->word.Leave();
    for (int i = 0; i < n; ++i) s[i]->multi.fetch_sub(1, std::memory_order_seq_cst);
    return got;
  }
};
std::mutex Sem::mm;
std::condition_variable Sem::mcv;
std::atomic<uint64_t> Sem::mseq{0};

static void Rules() {
  std::mt19937 r(7);
  for (uint32_t max : {1u, 2u, 5u, 1000u, 0x7FFFFFFFu}) {
    uint32_t model = r() % (max < 1000 ? max + 1 : 1000), slow = 0, blocked = 0;
    uint32_t number = 0;  // (port 1677: what the blocked threads compare, beside the counts)
    const auto high = [&] { return slow | blocked << 12 | (number & 0x7FF) << 21; };
    SemaphoreWord w(model, max);
    for (int i = 0; i < 400000; ++i) {
      int32_t prev = -1;
      int32_t wake = -1;
      uint32_t seen = 0;
      switch (r() % 12) {
        case 0: case 1: case 2: {
          const bool t = w.TryTake();
          CHECK(t == (slow == 0 && model > 0));
          model -= t;
          break;
        }
        case 3: case 4: {
          const uint32_t n = r() % 16 == 0 ? 0x7FFFFFFFu : 1 + r() % 3;
          const auto g = w.TryGive(n, &prev);
          if (slow || blocked) CHECK(g == SemaphoreWord::Give::kSlow);
          else if (n > max - model) CHECK(g == SemaphoreWord::Give::kLimit);
          else { CHECK(g == SemaphoreWord::Give::kDone && prev == int32_t(model)); model += n; }
          break;
        }
        case 5: if (slow < 3) { w.Enter(); ++slow; } else { w.Leave(); --slow; } break;
        case 6: if (slow) { w.Leave(); --slow; } break;
        case 7:
          if (r() & 1) { const uint32_t left = w.TakeLocked(); if (model) --model; CHECK(left == model); }
          else {
            const bool g = w.GiveLocked(2, &prev, &wake);
            CHECK(g == (2 <= max - model));
            if (g) { CHECK(prev == int32_t(model) && wake == int32_t(std::min(2u, blocked))); model += 2; number += blocked != 0; }
          }
          break;
        case 8: {  // the start of a wait
          const bool held = r() & 1;
          const auto step = w.Enter(&seen, held);
          if (model && slow && !held) CHECK(step == rex::thread::SemaphoreStep::kMutex);
          else if (model) { CHECK(step == rex::thread::SemaphoreStep::kTaken); --model; }
          else if (blocked == SemaphoreWord::kMostBlocked) CHECK(step == rex::thread::SemaphoreStep::kRefused);
          else { ++blocked; CHECK(step == rex::thread::SemaphoreStep::kBlocked && seen == high()); }
          break;
        }
        case 9: {  // a blocked thread runs again
          if (!blocked) break;
          const bool held = r() & 1, leave = r() & 1;
          const auto step = w.Resume(&seen, leave, held);
          if (model && slow && !held) CHECK(step == rex::thread::SemaphoreStep::kMutex);
          else if (model) { CHECK(step == rex::thread::SemaphoreStep::kTaken); --model; --blocked; }
          else if (leave) { CHECK(step == rex::thread::SemaphoreStep::kNothing); --blocked; }
          else CHECK(step == rex::thread::SemaphoreStep::kBlocked && seen == high());
          if (!blocked) number = 0;
          break;
        }
        case 10: {
          const uint32_t n = 1 + r() % 3;
          const auto g = w.GiveBlocked(n, &prev, &wake);
          if (slow) CHECK(g == SemaphoreWord::Give::kSlow);
          else if (n > max - model) CHECK(g == SemaphoreWord::Give::kLimit);
          else {
            CHECK(g == SemaphoreWord::Give::kDone && prev == int32_t(model) && wake == int32_t(std::min(n, blocked)));
            model += n;
            number += blocked != 0;
          }
          break;
        }
        case 11: CHECK(w.Interrupt() == (blocked != 0)); number += blocked != 0; break;
      }
      CHECK(w.Empty() == (model == 0) && w.Count() == model && w.address()->load() == high());
      if (g_bad > 5) return;
    }
  }
  std::printf("rules: %s\n", g_bad ? "FAILED" : "ok");
}

static void Units(int seconds) {
  const uint32_t kMax = 40;
  Sem a(3, kMax), b(0, kMax), never(0, 1);
  std::atomic<uint64_t> given{3}, taken{0}, progress{0};
  std::atomic<int> producers{4};
  std::atomic<bool> stop{false}, drain{false}, stalled{false};
  std::atomic<uint64_t> kinds[6] = {};
  std::vector<std::thread> t;
  for (int p = 0; p < 4; ++p) t.emplace_back([&, p] {
    std::mt19937 r(100 + p);
    while (!stop) {
      const uint32_t n = 1 + r() % 3;
      int32_t prev = -1;
      if ((r() % 4 ? a : b).Release(n, &prev)) { given += n; ++progress; if (prev < 0 || uint32_t(prev) + n > kMax) { std::printf("FAILED: past the limit\n"); ++g_bad; } }
      else std::this_thread::yield();
      if (r() % 64 == 0) std::this_thread::sleep_for(std::chrono::microseconds(r() % 200));
    }
    --producers;
  });
  std::vector<std::thread> c;
  for (int k = 0; k < 6; ++k) c.emplace_back([&, k] {
    std::mt19937 r(200 + k);
    while (!drain) {
      const int how = r() % 6;
      uint32_t got = 0;
      if (how == 0) got = a.Wait(ms(200));
      else if (how == 1) got = b.Wait(ms(1));
      else if (how == 2) got = a.Wait(ms(0));
      else if (how == 3) got = (r() & 1 ? a : b).Wait(ms(0));
      else if (how == 4) { Sem* s[] = {&never, r() & 1 ? &a : &b}; got = Sem::Multi(s, 2, false, ms(r() % 3)) >= 0; }
      else { Sem* s[] = {&a, &b}; got = Sem::Multi(s, 2, true, ms(r() % 3)) >= 0 ? 2 : 0; }
      taken += got; kinds[how] += got; progress += got != 0;
    }
  });
  const auto end = Clock::now() + std::chrono::seconds(seconds);
  uint64_t last = 0;
  auto seen = Clock::now();
  while (Clock::now() < end) {
    std::this_thread::sleep_for(ms(20));
    if (progress != last) { last = progress; seen = Clock::now(); }
    else if (Clock::now() - seen > std::chrono::seconds(2)) { stalled = true; break; }
  }
  stop = true;
  for (auto& x : t) x.join();
  drain = true;
  for (auto& x : c) x.join();
  uint64_t left = 0;
  while (a.Wait(ms(0))) ++left;
  while (b.Wait(ms(0))) ++left;
  CHECK(!stalled);
  CHECK(given == taken + left);
  for (auto& k : kinds) CHECK(k > 0);
  std::printf("units: %llu given, %llu taken (%llu %llu %llu %llu %llu %llu), %llu left%s\n", (unsigned long long)given, (unsigned long long)taken,
              (unsigned long long)kinds[0], (unsigned long long)kinds[1], (unsigned long long)kinds[2], (unsigned long long)kinds[3],
              (unsigned long long)kinds[4], (unsigned long long)kinds[5], (unsigned long long)left, stalled ? ", STALLED" : "");
}

static void PingPong(int seconds) {
  Sem a(1, 1), b(0, 1);
  std::atomic<uint64_t> n{0};
  std::atomic<bool> stop{false};
  auto run = [&](Sem& mine, Sem& other) { while (!stop) { if (mine.Wait(ms(3000))) { ++n; CHECK(other.Release(1, nullptr)); } else if (!stop) { std::printf("FAILED: a lost wake-up\n"); ++g_bad; return; } } };
  std::thread x(run, std::ref(a), std::ref(b)), y(run, std::ref(b), std::ref(a));
  std::this_thread::sleep_for(std::chrono::seconds(seconds));
  stop = true;
  x.join(); y.join();
  std::printf("pingpong: %llu hand-overs\n", (unsigned long long)n);
}

int main(int argc, char** argv) {
  const int seconds = argc > 1 ? std::atoi(argv[1]) : 4;
  Rules();
  Units(seconds);
  PingPong(seconds);
  std::printf(g_bad ? "FAILED\n" : "ALL OK\n");
  return g_bad != 0;
}
