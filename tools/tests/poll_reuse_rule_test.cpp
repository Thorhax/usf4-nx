// Port 1027: rex/input/switch/poll_reuse_rule.h (BAO-NX's input_poll_reuse_us).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/poll_reuse_rule_test.cpp -o prr && ./prr
#include "rex/input/switch/poll_reuse_rule.h"

#include <cstdio>

using rex::input::switchpad::ReusePoll;

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
}  // namespace

int main() {
  constexpr int64_t kLast = 5'000'000'000;
  Check(!ReusePoll(kLast + 1, kLast, 0, 7, 7), "off: always a new read");
  Check(!ReusePoll(1000, 0, 2000, 7, 7), "the first read");
  Check(ReusePoll(kLast + 1'999'999, kLast, 2000, 7, 7) && !ReusePoll(kLast + 2'000'000, kLast, 2000, 7, 7), "2 ms");
  Check(!ReusePoll(kLast + 10, kLast, 2000, 8, 7), "a new frame reads anew");
  Check(!ReusePoll(kLast - 10, kLast, 2000, 7, 7), "a clock that went back reads anew");
  if (failures == 0) std::printf("poll_reuse_rule_test: ok\n");
  return failures ? 1 : 0;
}
