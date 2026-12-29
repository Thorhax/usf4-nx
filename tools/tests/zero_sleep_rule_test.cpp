// Port 1227: rex/thread/zero_sleep_rule.h: only a loop of zero sleeps sleeps.
//   clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/zero_sleep_rule_test.cpp -o zero_sleep_rule_test && ./zero_sleep_rule_test
#include <rex/thread/zero_sleep_rule.h>

#include <cstdio>

int main() {
  int bad = 0;
  auto check = [&](const char* what, bool ok) {
    std::printf("%-60s %s\n", what, ok ? "ok" : "WRONG");
    bad += !ok;
  };
  rex::thread::ZeroSleepRule r;
  check("the first one: at once", r.Sleep(5000000, 200) == 0);
  r.Done(5000000);
  check("again at once: sleeps", r.Sleep(5000003, 200) == 200);
  r.Done(5000203);
  check("and the next", r.Sleep(5000210, 200) == 200);
  check("the key at 0: never", r.Sleep(5000210, 0) == 0 && r.Sleep(5000210, -5) == 0);
  check("no more than the most", r.Sleep(5000210, 5000000) == rex::thread::ZeroSleepRule::kMostUs);
  check("the edge of a loop", r.Sleep(5001203, 200) == 200 && r.Sleep(5001204, 200) == 0);
  r.Done(5000210);
  check("one a frame: at once", r.Sleep(5016876, 200) == 0);
  check("a clock that went back: at once", r.Sleep(4000000, 200) == 0);

  // a waiter's loop over 16 ms whose own look at the flag takes 1 us: the calls, and the time awake
  rex::thread::ZeroSleepRule w;
  int64_t now = 1000000, awake = 0;
  int calls = 0;
  while (now < 1016000) {
    const int64_t s = w.Sleep(now, 200);
    now += s;
    w.Done(now);
    ++now;
    ++awake;
    ++calls;
  }
  std::printf("16 ms of waiting: %d calls, %lld us awake\n", calls, (long long)awake);
  check("it sleeps through its wait", awake < 100);
  std::printf("%s\n", bad ? "FAIL" : "PASS");
  return bad != 0;
}
