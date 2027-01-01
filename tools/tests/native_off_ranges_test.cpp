// Port 982: app/src/cpu/native_off_ranges.h (banjo_cpu_native_off_ranges).
//  - "LO-HI" both ends included, one address, 0x / sub_ prefixes, spaces, lower and upper case;
//  - an item that does not read is skipped and counted (a reversed range, a non-hex digit, more than 8 digits);
//  - an empty list switches nothing off.
// Build: clang++ -std=c++20 -O2 -static -I app/src/cpu tools/tests/native_off_ranges_test.cpp -o nor && ./nor
#include <cstdio>
#include <cstdlib>

#include "native_off_ranges.h"

using namespace banjo::hot;
static int failures = 0;
static void Check(bool ok, const char* what) {
  if (!ok) {
    ++failures;
    std::printf("FAIL: %s\n", what);
  }
}

int main() {
  const OffRanges r = ParseOffRanges(" 82100000-821FFFFF, sub_8299E2E8 ,0x82400000 - 0x824000ff,8250abcd");
  Check(r.ranges.size() == 4 && r.skipped == 0, "four items read");
  Check(InOffRanges(r, 0x82100000) && InOffRanges(r, 0x821FFFFF), "both ends of a range included");
  Check(!InOffRanges(r, 0x820FFFFC) && !InOffRanges(r, 0x82200000), "just outside a range not");
  Check(InOffRanges(r, 0x8299E2E8) && !InOffRanges(r, 0x8299E2EC), "one address (sub_ prefix)");
  Check(InOffRanges(r, 0x824000FF) && !InOffRanges(r, 0x82400100), "0x prefixes and spaces around the dash");
  Check(InOffRanges(r, 0x8250ABCD), "lower-case hex");
  const OffRanges bad = ParseOffRanges("82300000-82200000,8230G000,123456789,,");
  Check(bad.ranges.empty() && bad.skipped == 3, "a reversed range, a non-hex digit, 9 digits skipped; empty items ignored");
  Check(ParseOffRanges("").ranges.empty() && !InOffRanges(ParseOffRanges(""), 0x82000000), "an empty list: nothing off");
  std::printf("native_off_ranges_test: %s\n", failures ? "FAIL" : "all pass");
  return failures ? 1 : 0;
}
