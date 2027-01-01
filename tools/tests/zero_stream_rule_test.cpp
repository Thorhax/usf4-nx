// Port 899: app/src/renut_engine/gpu/render/zero_stream_rule.h. The missing-input stream's slot: the highest free
// vertex buffer on deko3d (0-15 only), slot 16 elsewhere, with the key off, or when all sixteen are used.
//
// Build: clang++ -std=c++20 -O2 -I app/src tools/tests/zero_stream_rule_test.cpp -o zsr && ./zsr
#include "renut_engine/gpu/render/zero_stream_rule.h"

#include <cstdio>

using renut::gpu::ZeroStreamSlotFor;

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
  Check(ZeroStreamSlotFor(0x0001, true, true, 16) == 15, "stream 0 used: the highest free is 15");
  Check(ZeroStreamSlotFor(0x0000, true, true, 16) == 15, "nothing used: 15");
  Check(ZeroStreamSlotFor(0x8001, true, true, 16) == 14, "15 used: 14");
  Check(ZeroStreamSlotFor(0xFFFE, true, true, 16) == 0, "only 0 free: 0");
  Check(ZeroStreamSlotFor(0xFFFF, true, true, 16) == 16, "all sixteen used: the fixed slot");
  Check(ZeroStreamSlotFor(0x0001, false, true, 16) == 16, "not deko3d: the fixed slot");
  Check(ZeroStreamSlotFor(0x0001, true, false, 16) == 16, "key off: the fixed slot");
  Check(ZeroStreamSlotFor(0xFFFF0001u, true, true, 16) == 15, "bits above 15 are ignored");
  for (uint32_t mask = 0; mask < 0x10000u; mask += 7) {
    const uint32_t slot = ZeroStreamSlotFor(mask, true, true, 16);
    Check(slot == 16 ? mask == 0xFFFFu : (slot < 16 && !((mask >> slot) & 1u)), "the slot is never a used stream");
  }
  std::printf("zero_stream_rule_test: %s\n", failures ? "FAILED" : "ok");
  return failures ? 1 : 0;
}
