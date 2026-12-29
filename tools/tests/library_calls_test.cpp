// Port 1489 (2026-12-27): sdk/src/core/library_calls_rule.h, the clock's nanoseconds by one multiplication, against ticks * 625 / 12: every count of the
// first two seconds, random ones up to 2^54 and those beside each power of two. And beside libnx's own way (seconds and a rest, rounded down to
// 52 ns): never more than 52 ns apart, never behind.
//
//   clang++ -std=c++20 -O2 -Isdk/src/core tools/tests/library_calls_test.cpp -o library_calls_test && ./library_calls_test
#include "library_calls_rule.h"

#include <cstdio>
#include <random>

using rex::library::NsOfTicks;

static uint64_t Exact(uint64_t t) { return uint64_t(static_cast<unsigned __int128>(t) * 625 / 12); }
static uint64_t Libnx(uint64_t t) {  // __syscall_clock_gettime
  const uint64_t seconds = t / 19200000, rest = t - seconds * 19200000;
  return seconds * 1000000000 + rest * 10000 / 192 / 52 * 52;
}

int main() {
  static_assert(NsOfTicks(19200000) == 1000000000 && NsOfTicks(0) == 0 && NsOfTicks(12) == 625);
  uint64_t wrong = 0, far = 0;
  const auto look = [&](uint64_t t) {
    const uint64_t ns = NsOfTicks(t);
    wrong += ns != Exact(t);
    const uint64_t libnx = Libnx(t);
    far += ns < libnx || ns - libnx > 52;
  };
  for (uint64_t t = 0; t < 38400000; ++t) look(t);
  std::mt19937_64 rng(1489);
  for (int i = 0; i < 20000000; ++i) look(rng() >> (10 + i % 40));
  for (int bit = 0; bit <= 54; ++bit)
    for (int64_t d = -2000; d <= 2000; ++d)
      if (int64_t t = (int64_t(1) << bit) + d; t >= 0) look(uint64_t(t));
  std::printf("library_calls_test: %s (%llu wrong, %llu too far from libnx's)\n", wrong || far ? "FAIL" : "PASS", (unsigned long long)wrong,
              (unsigned long long)far);
  return wrong || far;
}
