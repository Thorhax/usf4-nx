// Port 1834 (app/src/cpu/hot/guard_scratch.h): of two pictures of the memory a call wrote, the first byte that differs and that a caller may read.
// Random ranges around a stack pointer against the plain rule; without a pointer it is memcmp's place; a result above the pointer is never missed.
//   clang++ -std=c++20 -I app/src tools/tests/guard_scratch_test.cpp -o t.exe && ./t.exe
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

#include "cpu/hot/guard_scratch.h"

int main() {
  using banjo::hot::FirstDifference;
  using banjo::hot::kFreeStack;
  std::mt19937 rng(1834);
  int bad = 0, free_only = 0, found = 0;
  for (int i = 0; i < 400000; ++i) {
    const uint32_t len = 1 + rng() % 64, sp = rng() % 50 == 0 ? 0 : 0x70100000u + (rng() % 4096) * 16;
    const uint32_t at = sp ? sp - (rng() % 8 ? rng() % 96 : kFreeStack - 40 + rng() % 80) + rng() % 48 : 0xB0000000u;
    std::vector<uint8_t> a(len), b;
    for (auto& x : a) x = uint8_t(rng());
    b = a;
    for (uint32_t n = rng() % 4; n; --n) b[rng() % len] ^= uint8_t(1 + rng() % 255);
    uint32_t want = len;
    size_t want_free = 0, got_free = 0;
    for (uint32_t k = 0; k < len; ++k) {
      if (a[k] == b[k]) continue;
      const uint32_t va = at + k;
      if (sp != 0 && va < sp && va >= sp - kFreeStack) {
        ++want_free;
        continue;
      }
      want = k;
      break;
    }
    const uint32_t got = FirstDifference(a.data(), b.data(), at, len, sp, got_free);
    bad += got != want || got_free != want_free;
    free_only += want == len && want_free;
    found += want != len;
  }
  // The plain cases: at the pointer and above it a byte counts, the one under it does not, and with no pointer every byte does.
  uint8_t x[16] = {}, y[16] = {};
  y[8] = 1;
  size_t n = 0;
  bad += FirstDifference(x, y, 0x1000, 16, 0x1008, n) != 8 || n != 0;
  bad += FirstDifference(x, y, 0x1000, 16, 0x1009, n) != 16 || n != 1;
  n = 0;
  bad += FirstDifference(x, y, 0x1000, 16, 0, n) != 8 || n != 0;
  std::printf("guard_scratch_test: %d wrong (%d with free bytes alone, %d with a difference)\n", bad, free_only, found);
  return bad != 0 || free_only < 1000 || found < 1000;
}
