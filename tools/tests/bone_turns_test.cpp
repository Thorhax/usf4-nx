// tabletennis-nx (2026-12-29): the factor 1 / sqrt(d) of cpu/hot/natives/n_8225D1D0.h for a d within 2048 floats of 1, which it takes from the
// distance alone: against the root and the quotient, for each such d.
// Build: clang++ -std=c++20 -O2 -static tools/tests/bone_turns_test.cpp -o t.exe && ./t.exe (exit 0: all pass)
#include <bit>
#include <cmath>
#include <cstdint>
#include <cstdio>

int main() {
  constexpr int32_t kOne = 0x3F800000, kNear = 2048;
  int bad = 0;
  for (int32_t off = -kNear; off <= kNear; ++off) {
    const float d = std::bit_cast<float>(kOne + off);
    const volatile float root = std::sqrt(d);
    const float factor = 1.0f / root;
    const int32_t quick = kOne + (off < 0 ? (3 - off) >> 2 : (off & 1) - off);
    bad += std::bit_cast<int32_t>(factor) != quick;
  }
  std::printf(bad ? "FAIL: %d\n" : "ok\n", bad);
  return bad != 0;
}
