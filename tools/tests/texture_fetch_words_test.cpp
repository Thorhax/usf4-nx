// Port 1403 (host code round, 2026-12-27): ChangedFetchWords (app/src/renut_engine/gpu/d3d/texture_fetch_words.h) against
// SetTexture's own way of making the six fetch constant words one by one (d3d_native_state.cpp): every bit of every word, on
// random headers and devices, and on devices that hold the header's words already.
// Build: clang++ -std=c++20 -O2 -I app/src tools/tests/texture_fetch_words_test.cpp && ./a.out (exit 0: all pass)
#include "renut_engine/gpu/d3d/texture_fetch_words.h"

#include <cstdio>
#include <random>

using namespace renut::gpu::native;

namespace {
uint32_t Get(const uint8_t *p) { uint32_t v; std::memcpy(&v, p, 4); return __builtin_bswap32(v); }
void Put(uint8_t *p, uint32_t v) { v = __builtin_bswap32(v); std::memcpy(p, &v, 4); }
constexpr uint32_t Extract(uint32_t w, uint32_t s, uint32_t n) { return (w >> s) & ((1u << n) - 1); }
constexpr uint32_t Insert(uint32_t w, uint32_t v, uint32_t s, uint32_t n) {
  const uint32_t mask = ((1u << n) - 1) << s;
  return (w & ~mask) | ((v << s) & mask);
}
constexpr uint32_t GpuAddress(uint32_t a) { return (a & 0x1FFFFFFFu) + (((a >> 20) + 0x200u) & 0x1000u); }

void OneByOne(const uint8_t *header, uint8_t *fetch, uint32_t max_byte, uint32_t min_byte) {  // the old text
  const uint32_t t0 = Get(header + 28), t1 = Get(header + 32), t2 = Get(header + 36), t3 = Get(header + 40),
                 t4 = Get(header + 44), t5 = Get(header + 48);
  const uint32_t f0 = Get(fetch), f1 = Get(fetch + 4), f3 = Get(fetch + 12), f4 = Get(fetch + 16), f5 = Get(fetch + 20);
  const uint32_t mip_base = (t5 & 0x1FFFFE00u) + (((t5 >> 20) + 0x200u) & 0x1000u);
  Put(fetch + 8, t2);
  uint32_t dword4 = (t4 & 0x3FC) | (f4 & 0xFFFFFC03u);
  Put(fetch, (t0 & ~0x3FFC00u) | (f0 & 0x3FFC00u));
  Put(fetch + 4, (GpuAddress(t1) & ~0x800u) | (f1 & 0x800u));
  Put(fetch + 12, (t3 & ~0x7FF80000u) | (f3 & 0x7FF80000u));
  Put(fetch + 20, (mip_base & ~0x1FFu) | (f5 & 0x1FFu));
  uint32_t max_level = max_byte;
  if (Extract(t4, 2, 4) > max_level) max_level = Extract(t4, 2, 4);
  dword4 = Insert(dword4, max_level, 2, 4);
  uint32_t min_level = min_byte;
  if (Extract(t4, 6, 4) < min_level) min_level = Extract(t4, 6, 4);
  dword4 = Insert(dword4, min_level, 6, 4);
  Put(fetch + 16, dword4);
}
}  // namespace

int main() {
  std::mt19937 rng(1403);
  int fail = 0;
  for (int i = 0; i < 2000000 && fail < 5; ++i) {
    uint8_t header[52], fetch[24], was[24], want[24];
    for (uint8_t &b : header) b = uint8_t(rng());
    for (uint8_t &b : fetch) b = uint8_t(rng());
    const uint32_t max_byte = i & 1 ? rng() & 255 : rng() & 15, min_byte = i & 2 ? rng() & 255 : rng() & 15;
    if (i & 4) OneByOne(header, fetch, max_byte, min_byte);   // the same texture again
    if ((i & 12) == 12) fetch[rng() % 24] ^= uint8_t(1u << (rng() & 7));  // but for one bit
    std::memcpy(was, fetch, 24);
    std::memcpy(want, fetch, 24);
    OneByOne(header, want, max_byte, min_byte);
    const TextureFetchChange change = ChangedFetchWords(header, fetch, max_byte, min_byte);
    for (int k = 0; k < 3; ++k) {
      uint64_t v;
      std::memcpy(&v, fetch + 8 * k, 8);
      v ^= change.pair[k];
      std::memcpy(fetch + 8 * k, &v, 8);
      if ((change.pair[k] == 0) != (std::memcmp(was + 8 * k, want + 8 * k, 8) == 0)) ++fail;
    }
    if (std::memcmp(fetch, want, 24)) ++fail;
  }
  std::printf(fail ? "texture_fetch_words_test: FAIL\n" : "texture_fetch_words_test: all pass\n");
  return fail ? 1 : 0;
}
