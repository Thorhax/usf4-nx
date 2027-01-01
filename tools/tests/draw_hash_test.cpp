// Port 1424 (host code round, 2026-12-27): the slots render/draw_hash.h gives keys as a frame's draws have them (records a fixed
// step apart, guest addresses in steps, counters) crowd the render thread's tables no more than the hashes before it did, and no
// more than chance: a key lost to a full set is a miss (the work done again), never another answer.
// Build: clang++ -std=c++20 -O2 -static -I app/src/renut_engine/gpu/render tools/tests/draw_hash_test.cpp -o t && ./t
#define RENUT_DRAW_HASH_TEST_CRC 1  // the A57's crc32cx, in software
#include "draw_hash.h"

#include <cstdio>
#include <functional>
#include <random>
#include <vector>

using namespace renut::gpu::draw_hash;
using u32 = uint32_t;
using u64 = uint64_t;

static int g_failed = 0;

// Keys that find their set full, of 'keys' put into 2^bits sets of 'ways'.
static u32 Lost(const std::vector<u32> &slots, u32 bits, u32 ways) {
  std::vector<u32> n(size_t(1) << bits);
  u32 lost = 0;
  for (const u32 s : slots) {
    if (s >= n.size()) {
      std::printf("a slot past the table\n");
      ++g_failed;
      return ~0u;
    }
    lost += ++n[s] > ways;
  }
  return lost;
}

static void Compare(const char *name, u32 runs, u32 bits, u32 ways, const std::function<void(std::mt19937 &, std::vector<u32> &, std::vector<u32> &)> &make) {
  u64 before = 0, now = 0, chance = 0, keys = 0;
  for (u32 r = 0; r < runs; ++r) {
    std::mt19937 rng(1424 + r);
    std::vector<u32> a, b, c;
    make(rng, a, b);
    for (size_t i = 0; i < a.size(); ++i)
      c.push_back(rng() >> (32 - bits));
    keys += a.size();
    before += Lost(a, bits, ways), now += Lost(b, bits, ways), chance += Lost(c, bits, ways);
  }
  const bool ok = double(now) <= 1.15 * double(chance) + 0.002 * double(keys);
  g_failed += !ok;
  std::printf("%-14s %6llu keys, %u sets of %u: lost %llu before, %llu now, %llu by chance%s\n", name, (unsigned long long)(keys / runs), 1u << bits,
              ways, (unsigned long long)(before / runs), (unsigned long long)(now / runs), (unsigned long long)(chance / runs), ok ? "" : "  FAIL");
}

int main() {
  // CRC32C's published results (RFC 3720 B.4): 32 zero bytes and 32 bytes of 0xFF, inverted at the end.
  const auto four = [](u64 v) { return ~Step(Step(Step(Step(kSeed, v), v), v), v); };
  if (four(0) != 0x8A9136AAu || four(~u64(0)) != 0x62A8AB43u) {
    std::printf("the software CRC is not the instruction's: %08x %08x\n", four(0), four(~u64(0)));
    ++g_failed;
  }
  constexpr u64 kHost = 0x21'4A00'0000ull;  // heap addresses, 39 bits
  Compare("mesh objects", 40, 13, 2, [](std::mt19937 &rng, std::vector<u32> &a, std::vector<u32> &b) {
    const u32 vb = 0xA0000000u + (rng() & 0xFFFFFu) * 4096, stride = 12 + 4 * (rng() % 12);
    u32 at = 0, index = 0;
    for (u32 i = 0; i < 1900; ++i) {
      const u64 vs = kHost + (i / 23) * 1216, layout = kHost + 0x800000 + (i / 61) * 928;
      const u32 base = (i % 5) ? 0 : i * 4, count = 3 * (20 + rng() % 400), start = index, verts = 40 + rng() % 500;
      const u32 w0 = ((vb + at) & 0x1FFFFFFCu) | 3, w1 = verts * stride | 2, w2 = 0x40300000u + (i / 7) * 32, w3 = stride / 4;
      const u32 ib0 = 3, ib1 = 0xB0000000u + (i / 7) * 0x8000, ib2 = 0x8000;
      if (rng() % 3)
        at += verts * stride;
      index = (i % 7) ? index + count : 0;
      const auto mix = [](u64 h, u64 v) { return h ^ (v + 0x9E3779B97F4A7C15ull + (h << 6) + (h >> 2)); };
      u64 h = mix(layout * 0x9E3779B97F4A7C15ull, vs * 0xC2B2AE3D27D4EB4Full);
      h = mix(mix(h, layout ^ (vs + 64) << 1), vs);
      h = mix(mix(h, u64(base) << 32 | count), u64(start) << 1 | 1);
      h = mix(mix(h, u64(w0) << 32 | w1), u64(w2) << 32 | w3);
      a.push_back(u32((h * 0x9E3779B97F4A7C15ull) >> 50) >> 1);
      u32 c = Step(Step(Step(kSeed, vs ^ layout << 24), u64(base) << 32 | count), u64(start) << 1 | 1);
      c = Step(Step(c, u64(w0) << 32 | w1), u64(w2) << 32 | w3);
      b.push_back(Slot(c, 14) >> 1);
      (void)ib0, (void)ib1, (void)ib2;  // (the slot is taken before the index words)
    }
  });
  for (const u32 textures : {600u, 4000u})
    Compare("texture memo", 40, 12, 4, [textures](std::mt19937 &rng, std::vector<u32> &a, std::vector<u32> &b) {
      const u32 step = 0x1000u << (rng() % 6), headers = 32u + 4 * (rng() % 24), first = rng() & 0x0FFFF000u;
      for (u32 i = 0; i < textures; ++i) {
        const u32 va = 0x40200000u + i * headers, d1 = ((first + i * step) & 0xFFFFF000u) | (6 + rng() % 3) << 0 | 2 << 6;
        const u32 d0 = 2u | (rng() % 4) << 10 | (16u << (rng() % 4)) << 22 | 1u << 31;
        u64 k = (u64(va) << 32 | d1) ^ (u64(d0) * 0xC2B2AE3D27D4EB4Full);
        k *= 0x9E3779B97F4A7C15ull, k ^= k >> 29, k *= 0xBF58476D1CE4E5B9ull;
        a.push_back(u32(k >> 52));
        b.push_back(Slot(Step(Step(kSeed, u64(va) << 32 | d1), d0), 12));
      }
    });
  Compare("fast pipelines", 40, 11, 2, [](std::mt19937 &rng, std::vector<u32> &a, std::vector<u32> &b) {
    const u64 first = rng() % 100000;
    for (u32 i = 0; i < 900; ++i) {
      const u64 epoch = first + i / 3, vs = kHost + (rng() % 90) * 1504, ps = kHost + 0x400000 + (rng() % 140) * 1504;
      const u64 layout_hash = (vs * 0x9E3779B97F4A7C15ull) ^ ((rng() % 3) * 0xFF51AFD7ED558CCDull);
      const u32 misc = 7u | (rng() % 3) << 5;
      u64 h = epoch * 0x9E3779B97F4A7C15ull ^ (vs >> 4) * 0xFF51AFD7ED558CCDull ^ (ps >> 4) * 0xC4CEB9FE1A85EC53ull;
      h ^= layout_hash + misc;
      a.push_back((u32(h ^ (h >> 29)) & 4095u) >> 1);
      b.push_back(Slot(Step(Step(Step(Step(kSeed, epoch), vs), ps), layout_hash + misc), 12) >> 1);
    }
  });
  std::printf(g_failed ? "draw_hash: %d FAILED\n" : "draw_hash: ok\n", g_failed);
  return g_failed != 0;
}
