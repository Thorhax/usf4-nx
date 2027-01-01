// Port 1465 (2026-12-27): host test of sdk/src/core/timer_queue.cpp (compiled in here): the order timers fire in, repeating and
// single ones, one that disarms itself, Disarm waiting for a callback that runs, timers queued from many threads at once, and
// that the queue lets go of every item.
//
//   clang++ -O2 -std=c++20 -static -DFMT_HEADER_ONLY -I sdk/include -I sdk/thirdparty/fmt/include tools/tests/timer_queue_test.cpp -o out/timer_queue_test.exe -lsynchronization
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <functional>
#include <memory>
#include <mutex>
#include <string_view>
#include <thread>
#include <vector>

#include <rex/thread/timer_queue.h>

#include "../../sdk/src/core/timer_queue.cpp"

namespace rex::thread {
void set_current_thread_name(std::string_view) {}
}  // namespace rex::thread

using namespace std::chrono;
using namespace rex::thread;
using clock_type = TimerQueueWaitItem::clock;

namespace {
int g_failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) std::printf("FAILED: %s\n", what), ++g_failures;
}
std::mutex g_mutex;
std::vector<int> g_order;
void Note(void* what) {
  std::lock_guard lock(g_mutex);
  g_order.push_back(int(reinterpret_cast<intptr_t>(what)));
}
std::vector<int> TakeOrder() {
  std::lock_guard lock(g_mutex);
  return std::exchange(g_order, {});
}
void* Id(int i) { return reinterpret_cast<void*>(intptr_t(i)); }
}  // namespace

int main() {
  // By time, whatever the order they were queued in; at the same time the one queued before (each taken over on its own).
  const auto t = clock_type::now() + milliseconds(150);
  std::vector<std::weak_ptr<TimerQueueWaitItem>> weak;
  const auto queue = [&](int id, clock_type::time_point due) {
    weak.push_back(QueueTimerOnce(&Note, Id(id), due));
    std::this_thread::sleep_for(milliseconds(5));
  };
  queue(5, t + milliseconds(40));
  queue(1, t);
  queue(3, t + milliseconds(20));
  queue(4, t + milliseconds(20));
  queue(2, t);
  std::this_thread::sleep_for(milliseconds(300));
  Check(TakeOrder() == std::vector<int>({1, 2, 3, 4, 5}), "order by time, then as queued");
  for (auto& w : weak) Check(w.expired(), "a fired item is let go of");

  // Taken over at once: the last of the same time first (the dispatch thread is held in a callback meanwhile).
  std::atomic<int> gate{0};
  (void)QueueTimerOnce([&](void*) { gate = 1; while (gate != 2) std::this_thread::yield(); }, nullptr, clock_type::now());
  while (gate != 1) std::this_thread::yield();
  const auto u = clock_type::now() + milliseconds(50);
  for (int i = 1; i <= 4; ++i) (void)QueueTimerOnce(&Note, Id(i), u);
  gate = 2;
  std::this_thread::sleep_for(milliseconds(150));
  Check(TakeOrder() == std::vector<int>({4, 3, 2, 1}), "taken over at once: the last first");

  // A repeating one, disarmed from outside while it runs: none runs after Disarm.
  std::atomic<int> runs{0};
  std::atomic<bool> gone{false}, late{false};
  const auto begun = clock_type::now();
  auto repeating = QueueTimerRecurring([&](void*) {
    if (gone) late = true;
    ++runs;
    std::this_thread::sleep_for(microseconds(300));
    if (gone) late = true;
  }, nullptr, clock_type::now(), milliseconds(1));
  std::this_thread::sleep_for(milliseconds(200));
  if (auto item = repeating.lock()) item->Disarm();
  gone = true;
  const int n = runs;
  std::this_thread::sleep_for(milliseconds(30));
  const auto ran_ms = duration_cast<milliseconds>(clock_type::now() - begun).count();
  Check(n >= 5 && n <= ran_ms + 2, "at most one a millisecond");
  Check(runs == n && !late, "nothing runs once Disarm has returned");
  Check(repeating.expired(), "a disarmed item is let go of");

  // Many of those, started and disarmed at once by several threads; Disarm often meets the callback.
  {
    std::atomic<int> bad{0}, met{0};
    std::vector<std::thread> threads;
    for (int k = 0; k < 4; ++k)
      threads.emplace_back([&] {
        for (int i = 0; i < 1500; ++i) {
          auto alive = std::make_shared<std::atomic<int>>(1);
          auto item = QueueTimerRecurring([alive, &bad, &met](void*) {
            if (alive->load() != 1) ++bad;
            ++met;
            for (int s = 0; s < 200; ++s) std::atomic_signal_fence(std::memory_order_seq_cst);
            if (alive->load() != 1) ++bad;
          }, nullptr, clock_type::now(), microseconds(50));
          if (i % 3) std::this_thread::yield();
          if (auto locked = item.lock()) locked->Disarm();
          alive->store(0);
        }
      });
    for (auto& th : threads) th.join();
    Check(bad == 0, "no callback runs after its Disarm");
    Check(met > 0, "some ran");
  }

  // Disarmed by its own callback.
  runs = 0;
  std::weak_ptr<TimerQueueWaitItem> self;
  std::atomic<bool> set{false};
  self = QueueTimerRecurring([&](void*) {
    while (!set) std::this_thread::yield();
    if (++runs == 3)
      if (auto item = self.lock()) item->Disarm();
  }, nullptr, clock_type::now(), milliseconds(2));
  set = true;
  std::this_thread::sleep_for(milliseconds(100));
  Check(runs == 3 && self.expired(), "disarmed by itself: no more, and let go of");

  // From many threads, every one fires.
  runs = 0;
  std::vector<std::thread> threads;
  for (int k = 0; k < 4; ++k)
    threads.emplace_back([&] {
      for (int i = 0; i < 5000; ++i)
        (void)QueueTimerOnce([&](void*) { ++runs; }, nullptr, clock_type::now() + microseconds(i % 7 * 100));
    });
  for (auto& th : threads) th.join();
  for (int i = 0; i < 200 && runs != 20000; ++i) std::this_thread::sleep_for(milliseconds(10));
  Check(runs == 20000, "queued by four threads: all fired");

  // Far off and never due: the process still ends.
  (void)QueueTimerOnce(&Note, nullptr, clock_type::now() + hours(1000));
  std::printf(g_failures ? "timer_queue_test: %d failed\n" : "timer_queue_test: ok\n", g_failures);
  return g_failures != 0;
}
