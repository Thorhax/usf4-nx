// Port 1438: the sampler memo's key (render/sampler_key_rule.h): equal exactly when everything a sampler is made from is equal.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/sampler_key_rule_test.cpp -o t && ./t
#include "renut_engine/gpu/render/sampler_key_rule.h"

#include <array>
#include <cstdio>
#include <map>
#include <random>

using Fields = std::array<uint32_t, 13>;

// What SamplerSlotUncached reads (render/texture_layout.h's accessors), and the three that are not in the words.
static Fields Read(uint32_t w0, uint32_t w3, uint32_t w4, uint32_t w5, uint32_t code, bool f32, uint32_t aniso) {
  return {(w0 >> 10) & 7, (w0 >> 13) & 7, (w0 >> 16) & 7, (w3 >> 19) & 3, (w3 >> 21) & 3, (w3 >> 23) & 3, (w3 >> 25) & 7,
          (w4 >> 2) & 0xF, (w4 >> 6) & 0xF, uint32_t(int32_t(w4 << 10) >> 22), w5 & 3, code | uint32_t(f32) << 3, aniso};
}

int main() {
  std::mt19937 rng(1438);
  int bad = 0;
  std::map<uint64_t, Fields> seen;
  const uint32_t anisos[] = {1, 2, 4, 8, 16};
  for (int i = 0; i < 3000000; ++i) {
    // Few different values in the fields, all in the bits around them, so that equal ones come often.
    const uint32_t w0 = (rng() & 0xFFF803FFu) | (rng() & 0x3u) << (10 + 3 * (rng() % 3));
    const uint32_t w3 = (rng() & 0xF007FFFFu) | (rng() & 0x3u) << (19 + 2 * (rng() % 4));
    const uint32_t w4 = (rng() & 0xFFC00003u) | (rng() & 0x3u) << (2 + 4 * (rng() % 5));
    const uint32_t w5 = rng(), code = rng() & 7, aniso = anisos[rng() % 5];
    const bool f32 = rng() & 1;
    const uint64_t key = renut::gpu::SamplerKey(w0, w3, w4, w5, code, f32, aniso);
    const Fields f = Read(w0, w3, w4, w5, code, f32, aniso);
    bad += key == 0;
    const auto [it, first] = seen.emplace(key, f);
    bad += !first && it->second != f;  // one key, two samplers
  }
  std::map<Fields, uint64_t> keys;  // and one sampler, one key
  for (const auto &[key, f] : seen) {
    const auto [it, first] = keys.emplace(f, key);
    if (!first && it->second != key) {
      // (LOD bias bits 12-21 and the unused 10-11 of word 4 stand in the key too: another key, never a wrong answer)
      bad += ((key ^ it->second) >> 32 & ~0xC00u) != 0 || uint32_t(key) != uint32_t(it->second);
    }
  }
  std::printf("%s: %zu keys of 3000000, %d wrong\n", bad ? "FAILED" : "ok", seen.size(), bad);
  return bad != 0;
}
