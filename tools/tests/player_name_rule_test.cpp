// Port 1033: rex/system/xam/player_name_rule.h (tekken6-nx): the name a game shows for the player.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/player_name_rule_test.cpp -o pnr && ./pnr
#include "rex/system/xam/player_name_rule.h"

#include <cstdio>

using rex::system::xam::PlayerName;

namespace {
int failures = 0;
void Check(const std::string& got, const char* want, const char* what) {
  if (got != want) {
    std::printf("FAIL: %s: '%s'\n", what, got.c_str());
    ++failures;
  }
}
}  // namespace

int main() {
  Check(PlayerName(""), "User", "none");
  Check(PlayerName("  \t "), "User", "blanks only");
  Check(PlayerName("Jin Kazama"), "Jin Kazama", "as it is");
  Check(PlayerName("  Jin\tK \r\n"), "Jin K", "no blanks at the ends, no line end");
  Check(PlayerName("123456789012345"), "123456789012345", "15 letters");
  Check(PlayerName("1234567890123456"), "123456789012345", "the sixteenth is cut");
  Check(PlayerName("12345678901234 6"), "12345678901234", "and the blank it leaves");
  Check(PlayerName("Zo\xC3\xAB"), "Zo\xC3\xAB", "an accent");
  Check(PlayerName("12345678901234\xC3\xAB"), "12345678901234", "no half letter");
  Check(PlayerName("ab\xC3"), "ab", "a letter without its end");
  Check(PlayerName("ab\xFFzz"), "ab", "not UTF-8");
  Check(PlayerName("a\x01\x7F" "b"), "ab", "control characters");
  if (failures == 0) std::printf("player_name_rule_test: ok\n");
  return failures ? 1 : 0;
}
