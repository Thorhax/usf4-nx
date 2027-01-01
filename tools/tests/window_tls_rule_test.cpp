// Port 1300 (PES18-NX, 2026-12-27): sdk/src/core/window_tls_rule.h. The kernel's thread-local region holds the main thread's page
// anywhere in it: wherever that is, the span covers all of the region.
//   clang++ -std=c++20 -I sdk/src/core tools/tests/window_tls_rule_test.cpp -o t && ./t
#include <cstdio>
#include <algorithm>
#include <random>

#include "window_tls_rule.h"

static int failed = 0;
#define CHECK(x) \
  do { if (!(x)) { ++failed; std::printf("FAILED line %d: %s\n", __LINE__, #x); } } while (0)

int main() {
  using rex::gm::TlsSpanToAvoid;
  constexpr uint64_t kGb = 1ull << 30;
  std::mt19937_64 rng(1300);
  // 39 bits: a region of 64 GB anywhere between 128 MB and 512 GB, the main thread's page anywhere in it.
  constexpr uint64_t kStart = 0x8000000, kSize = 0x7FF8000000;
  for (int i = 0; i < 200000; ++i) {
    const uint64_t region = (kStart + rng() % (kSize - 64 * kGb)) & ~0x1FFFFFull;
    const uint64_t tls = region + (rng() % (64 * kGb)) / 0x200 * 0x200;
    const auto s = TlsSpanToAvoid(kStart, kSize, tls);
    if (!(s.lo <= std::max(region, kStart) && s.hi >= std::min(region + 64 * kGb, kStart + kSize))) { CHECK(false); break; }
    if (s.lo < kStart || s.hi > kStart + kSize || (s.lo & 0xFFF) || (s.hi & 0xFFF) || s.hi - s.lo > 129 * kGb) { CHECK(false); break; }
  }
  // 36 bits: the page in the lowest 2 GB; the span must leave the rest of the 64 GB free for a window of 4.5 GB.
  for (int i = 0; i < 200000; ++i) {
    const uint64_t tls = 0x8000000 + (rng() % 0x78000000) / 0x200 * 0x200;
    const auto s = TlsSpanToAvoid(0x8000000, 0xFF8000000, tls);
    if (!(s.lo == 0x8000000 && s.hi >= 0x80000000 && s.hi <= 4 * kGb + 0x1000)) { CHECK(false); break; }
  }
  CHECK(TlsSpanToAvoid(0, 0, 0x1000).hi == 0);
  CHECK(TlsSpanToAvoid(kStart, kSize, 0).hi == 0);
  CHECK(TlsSpanToAvoid(~0ull - 10, 100, 0x1000).hi == 0);
  std::printf(failed ? "%d FAILED\n" : "all checks passed\n", failed);
  return failed != 0;
}
