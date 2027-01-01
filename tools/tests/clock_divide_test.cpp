// Port 1695 (2026-12-27): rex/chrono/reciprocal.h against the plain divisions it stands for.
//   clang++ -O2 -std=c++20 -I sdk/include tools/tests/clock_divide_test.cpp -o clock_divide_test && ./clock_divide_test
#include <rex/chrono/reciprocal.h>

#include <cstdio>
#include <random>

int main() {
  using namespace rex::chrono;
  std::mt19937_64 rng(1695);
  int bad = 0;
  uint64_t checks = 0;
  const auto one = [&](uint64_t den, uint64_t x) {
    ++checks;
    if (DivideBy(den, ReciprocalOf(den), x) != x / den && bad++ < 10) std::printf("FAIL: %llu / %llu\n", (unsigned long long)x, (unsigned long long)den);
  };
  const auto time = [&](const SystemTimeRatio& r, uint64_t frequency, uint64_t ticks) {
    ++checks;
    uint64_t n = 10000000, d = frequency;
    rex::reduce_fraction(n, d);
    const uint64_t offset = ticks * n / d;
    if ((r.Offset(ticks) != offset || r.Millis(ticks) != offset / 10000) && bad++ < 10)
      std::printf("FAIL: %llu ticks of %llu a second\n", (unsigned long long)ticks, (unsigned long long)frequency);
  };
  for (int i = 0; i < 2000000; ++i) {
    const uint64_t den = (rng() >> (rng() % 64)) | 1, x = rng() >> (rng() % 64);
    one(den, x), one(den + 1 ? den + 1 : 2, x), one(den, den * (x % 1000)), one(den, den * (x % 1000) - 1);
  }
  for (const uint64_t frequency : {50000000ull, 19200000ull, 49875000ull, 10000000ull, 1ull, 3ull, 1000000007ull, 0x7FFFFFFFFFFFFFE7ull}) {
    const SystemTimeRatio r(frequency);
    for (int i = 0; i < 300000; ++i) time(r, frequency, rng() >> (rng() % 64));
    for (uint64_t ms = 0; ms < 3000; ++ms)  // around each new millisecond
      for (int k = -2; k <= 2; ++k) time(r, frequency, frequency / 1000 * ms + uint64_t(k));
  }
  std::printf("clock_divide_test: %llu divisions, %s\n", (unsigned long long)checks, bad ? "FAIL" : "PASS");
  return bad ? 1 : 0;
}
