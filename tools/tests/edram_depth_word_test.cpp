// Port 1062: a depth as a D24S8 EDRAM word's 24 bits (render/edram_depth_word.h, the CPU's twin of depth_resolve.hlsli's
// EncodeUnorm24): the nearest step for every depth, 1.0 the last one, never past 24 bits, and the shader has the same rule.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/edram_depth_word_test.cpp -o t && ./t app/src/renut_engine/gpu/shaders/host/depth_resolve.hlsli
#include "renut_engine/gpu/render/edram_depth_word.h"

#include <bit>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <string>

int main(int argc, char **argv) {
  using renut::gpu::EncodeUnorm24;
  int bad = 0;
  const auto expect = [&](bool ok, const char *what) {
    if (!ok) {
      std::printf("FAIL: %s\n", what);
      ++bad;
    }
  };
  expect(EncodeUnorm24(1.0f) == 0xFFFFFFu, "1.0 is the last step (it was 2^24: a word of 0)");
  expect(uint32_t(1.0f * 16777215.0f + 0.5f) == 0x1000000u, "the old form did give 2^24");
  expect(EncodeUnorm24(0.0f) == 0 && EncodeUnorm24(-1.0f) == 0 && EncodeUnorm24(std::nanf("")) == 0, "0, negative, NaN");
  // every float of [0.25, 1] and a stride of those below: at most half a step (and the float product's own rounding) away,
  // never past 24 bits, never going down
  uint32_t last = 0, wrong = 0, down = 0, old_wrong = 0;
  for (uint32_t bits = 0; bits <= std::bit_cast<uint32_t>(1.0f); bits += bits < std::bit_cast<uint32_t>(0.25f) ? 97u : 1u) {
    const float d = std::bit_cast<float>(bits);
    const uint32_t w = EncodeUnorm24(d);
    const double exact = double(d) * 16777215.0;
    wrong += w > 0xFFFFFFu || std::fabs(double(w) - exact) > 0.8;
    old_wrong += std::fabs(double(uint32_t(d * 16777215.0f + 0.5f)) - exact) > 0.8;
    down += w < last;
    last = w;
  }
  expect(wrong == 0, "within 0.8 of a step of the exact value (half a step, and the float product's rounding)");
  expect(down == 0, "never smaller for a larger depth");
  expect(old_wrong > 0, "the old form was not");
  // each of the 2^24 values read back as a depth (value / (2^24 - 1)) encodes to itself, as the restore draws it
  uint32_t lost = 0;
  for (uint32_t v = 0; v <= 0xFFFFFFu; ++v)
    lost += EncodeUnorm24(float(double(v) / 16777215.0)) != v;
  std::printf("%u of 16777216 values do not come back as themselves\n", lost);
  expect(lost == 0, "a stored value comes back as itself");
  if (argc > 1) {
    std::ifstream in(argv[1], std::ios::binary);
    const std::string t((std::istreambuf_iterator<char>(in)), {});
    expect(t.find("return scaled < 8388608.0 ? uint(scaled + 0.5) : uint(scaled);") != std::string::npos, "the shader's rule");
    expect(t.find("16777215.0 + 0.5") == std::string::npos, "the shader's old form is gone");
  }
  std::printf(bad ? "FAILED: %d\n" : "ALL OK\n", bad);
  return bad != 0;
}
