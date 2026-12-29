// Port 1917: the program of alertable_wait_test.py (which puts threading_posix.cpp's own code in the two marked places).
#include <pthread.h>
#include <windows.h>
#include <synchapi.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <functional>
#include <mutex>
#include <thread>
#include <utility>
#include <vector>

#include <rex/thread/own_line.h>

#include "wake_point.h"

#define CHECK(x) \
  do { \
    if (!(x)) { \
      std::printf("line %d: %s\n", __LINE__, #x); \
      std::fflush(stdout); \
      std::_Exit(1); \
    } \
  } while (0)

using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;

namespace rex {
namespace syscount { enum { kAlertWake, kAlertSlice }; }
namespace thread {
enum class WaitResult { kSuccess, kUserCallback, kTimeout, kAbandoned, kFailed };
enum class SleepResult { kSuccess, kAlerted };
namespace detail {
struct Arbiter {
  static bool WaitIfEqual(std::atomic<uint32_t>* word, uint32_t value, int64_t ns) {
    uint32_t v = value;
    if (WaitOnAddress(reinterpret_cast<volatile void*>(word), &v, sizeof(v), DWORD((ns + 999999) / 1000000))) return true;
    return GetLastError() != ERROR_TIMEOUT;
  }
  static void Wake(std::atomic<uint32_t>* word, int32_t) { WakeByAddressAll(reinterpret_cast<void*>(word)); }
};
}  // namespace detail
using WakePoint = detail::AddressWakePoint<detail::Arbiter>;
using MutexHold = std::lock_guard<std::mutex>;
static bool thread_wait_blocking = true;
constexpr int thread_alertable_slice_ms = 1000;
#define REXCVAR_GET(name) name
static std::atomic<uint64_t> g_slices{0};
#define REX_SYS_COUNT(id, n) ((id) == ::rex::syscount::kAlertSlice ? (void)g_slices.fetch_add(n) : (void)0)
inline void Sleep(std::chrono::microseconds t) { std::this_thread::sleep_for(t); }

// An event that resets itself, over a condition variable.
class PosixConditionBase {
 public:
  virtual ~PosixConditionBase() = default;
  virtual WaitResult Wait(std::chrono::milliseconds timeout, const std::atomic<bool>* interrupt = nullptr) {
    std::unique_lock<std::mutex> lock(mutex_);
    const auto done = [&] { return signaled_ || (interrupt && interrupt->load(std::memory_order_acquire)); };
    if (timeout == std::chrono::milliseconds::max()) cond_.wait(lock, done);
    else cond_.wait_for(lock, timeout, done);
    if (!signaled_) return WaitResult::kTimeout;
    signaled_ = false;
    return WaitResult::kSuccess;
  }
  virtual void InterruptWaiters() {
    std::lock_guard<std::mutex> lock(mutex_);
    ++interrupts_;
    cond_.notify_all();
  }
  bool Signal() {
    std::lock_guard<std::mutex> lock(mutex_);
    signaled_ = true;
    cond_.notify_all();
    return true;
  }
  static std::pair<WaitResult, size_t> WaitMultiple(PosixConditionBase* const* handles, size_t count, bool, std::chrono::milliseconds timeout,
                                                    WakePoint* wake, const std::atomic<bool>* interrupt) {
    if (count == 1) return {handles[0]->Wait(timeout, interrupt), 0};
    const auto end = Clock::now() + timeout;
    for (;;) {
      for (size_t i = 0; i < count; ++i)
        if (handles[i]->Wait(0ms) == WaitResult::kSuccess) return {WaitResult::kSuccess, i};
      if ((interrupt && interrupt->load(std::memory_order_acquire)) || Clock::now() >= end) return {WaitResult::kTimeout, 0};
      if (wake) wake->ParkUntil(end, [&] { return interrupt && interrupt->load(std::memory_order_acquire); });
      else std::this_thread::sleep_for(timeout);
    }
  }
  int interrupts_ = 0;

 private:
  std::mutex mutex_;
  std::condition_variable cond_;
  bool signaled_ = false;
};
inline PosixConditionBase* ConditionOf(PosixConditionBase* handle) { return handle; }
using WaitHandle = PosixConditionBase;

struct Thread {
  static Thread* GetCurrentThread();
};
template <typename T> class PosixCondition;
template <> class PosixCondition<Thread> : public PosixConditionBase {
 public:
//@QUEUE@
  void WaitStarted() const {}
  bool NothingRegistered() {
    std::lock_guard<std::mutex> lock(wake_mutex_);
    return !wake_cond_ && !wake_point_;
  }

 private:
  pthread_t thread_ = pthread_self();
  mutable std::mutex callback_mutex_;
  std::deque<std::function<void()>> user_callbacks_;
  std::atomic<bool> has_pending_user_callbacks_{false};
  std::mutex wake_mutex_;
  PosixConditionBase* wake_cond_ = nullptr;
  WakePoint* wake_point_ = nullptr;
};
static std::atomic<int> g_first{0};
Thread* Thread::GetCurrentThread() {
  thread_local PosixCondition<Thread> condition;
  ++g_first;
  Own().posix_condition = &condition;
  return nullptr;
}

//@WAITS@
}  // namespace thread
}  // namespace rex

using namespace rex::thread;
using Self = PosixCondition<Thread>;
static Self* Mine() {
  if (!Own().posix_condition) Thread::GetCurrentThread();
  return static_cast<Self*>(Own().posix_condition);
}

// The ways a thread can wait; true when a queued call ended the wait. Nothing is ever signalled here.
constexpr int kWays = 4;
static bool WaitBy(int way, std::chrono::milliseconds timeout) {
  thread_local PosixConditionBase a, b;
  PosixConditionBase* const both[2] = {&a, &b};
  switch (way) {
    case 0: {
      const WaitResult r = Wait(&a, true, timeout);
      CHECK(r == WaitResult::kUserCallback || r == WaitResult::kTimeout);
      return r == WaitResult::kUserCallback;
    }
    case 1:
    case 2: {
      const auto r = WaitMultipleAlertable(both, size_t(way), false, timeout);
      CHECK(r.first == WaitResult::kUserCallback || r.first == WaitResult::kTimeout);
      return r.first == WaitResult::kUserCallback;
    }
    default: return AlertableSleep(timeout) == SleepResult::kAlerted;
  }
}
static void Rests() {
  CHECK(!Own().alertable);
  CHECK(Mine()->NothingRegistered());
}

static void OneThread() {
  Self* const me = Mine();
  for (int way = 0; way < kWays; ++way) {
    std::vector<int> ran;
    // queued by the thread itself, outside a wait: kept for the next wait, one call a wait, in their order
    for (int i = 0; i < 3; ++i)
      me->QueueUserCallback([&ran, i] {
        CHECK(Own().alertable);
        ran.push_back(i);
      });
    CHECK(ran.empty());
    for (int i = 0; i < 3; ++i) {
      CHECK(WaitBy(way, 5000ms));
      CHECK(int(ran.size()) == i + 1 && ran.back() == i);
      Rests();
    }
    // nothing queued: the time is waited out, and a zero time returns
    auto t = Clock::now();
    CHECK(!WaitBy(way, 20ms));
    CHECK(Clock::now() - t >= 19ms);
    CHECK(!WaitBy(way, 0ms));
    Rests();
    // a call queued by the thread itself inside a call runs at once, and a call may wait itself
    me->QueueUserCallback([&] {
      me->QueueUserCallback([&] { ran.push_back(10); });
      CHECK(ran.back() == 10);
      CHECK(!WaitBy(way, 2ms));
      ran.push_back(11);
    });
    CHECK(WaitBy(way, 5000ms));
    CHECK(ran.back() == 11);
    Rests();
  }
  // an object that is set ends the wait
  PosixConditionBase a, b;
  PosixConditionBase* const both[2] = {&a, &b};
  a.Signal();
  CHECK(Wait(&a, true, 0ms) == WaitResult::kSuccess);
  b.Signal();
  CHECK(WaitMultipleAlertable(both, 2, false, std::chrono::milliseconds::max()) == std::make_pair(WaitResult::kSuccess, size_t(1)));
  CHECK(Wait(nullptr, true, 0ms) == WaitResult::kFailed);
  Rests();
}

// Calls from two other threads, while this one waits by every way in turn.
static void Others(int calls, bool blocking) {
  thread_wait_blocking = blocking;
  std::atomic<Self*> target{nullptr};
  std::atomic<int> ran{0};
  int last[2] = {-1, -1};
  std::thread waiter([&] {
    const std::thread::id id = std::this_thread::get_id();
    CHECK(!Own().posix_condition);  // a thread the host did not make: its condition is made at the first wait
    const int first = g_first;
    CHECK(!WaitBy(0, 0ms));
    CHECK(g_first == first + 1 && Own().posix_condition);
    target = Mine();
    for (int way = 0; ran < 2 * calls; way = (way + 1) % kWays) {
      const int before = ran;
      if (WaitBy(way, 10'000ms)) CHECK(ran == before + 1);
      else CHECK(!"a call was lost");
      CHECK(!Own().alertable);
    }
    CHECK(id == std::this_thread::get_id());
    Rests();
    target = nullptr;
  });
  std::thread from[2];
  while (!target) std::this_thread::yield();
  Self* const to = target;
  const auto t = Clock::now();
  for (int k = 0; k < 2; ++k)
    from[k] = std::thread([&, k] {
      for (int i = 0; i < calls; ++i) {
        while (ran < 2 * i - 8) std::this_thread::yield();  // (so that the waiter does park)
        to->QueueUserCallback([&, k, i] {
          CHECK(last[k] == i - 1);
          last[k] = i;
          ++ran;
        });
      }
    });
  for (auto& f : from) f.join();
  waiter.join();
  CHECK(ran == 2 * calls && last[0] == calls - 1 && last[1] == calls - 1);
  std::printf("%d calls in %lld ms, %s\n", 2 * calls, (long long)std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - t).count(),
              blocking ? "parked" : "polled");
}

// A call for a thread that is parked wakes it: far sooner than the look of every second.
static void WakesAtOnce() {
  thread_wait_blocking = true;
  for (int way = 0; way < kWays; ++way) {
    int64_t best = INT64_MAX;
    for (int n = 0; n < 8; ++n) {
      std::atomic<Self*> target{nullptr};
      std::atomic<int64_t> woke{0};
      std::thread waiter([&] {
        target = Mine();
        CHECK(WaitBy(way, 60'000ms));
        woke = Clock::now().time_since_epoch().count();
      });
      while (!target) std::this_thread::yield();
      std::this_thread::sleep_for(15ms);
      const int64_t t = Clock::now().time_since_epoch().count();
      target.load()->QueueUserCallback([] {});
      waiter.join();
      best = std::min(best, woke - t);
    }
    CHECK(best < std::chrono::nanoseconds(300ms).count());
  }
}

int main() {
  OneThread();
  thread_wait_blocking = false;
  OneThread();
  WakesAtOnce();
  Others(20000, true);
  Others(300, false);
  std::printf("%llu looks without a call\n", (unsigned long long)g_slices.load());
}
