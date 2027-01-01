// Port 1018: rex/kernel/xam/relaunch_rule.h, which program the system is asked for at a title relaunch (sims3-nx).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/relaunch_rule_test.cpp -o rrt && ./rrt
#include "rex/kernel/xam/relaunch_rule.h"

#include <cstdio>

using namespace rex::kernel::xam;

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
constexpr uint64_t kForwarder = 0x05D6EA1333487000ull, kOther = 0x050C558A3DE72000ull, kRetail = 0x0100080021954000ull;
}  // namespace

int main() {
  Check(IsSameNro("sdmc:/switch/a/A.nro", "/switch/a/a.NRO\r\n"), "device, case and a line break make no difference");
  Check(!IsSameNro("/switch/a.nro", "/switch/b.nro") && !IsSameNro("/switch/a.nro", "/switch/a.nr"), "two files");
  Check(!IsSameNro("", "") && !IsSameNro("sdmc:", "") && !IsSameNro("\n", "\n"), "no path is no file");
  Check(ForwarderIdFile("sdmc:/switch/a/a.nro") == "sdmc:/switch/a/forwarder_id.txt", "beside the NRO");
  Check(ForwarderIdFile("/switch/a.nro") == "sdmc:/switch/forwarder_id.txt", "a path without a device is on the card");
  Check(ForwarderIdFile("a.nro").empty() && ForwarderIdFile("").empty(), "no folder: no file");

  auto t = PickRelaunchTarget(kForwarder, true, kOther);
  Check(t.id == kForwarder && t.own, "a forwarder of its own comes first");
  t = PickRelaunchTarget(kRetail, true, 0);
  Check(t.id == kRetail && t.own, "also one with an id of the 01 range (its RomFS names this NRO)");
  t = PickRelaunchTarget(kOther, false, kForwarder);
  Check(t.id == kForwarder && !t.own, "from a launcher: the forwarder it was last started from");
  t = PickRelaunchTarget(kRetail, false, kForwarder);
  Check(t.id == kForwarder && !t.own, "from a taken-over title too");
  t = PickRelaunchTarget(kOther, false, 0);
  Check(t.id == kOther && t.own, "from a launcher with nothing saved: the launcher");
  t = PickRelaunchTarget(kOther, false, kOther);
  Check(t.id == kOther && t.own, "a saved id that is the launcher's");
  Check(PickRelaunchTarget(kRetail, false, 0).id == 0, "a retail title taken over is never asked for");
  Check(PickRelaunchTarget(kRetail, false, kRetail).id == 0 && PickRelaunchTarget(kRetail, false, kRetail + 0x1000).id == 0,
        "nor one out of the saved file");
  Check(PickRelaunchTarget(0, true, 0).id == 0 && PickRelaunchTarget(0, false, 0).id == 0, "an unknown program: nobody");
  if (failures == 0) std::printf("relaunch_rule_test: ok\n");
  return failures ? 1 : 0;
}
