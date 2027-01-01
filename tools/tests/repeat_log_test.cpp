// Port 804: rex/filesystem/repeat_log.h, the log throttle for a path that fails again and again (tekken6-nx).
//  - one path: logged at its 1st, 2nd, 4th, 8th ... failure only;
//  - paths count apart;
//  - past kMaxKeys different paths a new one is still logged (and the table stops growing).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/repeat_log_test.cpp -o rlt && ./rlt
#include "rex/filesystem/repeat_log.h"

#include <cstdio>

using rex::filesystem::RepeatLogThrottle;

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
  RepeatLogThrottle t;
  int logged = 0;
  for (int i = 1; i <= 1000; ++i) {
    const bool yes = t.Allow("cache:\\x");
    const bool power = (i & (i - 1)) == 0;
    if (yes != power) Check(false, "logged exactly at powers of two");
    logged += yes;
  }
  Check(logged == 10, "1000 failures: 10 lines");
  Check(t.Allow("cache:\\y"), "another path starts at its first failure");
  for (size_t i = 0; i < RepeatLogThrottle::kMaxKeys + 10; ++i) t.Allow("p" + std::to_string(i));
  Check(t.Allow("a-new-path-after-the-cap") && t.Allow("a-new-path-after-the-cap"), "past the cap a new path is always logged");
  if (failures == 0) std::printf("repeat_log_test: ok\n");
  return failures ? 1 : 0;
}
