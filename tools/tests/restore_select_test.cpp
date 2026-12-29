// Port 1263 (MPayne3-nx, 2026-12-26): which passes of the EDRAM depth restore are drawn. shaders/host/restore_select.hlsli
// itself (included here as C++) with render/depth_restore_rule.h's code, against the words:
//  - For every pair of texels (any two stencil bytes, each with depth bits 0 or not) and random sets of up to 12, with
//    renut_restore_stencil_by_depth off, at the texels' own values and at others: the passes drawn, in render/draw.cpp's
//    order, leave each texel its word's low byte.
//  - Exactly one depth pass is drawn; never more than four one-bit passes; just two passes when the values are the key's.
//  - ParseStencilByDepth: two hexadecimal bytes, everything else refused. Every code is exact in a float.
//  - The HLSL shaders include the header, and depth_restore_ps.hlsl has both kinds of one-bit pass.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/restore_select_test.cpp -o rst && ./rst (exit 0: all pass; from
// the repo's root, for the shader files)
#include <bit>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <random>
#include <sstream>
#include <string>
#include <vector>

using uint = unsigned;
static uint countbits(uint v) { return uint(std::popcount(v)); }
#include "renut_engine/gpu/shaders/host/restore_select.hlsli"
#include "renut_engine/gpu/render/depth_restore_rule.h"

using namespace renut::gpu;

namespace {

long failures = 0;

void Check(bool ok, const char *what) {
  if (!ok && ++failures <= 20)
    std::printf("FAIL: %s\n", what);
}

struct Texel {
  uint stencil;
  bool zero;  // its depth bits are 0
};

void Run(const std::vector<Texel> &texels, bool by_depth, uint zero, uint other) {
  uint q[4] = {};  // restore_stencil_cs.hlsl's word
  for (const Texel &t : texels) {
    q[t.zero ? 0 : 2] |= t.stencil;
    q[t.zero ? 1 : 3] |= ~t.stencil & 0xFFu;
  }
  std::vector<uint> image(texels.size(), 0);  // the clear before the passes
  int depth_passes = 0, bit_passes = 0;
  const auto drawn = [&](uint kind, uint bit) {
    const uint code = RestoreSelectCode(kind, by_depth, zero, other);
    Check(uint(float(code)) == code, "the code in a float");
    return RestorePassDrawn(uint(float(code)), bit, q[0], q[1], q[2], q[3]);
  };
  const uint starts[3] = {0x00, 0xFF, zero};
  const uint kinds[3] = {1, 2, 5};
  for (int i = 0; i < (by_depth ? 3 : 2); ++i)
    if (drawn(kinds[i], 0)) {
      ++depth_passes;
      for (uint &v : image)
        v = starts[i];
    }
  bool other_drawn = false;
  if (by_depth && drawn(6, 0)) {
    other_drawn = true;
    for (size_t i = 0; i < texels.size(); ++i)
      if (!texels[i].zero)
        image[i] = other;
  }
  for (uint bit = 0; bit < 8; ++bit)
    if (drawn(3, bit)) {
      ++bit_passes;
      for (size_t i = 0; i < texels.size(); ++i)
        if ((texels[i].stencil >> bit) & 1u)
          image[i] |= 1u << bit;
    }
  for (uint bit = 0; bit < 8; ++bit)
    if (drawn(4, bit)) {
      ++bit_passes;
      for (size_t i = 0; i < texels.size(); ++i)
        if (!((texels[i].stencil >> bit) & 1u))
          image[i] &= ~(1u << bit);
    }
  Check(depth_passes == 1, "one depth pass");
  bool holds = by_depth;
  bool same = true;
  for (size_t i = 0; i < texels.size(); ++i) {
    same &= image[i] == texels[i].stencil;
    holds &= texels[i].stencil == (texels[i].zero ? zero : other);
  }
  Check(same, "the stencil is the words'");
  Check(other_drawn == holds, "by depth just when the values are the key's");
  Check(!holds || bit_passes == 0, "no one-bit pass by depth");
}

std::string Read(const char *path) {
  std::ifstream f(path, std::ios::binary);
  std::stringstream s;
  s << f.rdbuf();
  return s.str();
}

}  // namespace

int main() {
  for (uint a = 0; a < 256; ++a)
    for (uint b = 0; b < 256; ++b)
      for (uint zeros = 0; zeros < 4; ++zeros) {
        const std::vector<Texel> texels = {{a, (zeros & 1) != 0}, {b, (zeros & 2) != 0}};
        Run(texels, false, 0, 0);
        Run(texels, true, 0x7F, 0xFF);
        Run(texels, true, a, b);
      }
  std::mt19937 rng(1263);
  for (int i = 0; i < 300000; ++i) {
    std::vector<Texel> texels(1 + rng() % 12);
    const uint keep = rng() & 0xFF, set = rng() & 0xFF, v0 = rng() & 0xFF, v1 = rng() & 0xFF;
    const bool two = rng() % 3 == 0;
    for (Texel &t : texels) {
      t.zero = rng() % 2;
      t.stencil = two ? (t.zero ? v0 : v1) : ((rng() & keep) | set) & 0xFF;
    }
    Run(texels, rng() % 2, v0, v1);
  }
  uint zero = 1, other = 1;
  Check(ParseStencilByDepth("7F:FF", zero, other) && zero == 0x7F && other == 0xFF, "7F:FF");
  Check(ParseStencilByDepth("0a:b3", zero, other) && zero == 0x0A && other == 0xB3, "0a:b3");
  for (const char *bad : {"", "7F", "7F:F", "7FF:F", "7G:FF", "7F-FF", "7F:FF ", ":7FFF"})
    Check(!ParseStencilByDepth(bad, zero, other), "refused text");
  Check(StencilByDepthExact(true, true) && StencilByDepthExact(true, false) && StencilByDepthExact(false, false) &&
            !StencilByDepthExact(false, true), "a 24-bit unorm target of a float depth is not exact");
  const std::string host = "app/src/renut_engine/gpu/shaders/host/";
  Check(Read((host + "restore_select_vs.hlsl").c_str()).find("#include \"restore_select.hlsli\"") != std::string::npos,
        "restore_select_vs.hlsl includes the header (run from the repo's root)");
  Check(Read((host + "depth_restore_ps.hlsl").c_str()).find("if (code < 8u ? !set : set)") != std::string::npos,
        "depth_restore_ps.hlsl has the set and the clear passes");
  std::printf(failures ? "%ld FAILED\n" : "restore_select_test: all pass\n", failures);
  return failures ? 1 : 0;
}
