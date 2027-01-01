// Port 1493: rex/math.h's lzcnt, tzcnt and bit_scan_forward in place give what the functions of math_gcc.cpp gave.
//   clang++ -std=c++20 -O2 -DBIT_SCAN_TEST_INLINE -Isdk/include -o bit_scan_test tools/tests/bit_scan_test.cpp && ./bit_scan_test
// (Windows' own build takes math_msvc.cpp: BIT_SCAN_TEST_INLINE makes the header choose the other branch.)
#include <rex/platform.h>
#if defined(BIT_SCAN_TEST_INLINE)
#undef REX_PLATFORM_WIN32
#define REX_PLATFORM_WIN32 0
#endif
#include <rex/math.h>

#include <cstdio>
#include <random>

namespace old {  // math_gcc.cpp as it was (ffs as the builtin it is)
uint8_t lzcnt(uint8_t v) { return v == 0 ? 8 : static_cast<uint8_t>(__builtin_clz(v) - 24); }
uint8_t lzcnt(uint16_t v) { return v == 0 ? 16 : static_cast<uint8_t>(__builtin_clz(v) - 16); }
uint8_t lzcnt(uint32_t v) { return v == 0 ? 32 : static_cast<uint8_t>(__builtin_clz(v)); }
uint8_t lzcnt(uint64_t v) { return v == 0 ? 64 : static_cast<uint8_t>(__builtin_clzll(v)); }
uint8_t tzcnt(uint8_t v) { return v == 0 ? 8 : static_cast<uint8_t>(__builtin_ctz(v)); }
uint8_t tzcnt(uint16_t v) { return v == 0 ? 16 : static_cast<uint8_t>(__builtin_ctz(v)); }
uint8_t tzcnt(uint32_t v) { return v == 0 ? 32 : static_cast<uint8_t>(__builtin_ctz(v)); }
uint8_t tzcnt(uint64_t v) { return v == 0 ? 64 : static_cast<uint8_t>(__builtin_ctzll(v)); }
bool bit_scan_forward(uint32_t v, uint32_t* out) { int i = __builtin_ffs(int(v)); *out = i - 1; return i != 0; }
bool bit_scan_forward(uint64_t v, uint32_t* out) { int i = __builtin_ffsll((long long)(v)); *out = i - 1; return i != 0; }
}  // namespace old

unsigned long long g_checks = 0, g_bad = 0;
template <typename T>
void One(T v) {
  uint32_t a = 77, b = 77;
  bool same = rex::lzcnt(v) == old::lzcnt(v) && rex::tzcnt(v) == old::tzcnt(v);
  if constexpr (sizeof(T) >= 4) same = same && rex::bit_scan_forward(v, &a) == old::bit_scan_forward(v, &b) && a == b;
  ++g_checks;
  if (!same && ++g_bad < 5) std::printf("different: %llu of %d bytes\n", (unsigned long long)v, int(sizeof(T)));
}

int main() {
  for (uint32_t v = 0; v < 65536; ++v) {
    One(uint16_t(v));
    if (v < 256) One(uint8_t(v));
    One(v);
    One(v << 16);
    One(uint64_t(v) << 48);
    One(uint64_t(v) << 24);
  }
  std::mt19937_64 random(1493);
  for (int i = 0; i < 4000000; ++i) {
    const uint64_t v = random() >> (random() % 64) << (random() % 64);
    One(v);
    One(uint32_t(v >> 16));
  }
  std::printf("bit_scan_test: %llu values, %llu different: %s\n", g_checks, g_bad, g_bad ? "FAILED" : "ok");
  return g_bad != 0;
}
