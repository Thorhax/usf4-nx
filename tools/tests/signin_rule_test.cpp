// Port 808: rex/system/xam/signin_rule.h, xam_all_users_signed_in (tekken6-nx).
//  - off: only user 0 is signed in, guests are allowed (the base's behaviour);
//  - on: users 0-3, no guests; 4 and up never.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/signin_rule_test.cpp -o sit && ./sit
#include "rex/system/xam/signin_rule.h"

#include <cstdio>

using namespace rex::system::xam;

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  check(IsSignedInUserIndex(0, false) && !IsSignedInUserIndex(1, false) && !IsSignedInUserIndex(3, false), "off: only user 0");
  check(IsSignedInUserIndex(0, true) && IsSignedInUserIndex(1, true) && IsSignedInUserIndex(3, true), "on: users 0-3");
  check(!IsSignedInUserIndex(4, true) && !IsSignedInUserIndex(0xFFFFFFFFu, true), "on: 4 and the invalid ones never");
  check(IsSignedInUserIndex(0, false) && IsSignedInUserIndex(0, true), "user 0 always");
  check(GuestsAllowed(false) && !GuestsAllowed(true), "no guests with the key on");
  if (failures == 0) std::printf("signin_rule_test: ok\n");
  return failures ? 1 : 0;
}
