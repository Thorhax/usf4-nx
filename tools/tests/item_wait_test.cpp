// Port 2001 (splatterhouse-nx, 2026-12-28): the kernel's dispatch thread takes an item only when there is one.
//   clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/item_wait_test.cpp -o t && ./t
#include <atomic>
#include <condition_variable>
#include <cstdio>
#include <functional>
#include <list>
#include <mutex>
#include <thread>

#include <rex/system/item_wait.h>

static int g_bad = 0;
static void Check(bool ok, const char* what) {
  std::printf("%s  %s\n", ok ? "ok  " : "FAIL", what);
  g_bad += !ok;
}

// A condition variable that comes back for nothing, a given number of times, before 'then' happens.
struct Wakes {
  int nothing;
  std::function<void()> then;
  int waits = 0;
  void wait(int& lock) {
    ++waits;
    ++lock;
    if (nothing-- == 0) then();
  }
};

int main() {
  using rex::system::WaitForItem;
  int lock = 0;
  std::list<int> queue;
  bool running = true;
  Wakes three{3, [&] { queue.push_back(7); }};
  Check(WaitForItem(queue, running, three, lock) && three.waits == 4 && queue.front() == 7, "three wake-ups for nothing, then an item");
  Wakes never{0, [] {}};
  Check(WaitForItem(queue, running, never, lock) && never.waits == 0, "an item that is there is not waited for");
  running = false;
  Check(WaitForItem(queue, running, never, lock), "an item queued before the end is still done");
  queue.clear();
  Check(!WaitForItem(queue, running, never, lock) && never.waits == 0, "the end: no item, no wait");
  running = true;
  Wakes stop{2, [&] { running = false; }};
  Check(!WaitForItem(queue, running, stop, lock) && stop.waits == 3, "the end while it waits");

  // Two threads, with notifies that bring nothing between the items.
  std::mutex m;
  std::condition_variable_any cv;
  std::list<int> items;
  bool on = true;  // written under the lock
  long long sum = 0;
  int taken = 0;
  std::thread worker([&] {
    std::unique_lock<std::mutex> l(m);
    while (WaitForItem(items, on, cv, l)) {
      sum += items.front();
      items.pop_front();
      ++taken;
    }
  });
  for (int i = 1; i <= 20000; ++i) {
    cv.notify_all();
    if (i % 2) {
      std::lock_guard<std::mutex> g(m);
      items.push_back(i);
    }
    cv.notify_all();
  }
  {
    std::lock_guard<std::mutex> g(m);
    on = false;
  }
  cv.notify_all();
  worker.join();
  Check(taken == 10000 && sum == 100000000, "10,000 items among 40,000 notifies");
  std::printf(g_bad ? "%d FAILED\n" : "PASS\n", g_bad);
  return g_bad != 0;
}
