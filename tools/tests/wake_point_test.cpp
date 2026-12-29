// Port 1465 (2026-12-27): host test of sdk/src/core/wake_point.h's AddressWakePoint (WaitForMultipleObjects callers, alertable
// waits and the timer thread on the Switch), with Windows' WaitOnAddress for svcWaitForAddress (as pulse_event_test.cpp), and of
// the PC's WakePoint beside it. Three threads hand one parked thread work as fast as they can, sometimes with a pause so that it
// sleeps: every poke must reach it (a lost one shows as a park that lasts to its deadline). Then the deadline itself.
//
//   C:\devkitPro\msys2\clang64\bin\clang++.exe -O2 -std=c++20 -static tools/tests/wake_point_test.cpp -o out/wake_point_test.exe -lsynchronization
#include <windows.h>
#include <synchapi.h>

#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <thread>

#include "../../sdk/src/core/wake_point.h"

using namespace std::chrono;

namespace {
std::atomic<uint64_t> g_wakes{0};  // system calls

struct WinArbiter {
  static bool WaitIfEqual(std::atomic<uint32_t>* word, uint32_t value, int64_t ns) {
    uint32_t v = value;
    if (WaitOnAddress(reinterpret_cast<volatile void*>(word), &v, sizeof(v), DWORD((ns + 999999) / 1000000))) return true;
    return GetLastError() != ERROR_TIMEOUT;
  }
  static void Wake(std::atomic<uint32_t>* word, int32_t) {
    g_wakes.fetch_add(1, std::memory_order_relaxed);
    WakeByAddressAll(reinterpret_cast<void*>(word));
  }
};

int g_failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) std::printf("FAILED: %s\n", what), ++g_failures;
}

template <typename Point>
void Work(const char* name) {
  Point point;
  constexpr uint32_t kThreads = 3, kEach = 200000;
  std::atomic<uint32_t> given[kThreads]{};
  uint32_t taken[kThreads]{};
  std::atomic<bool> lost{false};
  std::atomic<uint32_t> seen_total{0};
  g_wakes = 0;
  std::thread parked([&] {
    uint32_t total = 0;
    while (total < kThreads * kEach) {
      const bool woke = point.ParkUntil(steady_clock::now() + seconds(5), [&] {
        for (uint32_t i = 0; i < kThreads; ++i)
          if (given[i].load(std::memory_order_acquire) != taken[i]) return true;
        return false;
      });
      if (!woke) {
        lost = true;
        return;
      }
      for (uint32_t i = 0; i < kThreads; ++i) {
        const uint32_t now = given[i].load(std::memory_order_acquire);
        total += now - taken[i];
        taken[i] = now;
      }
      seen_total.store(total, std::memory_order_release);
    }
  });
  std::thread pokers[kThreads];
  for (uint32_t t = 0; t < kThreads; ++t)
    pokers[t] = std::thread([&, t] {
      for (uint32_t i = 0; i < kEach && !lost.load(std::memory_order_relaxed); ++i) {
        given[t].store(i + 1, std::memory_order_release);
        point.Poke();
        if ((i & 1023) == t * 100) std::this_thread::sleep_for(microseconds(200));  // it goes to sleep
        if ((i & 63) == 7 * t) {  // one at a time: wait until this one was taken
          while (given[t].load() == i + 1 && seen_total.load(std::memory_order_acquire) == 0 && !lost.load()) std::this_thread::yield();
        }
      }
    });
  for (auto& t : pokers) t.join();
  parked.join();
  Check(!lost, name);
  Check(seen_total.load() == kThreads * kEach || lost, "every item taken");
  std::printf("%s: %u pokes, %llu wake calls\n", name, kThreads * kEach, static_cast<unsigned long long>(g_wakes.load()));
}

template <typename Point>
void Deadline() {
  Point point;
  const auto t0 = steady_clock::now();
  Check(!point.ParkUntil(t0 + milliseconds(30), [] { return false; }), "nobody poked: false");
  Check(steady_clock::now() - t0 >= milliseconds(29), "not before the deadline");
  Check(point.ParkUntil(t0, [] { return true; }), "ready although the time is over");
  Check(!point.ParkUntil(t0, [] { return false; }), "the time is over");
  std::atomic<bool> flag{false};
  std::thread poker([&] {
    std::this_thread::sleep_for(milliseconds(20));
    point.Poke();  // for nothing: it sleeps on
    std::this_thread::sleep_for(milliseconds(20));
    flag.store(true, std::memory_order_release);
    point.Poke();
  });
  Check(point.ParkUntil(steady_clock::time_point::max(), [&] { return flag.load(std::memory_order_acquire); }), "for good");
  Check(steady_clock::now() - t0 < seconds(5), "woken by the poke");
  poker.join();
}
}  // namespace

int main() {
  using Address = rex::thread::detail::AddressWakePoint<WinArbiter>;
  Deadline<Address>();
  Deadline<rex::thread::detail::WakePoint>();
  Work<Address>("address");
  Work<rex::thread::detail::WakePoint>("condition variable");
  std::printf(g_failures ? "wake_point_test: %d failed\n" : "wake_point_test: ok\n", g_failures);
  return g_failures != 0;
}
