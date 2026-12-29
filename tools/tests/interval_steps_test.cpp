// Port 1673: the steps of rex::thread::IntervalThread (sdk/src/core/interval_steps.h) beside the timer queue's own arithmetic for
// a repeating timer (TimerQueue::Fire), call by call, with calls that come early, late by a little and late by hours.
//   clang++ -O2 -std=c++20 -static -I sdk/include tools/tests/interval_steps_test.cpp -o out/interval_steps_test.exe
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <random>

#include "../../sdk/src/core/interval_steps.h"

int main() {
  using clock = std::chrono::steady_clock;
  std::mt19937_64 rng(1673);
  uint64_t checked = 0;
  for (int run = 0; run < 2000; ++run) {
    const uint64_t second = 1'000'000'000;  // the queue counts nanoseconds; the console's counter 19.2 a microsecond
    const uint64_t interval = (1 + rng() % 50) * 1'000'000;
    const rex::thread::detail::IntervalSteps steps{interval, second};
    uint64_t due = run % 3 == 0 ? ~uint64_t(0) - rng() % (second * 3) : rng() % (second * 3);  // also around the counter's end
    const uint64_t base = due;
    clock::duration queue_due{0};
    const clock::duration step(interval);
    for (int i = 0; i < 300; ++i) {
      uint64_t late = rng() % interval;
      if (rng() % 20 == 0) late = rng() % (5 * second);
      if (rng() % 100 == 0) late = rng() % (30'000 * second);
      const uint64_t now = due + late;
      // TimerQueue::Fire
      const clock::duration queue_now(int64_t(now - base));
      queue_due += step;
      if (queue_now - queue_due > std::chrono::seconds(1)) queue_due += ((queue_now - queue_due) / step + 1) * step;
      due = steps.Next(due, now);
      if (int64_t(due - base) != queue_due.count() || int64_t(due - now) > int64_t(interval)) {
        std::printf("run %d call %d: %lld, the timer queue %lld\n", run, i, (long long)(due - base), (long long)queue_due.count());
        return 1;
      }
      ++checked;
    }
  }
  std::printf("interval_steps_test: ok (%llu calls)\n", (unsigned long long)checked);
  return 0;
}
