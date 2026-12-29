// Port 526 (lp3-nx, 2026-11-24): renut_engine/guest_fiber_rules.h, the decisions of the guest fibers (guest_fibers.cpp).
//  - PlausibleGuestAddress: word-aligned, not in the first or last 64 KB.
//  - ParseGuestAddress: hex with or without 0x / sub_, any case, spaces around; empty, too long, bad digits or an
//    implausible address give 0.
//  - ContextRemade: only a known context whose r1 at +48 changed since its switch out.
//  - ChooseStart: the start stub's call with r3 = r31 when the lr is the stub and both keys are set; else the lr
//    itself; 0 for an implausible lr.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/guest_fiber_rules_test.cpp -o gfr && ./gfr (exit 0: all pass)
#include "renut_engine/guest_fiber_rules.h"

#include <cstdio>

using namespace renut::guest_fibers;

namespace {
int failures = 0;
void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
}  // namespace

int main() {
  Check(PlausibleGuestAddress(0x40020E10), "a heap context");
  Check(PlausibleGuestAddress(0x8330FE20), "a code address");
  Check(!PlausibleGuestAddress(0), "null");
  Check(!PlausibleGuestAddress(0xFFFC), "the first 64 KB");
  Check(!PlausibleGuestAddress(0xFFFF0000u), "the last 64 KB");
  Check(!PlausibleGuestAddress(0x40020E12), "not word-aligned");

  Check(ParseGuestAddress("8330FE20") == 0x8330FE20, "plain hex");
  Check(ParseGuestAddress("0x8330fe20") == 0x8330FE20, "0x, lower case");
  Check(ParseGuestAddress("sub_83300CF8") == 0x83300CF8, "sub_");
  Check(ParseGuestAddress("  83300CF8 ") == 0x83300CF8, "spaces around");
  Check(ParseGuestAddress("") == 0, "empty");
  Check(ParseGuestAddress("0x") == 0, "0x alone");
  Check(ParseGuestAddress("8330FE2G") == 0, "a bad digit");
  Check(ParseGuestAddress("18330FE20") == 0, "nine digits");
  Check(ParseGuestAddress("0") == 0, "zero");
  Check(ParseGuestAddress("8330FE21") == 0, "not word-aligned");

  Check(!ContextRemade(false, 0x7045FFB0, 0x7046FFB0), "no record");
  Check(!ContextRemade(true, 0x7045FFB0, 0x7045FFB0), "the r1 it was left with");
  Check(ContextRemade(true, 0x7045FFB0, 0x7046FFB0), "another r1: made again");

  uint32_t run = 1;
  Check(ChooseStart(0x8330FE20, 0x8330FE20, 0x83300CF8, &run) && run == 0x83300CF8, "the stub: its call");
  Check(!ChooseStart(0x824B2600, 0x8330FE20, 0x83300CF8, &run) && run == 0x824B2600, "another lr: the lr");
  Check(!ChooseStart(0x8330FE20, 0x8330FE20, 0, &run) && run == 0x8330FE20, "no call set: the lr");
  Check(!ChooseStart(0x8330FE20, 0, 0x83300CF8, &run) && run == 0x8330FE20, "no stub set: the lr");
  Check(!ChooseStart(0, 0x8330FE20, 0x83300CF8, &run) && run == 0, "a null lr: nothing");
  Check(!ChooseStart(0x8330FE22, 0, 0, &run) && run == 0, "an unaligned lr: nothing");

  if (failures)
    return 1;
  std::printf("guest_fiber_rules: all pass\n");
  return 0;
}
