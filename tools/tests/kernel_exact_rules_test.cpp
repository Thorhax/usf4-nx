// Ports 579-584: sdk/include/rex/system/kernel_exact_rules.h.
//  - SuspendAllowed: up to 126 suspends allowed, the 127th refused (the console's limit), never a wrap;
//  - PendingResume, SuspendStops, ResumeWakes (rr6-nx, 2026-12-19): the count read as signed (Windows' resume wraps 0 to
//    255): above 127 a resume waiting, not a suspension at the cap; a suspend stops the thread only when the count
//    becomes positive, a resume wakes it only when the count was positive;
//  - HasDuplicatePointer: one object named twice in a wait for all;
//  - PageBase: the page holding an address (4 KB and 64 KB pages);
//  - XexHeaderPatchLength: the whole delta list up to the descriptor's size, never past the header; the old form;
//  - DeltaEntryFits: an entry inside its patch, its target and source inside the patched buffer, near 4 GB too.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/kernel_exact_rules_test.cpp -o ker && ./ker
#include "rex/system/kernel_exact_rules.h"

#include <cstdio>

using namespace rex::kernel_exact;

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
  Check(SuspendAllowed(0) && SuspendAllowed(126), "suspends up to the 127th allowed");
  Check(!SuspendAllowed(127) && !SuspendAllowed(255), "the 127th refused, never a wrap");
  Check(PendingResume(255) && PendingResume(128), "a count above 127 is a resume waiting");
  Check(!PendingResume(127) && !PendingResume(0) && !PendingResume(126), "0 to 127 are suspensions");
  Check(SuspendStops(1) && SuspendStops(127), "a suspend to a positive count stops the thread");
  Check(!SuspendStops(0) && !SuspendStops(255), "a suspend that only takes back a waiting resume does not (-1 -> 0, -2 -> -1)");
  Check(ResumeWakes(1) && ResumeWakes(127), "a resume of a suspended thread wakes it");
  Check(!ResumeWakes(0) && !ResumeWakes(255), "a resume of a running thread is remembered, wakes nothing");

  int a, b, c;
  const void *distinct[] = {&a, &b, &c};
  const void *twice[] = {&a, &b, &a};
  Check(!HasDuplicatePointer(distinct, 3), "three objects: none twice");
  Check(HasDuplicatePointer(twice, 3), "one object twice");
  Check(!HasDuplicatePointer(twice, 0) && !HasDuplicatePointer(twice, 1), "none or one: no duplicate");

  Check(PageBase(0x82001234u, 0x1000) == 0x82001000u, "4 KB page");
  Check(PageBase(0x82001234u, 0x10000) == 0x82000000u, "64 KB page");
  Check(PageBase(0x82001234u, 0) == 0x82001234u, "no page size: as given");

  // A descriptor of 0x200 bytes whose list starts at 0x4C, in a header with 0x1000 bytes from there.
  Check(XexHeaderPatchLength(0x200, 0x4C, 0x1000, 0x20, true) == 0x200 - 0x4C, "the whole list");
  Check(XexHeaderPatchLength(0x200, 0x4C, 0x100, 0x20, true) == 0x100, "never past the header");
  Check(XexHeaderPatchLength(0x50, 0x4C, 0x1000, 0x20, true) == 0, "a descriptor too short for one entry: none");
  Check(XexHeaderPatchLength(0x200, 0x4C, 8, 0x20, true) == 0, "a header with no room for an entry: none");
  Check(XexHeaderPatchLength(0x200, 0x4C, 0x1000, 0x20, false) == 0x20 + 12, "the old form: the first entry");

  // A patch of 64 bytes patching a 0x1000-byte buffer.
  Check(DeltaEntryFits(0, 64, 0, 0x100, 0x80, 0, 0x1000), "a zero fill inside");
  Check(DeltaEntryFits(0, 64, 0x200, 0x100, 0x80, 1, 0x1000), "a copy inside");
  Check(DeltaEntryFits(0, 64, 0x200, 0x100, 0x80, 40, 0x1000), "a delta of 40 bytes inside");
  Check(!DeltaEntryFits(0, 64, 0x200, 0x100, 0x80, 60, 0x1000), "a delta's data past the patch");
  Check(!DeltaEntryFits(56, 64, 0, 0x100, 0x80, 0, 0x1000), "an entry header past the patch");
  Check(!DeltaEntryFits(0, 64, 0, 0xFC0, 0x80, 0, 0x1000), "a target past the buffer");
  Check(!DeltaEntryFits(0, 64, 0xFC0, 0x100, 0x80, 1, 0x1000), "a copy source past the buffer");
  Check(DeltaEntryFits(0, 64, 0xFFFFFFFFu, 0x100, 0x80, 0, 0x1000), "a zero fill's source is not read");
  Check(!DeltaEntryFits(0, 64, 0, 0xFFFFFFF0u, 0x80, 0, 0xFFFFFFFFull), "an address near 4 GB does not wrap");

  std::printf("kernel_exact_rules_test: %s\n", failures ? "FAILED" : "all pass");
  return failures ? 1 : 0;
}
