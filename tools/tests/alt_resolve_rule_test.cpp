// Port 972: the alternate-format resolve cache's rules (renut_engine/gpu/render/alt_resolve_rule.h). The cache itself is textures.cpp's.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/alt_resolve_rule_test.cpp -o alt_resolve_rule_test && ./alt_resolve_rule_test
#include "renut_engine/gpu/render/alt_resolve_rule.h"

#include <cstdio>
#include <vector>

int main() {
  using namespace renut::gpu;
  int bad = 0;
  const auto expect = [&](bool ok, const char *what) {
    if (!ok) {
      std::printf("FAIL: %s\n", what);
      ++bad;
    }
  };
  // the budget: a model of the eviction loop (oldest first) never leaves more than the limits, whatever is parked
  std::vector<uint64_t> held;
  uint64_t bytes = 0;
  uint64_t seed = 12345;
  for (int i = 0; i < 2000; ++i) {
    seed = seed * 6364136223846793005ull + 1442695040888963407ull;
    const uint64_t b = (seed >> 33) % (60ull << 20);  // up to 60 MB: some over the whole budget
    if (!AltResolveMayPark(b))
      continue;  // retired, never held
    held.push_back(b);
    bytes += b;
    while (!held.empty() && AltResolveOverBudget(held.size(), bytes)) {
      bytes -= held.front();
      held.erase(held.begin());
    }
    expect(held.size() <= kAltResolveMaxCount && bytes <= kAltResolveMaxBytes, "the budget holds after every park");
    expect(!held.empty(), "a texture within the budget is never evicted by its own park");
  }
  expect(!AltResolveMayPark(0), "an empty texture is not parked");
  expect(!AltResolveMayPark(kAltResolveMaxBytes + 1), "a texture over the whole budget is retired");
  // eligibility needs every condition
  const bool all[10] = {true, false, false, true, true, false, true, true, true, true};
  expect(AltResolveEligible(all[0], all[1], all[2], all[3], all[4], all[5], all[6], all[7], all[8], all[9]), "all conditions");
  for (int flip = 0; flip < 10; ++flip) {
    bool v[10];
    for (int k = 0; k < 10; ++k)
      v[k] = all[k] != (k == flip);
    expect(!AltResolveEligible(v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8], v[9]), "one condition short");
  }
  // matches: the same address, format, description, scale and size
  expect(AltResolveMatches(0x40F15684, 0x40F15684, true, true, true, true, true, true), "match");
  expect(!AltResolveMatches(0x40F15684, 0x40F15688, true, true, true, true, true, true), "another address");
  expect(!AltResolveMatches(0x40F15684, 0x40F15684, false, true, true, true, true, true), "another format");
  expect(!AltResolveMatches(0x40F15684, 0x40F15684, true, false, true, true, true, true), "no image");
  expect(!AltResolveMatches(0x40F15684, 0x40F15684, true, true, false, true, true, true), "not a target");
  expect(!AltResolveMatches(0x40F15684, 0x40F15684, true, true, true, false, true, true), "another scale");
  expect(!AltResolveMatches(0x40F15684, 0x40F15684, true, true, true, true, false, true), "another size");
  expect(!AltResolveMatches(0x40F15684, 0x40F15684, true, true, true, true, true, false), "another description");
  // port 1066: the scale's rule needs every condition too (the last two together: another scale or another size at it)
  const bool scale_all[10] = {true, false, false, true, true, false, true, false, false, true};
  expect(AltResolveScaleEligible(scale_all[0], scale_all[1], scale_all[2], scale_all[3], scale_all[4], scale_all[5], scale_all[6],
                                 scale_all[7], scale_all[8], scale_all[9]), "a scale's conditions");
  for (int flip = 0; flip < 9; ++flip) {
    bool v[10];
    for (int k = 0; k < 10; ++k)
      v[k] = scale_all[k] != (k == flip);
    expect(!AltResolveScaleEligible(v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8], v[9]), "one short (a scale's)");
  }
  // port 1066: a model of one address as textures.cpp's ResolveTarget runs it: the textures made over frames of resolves
  struct Tex { int scale; uint64_t used; };
  const auto made = [&](bool on, const std::vector<std::vector<int>> &frames, size_t &parked_after) {
    int count = 0;
    Tex slot{0, 0};
    std::vector<Tex> parked;
    uint64_t frame = 0;
    for (const std::vector<int> &resolves : frames) {
      ++frame;
      for (const int scale : resolves) {
        const bool alt = slot.scale && AltResolveScaleEligible(on, false, false, true, true, false, true, false, slot.scale == scale, true);
        if (alt) {
          for (size_t i = parked.size(); i-- > 0;) {
            if (AltResolveStale(parked[i].used, frame)) {
              parked.erase(parked.begin() + long(i));
              continue;
            }
            if (parked[i].scale != scale)
              continue;
            std::swap(parked[i], slot);
            break;
          }
        }
        if (slot.scale != scale) {
          if (AltResolveScaleMayPark(alt, slot.used, frame))
            parked.push_back(slot);
          slot = {scale, frame};
          ++count;
        }
        slot.used = frame;
      }
    }
    parked_after = parked.size();
    return count;
  };
  size_t left = 0;
  const std::vector<std::vector<int>> alternating(100, {4, 1}), steps = {{4}, {4}, {6}, {6}, {4}, {4}};
  expect(made(false, alternating, left) == 200 && left == 0, "without the rule: twice a frame");
  expect(made(true, alternating, left) == 2 && left == 1, "with it: each once, one parked");
  expect(made(true, steps, left) == made(false, steps, left) && left == 0, "steps of the dynamic resolution: as before, none parked");
  std::vector<std::vector<int>> leaves(10, {4, 1});
  leaves.insert(leaves.end(), 400, {1});
  leaves.push_back({6, 1});
  expect(made(true, leaves, left) == 4 && left == 1, "a scale left long ago goes when another comes");
  std::printf("alt_resolve_rule_test: %s\n", bad ? "FAILED" : "OK");
  return bad ? 1 : 0;
}
