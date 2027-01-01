// Port 1151 (2026-12-26): build_ppc_tests.py --host --neon: the AArch64 branches of the instruction helpers
// (sdk/include/rex/ppc) and of the macros the generated header holds, compiled for this PC through simde's model of the
// NEON instructions, so that the forms the Switch runs are checked without a console. Included before everything else.
//
// What is not the Switch's here: the helpers written as inline assembly (rex/ppc/diet_ops.h's conversions and
// divisions, interlocked.h, the DC ZVA of vec_batch1.h) keep their PC form; the float rules are x86's (a new NaN is
// negative there and positive on Arm; fmax / fmin through simde). simde's vcvtq_u32_f32 and vcvtq_s32_f32 go through
// x86's conversions, which do not saturate: replaced below with the instruction's definition, as are fmla, fmax and fmin.
#pragma once

// 1. Everything of the host's own, while this is still an x86 build: the standard library, the SDK headers the
//    generated header needs, the helpers with inline assembly.
#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <cassert>
#include <charconv>
#include <chrono>
#include <climits>
#include <cmath>
#include <concepts>
#include <condition_variable>
#include <csetjmp>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <exception>
#include <filesystem>
#include <format>
#include <functional>
#include <limits>
#include <list>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <queue>
#include <random>
#include <set>
#include <shared_mutex>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <tuple>
#include <type_traits>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <variant>
#include <vector>

#include <rex/platform.h>  // (with the compiler's intrin.h: before simde takes the names of the CRC intrinsics)
#include <simde/x86/avx.h>
#include <simde/x86/avx2.h>
#include <simde/x86/sse4.1.h>
#define SIMDE_ARM_NEON_A32V7_ENABLE_NATIVE_ALIASES
#define SIMDE_ARM_NEON_A32V8_ENABLE_NATIVE_ALIASES
#define SIMDE_ARM_NEON_A64V8_ENABLE_NATIVE_ALIASES
#include <simde/arm/neon.h>

#include <rex/chrono/clock.h>
#include <rex/logging.h>
#include <rex/perf/counter.h>
#include <rex/platform/fpscr.h>
#include <rex/ppc/diet_ops.h>
#include <rex/ppc/interlocked.h>
#include <rex/sys_counters.h>
#include <rex/thread/mutex.h>
#include <rex/types.h>

// 2. simde's crossings between its x86 and NEON types, which it has in an Arm build only.
#define REX_TEST_CROSS(NAME, X86, NEON, SUFFIX)                                                       \
  inline X86 NAME##_from_neon_##SUFFIX(NEON v) { X86 r; std::memcpy(&r, &v, 16); return r; }          \
  inline NEON NAME##_to_neon_##SUFFIX(X86 v) { NEON r; std::memcpy(&r, &v, 16); return r; }
REX_TEST_CROSS(simde__m128, simde__m128, simde_float32x4_t, f32)
REX_TEST_CROSS(simde__m128i, simde__m128i, simde_int8x16_t, i8)
REX_TEST_CROSS(simde__m128i, simde__m128i, simde_int16x8_t, i16)
REX_TEST_CROSS(simde__m128i, simde__m128i, simde_int32x4_t, i32)
REX_TEST_CROSS(simde__m128i, simde__m128i, simde_int64x2_t, i64)
REX_TEST_CROSS(simde__m128i, simde__m128i, simde_uint8x16_t, u8)
REX_TEST_CROSS(simde__m128i, simde__m128i, simde_uint16x8_t, u16)
REX_TEST_CROSS(simde__m128i, simde__m128i, simde_uint32x4_t, u32)
REX_TEST_CROSS(simde__m128i, simde__m128i, simde_uint64x2_t, u64)
#undef REX_TEST_CROSS

// 3. The instructions whose simde form on x86 is not the Arm one for every input, by their definitions.
namespace rex_test_neon {
template <class Out, class In, class F>
inline Out Lanes(In v, F f) {
  float x[4];
  std::memcpy(x, &v, 16);
  decltype(f(0.f)) y[4] = {f(x[0]), f(x[1]), f(x[2]), f(x[3])};
  Out r;
  std::memcpy(&r, y, 16);
  return r;
}
inline simde_int32x4_t Fcvtzs(simde_float32x4_t v) {
  return Lanes<simde_int32x4_t>(v, [](float x) -> int32_t {
    return x != x ? 0 : x >= 2147483648.f ? INT32_MAX : x <= -2147483648.f ? INT32_MIN : int32_t(x);
  });
}
inline simde_uint32x4_t Fcvtzu(simde_float32x4_t v) {
  return Lanes<simde_uint32x4_t>(v, [](float x) -> uint32_t {
    return x != x || x <= 0.f ? 0u : x >= 4294967296.f ? UINT32_MAX : uint32_t(x);
  });
}
// FMLA: one rounding (simde's is a multiply and an add without a fused instruction in the x86 build), the operands and the
// result flushed when the flush mode is on (x86's DAZ and FTZ bits, rex/platform/fpscr.h).
inline float Fused(float acc, float a, float b, bool flush) {
  auto f = [flush](float x) { return flush && std::fpclassify(x) == FP_SUBNORMAL ? std::copysign(0.f, x) : x; };
  return f(std::fmaf(f(a), f(b), f(acc)));
}
inline simde_float32x4_t Fmla(simde_float32x4_t acc, simde_float32x4_t a, simde_float32x4_t b, bool minus) {
  float c[4], x[4], y[4];
  std::memcpy(c, &acc, 16);
  std::memcpy(x, &a, 16);
  std::memcpy(y, &b, 16);
  const unsigned saved = _mm_getcsr();
  _mm_setcsr(saved & ~0x8040u);  // the library's fused multiply-add, and the class test, with denormals as they are
  for (int i = 0; i < 4; ++i) c[i] = Fused(c[i], minus ? -x[i] : x[i], y[i], (saved & 0x8000u) != 0);
  _mm_setcsr(saved);
  std::memcpy(&acc, c, 16);
  return acc;
}
inline float MaxMin(float a, float b, bool max) {  // FMAX / FMIN: the first NaN quieted, -0 below +0
  const uint32_t ia = std::bit_cast<uint32_t>(a), ib = std::bit_cast<uint32_t>(b);
  auto snan = [](uint32_t w) { return (w & 0x7FFFFFFFu) > 0x7F800000u && !(w & 0x00400000u); };
  if (snan(ia)) return std::bit_cast<float>(ia | 0x00400000u);
  if (snan(ib)) return std::bit_cast<float>(ib | 0x00400000u);
  if (a != a) return a;
  if (b != b) return b;
  if (a == b) return std::bit_cast<float>(max ? ia & ib : ia | ib);  // differ in the sign of a zero only
  return (a > b) == max ? a : b;
}
inline simde_float32x4_t MaxMin(simde_float32x4_t a, simde_float32x4_t b, bool max) {
  float x[4], y[4];
  std::memcpy(x, &a, 16);
  std::memcpy(y, &b, 16);
  for (int i = 0; i < 4; ++i) x[i] = MaxMin(x[i], y[i], max);
  std::memcpy(&a, x, 16);
  return a;
}
}  // namespace rex_test_neon
#undef vcvtq_s32_f32
#undef vcvtq_u32_f32
#undef vfmaq_f32
#undef vfmsq_f32
#undef vmaxq_f32
#undef vminq_f32
#define vcvtq_s32_f32(a) rex_test_neon::Fcvtzs(a)
#define vcvtq_u32_f32(a) rex_test_neon::Fcvtzu(a)
#define vfmaq_f32(acc, a, b) rex_test_neon::Fmla((acc), (a), (b), false)
#define vfmsq_f32(acc, a, b) rex_test_neon::Fmla((acc), (a), (b), true)
#define vmaxq_f32(a, b) rex_test_neon::MaxMin((a), (b), true)
#define vminq_f32(a, b) rex_test_neon::MaxMin((a), (b), false)

// 4. From here on the headers see AArch64. Their assembly: the empty statements that only hold a value in place go
//    away; the forms that need an instruction are asked for their other form.
#define __asm__(...) ((void)0)
#define REX_FLOAT_BE_LANE_FORM 1
#define REX_DCBZ_MEMSET 1
#define __aarch64__ 1
