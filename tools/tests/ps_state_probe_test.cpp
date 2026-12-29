// Port 1317 (PES18-NX, 2026-12-27): app/src/renut_engine/gpu/render/ps_state_probe.h.
//   clang++ -std=c++20 -I app/src/renut_engine/gpu/render tools/tests/ps_state_probe_test.cpp -o t && ./t
#include <cstdio>

#include "ps_state_probe.h"

using renut::gpu::PsStateProbeBits;
constexpr uint64_t A = 0xD4E4AE8D74DCAB8Cull, B = 0x00000000000000FFull;
static_assert(PsStateProbeBits("", A) == -1);
static_assert(PsStateProbeBits("D4E4AE8D74DCAB8C:2", A) == 2 && PsStateProbeBits("D4E4AE8D74DCAB8C:2", B) == -1);
static_assert(PsStateProbeBits("d4e4ae8d74dcab8c:0, FF:15 ", A) == 0 && PsStateProbeBits("d4e4ae8d74dcab8c:0, FF:15 ", B) == 15);
static_assert(PsStateProbeBits("FF:1,00000000000000FF:8", B) == 8);  // the last one counts
// What is no entry is left out, and the rest still read.
static_assert(PsStateProbeBits("FF", B) == -1 && PsStateProbeBits("FF:", B) == -1 && PsStateProbeBits(":4", 0) == -1);
static_assert(PsStateProbeBits("FF:16", B) == -1 && PsStateProbeBits("FF:x", B) == -1 && PsStateProbeBits("FF:123", B) == -1);
static_assert(PsStateProbeBits("FG:1,0x1:2,100000000000000FF:1,,FF:4", B) == 4);
int main() { std::puts("all checks passed"); }
