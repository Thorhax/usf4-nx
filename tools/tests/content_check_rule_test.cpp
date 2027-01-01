// Port 1430: which fetch constant a texture's content check takes, and the bytes its sampled hash reads
// (renut_engine/gpu/render/content_check_rule.h), against the forms they replace.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/content_check_rule_test.cpp -o t && ./t
#include "renut_engine/gpu/render/content_check_rule.h"

#include <algorithm>
#include <cstdio>
#include <random>

using namespace renut::gpu;

static constexpr uint32_t kDescMask[6] = {0xFFC003FFu, 0xFFFFFFFFu, 0xFFFFFFFFu, 0x0007FFFFu, 0x000003FCu, 0xFFFFFE00u};

// RefreshBindingLocked as it was: 0 the header's, 1 the device's, 2 none.
static int Old(const uint32_t h[6], const uint32_t d[6], bool swizzle) {
  uint32_t fetch[6];
  std::memcpy(fetch, h, 24);
  int from = 0;
  if ((fetch[0] & 3) != 2 || (fetch[1] >> 12) != (d[1] >> 12)) {
    std::memcpy(fetch, d, 24);
    from = 1;
  }
  if ((fetch[0] & 3) != 2)
    return 2;
  if ((d[0] & 3) == 2 && std::memcmp(fetch, d, 24) != 0) {
    uint32_t a[6], b[6];
    for (int i = 0; i < 6; ++i) {
      a[i] = fetch[i] & kDescMask[i];
      b[i] = d[i] & kDescMask[i];
    }
    if (!(a[1] == b[1] && a[2] == b[2] && (a[5] & 0x600u) == (b[5] & 0x600u))) {
      from = 1;
    } else {
      uint32_t differ = 0;
      for (int i = 0; i < 6; ++i)
        differ |= a[i] != b[i] ? 1u << i : 0u;
      if ((differ & 0x29u) && swizzle)
        from = 1;
    }
  }
  return from;
}
static int New(const uint32_t h[6], const uint32_t d[6], bool swizzle) {
  switch (PickCheckFetch(FetchPairs::Of(h), FetchPairs::Of(d))) {
  case CheckFetch::kHeader: return 0;
  case CheckFetch::kDevice: return 1;
  case CheckFetch::kDeviceWithSwizzleKey: return swizzle ? 1 : 0;
  case CheckFetch::kNone: return 2;
  }
  return -1;
}

// d3d.h CpuToGpuAddress, and TextureFetch::FromHeader's word as it was and is.
static uint32_t CpuToGpu(uint32_t a) { return (a & 0x1FFFFFFFu) + (((a >> 20) + 0x200u) & 0x1000u); }
static uint32_t OldWord(uint32_t w) { return (w >> 12) ? (w & 0xFFFu) | (CpuToGpu(w & ~0xFFFu) & ~0xFFFu) : w; }

static uint32_t OldBytes(uint32_t size) {
  uint64_t bytes = 0;
  if (size) {
    const uint32_t n = std::min<uint32_t>(size, kSampleEndBytes);
    bytes += 2 * n + (size > 2 * n + kSampleProbeBytes ? kSampleProbes * kSampleProbeBytes : 0);
  }
  return uint32_t(bytes);
}

int main() {
  int bad = 0;
  std::mt19937 rng(1430);
  uint64_t seen[3] = {};
  for (int n = 0; n < 4000000; ++n) {
    uint32_t h[6], d[6];
    for (int i = 0; i < 6; ++i)
      d[i] = rng();
    d[0] = (d[0] & ~3u) | ((rng() & 7) ? 2u : rng() & 3u);
    std::memcpy(h, d, 24);
    for (uint32_t flips = rng() % 4; flips; --flips)
      h[rng() % 6] ^= 1u << (rng() % 32);
    if ((rng() & 15) == 0)
      h[0] = (h[0] & ~3u) | (rng() & 3u);
    // The new form may name the device's where the old one kept words that are the same: compare the words taken.
    for (bool swizzle : {false, true}) {
      const int a = Old(h, d, swizzle), b = New(h, d, swizzle);
      if (n & 1)
        ++seen[a];
      const uint32_t *wa = a == 1 ? d : h, *wb = b == 1 ? d : h;
      bad += (a == 2) != (b == 2) || (a != 2 && std::memcmp(wa, wb, 24) != 0);
    }
  }
  for (uint64_t w = 0; w < 0x100000000ull; w += 0x3FD)
    bad += OldWord(uint32_t(w)) != CpuToGpu(uint32_t(w));
  for (uint32_t low : {0u, 1u, 0xFFFu, 0xABCu})
    for (uint32_t page = 0; page < 0x100000u; ++page)
      bad += OldWord((page << 12) | low) != CpuToGpu((page << 12) | low);
  // A header's 24 bytes as pairs against word by word.
  for (int n = 0; n < 200000; ++n) {
    unsigned char g[24];
    for (unsigned char &c : g)
      c = (unsigned char)rng();
    uint32_t want[6], got[6];
    for (int i = 0; i < 6; ++i)
      want[i] = uint32_t(g[4 * i]) << 24 | uint32_t(g[4 * i + 1]) << 16 | uint32_t(g[4 * i + 2]) << 8 | g[4 * i + 3];
    want[1] = OldWord(want[1]);
    want[5] = OldWord(want[5]);
    PairsFromHeader(g, CpuToGpu).Store(got);
    bad += std::memcmp(want, got, 24) != 0;
  }
  for (uint32_t size = 0; size < 4096; ++size)
    bad += OldBytes(size) != SampleReadBytes(size);
  bad += OldBytes(0xFFFFFFFFu) != SampleReadBytes(0xFFFFFFFFu);
  std::printf("content_check_rule_test: %s (header %llu, device %llu, none %llu)\n", bad ? "FAILED" : "ok",
              (unsigned long long)seen[0], (unsigned long long)seen[1], (unsigned long long)seen[2]);
  return bad != 0;
}
