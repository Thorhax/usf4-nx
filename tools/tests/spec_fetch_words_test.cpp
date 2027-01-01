// Port 1428 (host code round, 2026-12-27): render/spec_fetch_words.h gives, for any mask, words and switches, the bits the
// loops of SasrtSpecWordsOf gave (kept here as they were).
// Build: clang++ -std=c++20 -O2 -static -I app/src/renut_engine/gpu/render tools/tests/spec_fetch_words_test.cpp -o t && ./t
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>

#include "spec_fetch_words.h"

using u32 = uint32_t;

static void Before(u32 *w, const renut::gpu::spec_fetch::Inputs &in) {
  if (in.conversion)
    for (u32 bits = in.mask & 0xFFu; bits; bits &= bits - 1) {
      const u32 r = u32(std::countr_zero(bits)), sampler = in.samplers[r], word = in.tex2d[r];
      const u32 field = 0x8000u | ((sampler >> 16) & 15u) | ((sampler >> 13) & 7u) << 4 | ((word >> 20) & 63u) << 7 |
                        ((sampler & 0x1FE0u) ? 0x2000u : 0u) | (word & in.footprint) >> 15;
      w[12 + r / 2] |= field << (16 * (r & 1));
    }
  if (in.exponent)
    for (u32 bits = in.mask & 0xFFu; bits; bits &= bits - 1) {
      const u32 r = u32(std::countr_zero(bits));
      w[16 + r / 4] |= (0x80u | ((in.tex3d[r] >> 20) & 63u)) << (8 * (r & 3));
      w[18 + r / 4] |= (0x80u | ((in.cube[r] >> 20) & 63u)) << (8 * (r & 3));
    }
  if ((in.mask & 0xFF00u) && in.high) {
    const u32 hi = in.mask & 0xFF00u;
    if (in.conversion)
      for (u32 bits = hi; bits; bits &= bits - 1) {
        const u32 r = u32(std::countr_zero(bits)), k = r - 8, sampler = in.samplers[r], word = in.tex2d[r];
        const u32 field = 0x8000u | ((sampler >> 16) & 15u) | ((sampler >> 13) & 7u) << 4 | ((word >> 20) & 63u) << 7 |
                          ((sampler & 0x1FE0u) ? 0x2000u : 0u) | (word & in.footprint) >> 15;
        w[20 + k / 2] |= field << (16 * (k & 1));
      }
    if (in.exponent)
      for (u32 bits = hi; bits; bits &= bits - 1) {
        const u32 r = u32(std::countr_zero(bits)), k = r - 8;
        w[24 + k / 4] |= (0x80u | ((in.tex3d[r] >> 20) & 63u)) << (8 * (k & 3));
        w[26 + k / 4] |= (0x80u | ((in.cube[r] >> 20) & 63u)) << (8 * (k & 3));
      }
  }
  if ((in.mask & 0xFFFFu) && in.scale) {
    constexpr u32 kExactCodes = (1u << 0) | (1u << 3) | (1u << 4) | (1u << 5) | (1u << 6);
    const u32 *rows[3] = {in.tex2d, in.tex3d, in.cube};
    for (u32 bits = in.mask & 0xFFFFu; bits; bits &= bits - 1) {
      const u32 r = u32(std::countr_zero(bits)), shift = 4 * (r & 7);
      for (u32 d = 0; d < 3; ++d) {
        const u32 code = (rows[d][r] >> 26) & 7u;
        if (kExactCodes >> code & 1u)
          w[28 + 2 * d + r / 8] |= (8u | code) << shift;
      }
    }
  }
}

int main() {
  std::mt19937 rng(1428);
  u32 rows[3][32], samplers[32];
  uint64_t cases = 0, differing = 0, alone = 0;
  for (u32 n = 0; n < 400000; ++n) {
    for (auto &row : rows)
      for (u32 &x : row) x = rng() & (rng() & 1 ? ~0u : rng());
    for (u32 &x : samplers) x = rng() & (rng() & 1 ? ~0u : ~0x1FE0u);
    u32 mask = rng() & rng();
    if (n & 1) mask &= 0xFu;
    if (n < 0x10000) mask = n;
    const u32 sw = rng();
    const renut::gpu::spec_fetch::Inputs in{rows[0], rows[1], rows[2], samplers, mask, sw & 32 ? 1u << 29 : 0u,
                                            (sw & 1) != 0, (sw & 2) != 0, (sw & 4) != 0, (sw & 8) != 0};
    u32 a[36] = {}, b[36] = {};
    a[7] = b[7] = rng(), a[34] = b[34] = rng(), a[35] = b[35] = rng();  // (the neighbours stay)
    Before(a, in);
    renut::gpu::spec_fetch::Words(b, in);
    if (std::memcmp(a, b, sizeof(a))) {
      for (int i = 0; i < 36; ++i)
        if (a[i] != b[i]) std::printf("mask %08x switches %x: [%d] %08x, was %08x\n", mask, sw & 47, i, b[i], a[i]);
      return 1;
    }
    // Differ (port 1420): the kept words, a few bits of the block's then changed. (Port 1609: four fetch constants a line, the 2D words
    // whole, and whether one of 'whole' has moved in any bit.)
    constexpr u32 kTexture = 0x3FF00000u, kSampler = 0x000FFFE0u;
    u32 kept[3][32], kept_samplers[32];
    renut::gpu::spec_fetch::KeptQuad quads[8];
    static_assert(sizeof(quads) == 512 && alignof(renut::gpu::spec_fetch::KeptQuad) == 64);
    for (u32 r = 0; r < 32; ++r) {
      kept[0][r] = rows[0][r], kept[1][r] = rows[1][r], kept[2][r] = rows[2][r] & kTexture;
      kept_samplers[r] = samplers[r] & kSampler;
      renut::gpu::spec_fetch::KeptQuad &q = quads[r / 4];
      q.tex2d[r % 4] = kept[0][r], q.tex3d[r % 4] = kept[1][r], q.cube[r % 4] = kept[2][r], q.samplers[r % 4] = kept_samplers[r];
    }
    mask = rng() & rng() & rng();
    const u32 whole = mask & rng() & 0xFFFFu;
    for (u32 flips = rng() & 3; flips; --flips) {
      const u32 at = rng();
      (at >> 5 & 3 ? rows[(at >> 5 & 3) - 1] : samplers)[at & 31] ^= 1u << (at >> 7 & 31);
    }
    u32 d = 0, m = 0;
    for (u32 bits = mask; bits; bits &= bits - 1) {
      const u32 r = u32(std::countr_zero(bits));
      d |= ((rows[0][r] ^ kept[0][r]) & kTexture) | (rows[1][r] ^ kept[1][r]) | ((rows[2][r] & kTexture) ^ kept[2][r]) |
           ((samplers[r] & kSampler) ^ kept_samplers[r]);
      if (whole >> r & 1u) m |= rows[0][r] ^ kept[0][r];
    }
    u32 moved = rng();
    if ((renut::gpu::spec_fetch::Differ({rows[0], rows[1], rows[2], samplers}, quads, mask, kTexture, kSampler, whole, moved) != 0) !=
            (d != 0) || (moved != 0) != (m != 0)) {
      std::printf("mask %08x whole %08x: the compare says %d (moved %d), should be %d (%d)\n", mask, whole, d == 0, moved != 0, d != 0, m != 0);
      return 1;
    }
    differing += d != 0;
    alone += d == 0 && m != 0;
    ++cases;
  }
  std::printf("spec_fetch_words: %llu cases, every word and every compare as before (%llu differing, %llu in the 2D words' other bits alone)\n",
              (unsigned long long)cases, (unsigned long long)differing, (unsigned long long)alone);
  return 0;
}
