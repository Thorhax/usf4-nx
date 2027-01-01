// Port 1426 (host code round, 2026-12-27): render/blend_rule.h against the functions it replaces (pipeline.cpp's BlendSkipMode and
// OutputTrimMask, which built the host's blend description first; draw.cpp's BlendConstantUsed): every factor and operation of the
// colour with 64 of the alpha's, and the other way round, for every write mask.
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/blend_rule_test.cpp -o t && ./t
#include "renut_engine/gpu/render/blend_rule.h"

#include <cstdint>
#include <cstdio>
#include <random>

using u32 = uint32_t;
namespace rule = renut::gpu::blend_rule;

namespace {
enum class B { ZERO, ONE, SRC_COLOR, INV_SRC_COLOR, SRC_ALPHA, INV_SRC_ALPHA, DEST_COLOR, INV_DEST_COLOR, DEST_ALPHA, INV_DEST_ALPHA,
               BLEND_FACTOR, INV_BLEND_FACTOR, CONSTANT_ALPHA, INV_CONSTANT_ALPHA, SRC_ALPHA_SAT };
enum class Op { ADD, SUBTRACT, MIN, MAX, REV_SUBTRACT };
B Factor(u32 f) {  // render/format.cpp ConvertBlendFactor
  switch (f) {
  case 0: return B::ZERO;
  case 1: return B::ONE;
  case 4: return B::SRC_COLOR;
  case 5: return B::INV_SRC_COLOR;
  case 6: return B::SRC_ALPHA;
  case 7: return B::INV_SRC_ALPHA;
  case 8: return B::DEST_COLOR;
  case 9: return B::INV_DEST_COLOR;
  case 10: return B::DEST_ALPHA;
  case 11: return B::INV_DEST_ALPHA;
  case 12: return B::BLEND_FACTOR;
  case 13: return B::INV_BLEND_FACTOR;
  case 14: return B::CONSTANT_ALPHA;
  case 15: return B::INV_CONSTANT_ALPHA;
  case 16: return B::SRC_ALPHA_SAT;
  default: return B::ONE;
  }
}
Op Operation(u32 op) {
  switch (op) {
  case 1: return Op::SUBTRACT;
  case 2: return Op::MIN;
  case 3: return Op::MAX;
  case 4: return Op::REV_SUBTRACT;
  default: return Op::ADD;
  }
}
B AlphaOnly(B b) {
  switch (b) {
  case B::SRC_COLOR: return B::SRC_ALPHA;
  case B::INV_SRC_COLOR: return B::INV_SRC_ALPHA;
  case B::DEST_COLOR: return B::DEST_ALPHA;
  case B::INV_DEST_COLOR: return B::INV_DEST_ALPHA;
  default: return b;
  }
}
struct Desc {
  B src, dst, src_alpha, dst_alpha;
  Op op, op_alpha;
  bool enabled;
  u32 write;
};
Desc BlendDesc(u32 control, u32 write) {
  const u32 cs = control & 0x1F, co = (control >> 5) & 7, cd = (control >> 8) & 0x1F;
  const u32 as = (control >> 16) & 0x1F, ao = (control >> 21) & 7, ad = (control >> 24) & 0x1F;
  Desc d;
  d.src = Factor(cs), d.dst = Factor(cd), d.op = Operation(co);
  d.src_alpha = AlphaOnly(Factor(as)), d.dst_alpha = AlphaOnly(Factor(ad)), d.op_alpha = Operation(ao);
  d.enabled = !(cs == 1 && cd == 0 && co == 0 && as == 1 && ad == 0 && ao == 0);
  d.write = write & 0xF;
  return d;
}
u32 SkipBefore(u32 control, u32 write) {
  const Desc b = BlendDesc(control, write);
  if (!b.enabled || b.write == 0)
    return 0;
  const bool rgb = (b.write & 7) != 0, alpha = (b.write & 8) != 0;
  if (alpha && !(b.op_alpha == Op::ADD && (b.dst_alpha == B::ONE || b.dst_alpha == B::INV_SRC_ALPHA)))
    return 0;
  if (!rgb)
    return 1;
  if (b.op != Op::ADD)
    return 0;
  const bool src_zero = b.src == B::ZERO || b.src == B::SRC_ALPHA || b.src == B::SRC_ALPHA_SAT;
  const bool dst_one = b.dst == B::ONE || b.dst == B::INV_SRC_ALPHA;
  if (src_zero && dst_one)
    return 1;
  if (dst_one || b.dst == B::INV_SRC_COLOR)
    return 2;
  return 0;
}
bool ReadsAlpha(B b) { return b == B::SRC_ALPHA || b == B::INV_SRC_ALPHA || b == B::SRC_ALPHA_SAT; }
u32 TrimBefore(u32 control, u32 mask, u32 channels) {
  const u32 write = mask & 0xF & channels;
  u32 t = ~write & 0xF;
  const Desc b = BlendDesc(control, mask);
  if (b.enabled && (write & 7) && (ReadsAlpha(b.src) || ReadsAlpha(b.dst)))
    t &= 7;
  return t;
}
bool ConstantBefore(u32 control) {
  for (u32 shift : {0u, 8u, 16u, 24u}) {
    const u32 factor = (control >> shift) & 0x1F;
    if (factor >= 12 && factor <= 15)
      return true;
  }
  return false;
}
uint64_t cases = 0;
bool Check(u32 control) {
  if (ConstantBefore(control) != (rule::ReadsConstant(control) != 0)) {
    std::printf("%08x: reads a constant %d, was %d\n", control, rule::ReadsConstant(control) != 0, ConstantBefore(control));
    return false;
  }
  for (u32 write = 0; write < 16; ++write) {
    if (rule::SkipMode(control, write) != SkipBefore(control, write)) {
      std::printf("%08x write %x: skip %u, was %u\n", control, write, rule::SkipMode(control, write), SkipBefore(control, write));
      return false;
    }
    for (u32 channels : {0x1u, 0x3u, 0x7u, 0xFu})
      if (rule::Trim(control, write & channels) != TrimBefore(control, write, channels)) {
        std::printf("%08x write %x channels %x: trim %x, was %x\n", control, write, channels, rule::Trim(control, write & channels),
                    TrimBefore(control, write, channels));
        return false;
      }
    ++cases;
  }
  return true;
}
}  // namespace

int main() {
  std::mt19937 rng(1426);
  for (u32 n = 0; n < 64; ++n) {
    // (some of the 64 are the usual blends; the control's unused bits are set at random)
    const u32 half = n == 0 ? 1u : n == 1 ? 0x706u : n == 2 ? 0x106u : n == 3 ? 0x501u : rng() & 0x1FFFu;
    for (u32 all = 0; all < 0x2000; ++all) {
      const u32 loose = rng() & 0xE000E000u;
      if (!Check(all | half << 16 | loose) || !Check(half | all << 16 | loose))
        return 1;
    }
  }
  std::printf("blend_rule: %llu cases, each answer as before\n", (unsigned long long)cases);
  return 0;
}
