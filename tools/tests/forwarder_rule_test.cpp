// Port 805: rex/switch_forwarder_rule.h, banjo_forwarder_program_id = "auto" (tekken6-nx).
//  - a forwarder's id (05..., 0x00..., any outside 01...) is its own target; a retail or system id (01...) and 0 are not;
//  - only the exact setting "auto" is the automatic one.
//  - port 2075: an installed title, and the heap taken without a loader.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/forwarder_rule_test.cpp -o frt && ./frt
#include "rex/switch_forwarder_rule.h"

#include <cstdio>

using namespace rex::switchrt;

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
  Check(AutomaticForwarderTarget(0x05D6EA1333487000ull) == 0x05D6EA1333487000ull, "a 05... forwarder is its own target");
  Check(AutomaticForwarderTarget(0x0100000000001000ull) == 0, "a system / retail 01... id is not");
  Check(AutomaticForwarderTarget(0x01FFFFFFFFFFFFFFull) == 0, "the top of the 01 range is not");
  Check(AutomaticForwarderTarget(0) == 0 && !IsAutomaticForwarderId(0), "id 0 is never a forwarder (it would name a folder of zeros)");
  Check(AutomaticForwarderTarget(0x0200000000000001ull) == 0x0200000000000001ull, "02... is outside the 01 range");
  Check(IsAutoSetting("auto") && !IsAutoSetting("Auto") && !IsAutoSetting("") && !IsAutoSetting("05D6EA1333487000"),
        "only 'auto' is automatic");
  constexpr uint64_t kMB = 1024 * 1024;
  Check(IsInstalledTitle(true, 0x0100AAAABBBB0000ull) && !IsInstalledTitle(true, 0) && !IsInstalledTitle(false, 5),
        "an installed title: an NSO with an id");
  // An emulator's NRO: as before port 2075, for every amount of memory.
  bool as_before = true, blocks = true, room = true;
  for (uint64_t total = 0; total < 4096 * kMB; total += 3 * kMB + 0x1000) {
    for (const uint64_t used : {uint64_t(0), 57 * kMB + 0x3000, 5000 * kMB}) {
      uint64_t before = total > used + 0x200000 ? (total - used - 0x200000) & ~uint64_t(0x1FFFFF) : 0;
      if (before < 1024 * kMB) before = 1024 * kMB;
      as_before &= HeapWithoutLoader(total, used, 1024 * kMB, false) == before;
      const uint64_t heap = HeapWithoutLoader(total, used, 1024 * kMB, true);
      blocks &= heap % 0x200000 == 0 && heap >= 1024 * kMB && heap <= before;
      room &= heap == 1024 * kMB || total - used - heap >= 162 * kMB;
    }
  }
  Check(as_before, "no title: the heap as it was");
  Check(blocks, "a title: whole 2 MB blocks, never less than asked nor more than before");
  Check(room, "a title: 162 MB stay free");
  if (failures == 0) std::printf("forwarder_rule_test: ok\n");
  return failures ? 1 : 0;
}
