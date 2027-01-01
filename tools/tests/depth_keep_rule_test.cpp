// Port 1179 (app/src/renut_engine/gpu/render/depth_keep_rule.h, mf2_nx's): random work on a depth target with resolves of
// its depth left in its image. The rule may leave a resolve there only while the image's depth is what the resolve read,
// whatever happened to its stencil, and it must leave it there through every work that changes the stencil alone.
//   clang++ -std=c++20 -O2 -static -I app/src/renut_engine/gpu tools/tests/depth_keep_rule_test.cpp -o t && ./t
#include <cstdio>
#include <cstdint>
#include <random>
#include <vector>

#include "render/depth_keep_rule.h"

using namespace renut::gpu;

struct Target {
  uint64_t depth = 1, stencil = 1;  // what the image holds
  uint64_t writes = 0, kept = 0, generation = 1;
};
struct Left {
  uint64_t depth, stamp, generation;
};

int main() {
  std::mt19937 rng(1179);
  uint64_t fresh = 1, wrong = 0, kept = 0, drawn = 0, needless = 0, taken = 0;
  for (int run = 0; run < 20000; ++run) {
    Target t;
    std::vector<Left> left;
    for (int step = 0; step < 40; ++step) {
      const uint32_t what = rng() % 10;
      if (what < 2) {  // a whole resolve of the depth, left in the image
        left.push_back({t.depth, DepthStamp(t.writes, t.kept), t.generation});
        continue;
      }
      const bool clear = what < 4;
      const uint32_t flags = clear ? (rng() % 3 + 1) << 4 | (rng() & 1) : 0;  // depth, stencil or both, and a colour
      const uint32_t dc = rng() & 0x7F;
      const bool stencil_writes = clear ? (flags & 0x20) != 0 : (dc & 1) && (rng() & 1);
      const bool depth_writes = clear ? (flags & 0x10) != 0 : (dc & 2) && (dc & 4);  // the renderer's own test: NEVER counts
      const bool keeps = clear ? ClearKeepsDepth(flags) : DrawKeepsDepth(dc);
      // the hardware: a write of the depth takes a test that can pass
      const bool changes = clear ? depth_writes : depth_writes && ((dc >> 4) & 7) != 0;
      if (!depth_writes && !stencil_writes)
        continue;
      std::vector<Left> stay;
      bool take = clear && (flags & 0x30) == 0x30;
      for (size_t i = left.size(); i-- > 0;) {
        const Left &l = left[i];
        const bool same = l.generation == t.generation && l.stamp == DepthStamp(t.writes, t.kept);
        if (same != (l.depth == t.depth))
          ++(same ? wrong : needless);
        if (take && same) {
          take = false;
          ++taken;  // the texture has the image: the target gets another
          t.generation = ++fresh;
          t.depth = ++fresh;
          continue;
        }
        if (keeps && same) {
          stay.insert(stay.begin(), l);
          ++kept;
          continue;
        }
        ++drawn;  // drawn out now, from the image: right only while it is unchanged
        if (l.generation == t.generation && l.depth != t.depth)
          ++wrong;
      }
      left = stay;
      if (changes)
        t.depth = ++fresh;
      if (stencil_writes)
        t.stencil = ++fresh;
      ++t.writes;
      t.kept += keeps;
      if (keeps && changes)
        ++wrong;
      for (const Left &l : left)
        if (l.generation == t.generation && l.depth != t.depth)
          ++wrong;
    }
  }
  std::printf("%llu left in place, %llu drawn out, %llu images taken; %llu wrong, %llu thought changed that were not\n",
              (unsigned long long)kept, (unsigned long long)drawn, (unsigned long long)taken, (unsigned long long)wrong,
              (unsigned long long)needless);
  const bool ok = !wrong && !needless && kept > 1000 && drawn > 1000 && taken > 1000;
  std::puts(ok ? "all passed" : "FAILED");
  return !ok;
}
