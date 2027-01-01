// Port 802: rex/codegen/switch_selector.h, the selector_mask of a [[switch_tables]] entry (tekken6-nx).
//  - absent: no mask; a mask of 1 to 32 bits is kept;
//  - zero, negative or wider than 32 bits: ignored (no mask), and flagged invalid for the warning.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/switch_selector_test.cpp -o sst && ./sst
#include "rex/codegen/switch_selector.h"

#include <cstdio>

using namespace rex::codegen;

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
  Check(SelectorMaskOf(std::nullopt) == kNoSelectorMask, "absent: no mask");
  Check(SelectorMaskIsValid(std::nullopt), "absent is valid");
  Check(SelectorMaskOf(0x7F) == 0x7Fu && SelectorMaskIsValid(0x7F), "a 7-bit mask is kept");
  Check(SelectorMaskOf(0xFFFFFFFFll) == kNoSelectorMask && SelectorMaskIsValid(0xFFFFFFFFll), "the full mask is no mask");
  Check(SelectorMaskOf(0) == kNoSelectorMask && !SelectorMaskIsValid(0), "zero is ignored and flagged");
  Check(SelectorMaskOf(-1) == kNoSelectorMask && !SelectorMaskIsValid(-1), "negative is ignored and flagged");
  Check(SelectorMaskOf(0x100000000ll) == kNoSelectorMask && !SelectorMaskIsValid(0x100000000ll), "33 bits is ignored and flagged");
  if (failures == 0) std::printf("switch_selector_test: ok\n");
  return failures ? 1 : 0;
}
