// Port 1681 (host code round 2, 2026-12-27): what a64_on_pc.py's C++ works on: the registers of an A64 processor, the few operations C++ has no
// word for, and the PC's memory in place of the console's.
#pragma once
#include <bit>
#include <cfenv>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <type_traits>

namespace a64 {

union V {
  uint8_t ub[16];
  uint16_t uh[8];
  uint32_t us[4];
  uint64_t ud[2];
  float fs[4];
  double fd[2];
};
struct S {
  uint64_t x[32];  // [31]: sp
  V v[32];
  bool n, z, c, o;
};
struct Function {
  const char* name;
  uint64_t address;
  void (*run)(S&);
  uint64_t* calls;
};
struct Block {  // a run of instructions without a way in or out
  int function;
  uint64_t address;
  int instructions;
};

[[noreturn]] inline void Trap(const char* what) {
  std::fprintf(stderr, "a64_on_pc: %s\n", what);
  std::exit(3);
}
inline void* At(uint64_t a) { return reinterpret_cast<void*>(a); }

template <class T> inline T Ror(T v, unsigned n) { return n ? T(v >> n) | T(v << (8 * sizeof(T) - n)) : v; }
template <class T> inline T Clz(T v) { return T(std::countl_zero(std::make_unsigned_t<T>(v))); }
template <class T> inline T Rbit(T v) {
  T r = 0;
  for (size_t i = 0; i < 8 * sizeof(T); ++i) r |= T((v >> i) & 1) << (8 * sizeof(T) - 1 - i);
  return r;
}
template <class T> inline T Adds(S& s, T a, T b) {
  const T r = T(a + b);
  constexpr unsigned top = 8 * sizeof(T) - 1;
  s.n = r >> top;
  s.z = r == 0;
  s.c = r < a;
  s.o = ((a ^ r) & (b ^ r)) >> top;
  return r;
}
template <class T> inline T Subs(S& s, T a, T b) {
  const T r = T(a - b);
  constexpr unsigned top = 8 * sizeof(T) - 1;
  s.n = r >> top;
  s.z = r == 0;
  s.c = a >= b;
  s.o = ((a ^ b) & (a ^ r)) >> top;
  return r;
}
template <class T> inline T Ands(S& s, T a, T b) {
  const T r = a & b;
  s.n = r >> (8 * sizeof(T) - 1);
  s.z = r == 0;
  s.c = s.o = false;
  return r;
}
template <class T> inline void FCmp(S& s, T a, T b) {
  const bool unordered = a != a || b != b;
  s.n = a < b;
  s.z = a == b;
  s.c = unordered || a >= b;
  s.o = unordered;
}
inline float Neg(float v) { return std::bit_cast<float>(std::bit_cast<uint32_t>(v) ^ 0x80000000u); }
inline double Neg(double v) { return std::bit_cast<double>(std::bit_cast<uint64_t>(v) ^ (1ull << 63)); }
inline float Abs(float v) { return std::bit_cast<float>(std::bit_cast<uint32_t>(v) & 0x7FFFFFFFu); }
inline double Abs(double v) { return std::bit_cast<double>(std::bit_cast<uint64_t>(v) & ~(1ull << 63)); }
template <class T> inline T MaxNm(T a, T b) {
  if constexpr (std::is_floating_point_v<T>) {
    if (a != a) return b;
    if (b != b) return a;
    if (a == b) return std::signbit(a) ? b : a;
  }
  return a > b ? a : b;
}
template <class T> inline T MinNm(T a, T b) {
  if constexpr (std::is_floating_point_v<T>) {
    if (a != a) return b;
    if (b != b) return a;
    if (a == b) return std::signbit(a) ? a : b;
  }
  return a < b ? a : b;
}
template <class T> inline T Sat(__int128 v) {
  const __int128 lo = std::numeric_limits<T>::min(), hi = std::numeric_limits<T>::max();
  return T(v < lo ? lo : v > hi ? hi : v);
}
template <class T> inline T Shl(T a, int n, bool rounded) {
  constexpr int bits = 8 * sizeof(T);
  if (n >= bits) return 0;
  if (n >= 0) return T(std::make_unsigned_t<T>(a) << n);
  if (-n > bits) return rounded || !std::is_signed_v<T> || a >= 0 ? T(0) : T(-1);
  return T((__int128(a) + (rounded ? __int128(1) << (-n - 1) : 0)) >> -n);
}
template <class T, class F> inline T ToInt(F v, char how) {
  if (v != v) return 0;
  v = how == 'z' ? std::trunc(v) : how == 'm' ? std::floor(v) : how == 'p' ? std::ceil(v) : how == 'a' ? std::round(v) : std::nearbyint(v);
  if (v <= F(std::numeric_limits<T>::min())) return std::numeric_limits<T>::min();
  if (v >= F(std::numeric_limits<T>::max())) return std::numeric_limits<T>::max();
  return T(v);
}

// What the console's C library does there and the PC's does here.
inline uint64_t host_calls = 0, host_bytes = 0;
inline void Host_malloc(S& s) { s.x[0] = reinterpret_cast<uint64_t>(std::malloc(s.x[0])); }
inline void Host_calloc(S& s) { s.x[0] = reinterpret_cast<uint64_t>(std::calloc(s.x[0], s.x[1])); }
inline void Host_realloc(S& s) { s.x[0] = reinterpret_cast<uint64_t>(std::realloc(At(s.x[0]), s.x[1])); }
inline void Host_free(S& s) { std::free(At(s.x[0])); }
inline void Host_memcpy(S& s) { std::memmove(At(s.x[0]), At(s.x[1]), s.x[2]); ++host_calls; host_bytes += s.x[2]; }
inline void Host_memmove(S& s) { Host_memcpy(s); }
inline void Host_memset(S& s) { std::memset(At(s.x[0]), int(s.x[1]), s.x[2]); ++host_calls; host_bytes += s.x[2]; }
inline void Host_abort(S&) { Trap("abort"); }
inline void Host_fprintf(S&) { Trap("fprintf"); }
inline void Host_fwrite(S&) { Trap("fwrite"); }

}  // namespace a64
