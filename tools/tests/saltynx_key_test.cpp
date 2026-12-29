// Port 831 (pes13-nx): rex/ui/switch_saltynx_rules.h, KeyIsFalse.
//  - `switch_saltynx = false` at the start of a line (spaces, tabs, a trailing comment) is false;
//  - true, a missing key, a commented key, a longer key with the same start, and `falsey` are not false;
//  - the first line holding the key decides.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/saltynx_key_test.cpp -o sk && ./sk
#include "rex/ui/switch_saltynx_rules.h"

#include <cstdio>

using rex::ui::switch_saltynx::KeyIsFalse;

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
  const char* k = "switch_saltynx";
  Check(KeyIsFalse("switch_saltynx = false\n", k), "plain");
  Check(KeyIsFalse("switch_saltynx=false", k), "no spaces, no newline");
  Check(KeyIsFalse("a = 1\r\n  switch_saltynx\t=\tfalse # off\r\nb = 2", k), "indented, tabs, comment, CRLF");
  Check(!KeyIsFalse("switch_saltynx = true\n", k), "true");
  Check(!KeyIsFalse("", k), "empty");
  Check(!KeyIsFalse("a = 1\n", k), "missing");
  Check(!KeyIsFalse("# switch_saltynx = false\n", k), "commented");
  Check(!KeyIsFalse("x = 1 # switch_saltynx = false\n", k), "after a value");
  Check(!KeyIsFalse("switch_saltynx_extra = false\n", k), "a longer key");
  Check(!KeyIsFalse("my_switch_saltynx = false\n", k), "a key with a prefix");
  Check(!KeyIsFalse("switch_saltynx = falsey\n", k), "falsey");
  Check(!KeyIsFalse("switch_saltynx = true\nswitch_saltynx = false\n", k), "the first line decides");
  Check(KeyIsFalse("switch_saltynx_extra = true\nswitch_saltynx = false\n", k), "a longer key before it is skipped");
  Check(!KeyIsFalse(nullptr, k) && !KeyIsFalse("x", nullptr) && !KeyIsFalse("x", ""), "null and empty arguments");
  if (failures) return 1;
  std::printf("saltynx_key_test: ok\n");
  return 0;
}
