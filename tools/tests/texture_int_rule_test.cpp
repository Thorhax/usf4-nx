// Port 569: app/src/renut_engine/gpu/render/texture_int_rule.h, which channels of an integer-format fetch read integers.
//  - the formats: uniform widths only (8-bit, 4_4_4_4, 16-bit); 5_6_5, 2_10_10_10, DXT1, float and EXPAND read normalized;
//  - the host view: UNORM for unsigned channels, SNORM for signed; anything else normalized;
//  - the swizzle: constants (4, 5) and components the view does not hold are not scaled; gamma and biased ones neither;
//  - the field and the exponent (the adjust plus n within -32..31);
//  - the shaders' arithmetic (renutSigns): v / (2^n - 1) rounded to float, times 2^n, then times 1 - 2^-n, is v for every value.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/texture_int_rule_test.cpp -o tir && ./tir
#include "renut_engine/gpu/render/texture_int_rule.h"

#include <cmath>
#include <cstdio>

using namespace renut::gpu;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

constexpr uint32_t Swz(uint32_t x, uint32_t y, uint32_t z, uint32_t w) { return x | y << 3 | z << 6 | w << 9; }
constexpr uint32_t kXYZW = Swz(0, 1, 2, 3);
constexpr uint32_t kAllData = 0xF;

// The shaders' steps in float: the host's normalized read, the correction, the exponent's power of two.
bool ShaderExact(uint32_t n, bool is_signed) {
  const int32_t top = int32_t((1u << n) - 1u);
  const float corr = float(1.0 - std::ldexp(1.0, -int(n)));
  for (int32_t v = is_signed ? -top : 0; v <= top; ++v) {
    const float norm = float(double(v) / double(top));
    const float out = (norm * std::ldexp(1.0f, int(n))) * corr;  // renutSigns: value *= exp2(exponent), then * intScale
    if (out != float(v))
      return false;
  }
  return true;
}

}  // namespace

int main() {
  // k_8_8_8_8, unsigned, identity swizzle, UNORM view: all four, n 8.
  auto r = TextureIntRangeOf(6, kXYZW, 0, TextureIntHost::Unorm, kAllData);
  Check(r.mask == 0xF && r.bits == 8, "k_8_8_8_8 unsigned: XYZW, 8 bits");
  Check(TextureIntField(r) == (0xFu | 7u << 4), "its field: mask 15, n - 1 = 7");

  // All signed on an SNORM view: n 7 (127).
  r = TextureIntRangeOf(6, kXYZW, 0x55, TextureIntHost::Snorm, kAllData);
  Check(r.mask == 0xF && r.bits == 7, "k_8_8_8_8 signed: 7 bits (127)");

  // 16-bit: n 16 unsigned, 15 signed.
  r = TextureIntRangeOf(26, kXYZW, 0, TextureIntHost::Unorm, kAllData);
  Check(r.mask == 0xF && r.bits == 16, "k_16_16_16_16 unsigned: 16 bits");
  r = TextureIntRangeOf(24, Swz(0, 0, 0, 0), 0x55, TextureIntHost::Snorm, kAllData);
  Check(r.mask == 0xF && r.bits == 15, "k_16 signed, XXXX: 15 bits");

  // 4_4_4_4 (host RGBA4 or RGBA8 expanded: the normalized value is the same): n 4.
  r = TextureIntRangeOf(15, kXYZW, 0, TextureIntHost::Unorm, kAllData);
  Check(r.mask == 0xF && r.bits == 4, "k_4_4_4_4: 4 bits");

  // A swizzle with constants: X Y from data, Z = 0, W = 1: only X and Y.
  r = TextureIntRangeOf(10, Swz(0, 1, 4, 5), 0, TextureIntHost::Unorm, kAllData);
  Check(r.mask == 0x3, "constants 0 and 1 are not scaled");

  // A two-component view whose Z / W are not its data (renut_two_component_swizzle off): only X Y.
  r = TextureIntRangeOf(10, kXYZW, 0, TextureIntHost::Unorm, 0x3);
  Check(r.mask == 0x3, "components the view does not hold are not scaled");

  // Gamma and biased components are left to their own conversion.
  r = TextureIntRangeOf(6, kXYZW, 3u | 2u << 2, TextureIntHost::Unorm, kAllData);  // X gamma, Y biased
  Check(r.mask == 0xC, "gamma X and biased Y are not scaled");

  // A signed component on a UNORM view (mixed signs: the host has no view for it): not scaled.
  r = TextureIntRangeOf(6, kXYZW, 1u, TextureIntHost::Unorm, kAllData);
  Check(r.mask == 0xE, "a signed X on a UNORM view is not scaled");

  // Normalized: mixed widths, compressed, float, EXPAND, EDRAM; a float or unknown view; nothing to scale.
  Check(TextureIntRangeOf(4, kXYZW, 0, TextureIntHost::Unorm, kAllData).mask == 0, "k_5_6_5: normalized");
  Check(TextureIntRangeOf(7, kXYZW, 0, TextureIntHost::Unorm, kAllData).mask == 0, "k_2_10_10_10: normalized");
  Check(TextureIntRangeOf(18, kXYZW, 0, TextureIntHost::Unorm, kAllData).mask == 0, "DXT1: normalized");
  Check(TextureIntRangeOf(32, kXYZW, 0, TextureIntHost::Unorm, kAllData).mask == 0, "16_16_16_16_FLOAT: normalized");
  Check(TextureIntRangeOf(29, kXYZW, 0, TextureIntHost::Unorm, kAllData).mask == 0, "16_16_16_16_EXPAND: normalized");
  Check(TextureIntRangeOf(21, kXYZW, 0, TextureIntHost::Unorm, kAllData).mask == 0, "16_16_16_16_EDRAM: normalized");
  r = TextureIntRangeOf(6, kXYZW, 0, TextureIntHost::Other, kAllData);
  Check(r.mask == 0 && r.why && r.why[0] == 'h', "a float or unknown view: normalized");
  r = TextureIntRangeOf(6, Swz(4, 4, 4, 5), 0, TextureIntHost::Unorm, kAllData);
  Check(r.mask == 0 && TextureIntField(r) == 0, "only constants: nothing, field 0");

  // The exponent: the adjust plus n, within -32..31.
  int32_t e = 99;
  r = TextureIntRangeOf(26, kXYZW, 0, TextureIntHost::Unorm, kAllData);
  Check(TextureIntExponent(-10, r, e) && e == 6, "SASRT's volume: adjust -10 with 16 bits is 6");
  Check(!TextureIntExponent(20, r, e), "adjust 20 with 16 bits (36) does not fit");
  Check(TextureIntExponent(-32 + 0, TextureIntRangeOf(6, kXYZW, 0, TextureIntHost::Unorm, kAllData), e) && e == -24,
        "adjust -32 with 8 bits is -24");
  Check(!TextureIntExponent(0, TextureIntRange{}, e), "no range: no exponent");

  // The shaders' arithmetic.
  Check(ShaderExact(8, false) && ShaderExact(8, true), "8-bit values exact");
  Check(ShaderExact(16, false) && ShaderExact(16, true), "16-bit values exact");
  Check(ShaderExact(4, false), "4-bit values exact");

  std::printf("texture_int_rule_test: %s\n", failures ? "FAILED" : "all pass");
  return failures ? 1 : 0;
}
