// Ports 998-1000 (2026-12-26): host test of sdk/include/rex/thread/yield_rules.h: which spin-wait hint yields
// (switch_spin_hint_every), the smart nap of a low priority Sleep(0) (switch_smart_nap) with WaitOnAddress for
// svcWaitForAddress, and the limit of an exempt thread's quick yields (switch_yield_exempt_limit).
//
//   C:\devkitPro\msys2\clang64\bin\clang++.exe -O2 -std=c++20 -static -I sdk/include tools/tests/yield_rules_test.cpp -o out/yield_rules_test.exe -lsynchronization
#include <windows.h>
#include <synchapi.h>

#include <cstdio>
#include <thread>

#include <rex/thread/yield_rules.h>

using namespace rex::thread;
using namespace std::chrono;

static int g_failures = 0;
static void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  if (!ok) ++g_failures;
}

static int g_waits = 0;
struct Arbiter {
  static void WaitIfEqual(std::atomic<uint32_t>* word, uint32_t value, int64_t ns) {
    ++g_waits;
    uint32_t v = value;
    // The host's shortest wait is a millisecond or more: a longer one here, so an early end shows.
    WaitOnAddress(reinterpret_cast<volatile void*>(word), &v, sizeof(v), DWORD(ns / 100'000 * 300));
  }
};

int main() {
  {
    uint32_t c = 0;
    int yields = 0;
    for (int i = 0; i < 1000; ++i) yields += SpinHintYields(c, 1);
    Check(yields == 1000 && c == 0, "hints, 1: every one yields");
    yields = 0;
    for (int i = 0; i < 10; ++i) yields += SpinHintYields(c, 0);
    Check(yields == 10, "hints, 0: as 1");
    yields = 0;
    int first = 0;
    for (int i = 1; i <= 1000; ++i)
      if (SpinHintYields(c, 100) && ++yields == 1) first = i;
    Check(yields == 10 && first == 100, "hints, 100: ten of a thousand, the first at the hundredth");
    yields = 0;
    for (int i = 0; i < 50; ++i) yields += SpinHintYields(c, 100);
    for (int i = 0; i < 5; ++i) yields += SpinHintYields(c, 20);  // the key lowered while the count is past it
    Check(yields == 1, "hints: the key lowered while running yields at once, then counts again");
  }
  {
    Check(!ExemptYieldSleeps(0xFFFFFFFFu, 0), "exempt, 0: never sleeps");
    Check(!ExemptYieldSleeps(256, 256) && ExemptYieldSleeps(257, 256), "exempt, 256: from the 257th on");
  }
  {
    std::atomic<uint32_t> progress{7}, sleepers{0};
    SmartNapState s;
    int yields = 0;
    auto yield = [&] { ++yields; };
    SmartNap<Arbiter>(s, progress, sleepers, yield);
    Check(yields == 1 && g_waits == 0 && s.seen == 7, "nap: the first Sleep(0) yields");
    progress.fetch_add(1);
    SmartNap<Arbiter>(s, progress, sleepers, yield);
    Check(yields == 2 && g_waits == 0, "nap: progress since the last: yields");
    // The rule itself, without the clock.
    const auto now = steady_clock::now();
    SmartNapState r{now, 3};
    Check(!SmartNapYields(r, now + microseconds(199), 3), "nap: again within 200 us, no progress: sleeps");
    Check(SmartNapYields(r, now + microseconds(201), 3), "nap: after 200 us of something else: yields");
    Check(SmartNapYields(r, now, 2), "nap: a word that differs either way is progress (it wraps)");
    // A sleeping thread ends at the bump, and looks once more without sleeping.
    s.previous = steady_clock::now() + seconds(10);  // (keeps the 200 us rule out of a loaded machine's way)
    s.seen = progress.load();
    std::thread bump([&] {
      while (sleepers.load() == 0) std::this_thread::yield();
      std::this_thread::sleep_for(milliseconds(5));
      progress.fetch_add(1);
      if (sleepers.load() != 0) WakeByAddressAll(&progress);
    });
    const auto t0 = steady_clock::now();
    SmartNap<Arbiter>(s, progress, sleepers, yield);
    const auto took = duration_cast<milliseconds>(steady_clock::now() - t0).count();
    bump.join();
    Check(g_waits == 1 && yields == 2 && took < 250, "nap: progress ends the sleep");
    Check(sleepers.load() == 0, "nap: nobody left counted asleep");
    SmartNap<Arbiter>(s, progress, sleepers, yield);
    Check(yields == 3, "nap: the progress that ended it lets the next one yield");
  }
  {
    using std::chrono::microseconds;
    Check(SelfCloseWait(microseconds(0), 0).count() == 0 && SelfCloseWait(microseconds(-5), 0).count() == 0, "own close, 0: no wait");
    Check(SelfCloseWait(microseconds(300), 20).count() == 19'700, "own close: what is missing to the age");
    Check(SelfCloseWait(microseconds(20'000), 20).count() == 0 && SelfCloseWait(std::chrono::hours(900), 20).count() == 0,
          "own close: an older thread does not wait");
    Check(SelfCloseWait(microseconds(-1'000'000), 20).count() == 20'000, "own close: never more than the age asked for");
    // Unreal's order: the creator wakes late from the event and then reads the thread object.
    for (uint32_t min_age : {0u, 60u}) {
      std::atomic<uint32_t> begun{0}, handle{0xF8000010};
      std::thread worker([&] {
        const auto started = steady_clock::now();
        begun.store(1);
        std::this_thread::sleep_for(SelfCloseWait(duration_cast<microseconds>(steady_clock::now() - started), min_age));
        handle.store(0);
      });
      while (!begun.load()) std::this_thread::yield();
      if (!min_age) while (handle.load()) std::this_thread::yield();  // (the worst case, made certain)
      const bool made = handle.load() != 0;
      worker.join();
      Check(made == (min_age != 0), min_age ? "own close: the creator still reads the handle" : "own close, 0: the race as it was");
    }
  }
  {
    // Port 2031: how often a taken lock is looked at, and that two threads at one lock lose nothing by it
    for (uint32_t turns : {0u, 1u, 7u, 256u})
      for (uint32_t free_at : {0u, 1u, 6u, 300u}) {
        uint32_t looks = 0;
        const bool seen = SpinSeesFree([&] { return looks++ < free_at; }, turns);
        Check(seen == (free_at < turns), "spin: free is seen when it comes in time");
        Check(looks == (seen ? free_at + 1 : turns), "spin: never more looks than asked for");
      }
    std::atomic<uint32_t> word{0};
    uint64_t guarded = 0;
    auto worker = [&](uint32_t self) {
      for (int i = 0; i < 200'000; ++i) {
        for (uint32_t none = 0; !word.compare_exchange_strong(none, self, std::memory_order_acquire); none = 0)
          if (!SpinSeesFree([&] { return word.load(std::memory_order_relaxed) != 0; }, 256)) std::this_thread::yield();
        ++guarded;
        word.store(0, std::memory_order_release);
      }
    };
    std::thread a(worker, 1), b(worker, 2);
    a.join();
    b.join();
    Check(guarded == 400'000 && word.load() == 0, "spin: two threads at one lock");
  }
  std::printf("%s\n", g_failures ? "FAILED" : "ALL OK");
  return g_failures ? 1 : 0;
}
