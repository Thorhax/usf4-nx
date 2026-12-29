// Ports 1010 and 1011: rex/kernel/xam/overlapped_rules.h.
//  - an output pointer on the caller's stack is found, whatever part of the stack it is in; a heap or global one is not;
//    with a stack pointer outside the known stack (a fiber's) every output counts as on it;
//  - a headless dialog waits what is left of its least time after the delay every deferred call has, never more than 1 s.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/overlapped_rules_test.cpp -o ovr && ./ovr
#include "rex/kernel/xam/overlapped_rules.h"

#include <cstdio>

using namespace rex::kernel::xam;

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  constexpr uint32_t kLimit = 0x70010000, kBase = 0x70050000, kR1 = 0x7004F000;
  check(!OutputOnCallerStack(0, kR1, kLimit, kBase), "no output");
  check(OutputOnCallerStack(kR1 + 88, kR1, kLimit, kBase), "Kane & Lynch's r1 + 88");
  check(OutputOnCallerStack(kR1 + 84, kR1, kLimit, kBase), "and r1 + 84");
  check(OutputOnCallerStack(kBase - 4, kR1, kLimit, kBase), "an outer caller's frame");
  check(!OutputOnCallerStack(kBase, kR1, kLimit, kBase), "one past the stack");
  check(!OutputOnCallerStack(0x82F00000, kR1, kLimit, kBase), "a global");
  check(!OutputOnCallerStack(0x40001000, kR1, kLimit, kBase), "a heap object");
  check(OutputOnCallerStack(0x40001000, 0x40000F00, kLimit, kBase), "a fiber's stack the kernel was not told of");
  check(OutputOnCallerStack(0x40001000, kR1, 0, 0), "no known stack");
  check(HeadlessAnswerWaitMs(50, 0) == 50 && HeadlessAnswerWaitMs(50, 100) == 0 && HeadlessAnswerWaitMs(50, 20) == 30, "what is left");
  check(HeadlessAnswerWaitMs(0, 0) == 0 && HeadlessAnswerWaitMs(-5, 0) == 0, "off");
  check(HeadlessAnswerWaitMs(50, -7) == 50 && HeadlessAnswerWaitMs(60000, 0) == 1000, "odd values");
  if (failures == 0) std::printf("overlapped_rules_test: ok\n");
  return failures ? 1 : 0;
}
