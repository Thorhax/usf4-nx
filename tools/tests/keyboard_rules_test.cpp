// Port 830 (pes13-nx): rex/kernel/xam/keyboard_rules.h.
//  - the system keyboard is refused only when the System pool is readable and under the limit (the figures pes13-nx's
//    console gave: 3.2 and 3.375 MB failed, 3.6 MB worked);
//  - the limit 0 and an unreadable pool never refuse;
//  - pool counters that make no sense are "unknown", never a huge or wrapped free figure;
//  - the pad keyboard's character limit and cursor wrap stay in range.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/keyboard_rules_test.cpp -o kr && ./kr
#include "rex/kernel/xam/keyboard_rules.h"

#include <cstdio>

using namespace rex::kernel::xam;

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
  Check(!SystemKeyboardAllowed(3200000, 3800000), "3.2 MB free refused");
  Check(!SystemKeyboardAllowed(3375000, 3800000), "3.375 MB free refused");
  Check(SystemKeyboardAllowed(3600000, 3500000), "3.6 MB free with a 3.5 MB limit taken");
  Check(SystemKeyboardAllowed(3800000, 3800000), "exactly the limit taken");
  Check(SystemKeyboardAllowed(0, 0), "limit 0: always");
  Check(SystemKeyboardAllowed(kSystemPoolUnknown, 3800000), "unreadable pool taken");
  Check(!SystemKeyboardAllowed(0, 3800000), "an empty pool refused");

  Check(PoolFreeBytes(100, 40) == 60, "free = total - used");
  Check(PoolFreeBytes(100, 100) == 0, "full pool: 0 free");
  Check(PoolFreeBytes(100, 101) == kSystemPoolUnknown, "used above total: unknown");
  Check(PoolFreeBytes(0, 0) == 0, "empty counters");

  Check(PadKeyboardMaxChars(0) == 1 && PadKeyboardMaxChars(1) == 1 && PadKeyboardMaxChars(2) == 1, "tiny buffers: 1");
  Check(PadKeyboardMaxChars(3) == 1 && PadKeyboardMaxChars(21) == 19, "the dialog's length + 1 minus 2");

  Check(PadKeyboardWrap(0, -1, 10) == 9, "left of the first key wraps");
  Check(PadKeyboardWrap(9, 1, 10) == 0, "right of the last key wraps");
  Check(PadKeyboardWrap(4, 1, 10) == 5 && PadKeyboardWrap(4, -1, 10) == 3, "inside a row");
  Check(PadKeyboardWrap(3, 1, 0) == 0 && PadKeyboardWrap(3, -1, -2) == 0, "an empty row stays at 0");
  Check(PadKeyboardWrap(0, -1, 1) == 0 && PadKeyboardWrap(0, 1, 1) == 0, "a one-key row");

  // Port 1033 (burnout-nx): the number pad.
  Check(KeyboardNumberPad(0x20, true) && KeyboardNumberPad(0x08, true) && KeyboardNumberPad(0x10, true), "digits alone: the pad");
  Check(KeyboardNumberPad(0x20 | 0x80, true) && KeyboardNumberPad(0x30000020, true), "a PIN, or with the display flags: too");
  Check(!KeyboardNumberPad(0x30000064, true) && !KeyboardNumberPad(0x21, true) && !KeyboardNumberPad(0x1020, true),
        "digits and letters: the letters");
  Check(!KeyboardNumberPad(0, true) && !KeyboardNumberPad(0, false) && !KeyboardNumberPad(0x80, false), "neither: the letters");
  Check(KeyboardNumberPad(0x64, false) && KeyboardNumberPad(0x20, false), "off: as before");

  if (failures) return 1;
  std::printf("keyboard_rules_test: ok\n");
  return 0;
}
