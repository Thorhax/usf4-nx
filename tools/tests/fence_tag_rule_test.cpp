// Port 1319 (PES18-NX, 2026-12-27): app/src/renut_engine/gpu/d3d/fence_tag_rule.h: a device's kicks from its start, against the plain
// rule (a fence is pending from the first use of its tag until the render thread completes it), from the console's start and from 0.
//   clang++ -std=c++20 -I app/src/renut_engine/gpu/d3d tools/tests/fence_tag_rule_test.cpp -o t && ./t
#include <cstdio>
#include <random>
#include <vector>

#include "fence_tag_rule.h"

using namespace renut::gpu;
static_assert(kFirstFenceTag == 3 && CompletedBefore(kFirstFenceTag) == 1);
static_assert(!FenceIsPending(3, 0, 1) && !FenceIsPending(3, 1, 1) && FenceIsPending(3, 3, 1));

// The fences that a run of random kicks and completions answers wrongly.
static int Wrong(uint32_t tag, uint32_t completed, int kicks, uint32_t seed) {
  struct Fence { uint32_t value; bool done; };
  std::vector<Fence> fences;
  std::mt19937 rng(seed);
  size_t next_done = 0;
  int wrong = 0;
  for (int k = 0; k < kicks; ++k) {
    fences.push_back({tag, false});  // the fence the work of this kick is tagged with, before it is kicked
    for (size_t i = fences.size() > 40 ? fences.size() - 40 : 0; i < fences.size(); ++i)
      wrong += fences[i].value == 0 || FenceIsPending(tag, fences[i].value, completed) != !fences[i].done;
    tag += kFenceTagStep;
    for (uint32_t n = rng() % 3; n && next_done < fences.size(); --n) {
      fences[next_done].done = true;
      completed = fences[next_done++].value;
    }
  }
  return wrong;
}

int main() {
  int failed = 0;
  for (uint32_t seed = 1; seed <= 50; ++seed) {
    failed += Wrong(kFirstFenceTag, CompletedBefore(kFirstFenceTag), 2000, seed);
    failed += Wrong(0xFFFFFF01u, CompletedBefore(0xFFFFFF01u), 2000, seed);  // past the wrap: odd tags miss 0
  }
  const int before = Wrong(0, 0, 2000, 1);
  std::printf("from 3: %d wrong answers; from 0, as before: %d\n", failed, before);
  if (failed || !before) return std::puts("FAILED"), 1;
  std::puts("all checks passed");
}
