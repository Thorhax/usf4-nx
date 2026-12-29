// The user (2026-12-18, Katamari's SMAA, FXAA and upscale): render/composite_after_rule.h, banjo_renut_composite_after_ps's
// pairs and banjo_renut_ui_follow_ps's list.
//  - the parsers: hex hashes in either case, spaces, empty items, and every malformed item left out and counted;
//  - the rule: a composite with no pair counts; with a pair it counts only in a frame where its earlier shader drew (frame 0
//    is "never"); with two pairs, either one.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/composite_after_rule_test.cpp -o car && ./car
#include "renut_engine/gpu/render/composite_after_rule.h"

#include <cstdio>

using namespace banjo::renut_gpu;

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
  // The parsers.
  {
    size_t bad = 9;
    const auto p = ParseCompositeAfterPairs("1A1FE07D0DD2A67A:464A90A8C7EB2388", &bad);
    Check(p.size() == 1 && p[0].composite == 0x1A1FE07D0DD2A67Aull && p[0].earlier == 0x464A90A8C7EB2388ull && bad == 0,
          "Katamari's pair");
  }
  {
    size_t bad = 0;
    const auto p = ParseCompositeAfterPairs(" aa:bb ,, CC : DD ,", &bad);
    Check(p.size() == 2 && p[0].composite == 0xAA && p[0].earlier == 0xBB && p[1].composite == 0xCC && p[1].earlier == 0xDD &&
              bad == 0,
          "spaces, lower case and empty items");
  }
  {
    size_t bad = 0;
    const auto p = ParseCompositeAfterPairs("AA,AA:,:BB,AA:BB:CC,XX:BB,0:BB,AA:0,11112222333344445:BB,AA:BB", &bad);
    Check(p.size() == 1 && p[0].composite == 0xAA && p[0].earlier == 0xBB && bad == 8, "malformed pairs left out, counted");
  }
  {
    size_t bad = 0;
    Check(ParseCompositeAfterPairs("", &bad).empty() && bad == 0, "an empty list");
    const auto v = ParseHashList("1A1FE07D0DD2A67A, beef ,,zz,0", &bad);
    Check(v.size() == 2 && v[0] == 0x1A1FE07D0DD2A67Aull && v[1] == 0xBEEF && bad == 2, "the follow list");
  }
  // The rule.
  {
    const std::vector<CompositeAfterPair> pairs = {{0x1A1F, 0x464A}};
    uint64_t seen[1] = {0};
    Check(CompositeAfterOk(pairs, seen, 0x981A, 5), "a composite without a pair counts");
    Check(!CompositeAfterOk(pairs, seen, 0x1A1F, 5), "never seen: the copy does not count (a 2D frame)");
    seen[0] = 5;
    Check(CompositeAfterOk(pairs, seen, 0x1A1F, 5), "seen this frame: the copy counts");
    Check(!CompositeAfterOk(pairs, seen, 0x1A1F, 6), "seen last frame only: not this one");
    seen[0] = 0;
    Check(!CompositeAfterOk(pairs, seen, 0x1A1F, 0), "frame 0 is never");
  }
  {
    const std::vector<CompositeAfterPair> pairs = {{0x1A1F, 0x464A}, {0x1A1F, 0x7777}};
    uint64_t seen[2] = {3, 9};
    Check(CompositeAfterOk(pairs, seen, 0x1A1F, 9), "two pairs: either earlier shader");
    Check(!CompositeAfterOk(pairs, seen, 0x1A1F, 10), "two pairs: neither this frame");
  }
  if (!failures)
    std::printf("composite_after_rule_test: ok\n");
  return failures ? 1 : 0;
}
