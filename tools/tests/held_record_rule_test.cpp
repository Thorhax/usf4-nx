// The places in a held draw's record (backend/held_record_rule.h), against records written one part behind the other as WriteHeldMarks does.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/held_record_rule_test.cpp
#include "renut_engine/gpu/backend/held_record_rule.h"

#include <cstdio>
#include <random>

using namespace renut::gpu::held_record;

int main() {
  int wrong = 0;
  std::mt19937_64 rng(4);
  for (int turn = 0; turn < 200000; ++turn) {
    const auto few = [&] { return turn % 3 == 0 ? rng() : turn % 3 == 1 ? rng() & rng() & rng() : rng() & rng() & rng() & rng() & rng(); };
    // The short chunk: the highest of the bits there are, of 32 bytes or fewer, or none.
    const uint32_t bits = 20 + uint32_t(rng() % 45);
    const uint64_t all = bits == 64 ? ~uint64_t(0) : (uint64_t(1) << bits) - 1;
    const uint64_t short_bit = rng() % 4 ? uint64_t(1) << (bits - 1) : 0;
    const uint32_t short_bytes = short_bit ? 4 * (1 + uint32_t(rng() % 15)) : 0;
    const uint64_t named = few() & all, vs = few(), ps = few();
    uint32_t at = 0;
    for (uint32_t b = 0; b < 64; ++b) {
      const uint64_t bit = uint64_t(1) << b;
      if (!(named & bit))
        continue;
      wrong += ChunkAt(named, bit) != at;
      at += bit == short_bit ? short_bytes : kUnit;
    }
    wrong += ChunkBytes(named, short_bit, short_bytes) != at;
    for (const uint64_t groups : {vs, ps}) {
      uint32_t in = 0;
      for (uint32_t g = 0; g < 64; ++g) {
        const uint64_t bit = (uint64_t(1) << 63) >> g;
        if (!(groups & bit))
          continue;
        wrong += GroupAt(groups, bit) != in;
        in += kUnit;
      }
    }
  }
  std::printf(wrong ? "%d WRONG\n" : "ALL OK\n", wrong);
  return wrong != 0;
}
