// Port 590: shader_common.h's renutRoundMantissa (XenosRecomp, RENUT_TRANSCENDENTAL_BITS) against upstream ReXGlue SDK
// v0.13.0's ShaderInterpreter::ReduceFloatPrecision (189b0f1), bit for bit:
//  - the select form the shaders use (written out here in C++ as the HLSL has it) gives upstream's result for every
//    mantissa width 1-22, on edge values (zeros, denormals, the largest finite, infinities, NaN, ties) and 2,000,000
//    random bit patterns;
//  - known values: 1/3 at 21 bits, a tie rounding up on the magnitude for both signs, the largest finite not carried
//    into infinity.
//
// Build: clang++ -std=c++20 -O2 -static tools/tests/transcendental_round_test.cpp -o trt && ./trt
#include <bit>
#include <cstdint>
#include <cstdio>
#include <limits>
#include <random>

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

// Upstream's ReduceFloatPrecision, as in its interpreter.cpp (mantissa_bits 1-22).
float Upstream(float value, uint32_t mantissa_bits) {
  const uint32_t value_bits = std::bit_cast<uint32_t>(value);
  if ((value_bits & 0x7F800000u) == 0x7F800000u)
    return value;
  const uint32_t truncate_bits = 23 - mantissa_bits;
  const uint32_t discarded_mask = (uint32_t{1} << truncate_bits) - 1;
  const uint32_t truncated_bits = value_bits & ~discarded_mask;
  uint32_t rounded_bits = truncated_bits + (uint32_t{1} << truncate_bits);
  if ((rounded_bits & 0x7F800000u) == 0x7F800000u)
    rounded_bits = truncated_bits;
  const uint32_t round_bit = uint32_t{1} << (truncate_bits - 1);
  return std::bit_cast<float>((value_bits & discarded_mask) >= round_bit ? rounded_bits : truncated_bits);
}

// shader_common.h's renutRoundMantissa with t = RENUT_TRANSCENDENTAL_TRUNCATE_BITS (23 - N), selects as in the HLSL.
template <class T> T Select(bool c, T a, T b) { return c ? a : b; }
float Shader(float value, uint32_t t) {
  const uint32_t bits = std::bit_cast<uint32_t>(value);
  const uint32_t discarded = (1u << t) - 1u;
  const uint32_t truncated = bits & ~discarded;
  uint32_t rounded = truncated + (1u << t);
  rounded = Select((rounded & 0x7F800000u) == 0x7F800000u, truncated, rounded);
  const uint32_t result = Select((bits & discarded) >= (1u << (t - 1u)), rounded, truncated);
  return Select((bits & 0x7F800000u) == 0x7F800000u, value, std::bit_cast<float>(result));
}

bool SameBits(float a, float b) { return std::bit_cast<uint32_t>(a) == std::bit_cast<uint32_t>(b); }

}  // namespace

int main() {
  const float edges[] = {0.0f,
                         -0.0f,
                         1.0f,
                         -1.0f,
                         1.0f / 3.0f,
                         std::numeric_limits<float>::denorm_min(),
                         -std::numeric_limits<float>::denorm_min(),
                         std::numeric_limits<float>::min(),
                         std::numeric_limits<float>::max(),
                         -std::numeric_limits<float>::max(),
                         std::numeric_limits<float>::infinity(),
                         -std::numeric_limits<float>::infinity(),
                         std::numeric_limits<float>::quiet_NaN(),
                         std::bit_cast<float>(0x3F800001u),
                         std::bit_cast<float>(0x3F800002u),
                         std::bit_cast<float>(0x3F800003u),
                         std::bit_cast<float>(0xBF800002u),
                         std::bit_cast<float>(0x007FFFFFu)};
  bool edges_same = true;
  for (uint32_t n = 1; n <= 22; ++n)
    for (float v : edges)
      if (!SameBits(Upstream(v, n), Shader(v, 23 - n)))
        edges_same = false;
  Check(edges_same, "edge values: the shader form is upstream's, every width");

  std::mt19937 rng(590);
  bool random_same = true;
  for (int i = 0; i < 2000000 && random_same; ++i) {
    const float v = std::bit_cast<float>(uint32_t(rng()));
    const uint32_t n = 1 + rng() % 22;
    if (!SameBits(Upstream(v, n), Shader(v, 23 - n)))
      random_same = false;
  }
  Check(random_same, "2,000,000 random bit patterns: the shader form is upstream's");

  // 1/3 = 0x3EAAAAAB; 21 bits drop the low 2 (binary 11, at or above half): up to 0x3EAAAAAC.
  Check(std::bit_cast<uint32_t>(Shader(1.0f / 3.0f, 2)) == 0x3EAAAAACu, "1/3 at 21 bits");
  // 0x3F800002: discarded 10 = exactly half: up on the magnitude, both signs.
  Check(std::bit_cast<uint32_t>(Shader(std::bit_cast<float>(0x3F800002u), 2)) == 0x3F800004u, "a tie rounds up");
  Check(std::bit_cast<uint32_t>(Shader(std::bit_cast<float>(0xBF800002u), 2)) == 0xBF800004u,
        "a negative tie rounds away from zero");
  Check(std::bit_cast<uint32_t>(Shader(std::bit_cast<float>(0x3F800001u), 2)) == 0x3F800000u, "below half truncates");
  // The largest finite (0x7F7FFFFF) would carry into infinity: truncated (0x7F7FFFFC).
  Check(std::bit_cast<uint32_t>(Shader(std::numeric_limits<float>::max(), 2)) == 0x7F7FFFFCu,
        "the largest finite is not rounded into infinity");
  Check(Shader(std::numeric_limits<float>::infinity(), 2) == std::numeric_limits<float>::infinity(), "infinity kept");
  const float nan = Shader(std::numeric_limits<float>::quiet_NaN(), 2);
  Check(nan != nan, "NaN kept");

  if (failures)
    return 1;
  std::printf("transcendental_round: all pass\n");
  return 0;
}
