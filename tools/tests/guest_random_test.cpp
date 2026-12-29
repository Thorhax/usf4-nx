// Port 522 (lp3-nx, 2026-11-30): rex/kernel/guest_random.h, the generator behind XNetRandom and XeCryptRandom.
//  - A fill writes exactly n bytes (0 to 70, guard bytes either side untouched), and none with a null pointer.
//  - Two GUID-sized fills differ (the constant fill made every GUID the same), and so do two seeds' streams.
//  - The same seed gives the same stream (the state is all there is).
//  - Over 4 MB the bytes are about even (each value's count within 10 % of the mean) and the bits about half set.
//  - A zero seed still gives a working state.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/guest_random_test.cpp -o grt && ./grt (exit 0: all pass)
#include "rex/kernel/guest_random.h"

#include <cstdio>
#include <cstring>
#include <vector>

using rex::kernel::GuestRandomFill;
using rex::kernel::GuestRandomNext;
using rex::kernel::GuestRandomSeed;
using rex::kernel::GuestRandomState;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

}  // namespace

int main() {
  GuestRandomState g;
  GuestRandomSeed(g, 0x123456789ABCDEFull);

  // Exact lengths, guards untouched.
  for (size_t n = 0; n <= 70; ++n) {
    std::vector<uint8_t> buf(n + 32, 0xCC);
    GuestRandomFill(g, buf.data() + 16, n);
    bool guards = true;
    for (size_t i = 0; i < 16; ++i)
      guards = guards && buf[i] == 0xCC && buf[16 + n + i] == 0xCC;
    if (!guards) {
      std::printf("FAIL: a fill of %zu bytes wrote outside them\n", n);
      ++failures;
    }
  }
  GuestRandomFill(g, nullptr, 16);  // must not crash
  Check(true, "a null buffer");

  // GUIDs differ.
  uint8_t a[16], b[16];
  GuestRandomFill(g, a, 16);
  GuestRandomFill(g, b, 16);
  Check(std::memcmp(a, b, 16) != 0, "two 16-byte fills differ");
  uint8_t same[16];
  std::memset(same, a[0], 16);
  Check(std::memcmp(a, same, 16) != 0, "a fill is not one repeated byte");

  // Seeds.
  GuestRandomState s1, s2, s3;
  GuestRandomSeed(s1, 42);
  GuestRandomSeed(s2, 42);
  GuestRandomSeed(s3, 43);
  bool equal = true, differ = false;
  for (int i = 0; i < 64; ++i) {
    const uint64_t x = GuestRandomNext(s1), y = GuestRandomNext(s2), z = GuestRandomNext(s3);
    equal = equal && x == y;
    differ = differ || x != z;
  }
  Check(equal, "the same seed gives the same stream");
  Check(differ, "another seed gives another stream");

  GuestRandomState zero;
  GuestRandomSeed(zero, 0);
  Check((zero.s[0] | zero.s[1] | zero.s[2] | zero.s[3]) != 0, "a zero seed: a non-zero state");
  const uint64_t z1 = GuestRandomNext(zero), z2 = GuestRandomNext(zero);
  Check(z1 != z2, "a zero seed: the stream moves");

  // Distribution.
  const size_t kBytes = 4u << 20;
  std::vector<uint8_t> big(kBytes);
  GuestRandomFill(g, big.data(), big.size());
  size_t counts[256] = {};
  uint64_t bits = 0;
  for (uint8_t v : big) {
    ++counts[v];
    bits += __builtin_popcount(v);
  }
  const double mean = double(kBytes) / 256.0;
  bool even = true;
  for (size_t c : counts)
    even = even && c > mean * 0.9 && c < mean * 1.1;
  Check(even, "the byte values about even");
  const double half = double(bits) / double(kBytes * 8);
  Check(half > 0.49 && half < 0.51, "about half the bits set");

  if (failures)
    return 1;
  std::printf("guest_random: all pass\n");
  return 0;
}
