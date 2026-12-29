// Port 1171 (mf2_nx, MasaGratoR's kernel_poll_block_after, reworked): rex/system/poll_streak.h, when a polling guest
// thread waits on its object.
//  - After `after` timed-out polls of one object in a row, not before; and from then on until something ends the row.
//  - What ends it: a poll that took the object, another object, a gap longer than the rule's between one poll's end and
//    the next one's start, a wait with a timeout, a clock that went back. A long yield inside a poll does not.
//  - Key off (after 0) or no object: never.
//  - A list's key: the same list the same key, another order, length or kind another; one object its own address.
//  - Two threads: a poll that waits runs on the signal, long before its millisecond is over; the 16 polls before it and
//    the answer (signaled or timed out) are what a plain poll loop sees.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/poll_streak_test.cpp -o pst && ./pst (exit 0: all pass)
#include "rex/system/poll_streak.h"

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <mutex>
#include <set>
#include <thread>

using rex::system::PollKeyOf;
using rex::system::PollRule;
using rex::system::PollStreak;

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
const PollRule kRule{16, 20'000};
int a_, b_;

// n timed-out polls of `object`, `gap` ns apart, each `takes` ns long; how many of them waited.
int Polls(PollStreak& s, const PollRule& rule, const void* object, int n, int64_t& now, int64_t gap = 500,
          int64_t takes = 2'000) {
  int waited = 0;
  for (int i = 0; i < n; ++i) {
    now += gap;
    waited += s.Begin(rule, object, now);
    now += takes;
    s.End(true, now);
  }
  return waited;
}

int64_t Now() {
  return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch())
      .count();
}
// An auto-reset event with a timed wait, as the kernel's.
struct Event {
  std::mutex m;
  std::condition_variable cv;
  bool set = false;
  bool Wait(int64_t ns) {
    std::unique_lock<std::mutex> l(m);
    if (!cv.wait_for(l, std::chrono::nanoseconds(ns), [&] { return set; })) return false;
    set = false;
    return true;
  }
  void Set() {
    {
      std::lock_guard<std::mutex> l(m);
      set = true;
    }
    cv.notify_one();
  }
};
}  // namespace

int main() {
  int64_t now = 1'000'000;
  {
    PollStreak s;
    Check(Polls(s, kRule, &a_, 16, now) == 0, "the first 16 answer at once");
    Check(Polls(s, kRule, &a_, 100, now) == 100, "from the 17th on they wait");
    Check(s.Begin(kRule, &a_, now + 100), "still in the row");
    s.End(false, now + 200);  // signaled
    now += 300;
    Check(Polls(s, kRule, &a_, 16, now) == 0, "a poll that took its object ends the row");
    Check(Polls(s, kRule, &a_, 1, now) == 1, "and a new one begins");
    Check(Polls(s, kRule, &b_, 16, now) == 0, "another object ends the row");
    Check(Polls(s, kRule, &a_, 16, now) == 0, "and so does the first one again");
    Check(Polls(s, kRule, &a_, 1, now, 20'000) == 1, "a gap of exactly the rule's is still the row");
    Check(Polls(s, kRule, &a_, 1, now, 20'001) == 0, "a longer one is not");
    Polls(s, kRule, &a_, 20, now);
    s.Break();
    Check(Polls(s, kRule, &a_, 16, now) == 0, "a wait with a timeout ends the row");
    Check(Polls(s, kRule, &a_, 3, now, 500, 9'000'000) == 3, "a yield that gave the core away does not (each poll 9 ms)");
    now -= 50'000'000;
    Check(Polls(s, kRule, &a_, 1, now) == 0, "a clock that went back begins anew");
  }
  {
    PollStreak s;
    for (int i = 0; i < 200; ++i)
      if (Polls(s, kRule, i & 1 ? &a_ : &b_, 1, now)) Check(false, "two objects in turn never wait");
    Check(Polls(s, PollRule{}, &a_, 100, now) == 0, "key off: never");
    Check(Polls(s, kRule, nullptr, 100, now) == 0, "no object: never");
  }
  {
    int x[4];
    int* l1[] = {&x[0], &x[1], &x[2]};
    int* l2[] = {&x[1], &x[0], &x[2]};
    int* l3[] = {&x[0], &x[1], &x[2], &x[3]};
    const void* k = PollKeyOf(l1, 3, true);
    Check(k == PollKeyOf(l1, 3, true), "a list's key is its own");
    std::set<const void*> keys{k, PollKeyOf(l2, 3, true), PollKeyOf(l3, 4, true), PollKeyOf(l1, 3, false),
                               PollKeyOf(l1, 2, true)};
    Check(keys.size() == 5, "another order, length or kind is another list");
    Check(PollKeyOf(l1, 1, true) == &x[0], "one object is its own key");
    Check((uintptr_t(k) & 1) == 1, "a list's key is no object's address");
  }
  {
    Event e;
    PollStreak s;
    std::atomic<int64_t> set_at{0};
    int waited = 0, polls = 0;
    double late_ms = 0;
    for (int round = 0; round < 20; ++round) {
      std::thread setter([&] {
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
        set_at = Now();
        e.Set();
      });
      for (;;) {
        ++polls;
        const bool waits = s.Begin(PollRule{16, 1'000'000}, &e, Now());  // (a wide gap: this PC's scheduler)
        waited += waits;
        const bool got = e.Wait(waits ? 1'000'000 : 0);
        const int64_t t = Now();
        s.End(!got, t);
        if (got) {
          late_ms += double(t - set_at) / 1e6 / 20;
          break;
        }
      }
      setter.join();
    }
    std::printf("20 waits of 20 ms: %d polls, %d of them waited, on average %.3f ms after the signal\n", polls, waited,
                late_ms);
    Check(waited > 20 && polls < 20 * 500, "a spinning poll waits instead of spinning");
    Check(late_ms < 5.0, "and runs on the signal");
  }
  std::printf(failures ? "%d FAILED\n" : "all passed\n", failures);
  return failures != 0;
}
