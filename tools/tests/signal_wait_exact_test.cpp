// Port 997 (2026-12-26): host test of SignalObjectAndWait's exact form with thread_event_pulse_exact off
// (thread_signal_wait_exact): the armed wait of port 404 for the waited event alone, its strict grants switched on by
// its first arm, and the alertable wait that stays counted between its slices. sdk/src/core/address_event_core.h with
// Windows' WaitOnAddress for svcWaitForAddress (as pulse_event_test.cpp, which tests port 404's key). The Event below
// mirrors PosixCondition<Event> on the Switch in threading_posix.cpp and threading_posix_horizon_waits.cpp (ArmWait,
// DisarmWait, AddressWait with `keep`), SignalAndWait its ArmedWait guard.
//
//   C:\devkitPro\msys2\clang64\bin\clang++.exe -O2 -std=c++20 -static tools/tests/signal_wait_exact_test.cpp -o out/signal_wait_exact_test.exe -lsynchronization
//   signal_wait_exact_test [seconds=3] [old]   ("old": the key off; the hand-overs may stall: exit code 3)
// Exit code 0 when everything run passed.
#include <windows.h>
#include <synchapi.h>

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <thread>
#include <vector>

#include "../../sdk/src/core/address_event_core.h"

using namespace std::chrono;
using rex::thread::detail::AddressEventCore;
using rex::thread::detail::AddressWaitResult;

namespace {

struct WinArbiter {
  static bool WaitIfEqual(std::atomic<uint32_t>* word, uint32_t value, int64_t ns) {
    DWORD ms = ns < 0 ? INFINITE : DWORD((ns + 999999) / 1000000);
    uint32_t v = value;
    if (WaitOnAddress(reinterpret_cast<volatile void*>(word), &v, sizeof(v), ms)) return true;
    return GetLastError() != ERROR_TIMEOUT;
  }
  static void Wake(std::atomic<uint32_t>* word, int32_t count) {
    if (count == 1)
      WakeByAddressSingle(reinterpret_cast<void*>(word));
    else
      WakeByAddressAll(reinterpret_cast<void*>(word));
  }
};

bool g_exact = true;  // thread_signal_wait_exact
int g_failures = 0;
enum class R { kSuccess, kTimeout };

class Event {
 public:
  Event(bool manual_reset, bool initial) : signal_(initial), manual_reset_(manual_reset) {}
  void Set() {
    int32_t wake;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      wake = core_.SetLocked(manual_reset_, signal_);
    }
    if (wake) core_.Wake(wake);
  }
  void Reset() {
    std::lock_guard<std::mutex> lock(mutex_);
    signal_ = false;
  }
  bool ArmWait(uint32_t* gen) {
    if (!g_exact) return false;
    std::lock_guard<std::mutex> lock(mutex_);
    core_.SetStrict(true);
    *gen = core_.ArmLocked();
    return true;
  }
  void DisarmWait(uint32_t gen) {
    int32_t wake;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      core_.DisarmLocked(manual_reset_, signal_, gen, &wake);
    }
    if (wake) core_.Wake(wake);
  }
  R Wait(milliseconds t, const std::atomic<bool>* interrupt = nullptr) { return AddressWait(t, interrupt, false, 0, false); }
  R WaitArmed(milliseconds t, const std::atomic<bool>* interrupt, uint32_t gen, bool keep) {
    return AddressWait(t, interrupt, true, gen, keep);
  }
  R AddressWait(milliseconds timeout, const std::atomic<bool>* interrupt, bool armed, uint32_t gen, bool keep) {
    const bool infinite = timeout == milliseconds::max();
    const auto deadline = infinite ? steady_clock::time_point::max() : steady_clock::now() + timeout;
    std::unique_lock<std::mutex> lock(mutex_);
    if (armed && core_.TakeGrantLocked(gen)) return R::kSuccess;
    if (signal_) {
      if (armed) core_.LeaveLocked();
      if (!manual_reset_) signal_ = false;
      return R::kSuccess;
    }
    if (interrupt && interrupt->load(std::memory_order_acquire)) {
      if (armed && !keep) core_.LeaveLocked();
      return R::kTimeout;
    }
    if (!infinite && steady_clock::now() >= deadline) {
      if (armed && !keep) core_.LeaveLocked();
      return R::kTimeout;
    }
    switch (core_.Block(lock, signal_, interrupt, infinite, deadline, safety_ns, armed, gen)) {
      case AddressWaitResult::kSignaled:
        if (!manual_reset_) signal_ = false;
        return R::kSuccess;
      case AddressWaitResult::kGranted:
        return R::kSuccess;
      default:
        if (armed && keep) core_.RearmLocked();
        return R::kTimeout;
    }
  }
  uint32_t blocked() {
    std::lock_guard<std::mutex> lock(mutex_);
    return core_.blocked_locked();
  }
  uint32_t grants() {
    std::lock_guard<std::mutex> lock(mutex_);
    return core_.grants_locked();
  }
  bool signalled() {
    std::lock_guard<std::mutex> lock(mutex_);
    return signal_;
  }
  int64_t safety_ns = 100'000'000;

 private:
  std::mutex mutex_;
  bool signal_;
  const bool manual_reset_;
  AddressEventCore<WinArbiter> core_;
};

struct ArmedWait {
  Event* event = nullptr;
  uint32_t gen = 0;
  ~ArmedWait() {
    if (event) event->DisarmWait(gen);
  }
  R Wait(Event& on, milliseconds t, const std::atomic<bool>* interrupt, bool keep) {
    if (!event) return on.Wait(t, interrupt);
    const R r = on.WaitArmed(t, interrupt, gen, keep);
    if (!keep || r != R::kTimeout) event = nullptr;
    return r;
  }
};
// `between` runs after the signal and before the wait (what another thread may do there); `slice` makes it alertable.
template <typename Between>
R SignalAndWait(Event& sig, Event& on, milliseconds timeout, milliseconds slice, Between between) {
  ArmedWait armed;
  if (&sig != &on && on.ArmWait(&armed.gen)) armed.event = &on;
  sig.Set();
  between();
  if (slice.count() == 0) return armed.Wait(on, timeout, nullptr, false);
  const auto deadline = timeout == milliseconds::max() ? steady_clock::time_point::max() : steady_clock::now() + timeout;
  for (;;) {
    if (armed.Wait(on, slice, nullptr, true) == R::kSuccess) return R::kSuccess;
    if (steady_clock::now() >= deadline) return R::kTimeout;
    between();
  }
}
R SignalAndWait(Event& sig, Event& on, milliseconds slice = milliseconds(0)) {
  return SignalAndWait(sig, on, milliseconds::max(), slice, [] {});
}

void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  if (!ok) ++g_failures;
}
void CheckIdle(Event& e, const char* what) {
  char buf[200];
  std::snprintf(buf, sizeof(buf), "%s: counters back at 0 (blocked %u, grants %u)", what, e.blocked(), e.grants());
  Check(e.blocked() == 0 && e.grants() == 0, buf);
}

void Cases() {
  for (const bool manual : {true, false}) {  // a Set and a Reset between the signal and the wait
    Event a(false, false), b(manual, false);
    const R r = SignalAndWait(a, b, milliseconds(0), milliseconds(0), [&] { b.Set(), b.Reset(); });
    Check(r == R::kSuccess, manual ? "manual: Set + Reset before the wait releases it" : "auto: Set + Reset before the wait releases it");
    Check(!b.signalled() && a.signalled(), "  the waited event is clear, the signalled one set");
    CheckIdle(b, "  waited event");
  }
  {  // a plain Set before the wait: taken once
    Event a(false, false), b(false, false);
    Check(SignalAndWait(a, b, milliseconds(0), milliseconds(0), [&] { b.Set(); }) == R::kSuccess, "auto: Set before the wait releases it");
    Check(b.Wait(milliseconds(0)) == R::kTimeout, "  and nothing is left for the next wait");
    CheckIdle(b, "  waited event");
  }
  {  // no Set: the timeout, nothing left counted
    Event a(false, false), b(false, false);
    Check(SignalAndWait(a, b, milliseconds(5), milliseconds(0), [] {}) == R::kTimeout, "no Set: times out");
    CheckIdle(b, "  waited event");
    Check(SignalAndWait(a, b, milliseconds(5), milliseconds(1), [] {}) == R::kTimeout, "no Set, alertable: times out");
    CheckIdle(b, "  waited event");
  }
  {  // alertable: a Set + Reset between two slices reaches it
    Event a(false, false), b(true, false);
    int n = 0;
    const R r = SignalAndWait(a, b, milliseconds(200), milliseconds(2), [&] {
      if (++n == 3) b.Set(), b.Reset();
    });
    Check(r == R::kSuccess && n == 3, "alertable: a Set + Reset between two slices releases it");
    CheckIdle(b, "  waited event");
  }
  {  // alertable, given up with a Set not taken: the Set is not lost
    Event b(false, false);
    {
      ArmedWait armed;
      b.ArmWait(&armed.gen);
      armed.event = &b;
      Check(armed.Wait(b, milliseconds(1), nullptr, true) == R::kTimeout, "alertable: a slice ends");
      Check(b.blocked() == 1, "  still counted as waiting");
      b.Set();
    }
    Check(b.signalled(), "  the callback ends the wait: the Set it did not take is the event's signal");
    CheckIdle(b, "  waited event");
  }
  {  // signalled and waited on in one call
    Event e(false, false);
    Check(SignalAndWait(e, e, milliseconds(0), milliseconds(0), [] {}) == R::kSuccess, "one auto event signalled and waited on: goes on");
    CheckIdle(e, "  event");
    std::atomic<bool> other{false};
    std::thread t([&] { other = e.Wait(milliseconds(2000)) == R::kSuccess; });
    while (e.blocked() == 0) std::this_thread::yield();
    Check(SignalAndWait(e, e, milliseconds(20), milliseconds(0), [] {}) == R::kTimeout, "  with a thread blocked on it: that thread has the signal");
    t.join();
    Check(other, "  and is released");
    CheckIdle(e, "  event");
  }
  {  // the first arm switches strict grants on while a thread is blocked, with its release already made
    Event a(false, false), e(false, false);
    std::atomic<bool> other{false};
    std::thread t([&] { other = e.Wait(milliseconds(5000)) == R::kSuccess; });
    while (e.blocked() == 0) std::this_thread::yield();
    e.Set();
    Check(SignalAndWait(a, e, milliseconds(20), milliseconds(0), [] {}) == R::kTimeout, "first arm after another thread's release: not taken");
    t.join();
    Check(other, "  the blocked thread is released");
    CheckIdle(e, "  event");
  }
}

std::atomic<bool> g_stop{false};
std::atomic<uint64_t> g_rounds{0};

// A value under a lock with one auto-reset event both threads wait on: each sets it and then waits on it itself, so a
// release can be taken by the thread that made it (its own 100 ms re-check, shortened here so that it happens at once).
struct CondValue {
  Event lock{false, true}, ev{false, false};
  int value = 0;
  milliseconds slice{0};
  void SetValue(int v) {
    lock.Wait(milliseconds::max());
    value = v;
    lock.Set();
    ev.Set();
  }
  void WaitValue(int target) {
    lock.Wait(milliseconds::max());
    while (value != target && !g_stop.load()) {
      SignalAndWait(lock, ev, slice);
      lock.Wait(milliseconds::max());
    }
    lock.Set();
  }
};
template <int kSlice>
std::vector<std::thread> PingPong() {
  static CondValue cv;
  cv.slice = milliseconds(kSlice);
  cv.ev.safety_ns = 1'000'000;
  std::vector<std::thread> threads;
  threads.emplace_back([] {
    while (!g_stop.load()) cv.WaitValue(1), cv.SetValue(0);
  });
  threads.emplace_back([] {
    while (!g_stop.load()) cv.SetValue(1), cv.WaitValue(0), g_rounds.fetch_add(1);
    for (int i = 0; i < 300; ++i) cv.ev.Set(), std::this_thread::sleep_for(milliseconds(1));
  });
  return threads;
}
// A frame hand-over: each thread signals the other's manual-reset event and waits for its own; the signaller clears the
// event right after (Set, then Reset), so the release exists only for a thread that counts as waiting.
std::vector<std::thread> HandOver() {
  static Event go(true, false), done(true, false);
  std::vector<std::thread> threads;
  auto side = [](Event& mine, Event& theirs, bool first) {
    // the exact form of "signal theirs, wait for mine", with theirs cleared at once
    ArmedWait armed;
    if (mine.ArmWait(&armed.gen)) armed.event = &mine;
    if (!first) theirs.Set(), theirs.Reset();
    armed.Wait(mine, milliseconds::max(), nullptr, false);
  };
  threads.emplace_back([side] {
    side(go, done, true);  // waits for the first go
    while (!g_stop.load()) side(go, done, false);
    done.Set();
  });
  threads.emplace_back([side] {
    while (go.blocked() == 0) std::this_thread::yield();
    while (!g_stop.load()) side(done, go, false), g_rounds.fetch_add(1);
    go.Set();
  });
  return threads;
}

void RunPattern(const char* name, std::vector<std::thread> (*start)(), int secs) {
  g_stop = false;
  g_rounds = 0;
  auto threads = start();
  uint64_t last = 0;
  for (int s = 0; s < secs; ++s) {
    std::this_thread::sleep_for(std::chrono::seconds(1));
    const uint64_t now = g_rounds.load();
    if (now == last) {
      std::printf("%s %s: no round for 1 s after %llu rounds (a lost release)\n", g_exact ? "FAIL" : "old ", name,
                  static_cast<unsigned long long>(now));
      std::fflush(stdout);
      std::_Exit(g_exact ? 1 : 3);  // the threads are stuck: exit without joining them
    }
    last = now;
  }
  g_stop = true;
  for (auto& t : threads) t.join();
  std::printf("ok   %s: %llu rounds in %d s, no lost release\n", name, static_cast<unsigned long long>(g_rounds.load()), secs);
}

}  // namespace

int main(int argc, char** argv) {
  const int seconds = argc > 1 ? std::max(1, std::atoi(argv[1])) : 3;
  g_exact = !(argc > 2 && std::strcmp(argv[2], "old") == 0);
  std::printf("[%s]\n", g_exact ? "thread_signal_wait_exact on" : "old: thread_signal_wait_exact off");
  if (g_exact) Cases();
  RunPattern("one event, two threads", PingPong<0>, seconds);
  RunPattern("one event, two threads, alertable", PingPong<2>, seconds);
  RunPattern("hand-over with Set + Reset", HandOver, seconds);
  std::printf("%s\n", g_failures ? "FAILED" : "ALL OK");
  return g_failures ? 1 : 0;
}
