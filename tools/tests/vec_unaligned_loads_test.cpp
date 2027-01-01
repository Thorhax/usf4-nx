// rex/ppc/vec_unaligned_loads.h against the generated code's two-block forms: every offset in a block, random bytes, and on
// Windows across the physical view's border at 0xE0000000. Build and run (MSYS2 clang, or the Switch compiler for size):
//   clang++ -std=c++23 -O2 -msse4.1 -I sdk/include -I sdk/thirdparty/simde tools/tests/vec_unaligned_loads_test.cpp -o t && ./t
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif
#include <rex/ppc/vec_unaligned_loads.h>

using rex::ppc::VecHost;

static void Left(const uint8_t* base, uint32_t ea, uint8_t* r) {  // lvlx, byte 0 of the guest in r[15]
  for (uint32_t k = 0; k < 16; ++k) r[15 - k] = (ea & 15) + k < 16 ? *VecHost(base, (ea & ~15u) + (ea & 15) + k) : 0;
}
static void Right(const uint8_t* base, uint32_t ea, uint8_t* r) {  // lvrx: the (ea & 15) bytes before ea, at the end
  const uint32_t n = ea & 15;
  for (uint32_t k = 0; k < 16; ++k) r[15 - k] = k >= 16 - n ? *VecHost(base, (ea & ~15u) + k - (16 - n)) : 0;
}

int main() {
  std::mt19937 rnd(1213);
  uint64_t tests = 0, bad = 0;
#if defined(_WIN32)
  uint8_t* base = static_cast<uint8_t*>(VirtualAlloc(nullptr, 0x100010000ull, MEM_RESERVE, PAGE_NOACCESS));
  if (!base) return std::printf("no 4 GB of addresses\n"), 1;
  const uint32_t spots[] = {0x40000000u, 0xDFFFF000u, 0xE0000000u};
  for (uint32_t s : spots)
    if (!VirtualAlloc(const_cast<uint8_t*>(VecHost(base, s)), 0x1000, MEM_COMMIT, PAGE_READWRITE)) return 1;
#else
  static uint8_t mem[0x1000];
  uint8_t* base = mem;
  const uint32_t spots[] = {0};
#endif
  for (int round = 0; round < 2000; ++round) {
    for (uint32_t s : spots) {
      uint8_t* p = const_cast<uint8_t*>(VecHost(base, s));
      for (int k = 0; k < 0x1000; k += 4) *reinterpret_cast<uint32_t*>(p + k) = rnd();
    }
    for (uint32_t s : spots) {
      for (uint32_t d = 0; d < 64; ++d) {
        for (uint32_t ea : {s + d + 16, s + 0xFB0u + d}) {
          const uint32_t end = (ea + 16) & ~15u;
          const bool next = end == s + 0x1000u && (ea & 15);
          if (next && s != 0xDFFFF000u) continue;  // the block after the page is not there
          if (ea + 16 > s + 0x1000u && s != 0xDFFFF000u) continue;
          uint8_t a[16], b[16], want[16], got[16];
          Left(base, ea, a);
          if (ea & 15) Right(base, ea + 16, b); else std::memset(b, 0, 16);
          for (int k = 0; k < 16; ++k) want[15 - k] = a[k] | b[k];
          simde_mm_storeu_si128(reinterpret_cast<simde__m128i*>(got), rex::ppc::LoadBlockUnaligned(base, ea));
          bad += std::memcmp(got, want, 16) != 0;
          simde_mm_storeu_si128(reinterpret_cast<simde__m128i*>(got), rex::ppc::LoadWordSplat(base, ea));
          for (int k = 0; k < 4; ++k) bad += std::memcmp(got + 4 * k, a + 12, 4) != 0;
          ++tests;
        }
      }
    }
  }
  std::printf("%llu addresses, %llu differences\n%s\n", (unsigned long long)tests, (unsigned long long)bad, bad ? "FAIL" : "PASS");
  return bad != 0;
}
