// Port 1272: app/src/cpu/poison_filter.h.
// Build: clang++ -std=c++20 -O2 -I app/src/cpu tools/tests/poison_filter_test.cpp -o pf && ./pf
#include "../../app/src/cpu/poison_filter.h"

#include <cstdio>

using namespace banjo::hot;

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  auto r = ParsePoisonRegs(" ");
  check(r.gpr == ~0u && r.fpr == ~0u && r.vr[0] == ~0ull && r.vr[1] == ~0ull && r.cr == 0xFF && r.ctr && r.xer, "empty: all");
  r = ParsePoisonRegs("f0-f13, v62-v65,r11");
  check(r.fpr == 0x3FFF && r.vr[0] == 3ull << 62 && r.vr[1] == 3 && r.gpr == 1u << 11 && !r.cr && !r.ctr && !r.xer && !r.skipped,
        "ranges and one register");
  r = ParsePoisonRegs("cr6,cr0-cr1,ctr,xer");
  check(r.cr == 0x43 && r.ctr && r.xer && !r.gpr && !r.skipped, "the condition fields, CTR and XER");
  r = ParsePoisonRegs("r0-r31,v0-v127");
  check(r.gpr == ~0u && r.vr[0] == ~0ull && r.vr[1] == ~0ull && r.fpr == 0, "whole files");
  r = ParsePoisonRegs("r32,f5-f3,q1,r1-f3,,r,r-1,v128,cr8");
  check(!r.gpr && !r.fpr && !r.vr[0] && !r.vr[1] && !r.cr && r.skipped == 8, "what does not read poisons nothing and is counted");
  uint32_t a = 0, b = 0;
  bool bad = true;
  check(!ParsePoisonHooks("", &a, &b, &bad) && !bad, "no hooks named: every one");
  check(ParsePoisonHooks("0-1113", &a, &b, &bad) && a == 0 && b == 1113 && !bad, "a range");
  check(ParsePoisonHooks(" 17 ", &a, &b, &bad) && a == 17 && b == 17, "one");
  check(!ParsePoisonHooks("9-3", &a, &b, &bad) && bad, "backwards");
  check(!ParsePoisonHooks("x", &a, &b, &bad) && bad, "not a number");
  if (failures) return 1;
  std::printf("poison_filter_test: ok\n");
  return 0;
}
