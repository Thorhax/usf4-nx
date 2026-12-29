// Port 1763 (svr2007-nx, 2026-12-27): the real header sdk/include/rex/kernel/xam/content_create_rule.h: with the three keys off every mode
// does what it did before, and each key changes only what it names.
// Build: clang++ -std=c++20 -I sdk/include tools/tests/content_create_rule_test.cpp && ./a.out
#include <rex/kernel/xam/content_create_rule.h>

#include <cstdio>
#include <initializer_list>

using namespace rex::kernel::xam;

int main() {
  int bad = 0;
  const auto want = [&](uint32_t mode, bool reopen, bool keeps, bool close, bool aside) {
    const ContentCreateSteps s = ContentCreateStepsFor(mode, reopen, keeps);
    if (s.close_root != close || s.set_aside != aside) {
      std::printf("FAIL: mode %u, reopen %d, keeps %d: close %d, set aside %d\n", mode, reopen, keeps, s.close_root, s.set_aside);
      ++bad;
    }
  };
  for (const uint32_t mode : {0u, 1u, 3u, 4u, 6u, 15u}) {
    for (const bool keeps : {false, true}) {
      want(mode, false, keeps, false, false);
      want(mode, true, keeps, true, false);
    }
  }
  for (const bool reopen : {false, true}) {
    want(2, reopen, false, true, true);  // CREATE_ALWAYS: a new package, as before
    want(2, reopen, true, true, false);  // the one that exists
    want(5, reopen, false, true, true);  // TRUNCATE_EXISTING is never kept
    want(5, reopen, true, true, true);
  }
  for (const bool now : {false, true})
    for (const bool on_stack : {false, true}) {
      bad += ContentCreateInCall(now, on_stack, false) != (now && on_stack);
      bad += !ContentCreateInCall(now, on_stack, true);
    }
  std::printf("content_create_rule_test: %s\n", bad ? "FAIL" : "PASS");
  return bad ? 1 : 0;
}
