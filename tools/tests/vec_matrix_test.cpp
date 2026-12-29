// rex/ppc/vec_matrix.h and the dot-product merges of vec_batch2.h against the dot products they replace, bit for bit: random
// floats, then denormals, infinities, zeros of both signs and NaNs of both kinds with their own payloads.
//   clang++ -std=c++20 -O2 -static -march=x86-64-v2 -ffp-contract=off -I sdk/include -I sdk/thirdparty/simde tools/tests/vec_matrix_test.cpp -o t && ./t
//   aarch64-none-elf-g++ -O2 -mcpu=cortex-a57 -ffp-contract=off ... (the Switch's own form, in an emulator)
#include <cstdint>
#include <cstdio>
#include <cstring>

#include <rex/ppc/vec_batch2.h>
#include <rex/ppc/vec_matrix.h>

using V = simde__m128;
using I = simde__m128i;

static uint64_t g_seed = 0x9E3779B97F4A7C15ull;
static uint32_t Rand() {
  g_seed ^= g_seed << 13, g_seed ^= g_seed >> 7, g_seed ^= g_seed << 17;
  return uint32_t(g_seed >> 16);
}
static uint32_t Word(int kind) {
  const uint32_t r = Rand();
  if (kind == 0) return (r & 0x807FFFFFu) | ((100u + (Rand() % 56u)) << 23);  // ordinary
  switch (Rand() % (kind == 1 ? 6 : 9)) {
    case 0: return r & 0x80000000u;                    // a zero
    case 1: return (r & 0x80000000u) | 0x3F800000u;    // a one
    case 2: return r & 0x807FFFFFu;                    // a denormal
    case 3: return (r & 0x80000000u) | 0x7F800000u;    // an infinity
    case 4: return (r & 0x807FFFFFu) | 0x7F000000u;    // close to the largest
    case 5: return (r & 0x807FFFFFu) | 0x00800000u;    // close to the smallest
    case 6: return r | 0x7FC00000u;                    // a quiet NaN
    case 7: return (r & 0x803FFFFFu) | 0x7F800001u;    // a signalling NaN
    default: return (r & 0x807FFFFFu) | ((100u + (Rand() % 56u)) << 23);
  }
}
static V Load(int kind) {
  alignas(16) uint32_t w[4] = {Word(kind), Word(kind), Word(kind), Word(kind)};
  return simde_mm_load_ps(reinterpret_cast<const float*>(w));
}
static V Dot(V a, V b) {  // rex_dp_ps_(a, b, 0xFF) on AArch64; DPPS on x86
#if defined(__aarch64__)
  float32x4_t p = vmulq_f32(simde__m128_to_neon_f32(a), simde__m128_to_neon_f32(b));
  p = vpaddq_f32(p, p);
  return simde__m128_from_neon_f32(vpaddq_f32(p, p));
#else
  return simde_mm_dp_ps(a, b, 0xFF);
#endif
}
static V Hi(V a, V b) { return simde_mm_castsi128_ps(simde_mm_unpackhi_epi32(simde_mm_castps_si128(a), simde_mm_castps_si128(b))); }
static V Lo(V a, V b) { return simde_mm_castsi128_ps(simde_mm_unpacklo_epi32(simde_mm_castps_si128(a), simde_mm_castps_si128(b))); }
static bool Nan(uint32_t w) { return (w & 0x7FFFFFFFu) > 0x7F800000u; }

static int g_bad = 0;
static long g_nan = 0;
static void Same(const char* what, V x, V y, bool nans) {
  uint32_t a[4], b[4];
  std::memcpy(a, &x, 16), std::memcpy(b, &y, 16);
  for (int i = 0; i < 4; ++i) {
    if (a[i] == b[i]) continue;
    if (nans && Nan(a[i]) && Nan(b[i])) {  // x86's DPPS and its separate adds may pick another payload: counted, not a fault
      ++g_nan;
      continue;
    }
    if (g_bad++ < 10) std::printf("%s lane %d: %08X, not %08X\n", what, i, b[i], a[i]);
  }
}

int main() {
#if defined(__aarch64__)
  const bool nans = false;
#else
  const bool nans = true;
#endif
  for (long n = 0; n < 3000000; ++n) {
    const int kind = n % 3;
    const V a[4] = {Load(kind), Load(kind), Load(kind), Load(kind)}, b = Load(kind);
    // The XDK's transposition of a (vmrghw / vmrglw), then one row of the product.
    const V x8 = Hi(a[2], a[0]), x6 = Lo(a[2], a[0]), x7 = Hi(a[3], a[1]), x5 = Lo(a[3], a[1]);
    const V c10 = Hi(x7, x8), c9 = Hi(x5, x6), c8 = Lo(x7, x8), c7 = Lo(x5, x6);
    const V ref = Hi(Hi(Dot(b, c7), Dot(b, c8)), Hi(Dot(b, c9), Dot(b, c10)));
    Same("row", ref, rex::ppc::VecMatRow(b, a[3], a[2], a[1], a[0]), nans);
    using rex::ppc::DpProd;
    Same("quad", ref, rex::ppc::DpQuad(DpProd<0xFF>(b, c7), DpProd<0xFF>(b, c9), DpProd<0xFF>(b, c8), DpProd<0xFF>(b, c10)), nans);
    Same("pair", Hi(Dot(b, c7), Dot(b, c8)), rex::ppc::DpPair(DpProd<0xFF>(b, c7), DpProd<0xFF>(b, c8)), nans);
    Same("sum", Dot(b, c7), rex::ppc::DpSum(DpProd<0xFF>(b, c7)), nans);
  }
  std::printf("vec_matrix_test: %s (%d differences, %ld NaN payloads of the host's own)\n", g_bad ? "FAIL" : "PASS", g_bad, g_nan);
  return g_bad != 0;
}
