// Port 1172 (mf2_nx, MasaGratoR): app/src/renut_engine/gpu/render/resolve_component_rule.h, the component of its target
// a colour resolve into an 8-bit texture keeps.
//  - Guest format 8 whose swizzle reads the byte in W alone (D3DFMT_A8, 000X): alpha; every other format 8 (L8's XXX1,
//    XXXX, 0XXX, X000, all constants): red. 8_A: alpha, 8_B: blue, whatever the swizzle.
//  - Every other format: not one byte, nothing changed (red and blue exchanged by the swizzle, as before).
//  - The view (textures.cpp SwizzleMapping's order, repeated here): an A8 reads (0, 0, 0, alpha), an L8 (red, red, red,
//    1), where before an A8 read (0, 0, 0, blue).
//
// Build: clang++ -std=c++20 -O2 -static -I app/src/renut_engine/gpu tools/tests/resolve_component_rule_test.cpp -o rcr && ./rcr
#include "render/resolve_component_rule.h"

#include <cstdio>
#include <initializer_list>

using renut::gpu::ResolveComponentOf;

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
constexpr uint32_t S(uint32_t x, uint32_t y, uint32_t z, uint32_t w) { return x | y << 3 | z << 6 | w << 9; }
constexpr uint32_t X = 0, Y = 1, Z = 2, W = 3, O = 4, I = 5;

// What a view of a four-component image gives for each shader component (0-3 the stored one, 4 zero, 5 one).
uint32_t ViewOf(uint32_t format, uint32_t swizzle, bool key) {
  const auto c = key ? ResolveComponentOf(format, swizzle) : renut::gpu::ResolveComponent{};
  const bool swap = !c.one_byte && (swizzle & 7) != 0;
  uint32_t out = 0;
  for (int i = 0; i < 4; ++i) {
    uint32_t s = (swizzle >> (i * 3)) & 7;
    if (c.x && s == 0)
      s = c.x;
    else if (swap && (s == 0 || s == 2))
      s ^= 2;
    out |= s << (i * 3);
  }
  return out;
}
}  // namespace

int main() {
  const uint32_t a8 = S(O, O, O, X), l8 = S(X, X, X, I);
  Check(ResolveComponentOf(2, a8).x == 3 && ResolveComponentOf(2, a8).one_byte, "A8 keeps alpha");
  for (const uint32_t s : {l8, S(X, X, X, X), S(O, X, X, X), S(X, O, O, O), S(I, I, I, I), S(X, Y, Z, W), S(O, O, X, X)})
    Check(ResolveComponentOf(2, s).x == 0 && ResolveComponentOf(2, s).one_byte, "every other format 8 keeps red");
  Check(ResolveComponentOf(2, S(I, I, I, X)).x == 3, "111X reads the byte in W alone too");
  for (const uint32_t s : {a8, l8, S(X, Y, Z, W)}) {
    Check(ResolveComponentOf(8, s).x == 3, "8_A keeps alpha");
    Check(ResolveComponentOf(9, s).x == 2, "8_B keeps blue");
  }
  for (uint32_t f = 0; f < 64; ++f)
    if (f != 2 && f != 8 && f != 9)
      Check(!ResolveComponentOf(f, a8).one_byte && ResolveComponentOf(f, a8).x == 0, "other formats are untouched");
  Check(ViewOf(2, a8, true) == S(O, O, O, W), "an A8's view reads the target's alpha");
  Check(ViewOf(2, a8, false) == S(O, O, O, Z), "it read blue before");
  Check(ViewOf(2, l8, true) == l8 && ViewOf(2, l8, false) == l8, "an L8's view is as before");
  Check(ViewOf(6, S(Z, Y, X, W), true) == S(X, Y, Z, W) && ViewOf(6, S(Z, Y, X, W), true) == ViewOf(6, S(Z, Y, X, W), false),
        "an ARGB destination is as before");
  std::printf(failures ? "%d FAILED\n" : "all passed\n", failures);
  return failures != 0;
}
