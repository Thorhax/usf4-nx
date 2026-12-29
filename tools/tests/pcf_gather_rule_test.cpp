// Port 1173 (mf2_nx, MasaGratoR): app/src/renut_engine/gpu/render/pcf_gather_rule.h, the fetch constants whose four point
// taps of one footprint may be one textureGather: 2D, 1x, level 0 alone, point filters, no anisotropy, addresses that act on
// each texel; and the flags' places: bit 29 of the 2D texture word is above the slot (0-19), the exponent (20-25) and the
// scale code (26-28), and falls on bit 14 of a conversion word (0-13 taken, 15 known) shifted right by 15.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src/renut_engine/gpu tools/tests/pcf_gather_rule_test.cpp -o pgr && ./pgr
#include "render/pcf_gather_rule.h"

#include <cstdio>

using namespace renut::gpu;

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char *what) {
    if (!ok) {
      std::printf("FAIL: %s\n", what);
      ++failures;
    }
  };
  PcfGatherInput good;
  good.image_2d = good.one_x = good.points = true;
  good.address_u = good.address_v = 2;
  check(PcfGatherFetch(good), "a point sampled 2D texture at level 0, clamped");
  auto with = [&](auto &&f) {
    PcfGatherInput in = good;
    f(in);
    return PcfGatherFetch(in);
  };
  check(!with([](auto &i) { i.image_2d = false; }), "a 3D, cube or stacked texture: no");
  check(!with([](auto &i) { i.one_x = false; }), "a scaled texture (half a guest texel is a whole host one): no");
  check(!with([](auto &i) { i.points = false; }), "a linear filter: no");
  check(!with([](auto &i) { i.anisotropic = true; }), "anisotropy: no");
  check(!with([](auto &i) { i.min_level = 1; }), "a sampler that starts at level 1: no");
  check(!with([](auto &i) { i.min_level = 1; i.base_map = true; }), "its base map (level 1): no");
  check(!with([](auto &i) { i.max_level = 3; }), "a sampler with levels: no");
  check(with([](auto &i) { i.max_level = 3; i.base_map = true; }), "with levels but the base map's filter: yes");
  for (unsigned u = 0; u < 8; ++u)
    for (unsigned v = 0; v < 8; ++v) {
      const bool per_texel = (u == 0 || u == 1 || u == 2 || u == 4) && (v == 0 || v == 1 || v == 2 || v == 4);
      check(with([&](auto &i) { i.address_u = u; i.address_v = v; }) == per_texel, "the address modes");
    }
  check((kPointFootprintBit & 0x1FFFFFFFu) == 0 && (kPointFootprintBit & 0x80000000u) == 0, "the texture word's bit is free");
  check((kPointFootprintBit >> 15) == kConvPointFootprint && (kConvPointFootprint & 0xBFFFu) == 0, "the conversion word's");
  std::printf(failures ? "%d FAILED\n" : "all passed\n", failures);
  return failures != 0;
}
