// Port 1077: dynamic resolution's heights (renut_engine/gpu/render/dynamic_steps_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/dynamic_steps_rule_test.cpp -o dynamic_steps_rule_test && ./dynamic_steps_rule_test
#include "renut_engine/gpu/render/dynamic_steps_rule.h"

#include <cstdio>
#include <vector>

using namespace renut::gpu;

static int g_bad = 0;
static void Expect(bool ok, const char *what) {
  if (!ok && ++g_bad < 20)
    std::printf("FAIL: %s\n", what);
}
static std::vector<int32_t> Heights(int32_t low, int32_t high, int between, int32_t grid, bool per_code) {
  int32_t out[10] = {};
  const int n = DynamicStepHeights(low, high, between, grid, per_code, out, 10);
  return std::vector<int32_t>(out, out + n);
}
// The loop surfaces.cpp had before the rule.
static std::vector<int32_t> Before(int32_t low, int32_t high, int between, int32_t grid) {
  int32_t steps[10] = {};
  int n = 0;
  steps[n++] = low;
  for (int i = 1; i <= between && n < 10 - 1; ++i) {
    const int32_t h = (low + (high - low) * i / (between + 1) + grid / 2) / grid * grid;
    if (h > steps[n - 1] && h < high)
      steps[n++] = h;
  }
  steps[n++] = high;
  return std::vector<int32_t>(steps, steps + n);
}

int main() {
  using V = std::vector<int32_t>;
  Expect(Heights(540, 720, 4, 36, false) == V({540, 576, 612, 648, 684, 720}), "the base's handheld range, as before");
  Expect(Heights(972, 1080, 4, 36, false) == V({972, 1008, 1044, 1080}), "the base's docked range, as before");
  Expect(Heights(540, 720, 4, 36, true) == V({540, 648, 720}), "one between: two codes for 540 and it");
  Expect(Heights(720, 1080, 4, 36, true).size() == 4, "both codes between 720 and 1080");
  Expect(Heights(972, 1080, 4, 36, true).size() == 3, "972, one between, 1080");
  Expect(Heights(540, 1080, 4, 36, true) == V({540, 720, 900, 1080}), "720 inside the range needs no code");
  Expect(Heights(504, 684, 4, 36, true) == V({504, 684}), "both ends take a code");
  Expect(Heights(540, 720, 0, 36, true) == V({540, 720}), "only the ends asked for");
  Expect(Heights(540, 1080, 1, 36, true) == V({540, 720, 1080}), "one asked for: 720");

  for (int32_t low = 360; low < 1080; low += 9)
    for (int32_t high = low + 9; high <= 1080; high += 9)
      for (int between = 0; between <= 8; ++between)
        for (const int32_t grid : V({9, 18, 36, 72})) {
          Expect(Heights(low, high, between, grid, false) == Before(low, high, between, grid), "key off: the loop before");
          const V v = Heights(low, high, between, grid, true);
          int codes = 0;
          bool rising = v.front() == low && v.back() == high && v.size() <= 10 && int(v.size()) <= between + 2;
          for (size_t i = 0; i < v.size(); ++i) {
            codes += NeedsSettableCode(v[i]);
            rising = rising && (i == 0 || v[i] > v[i - 1]);
          }
          Expect(rising, "the ends kept, in order");
          Expect(codes <= kSettableScaleCodes, "a code for each height");
        }
  std::printf(g_bad ? "dynamic_steps_rule_test: %d failed\n" : "dynamic_steps_rule_test: ALL OK\n", g_bad);
  return g_bad != 0;
}
