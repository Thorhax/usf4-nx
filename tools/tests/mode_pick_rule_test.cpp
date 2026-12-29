// Port 540 (pgr3-nx): gpu/render/mode_pick_rule.h, MSAA and SMAA per console mode.
//  - The per-mode keys rule unless a config set the single key and neither per-mode key (then the single key is both
//    modes'); nothing set at all: the per-mode keys (their defaults equal the single keys', so nothing changes).
//  - The pick is the single key's with the split off, else docked's or handheld's by the console's mode.
//  - A sample count is 4, 2 or 1: 4 or more is 4, 2 and 3 are 2, anything lower 1.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/mode_pick_rule_test.cpp -o mpr && ./mpr (exit 0: all pass)
#include "renut_engine/gpu/render/mode_pick_rule.h"

#include <cstdio>
#include <initializer_list>

using renut::gpu::MsaaSamples;
using renut::gpu::PickByMode;
using renut::gpu::SplitModeKeys;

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
  Check(SplitModeKeys(false, false, false), "nothing set: the per-mode keys rule");
  Check(!SplitModeKeys(true, false, false), "only the single key set: it rules both modes");
  Check(SplitModeKeys(true, true, false), "single and handheld set: split");
  Check(SplitModeKeys(true, false, true), "single and docked set: split");
  Check(SplitModeKeys(true, true, true), "all set: split");
  Check(SplitModeKeys(false, true, false) && SplitModeKeys(false, false, true), "a per-mode key alone: split");

  // A config that sets only msaa_level = 4: both modes 4, whatever the per-mode keys' defaults.
  bool single = true;
  for (bool docked : {false, true})
    single = single && PickByMode<int32_t>(SplitModeKeys(true, false, false), docked, 4, 1, 1) == 4;
  Check(single, "single key only: both modes take it");
  Check(PickByMode<int32_t>(true, false, 4, 1, 2) == 1, "split, handheld: the handheld key");
  Check(PickByMode<int32_t>(true, true, 4, 1, 2) == 2, "split, docked: the docked key");
  Check(PickByMode<bool>(true, false, false, true, false) && !PickByMode<bool>(true, true, true, true, false),
        "bools pick the same way");

  Check(MsaaSamples(4) == 4 && MsaaSamples(5) == 4 && MsaaSamples(7) == 4, "4 to 7: 4");
  Check(MsaaSamples(8) == 8 && MsaaSamples(9) == 8 && MsaaSamples(100) == 8, "8 and more: 8 (port 1974)");
  Check(MsaaSamples(2) == 2 && MsaaSamples(3) == 2, "2 and 3: 2");
  Check(MsaaSamples(1) == 1 && MsaaSamples(0) == 1 && MsaaSamples(-5) == 1, "1, 0, negative: 1");

  // The defaults' no-change claim: nothing set, handheld 1 / docked 1 = msaa_level's default 1 in both modes.
  bool same = true;
  for (bool docked : {false, true})
    same = same && MsaaSamples(PickByMode<int32_t>(SplitModeKeys(false, false, false), docked, 1, 1, 1)) == 1;
  Check(same, "defaults: both modes 1, as the single key's default");

  if (failures == 0)
    std::printf("all pass\n");
  return failures == 0 ? 0 : 1;
}
