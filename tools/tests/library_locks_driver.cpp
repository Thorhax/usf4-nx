// Port 1489: what library_locks_test.py runs, instruction by instruction, on its model of the console's threads: std::mutex and its relations as
// the game's host code uses them, against sdk/src/core/library_calls_switch.cpp and the installed libstdc++, newlib and libnx.
#include <pthread.h>
#include <switch.h>

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <mutex>
#include <new>
#include <shared_mutex>

using namespace std::chrono_literals;

// (rex/sys_counters.h, port 1698: no report is written here)
namespace rex::syscount {
[[gnu::visibility("hidden")]] extern std::atomic<bool> g_switch_counting;
std::atomic<bool> g_switch_counting{false};
}  // namespace rex::syscount
extern "C" void RexSwitchPerfAdd(unsigned, uint64_t) {}

extern "C" int __real_pthread_mutex_lock(pthread_mutex_t*);
extern "C" int __real_pthread_mutex_trylock(pthread_mutex_t*);
extern "C" int __real_pthread_mutex_unlock(pthread_mutex_t*);

// Volatile, and each step a load and a store of its own: two threads inside at once lose a count.
struct Count {
  volatile uint32_t n, inside;
};
static inline void Work(Count& c) {
  if (c.inside) __builtin_trap();
  c.inside = 1;
  c.n = c.n + 1;
  if (c.inside != 1) __builtin_trap();
  c.inside = 0;
}

struct State {
  std::mutex plain;
  std::recursive_mutex again;
  std::timed_mutex timed;
  std::recursive_timed_mutex timed_again;
  std::shared_mutex shared;
  std::mutex m;
  std::condition_variable cv, room;
  std::condition_variable_any any;
  Count by_plain, by_again, by_timed, by_timed_again, by_shared, by_event;
  volatile uint32_t queue, made, taken, failed_tries, timeouts, late, go, seen;
  volatile uint64_t start, end;
};
alignas(State) static unsigned char g_room[sizeof(State)];
static State& S() { return *reinterpret_cast<State*>(g_room); }

extern "C" {
[[gnu::used]] uint32_t kCounts[] = {offsetof(State, by_plain), offsetof(State, by_again), offsetof(State, by_timed), offsetof(State, by_timed_again),
                                    offsetof(State, by_shared), offsetof(State, queue), offsetof(State, made), offsetof(State, taken),
                                    offsetof(State, failed_tries), offsetof(State, timeouts), offsetof(State, late), offsetof(State, seen),
                                    offsetof(State, start), offsetof(State, end), offsetof(State, by_event)};
[[gnu::used]] unsigned char* kRoom = g_room;

[[gnu::used]] void t_setup() { new (g_room) State(); }

[[gnu::used]] void t_plain(uint32_t n) {
  for (; n; --n) {
    std::lock_guard<std::mutex> hold(S().plain);
    Work(S().by_plain);
  }
}
// The library's own functions on the same lock: what a lock taken before the start's look, or by newlib itself, does.
[[gnu::used]] void t_plain_library(uint32_t n) {
  pthread_mutex_t* const m = S().plain.native_handle();
  for (; n; --n) {
    if (n & 1) __real_pthread_mutex_lock(m);
    else while (__real_pthread_mutex_trylock(m)) svcSleepThread(1000);
    Work(S().by_plain);
    if (n & 2) __real_pthread_mutex_unlock(m);
    else S().plain.unlock();
  }
}
[[gnu::used]] void t_try(uint32_t n) {
  while (n) {
    if (!S().plain.try_lock()) {
      S().failed_tries = 1;  // (told only; no count: the search over every order would never end)
      svcSleepThread(500);
      continue;
    }
    Work(S().by_plain);
    if (S().plain.try_lock()) __builtin_trap();  // this thread has it: a std::mutex says no
    S().plain.unlock();
    --n;
  }
}
[[gnu::used]] void t_recursive(uint32_t n) {
  for (; n; --n) {
    S().again.lock();
    if (n % 3 == 0) {
      if (!S().again.try_lock()) __builtin_trap();
      S().again.lock();
      Work(S().by_again);
      S().again.unlock();
      S().again.unlock();
    }
    Work(S().by_again);
    S().again.unlock();
    if (n % 4 == 0 && S().again.try_lock()) {
      Work(S().by_again);
      S().by_again.n = S().by_again.n - 1;
      S().again.unlock();
    }
  }
}
// The library's condition wait gives a recursive lock back only when it is held once, and holds it once again after.
[[gnu::used]] void t_recursive_wait(uint32_t n) {
  pthread_mutex_t* const m = S().again.native_handle();
  static pthread_cond_t c = PTHREAD_COND_INITIALIZER;
  for (; n; --n) {
    S().again.lock();
    timespec at{};
    clock_gettime(CLOCK_REALTIME, &at);
    at.tv_nsec += 20000;
    if (at.tv_nsec >= 1000000000) at.tv_nsec -= 1000000000, at.tv_sec += 1;
    pthread_cond_timedwait(&c, m, &at);
    Work(S().by_again);
    S().again.unlock();
  }
}
[[gnu::used]] void t_timed(uint32_t n) {
  while (n) {
    if (n & 1) {
      if (!S().timed.try_lock_for(30us)) {
        S().timeouts = S().timeouts + 1;
        continue;
      }
    } else {
      S().timed.lock();
    }
    Work(S().by_timed);
    if (n % 5 == 0) svcSleepThread(60000);  // longer than the others wait
    S().timed.unlock();
    --n;
  }
}
[[gnu::used]] void t_timed_recursive(uint32_t n) {
  while (n) {
    if (!S().timed_again.try_lock_until(std::chrono::steady_clock::now() + 25us)) continue;
    while (!S().timed_again.try_lock()) {}  // (it says no while another thread looks at the lock's inside: libstdc++, allowed)
    Work(S().by_timed_again);
    S().timed_again.unlock();
    if (n % 4 == 0) svcSleepThread(40000);
    S().timed_again.unlock();
    --n;
  }
}
[[gnu::used]] void t_shared(uint32_t n) {
  for (; n; --n) {
    if (n & 1) {
      std::unique_lock<std::shared_mutex> hold(S().shared);
      Work(S().by_shared);
    } else {
      std::shared_lock<std::shared_mutex> hold(S().shared);
      if (S().by_shared.inside) __builtin_trap();
    }
  }
}
// A queue of three places: waits for room, waits for goods (without end, with one, with a predicate, through condition_variable_any).
[[gnu::used]] void t_make(uint32_t n) {
  for (; n; --n) {
    std::unique_lock<std::mutex> hold(S().m);
    S().room.wait(hold, [] { return S().queue < 3; });
    S().queue = S().queue + 1;
    S().made = S().made + 1;
    if (n & 1) hold.unlock();
    if (n % 4 == 0) S().cv.notify_all();
    else S().cv.notify_one();
    S().any.notify_one();
  }
}
[[gnu::used]] void t_take(uint32_t n) {
  for (; n; --n) {
    std::unique_lock<std::mutex> hold(S().m);
    while (S().queue == 0) S().cv.wait(hold);
    S().queue = S().queue - 1;
    S().taken = S().taken + 1;
    S().room.notify_all();
  }
}
[[gnu::used]] void t_take_timed(uint32_t n) {
  while (n) {
    std::unique_lock<std::mutex> hold(S().m);
    if (n & 1 ? !S().cv.wait_for(hold, 15us, [] { return S().queue != 0; }) : !S().any.wait_for(hold, 15us, [] { return S().queue != 0; })) {
      S().timeouts = S().timeouts + 1;
      continue;
    }
    S().queue = S().queue - 1;
    S().taken = S().taken + 1;
    --n;
    S().room.notify_one();
  }
}
// A wait with an end does not come back before it (both clocks).
[[gnu::used]] void t_deadline(uint32_t n) {
  std::mutex mine;
  std::condition_variable never;
  std::unique_lock<std::mutex> hold(mine);
  for (; n; --n) {
    const auto at = std::chrono::steady_clock::now() + 40us;
    while (never.wait_until(hold, at) != std::cv_status::timeout) {}
    if (std::chrono::steady_clock::now() < at) S().late = S().late + 1;
    const auto wall = std::chrono::system_clock::now() + 40us;
    while (never.wait_until(hold, wall) != std::cv_status::timeout) {}
    if (std::chrono::system_clock::now() < wall) S().late = S().late + 1;
    if (!hold.owns_lock() || mine.try_lock()) __builtin_trap();
  }
}
// Port 1698: an event that clears itself, each signal taken by one of its waiters, and one that stays signalled.
static Event g_event = {0x5001, 0x5002, true}, g_stays = {0x5003, 0x5004, false};
[[gnu::used]] void t_send(uint32_t n) {
  for (; n; --n) {
    const uint32_t before = S().by_event.n;
    svcSignalEvent(g_event.wevent);
    while (S().by_event.n == before) svcSleepThread(700);
  }
  svcSignalEvent(g_stays.wevent);
}
[[gnu::used]] void t_receive(uint32_t n) {
  while (n) {
    const uint64_t from = armGetSystemTick();
    const Result got = eventWait(&g_event, n & 1 ? 5000 : UINT64_MAX);
    if (R_SUCCEEDED(got)) {
      std::lock_guard<std::mutex> hold(S().plain);
      Work(S().by_event);
      --n;
    } else if (R_VALUE(got) != KERNELRESULT(TimedOut) || armGetSystemTick() - from < armNsToTicks(5000)) {
      __builtin_trap();
    }
  }
  for (int i = 0; i < 3; ++i)
    if (R_FAILED(eventWait(&g_stays, UINT64_MAX))) __builtin_trap();
  if (R_VALUE(eventWait(&g_event, 0)) != KERNELRESULT(TimedOut)) __builtin_trap();
}
// For the test's search over every order, where time stands still: no wait with an end.
[[gnu::used]] void t_receive_all(uint32_t n) {
  for (; n; --n) {
    if (R_FAILED(eventWait(&g_event, UINT64_MAX))) __builtin_trap();
    std::lock_guard<std::mutex> hold(S().plain);
    Work(S().by_event);
  }
  if (R_FAILED(eventWait(&g_stays, UINT64_MAX))) __builtin_trap();
}
[[gnu::used]] void t_short(uint32_t n) {  // as little as shows two at once inside
  for (; n; --n) {
    std::lock_guard<std::mutex> hold(S().plain);
    S().by_plain.n = S().by_plain.n + 1;
  }
}
[[gnu::used]] void t_put(uint32_t n) {  // a goods a round, told of after the lock is given back or before
  for (; n; --n) {
    std::unique_lock<std::mutex> hold(S().m);
    S().queue = S().queue + 1;
    if (n & 1) hold.unlock();
    S().cv.notify_one();
  }
}
[[gnu::used]] void t_get(uint32_t n) {
  for (; n; --n) {
    std::unique_lock<std::mutex> hold(S().m);
    while (S().queue == 0) S().cv.wait(hold);
    S().queue = S().queue - 1;
  }
}
// Port 1699: several wait for the same notify_all.
static std::mutex g_gate_lock;
static std::condition_variable g_gate;
static uint32_t g_open = 0;
[[gnu::used]] void t_gate(uint32_t n) {
  for (uint32_t k = 1; k <= n; ++k) {
    std::unique_lock<std::mutex> hold(g_gate_lock);
    g_gate.wait(hold, [&] { return g_open >= k; });
  }
}
[[gnu::used]] void t_open(uint32_t n) {
  for (; n; --n) {
    svcSleepThread(3000);
    std::lock_guard<std::mutex> hold(g_gate_lock);
    ++g_open;
    g_gate.notify_all();
  }
}
[[gnu::used]] void t_clock(uint32_t n) {
  auto last = std::chrono::steady_clock::now();
  for (; n; --n) {
    const auto now = std::chrono::steady_clock::now();
    if (now < last) __builtin_trap();
    last = now;
    timespec t{};
    clock_gettime(n & 1 ? CLOCK_MONOTONIC : CLOCK_REALTIME, &t);
    const int64_t library = int64_t(t.tv_sec) * 1000000000 + t.tv_nsec;
    // The library's was asked later. Ours can still be ahead of it by its rounding (52 ns) and by the time the start's reading of both took,
    // ten ticks or so in this model; a wait then lasts that much longer, never shorter.
    if (last.time_since_epoch().count() > library + 1500) __builtin_trap();
  }
}
}
