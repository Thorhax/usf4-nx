// Port 1675: the program of multi_wait_test.py (which puts threading_posix.cpp's own code in the marked place).
#include <windows.h>
#include <synchapi.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <mutex>
#include <random>
#include <thread>
#include <vector>

#include <rex/kernel/guest_block_hook.h>

#include "wake_point.h"

#define CHECK(x) \
  do { \
    if (!(x)) { \
      std::printf("line %d: %s\n", __LINE__, #x); \
      std::fflush(stdout); \
      std::_Exit(1); \
    } \
  } while (0)

static std::atomic<uint64_t> g_parks{0};
static std::atomic<uint64_t> g_in_gap{0};  // signalled between a thread's look and its entering the lists (without the mutex)
static void StandStill() {
  thread_local uint32_t n = 0;
  if (++n % 3 == 0) std::this_thread::yield();
  if (n % 7 == 0)
    for (const auto t = std::chrono::steady_clock::now() + std::chrono::microseconds(50 << (n % 6)); std::chrono::steady_clock::now() < t;) YieldProcessor();
}
// A lost wake-up, found by itself and not by the clock: a thread slept until its safety look, nobody had poked it since it went to sleep, and
// the look finds what it waits for. (A machine under load only makes that look later.) The look holds the objects' mutexes, so whoever
// changes a state under one of them has poked already; a release without the mutex may be between the two (g_releasing).
static std::atomic<uint64_t> g_safety_looks{0};
static std::atomic<uint32_t> g_releasing{0};
static thread_local bool t_unwoken = false;
static thread_local uint32_t t_slept_on = 0;  // the wake point's number as it was when the thread went to sleep
static void Found(const std::atomic<uint32_t>* seq) {
  if (!t_unwoken || g_releasing.load() != 0 || !seq || seq->load() != t_slept_on) return;
  std::printf("a wake-up was lost: a thread that nobody had poked found what it waited for\n");
  std::fflush(stdout);
  std::_Exit(4);
}
namespace rex {
template <typename F> bool LatchedFlag(std::atomic<int8_t>&, F f) { return f(); }
namespace syscount { enum { kMultiBlock, kMultiWake, kMultiSafety, kMultiPoll, kSignalIdle }; }
namespace thread {
enum class WaitResult { kSuccess, kUserCallback, kTimeout, kAbandoned, kFailed };
namespace detail {
struct HorizonArbiter {
  static bool WaitIfEqual(std::atomic<uint32_t>* word, uint32_t value, int64_t ns) {
    uint32_t v = value;
    if (WaitOnAddress(reinterpret_cast<volatile void*>(word), &v, sizeof(v), DWORD((ns + 999999) / 1000000))) return true;
    return GetLastError() != ERROR_TIMEOUT;
  }
  static void Wake(std::atomic<uint32_t>* word, int32_t) { WakeByAddressAll(reinterpret_cast<void*>(word)); }
};
}  // namespace detail
using WakePoint = detail::AddressWakePoint<detail::HorizonArbiter>;
inline void Lock(std::mutex& m) { m.lock(); }
inline bool TryLock(std::mutex& m) { return m.try_lock(); }
inline void Unlock(std::mutex& m) { m.unlock(); }
inline void LockCondition(std::mutex& m) { m.lock(); }
constexpr int thread_multiwait_safety_ms = 200;
constexpr bool thread_signal_skip_idle = true;
#define REXCVAR_GET(name) name
inline void Counted(int id) {
  if (id == syscount::kMultiBlock) t_unwoken = false, StandStill(), g_parks.fetch_add(1, std::memory_order_relaxed);
  if (id == syscount::kMultiSafety) t_unwoken = true, g_safety_looks.fetch_add(1, std::memory_order_relaxed);
}
#define REX_SYS_COUNT(id, n) ::rex::thread::Counted(id)
#define assert_true(x) ((void)0)  // (a debug build stops at a wait for no objects; the others go on as Ends() says)

//@PART@

using Base = PosixConditionBase;
// An auto- or manual-reset event as SignalClosed has it: the state and the pokes under one hold.
class TestEvent : public Base {
 public:
  explicit TestEvent(bool manual) : manual_(manual) {}
  bool Signal() override {
    MultiWakes multi;
    {
      ConditionHold lock(mutex_);
      signal_ = true;
      PokeMultiLocked(multi);
    }
    multi.Send();
    return true;
  }
  void Reset() {
    ConditionHold lock(mutex_);
    signal_ = false;
  }

 private:
  bool signaled() const override { return signal_; }
  void post_execution() override {
    if (!manual_) signal_ = false;
  }
  bool signal_ = false;
  const bool manual_;
};
class TestSemaphore : public Base {
 public:
  bool Signal() override {
    MultiWakes multi;
    {
      ConditionHold lock(mutex_);
      ++count_;
      PokeMultiLocked(multi);
    }
    multi.Send();
    return true;
  }

 private:
  bool signaled() const override { return count_ > 0; }
  void post_execution() override { --count_; }
  uint32_t count_ = 0;
};
// A mutant's release without the mutex (port 146): the state, then NotifyMulti.
class TestMutant : public Base {
 public:
  bool Signal() override {  // (free again)
    g_releasing.fetch_add(1);
    held_.fetch_sub(1, std::memory_order_seq_cst);
    NotifyMulti();
    g_releasing.fetch_sub(1);
    return true;
  }

 private:
  bool signaled() const override { return held_.load(std::memory_order_acquire) == 0; }
  void post_execution() override { held_.fetch_add(1, std::memory_order_seq_cst); }
  std::atomic<uint32_t> held_{0};
};
// Port 1916: an object with a slow section (a mutant's or a semaphore's kind) that knows who holds its mutex and what is open.
class TestSlow : public Base {
 public:
  explicit TestSlow(bool slow) { slow_hooks_ = slow; }
  bool Signal() override {
    ConditionHold lock(mutex_);
    signal_ = true;
    return true;
  }
  void Clear() { signal_ = false; }
  void Hold(bool on) {  // (by another thread than the one that waits)
    if (on) elsewhere_ = true, mutex_.lock();
    else mutex_.unlock(), elsewhere_ = false;
  }
  bool Rested() {  // nobody's slow section, mutex or list
    if (!mutex_.try_lock()) return false;
    mutex_.unlock();
    return sections_ == 0 && multi_count() == 0;
  }
  uint32_t entered() const { return entered_; }
  uint32_t taken() const { return taken_; }

 private:
  bool signaled() const override {
    CHECK(!slow_hooks_ || sections_ == 1);  // (a look only inside the section)
    return signal_;
  }
  void post_execution() override {
    CHECK(!slow_hooks_ || sections_ == 1);
    ++taken_;
    signal_ = false;
  }
  void SlowEnter() override { ++sections_, ++entered_; }
  void SlowLeave() override {
    --sections_;
    if (!elsewhere_) {
      CHECK(mutex_.try_lock());  // (as before: the section ends when its object's mutex is free)
      mutex_.unlock();
    }
    CHECK(multi_count() == 0);
  }
  bool signal_ = false;
  std::atomic<bool> elsewhere_{false};
  uint32_t sections_ = 0, entered_ = 0, taken_ = 0;
};
// The list itself, beside a vector.
class ListTest : public Base {
 public:
  bool Signal() override { return false; }
  void Run(uint32_t seed) {
    std::mt19937 rng(seed);
    std::vector<MultiNode> nodes(20);
    std::vector<WakePoint> points(20);
    std::vector<int> model, idle;
    for (int i = 0; i < 20; ++i) idle.push_back(i);
    for (int step = 0; step < 20000; ++step) {
      if (idle.empty() || (!model.empty() && rng() % 2)) {
        const size_t at = rng() % model.size();
        LeaveMulti(nodes[model[at]]);
        idle.push_back(model[at]);
        model.erase(model.begin() + long(at));
      } else {
        const size_t at = rng() % idle.size();
        EnterMulti(nodes[idle[at]], &points[idle[at]]);
        model.push_back(idle[at]);
        idle.erase(idle.begin() + long(at));
      }
      CHECK(multi_count() == model.size());
      size_t n = 0;
      for (MultiNode* node = first(); node; node = node->next) CHECK(n < model.size() && node->wake == &points[model[n++]]);
      CHECK(n == model.size());
    }
  }
  MultiNode* first() { return multi_first_now(); }

 private:
  // (the first node is what the head's link points at: a probe entered and left finds it)
  MultiNode* multi_first_now() {
    MultiNode probe;
    WakePoint none;
    EnterMulti(probe, &none);
    MultiNode** at = probe.link;
    LeaveMulti(probe);
    if (multi_count() == 0) return nullptr;
    // walk back to the head
    MultiNode* node = reinterpret_cast<MultiNode*>(reinterpret_cast<char*>(at) - offsetof(MultiNode, next));
    for (uint32_t i = multi_count(); i > 1; --i)
      node = reinterpret_cast<MultiNode*>(reinterpret_cast<char*>(node->link) - offsetof(MultiNode, next));
    return node;
  }
  bool signaled() const override { return false; }
  void post_execution() override {}
};
}  // namespace thread
}  // namespace rex

using namespace std::chrono;
using namespace rex::thread;
static std::atomic<const char*> g_part{"the list"};  // what the watcher names when it stops the test
static std::atomic<uint64_t> g_given{0}, g_taken{0};
static std::atomic<uint64_t> g_progress{0};  // (every part counts: the parts before the hand-overs take 6 s on a free machine and 30 on a full one)
static steady_clock::time_point g_until;
static bool Over() {
  g_progress.fetch_add(1, std::memory_order_relaxed);
  return steady_clock::now() >= g_until;
}
constexpr auto kForever = milliseconds::max();

// Producers release units of random semaphores; consumers wait for any (or for all of a pair): every unit arrives.
static std::atomic<bool> given_all{false}, stop_all{false};
static uint64_t Units(int kinds, int consumers, int producers, bool all, uint32_t seed) {
  std::vector<TestSemaphore> units(static_cast<size_t>(kinds));
  TestEvent stop(true);
  std::atomic<uint64_t> given{0}, taken{0};
  std::vector<std::thread> pool;
  for (int c = 0; c < consumers; ++c)
    pool.emplace_back([&, c] {
      std::mt19937 rng(seed + 100u + uint32_t(c));
      std::vector<Base*> handles;
      for (;;) {
        g_progress.fetch_add(1, std::memory_order_relaxed);
        handles.clear();
        WakePoint wake;
        if (all) {
          for (auto& u : units) handles.push_back(&u);
          const auto r = Base::WaitMultiple(handles.data(), handles.size(), true, rng() % 4 ? kForever : milliseconds(1 + rng() % 3), &wake);
          if (r.first == WaitResult::kSuccess) taken.fetch_add(units.size());
          if (stop_all.load()) return;
          continue;
        }
        const size_t from = rng() % units.size();
        for (size_t i = 0; i < units.size(); ++i) handles.push_back(&units[(from + i) % units.size()]);
        handles.push_back(&stop);
        const auto r = Base::WaitMultiple(handles.data(), handles.size(), false, rng() % 4 ? kForever : milliseconds(1 + rng() % 3), &wake);
        if (r.first == WaitResult::kTimeout) continue;
        CHECK(r.first == WaitResult::kSuccess);
        if (handles[r.second] == &stop) {
          if (taken.load() == given.load() && given_all.load()) return;
          continue;
        }
        taken.fetch_add(1);
      }
    });
  std::vector<std::thread> makers;
  for (int p = 0; p < producers; ++p)
    makers.emplace_back([&, p] {
      std::mt19937 rng(seed + uint32_t(p));
      while (!Over()) {
        if (all) {
          for (auto& u : units) given.fetch_add(1), u.Signal();
        } else {
          given.fetch_add(1), units[rng() % units.size()].Signal();
        }
        if (rng() % 8 == 0) std::this_thread::yield();
        while (given.load() > taken.load() + 64) std::this_thread::yield();
      }
    });
  for (auto& t : makers) t.join();
  g_given = given.load();
  if (all) {
    while (taken.load() != given.load()) g_taken = taken.load(), std::this_thread::yield();
    stop_all = true;
    for (int c = 0; c < consumers; ++c)
      for (auto& u : units) u.Signal();
  } else {
    given_all = true;
    stop.Signal();
  }
  for (auto& t : pool) t.join();
  if (!all) CHECK(taken == given);
  for (auto& u : units) CHECK(u.multi_count() == 0);
  CHECK(stop.multi_count() == 0);
  given_all = stop_all = false;
  return given;
}

// Two threads hand one turn to and fro, each waiting for its own object or a second one nobody sets.
template <typename Object>
static uint64_t PingPong(Object& a, Object& b) {
  uint64_t turns = 0;
  std::atomic<bool> stop{false};
  TestEvent never(false), never_either(false);  // (one each: a look holds the mutexes of both its objects)
  auto wait = [&](Object& mine) {
    WakePoint wake;
    Base* handles[2] = {&mine == &a ? &never : &never_either, &mine};
    const auto r = Base::WaitMultiple(handles, 2, false, kForever, &wake);
    CHECK(r.first == WaitResult::kSuccess && r.second == 1);
  };
  std::thread other([&] {
    for (;;) {
      wait(a);
      if (stop) return;
      b.Signal();
    }
  });
  while (!Over()) {
    a.Signal();
    wait(b);
    ++turns;
  }
  stop = true;
  a.Signal();
  other.join();
  CHECK(a.multi_count() == 0 && b.multi_count() == 0 && never.multi_count() == 0 &&
        never_either.multi_count() == 0);
  return turns;
}

static void Times() {
  TestEvent a(false), b(false), c(true);
  Base* handles[3] = {&a, &b, &c};
  WakePoint wake;
  for (int ms : {0, 1, 5, 30}) {
    g_progress.fetch_add(1, std::memory_order_relaxed);
    const auto t0 = steady_clock::now();
    CHECK(Base::WaitMultiple(handles, 3, false, milliseconds(ms), &wake).first == WaitResult::kTimeout);
    CHECK(steady_clock::now() - t0 >= milliseconds(ms));  // (how much later is the machine's affair)
    CHECK(a.multi_count() == 0 && b.multi_count() == 0 && c.multi_count() == 0);
  }
  // the first in the caller's order; all of them; nothing taken from a wait for all that finds one missing
  c.Signal(), b.Signal();
  auto r = Base::WaitMultiple(handles, 3, false, kForever, &wake);
  CHECK(r.first == WaitResult::kSuccess && r.second == 1);
  b.Signal();
  CHECK(Base::WaitMultiple(handles, 3, true, milliseconds(2), &wake).first == WaitResult::kTimeout);
  a.Signal();
  CHECK(Base::WaitMultiple(handles, 3, true, milliseconds(0), &wake).first == WaitResult::kSuccess);
  r = Base::WaitMultiple(handles, 3, false, milliseconds(0), &wake);
  CHECK(r.first == WaitResult::kSuccess && r.second == 2);
  c.Reset();
  // an interrupted wait (alertable): the flag, then a poke, as a queued callback does it
  std::atomic<bool> flag{false};
  std::thread caller([&] {
    std::this_thread::sleep_for(milliseconds(10));
    flag.store(true, std::memory_order_seq_cst);
    wake.Poke();
  });
  CHECK(Base::WaitMultiple(handles, 3, false, kForever, &wake, &flag).first == WaitResult::kTimeout);
  caller.join();
  CHECK(a.multi_count() == 0 && b.multi_count() == 0 && c.multi_count() == 0);
}

// Port 1916: every way out of a wait leaves each object's mutex, list and slow section, for 0 to 40 objects.
static uint64_t Ends() {
  uint64_t waits = 0;
  std::mt19937 rng(1916);
  WakePoint wake;
  for (size_t count : {size_t(2), size_t(3), size_t(16), size_t(17), size_t(40)}) {
    std::vector<std::unique_ptr<TestSlow>> objects;
    std::vector<Base*> handles;
    for (size_t i = 0; i < count; ++i) objects.push_back(std::make_unique<TestSlow>(i % 3 != 1)), handles.push_back(objects.back().get());
    for (int round = 0; round < 60; ++round, ++waits) {
      g_progress.fetch_add(1, std::memory_order_relaxed);
      const bool all = rng() % 2, with_wake = rng() % 4 != 0;
      std::atomic<bool> flag{false};
      const int kind = int(rng() % 6);  // 0 the answer at once, 1 a poll without, 2 the time over, 3 an interrupt raised before, 4 one while asleep, 5 a mutex held on the way
      std::vector<uint32_t> before;
      for (auto& o : objects) o->Clear(), before.push_back(o->taken());
      const size_t set = rng() % count;
      if (kind == 0) {
        if (all) for (auto& o : objects) o->Signal();
        else objects[set]->Signal();
      } else if (all) {
        for (size_t i = 0; i < count; ++i)
          if (i != set) objects[i]->Signal();
      }
      if (kind == 3) flag = true;
      std::thread other;
      if (kind == 4 && with_wake) other = std::thread([&] {
        std::this_thread::sleep_for(milliseconds(2));
        flag.store(true, std::memory_order_seq_cst);
        wake.Poke();
      });
      if (kind == 5) {
        std::atomic<bool> held{false};
        other = std::thread([&] {
          objects[set]->Hold(true);
          held = true;
          std::this_thread::sleep_for(milliseconds(rng() % 2 ? 1 : 6));
          objects[set]->Hold(false);
        });
        while (!held) std::this_thread::yield();
      }
      const auto time = kind == 1 ? milliseconds(0) : (kind == 4 && with_wake) || kind == 3 ? (with_wake ? kForever : milliseconds(3)) : milliseconds(3);
      const auto r = Base::WaitMultiple(handles.data(), count, all, time, with_wake ? &wake : nullptr, kind == 3 || kind == 4 ? &flag : nullptr);
      if (other.joinable()) other.join();
      CHECK(r.first == (kind == 0 ? WaitResult::kSuccess : WaitResult::kTimeout));
      CHECK(r.second == (kind == 0 && !all ? set : 0));
      for (size_t i = 0; i < count; ++i) {
        CHECK(objects[i]->Rested());
        CHECK(objects[i]->taken() - before[i] == (kind == 0 && (all || i == set) ? 1u : 0u));
        CHECK(objects[i]->entered() == (i % 3 != 1 ? uint32_t(round) + 1 : 0));
      }
    }
  }
  // Nothing to wait for: all of it is there; any of it never.
  CHECK(Base::WaitMultiple(nullptr, 0, true, kForever, nullptr).first == WaitResult::kSuccess);
  const auto t0 = steady_clock::now();
  CHECK(Base::WaitMultiple(nullptr, 0, false, milliseconds(4), nullptr).first == WaitResult::kTimeout);
  CHECK(steady_clock::now() - t0 >= milliseconds(4));
  return waits;
}

int main(int argc, char** argv) {
  const double seconds_ = argc > 1 ? std::atof(argv[1]) : 10;
  std::thread([] {
    for (uint64_t last = 0;;) {
      std::this_thread::sleep_for(std::chrono::seconds(20));
      const uint64_t now = g_progress.load();
      if (now == last) {
        std::printf("stopped: nothing has gone on for 20 s: %s, step %llu; slept %llu times, %llu of them to the safety look; units %llu given, %llu taken\n",
                    g_part.load(), (unsigned long long)now, (unsigned long long)g_parks.load(), (unsigned long long)g_safety_looks.load(),
                    (unsigned long long)g_given.load(), (unsigned long long)g_taken.load());
        std::fflush(stdout);
        std::_Exit(3);
      }
      last = now;
    }
  }).detach();
  for (uint32_t seed = 1; seed < 6; ++seed) ListTest().Run(seed);
  g_part = "the times", Times();
  g_part = "the ways out";
  uint64_t ends = Ends();
  rex::kernel::SetKernelFastOff(rex::kernel::kKernelOffWaitLists);  // (A/B 1173's off half keeps the same promises)
  Times();
  ends += Ends();
  rex::kernel::SetKernelFastOff(0);
  // the halves change under the threads, as in play
  std::thread([] {
    for (uint32_t n = 0;; ++n) {
      std::this_thread::sleep_for(milliseconds(7));
      rex::kernel::SetKernelFastOff(n % 4 == 3 ? uint32_t(rex::kernel::kKernelOffWaitLists) : 0u);
    }
  }).detach();
  const auto part = duration_cast<steady_clock::duration>(duration<double>(seconds_ / 6));
  auto next = [&](const char* what) { g_part = what, g_until = steady_clock::now() + part; };
  next("events");
  TestEvent ea(false), eb(false);
  const uint64_t events = PingPong(ea, eb);
  next("releases without the mutex");
  TestMutant ma, mb;
  {  // both held at first
    Base* one[1] = {&ma};
    (void)one;
    WakePoint wake;
    Base* two[2] = {&ma, &mb};
    CHECK(Base::WaitMultiple(two, 2, true, milliseconds(0), &wake).first == WaitResult::kSuccess);
  }
  g_in_gap = 0;
  const uint64_t mutants = PingPong(ma, mb);
  const uint64_t in_gap = g_in_gap;
  next("units of 2");
  const uint64_t few = Units(2, 1, 1, false, 1);
  next("units of 5");
  const uint64_t many = Units(5, 4, 3, false, 2);
  next("units of 23");
  const uint64_t long_list = Units(23, 3, 2, false, 3);  // (more than the nodes a call keeps on its stack)
  next("pairs");
  const uint64_t all = Units(2, 2, 2, true, 4);
  std::printf("hand-overs %llu by event, %llu by a release without the mutex (%llu in the gap); units %llu %llu %llu, pairs %llu; slept %llu times, %llu of them to the safety look; %llu ways out\n",
              (unsigned long long)events, (unsigned long long)mutants, (unsigned long long)in_gap, (unsigned long long)few, (unsigned long long)many,
              (unsigned long long)long_list, (unsigned long long)all, (unsigned long long)g_parks.load(),
              (unsigned long long)g_safety_looks.load(), (unsigned long long)ends);
  std::fflush(stdout);
  std::_Exit(0);
}
