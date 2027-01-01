// Port 1547: render/alpha_rule.h. Pairs of shaders put together at random from the operations it runs (swizzles, signs, saturates, both
// halves of an instruction, the scalar unit's last result, predicates and operations it does not run among them), drawn as triangles: the
// alpha of every pixel, worked out in floats over the whole programs, must lie in the interval the rule gives. The forms games use must
// be proven. The alpha range of stored texels against decoding each one.
// Port 1732: what a plan says it reads is all it reads, and AlphaMemo over scenes that stand and scenes that move: its answers are always the
// ones worked out, a scene that stands is worked out once, and one that never repeats itself seldom.
//   clang++ -std=c++20 -O2 -ffp-contract=off -DRENUT_ALPHA_RULE_TEST -I app/src/renut_engine/gpu tools/tests/alpha_rule_test.cpp
// With names of files: shader containers, to say what the rule makes of them.
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <functional>
#include <iterator>
#include <random>
#include <string>

#include "render/alpha_rule.h"
#include "xenos_words.h"

using namespace renut::gpu;

static int fails = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAILED line %d: %s\n", __LINE__, #c); if (++fails > 12) std::exit(1); } } while (0)

static std::mt19937 rng(1547);
static int Rnd(int n) { return int(rng() % uint32_t(n)); }
static float Real(double a, double b) { return float(std::uniform_real_distribution<double>(a, b)(rng)); }

constexpr uint32_t kVertex = 0x102A1101u, kPixel = 0x102A1100u;
constexpr int kTemps = 6;

// One program in plain floats, every instruction of it.
struct Floats {
  float r[64][4] = {}, out[64][4] = {}, ps = 0;
};
static float Sat(float v) { return v > 0 ? v < 1 ? v : 1.0f : 0.0f; }
static void Run(const std::vector<Code> &code, const std::vector<Definition> &defs, uint32_t first, const float constants[8][4],
                const std::function<void(const Code &, float *)> &fetch, bool fused, Floats &s) {
  const auto constant = [&](uint32_t reg, float *f) {
    std::copy(constants[reg & 7], constants[reg & 7] + 4, f);
    for (const Definition &d : defs)
      if (d.reg - first == reg)
        std::copy(d.v, d.v + 4, f);
  };
  const auto mad = [&](float a, float b, float c) { return fused ? std::fma(a, b, c) : a * b + c; };
  for (const Code &c : code) {
    const uint32_t w[3] = {c.w[0], c.w[1], c.w[2]};
    if (c.fetch) {
      float f[4];
      fetch(c, f);
      for (int i = 0; i < 4; ++i)
        if (const uint32_t k = (w[1] >> (3 * i)) & 7; k < 4)
          s.r[(w[0] >> 12) & 63][i] = f[k];
        else if (k == 4 || k == 5)
          s.r[(w[0] >> 12) & 63][i] = k == 5;
      continue;
    }
    const cover::Alu a(w);
    if (a.predicated())
      continue;  // (its predicate is false)
    float v[3][4], vec[4] = {}, scalar = s.ps;
    const auto load = [&](int k, bool force) {
      float f[4];
      const bool temp = a.temp(k) && !force;
      if (temp)
        std::copy(s.r[a.reg(k) & 63], s.r[a.reg(k) & 63] + 4, f);
      else
        constant(a.reg(k), f);
      const bool absolute = temp ? (a.reg(k) & 0x80) != 0 : a.abs_constants();
      for (uint32_t i = 0; i < 4; ++i) {
        float x = f[((a.swizzle(k) >> (2 * i)) + i) & 3];
        x = absolute ? std::fabs(x) : x;
        v[k][i] = a.negate(k) ? -x : x;
      }
    };
    for (int k = 0; k < 3; ++k)
      load(k, false);
    for (int i = 0; i < 4; ++i) {
      switch (a.vector_op()) {
      case cover::kAdd: vec[i] = v[0][i] + v[1][i]; break;
      case cover::kMul: vec[i] = v[0][i] * v[1][i]; break;
      case cover::kMax: vec[i] = std::max(v[0][i], v[1][i]); break;
      case cover::kMin: vec[i] = std::min(v[0][i], v[1][i]); break;
      case cover::kMad: vec[i] = mad(v[0][i], v[1][i], v[2][i]); break;
      case cover::kDp4: vec[i] = v[0][0] * v[1][0] + v[0][1] * v[1][1] + v[0][2] * v[1][2] + v[0][3] * v[1][3]; break;
      case cover::kDp3: vec[i] = v[0][0] * v[1][0] + v[0][1] * v[1][1] + v[0][2] * v[1][2]; break;
      case cover::kDp2Add: vec[i] = v[0][0] * v[1][0] + v[0][1] * v[1][1] + v[2][0]; break;
      default: vec[i] = std::floor(v[0][i]) - 100.0f; break;  // (one the rule does not run)
      }
      if (a.vector_saturate())
        vec[i] = Sat(vec[i]);
    }
    const uint32_t op = a.scalar_op();
    if (op != cover::kRetainPrev) {
      float x, y;
      if (cover::ScalarUsesConstant(op)) {
        load(2, true);
        x = v[2][3];
        y = s.r[(op & 1) | (a.temp(2) ? 2u : 0u) | (a.swizzle(2) & 0x3C)][a.swizzle(2) & 3];
        y = a.abs_constants() ? std::fabs(y) : y;
        y = a.negate(2) ? -y : y;
      } else {
        x = v[2][3];
        y = v[2][0];
      }
      switch (op) {
      case cover::kAdds: case cover::kAddsc0: case cover::kAddsc1: scalar = x + y; break;
      case cover::kAddsPrev: scalar = x + s.ps; break;
      case cover::kMuls: case cover::kMulsc0: case cover::kMulsc1: scalar = x * y; break;
      case cover::kMulsPrev: scalar = x * s.ps; break;
      case cover::kMaxs: scalar = std::max(x, y); break;
      case cover::kMins: scalar = std::min(x, y); break;
      case cover::kSubs: case cover::kSubsc0: case cover::kSubsc1: scalar = x - y; break;
      case cover::kSubsPrev: scalar = x - s.ps; break;
      default: scalar = -100.0f; break;
      }
      if (a.scalar_saturate())
        scalar = Sat(scalar);
      s.ps = scalar;
    }
    float *const vd = a.exports() ? s.out[a.vector_dest()] : s.r[a.vector_dest()], *const sd = a.exports() ? vd : s.r[a.scalar_dest()];
    for (uint32_t i = 0; i < 4; ++i) {
      if ((a.vector_writes() >> i) & 1)
        vd[i] = vec[i];
      if ((a.scalar_writes() >> i) & 1)
        sd[i] = scalar;
      if ((a.ones() >> i) & 1)
        vd[i] = 1;
      if ((a.zeros() >> i) & 1)
        vd[i] = 0;
    }
  }
}

static Words RandomAlu(bool odd) {
  static const uint32_t vops[] = {cover::kAdd, cover::kMul, cover::kMul, cover::kMax, cover::kMin, cover::kMad, cover::kMad, cover::kDp4, cover::kDp3,
                                  cover::kDp2Add};
  static const uint32_t sops[] = {cover::kAdds, cover::kAddsPrev, cover::kMuls, cover::kMulsPrev, cover::kMaxs, cover::kMins, cover::kSubs,
                                  cover::kSubsPrev, cover::kMulsc0, cover::kMulsc1, cover::kAddsc0, cover::kAddsc1, cover::kSubsc0, cover::kSubsc1};
  const auto src = [] {
    const bool temp = Rnd(3) != 0;
    return Src{uint32_t(temp ? Rnd(kTemps) : Rnd(8)), temp, Rnd(3) ? uint32_t(rng() & 255) : kXyzw, !Rnd(4)};
  };
  Src c = src();
  const uint32_t sop = Rnd(2) ? 50u : sops[Rnd(int(std::size(sops)))];
  if (cover::ScalarUsesConstant(sop)) {  // a constant and one register, whose number is spread over the operands' bits
    const uint32_t reg = uint32_t(Rnd(4));
    c = {uint32_t(Rnd(8)), (reg & 2) != 0, uint32_t(Rnd(4)) | (uint32_t(rng()) & 0xC0), !Rnd(4)};
    Words w = Alu(vops[Rnd(5)], uint32_t(Rnd(kTemps)), uint32_t(rng() & 15), src(), src(), c, false, (sop & ~1u) | (reg & 1), uint32_t(Rnd(kTemps)),
                  uint32_t(rng() & 15));
    return w;
  }
  Words w = Alu(vops[Rnd(int(std::size(vops)))], uint32_t(Rnd(kTemps)), uint32_t(rng() & 15), src(), src(), c, false, sop, uint32_t(Rnd(kTemps)),
                sop == 50u ? Rnd(6) ? 0u : uint32_t(rng() & 15) : uint32_t(rng() & 15));
  if (!Rnd(5))
    w[0] |= 1u << 24;
  if (!Rnd(5))
    w[0] |= 1u << 25;
  if (!Rnd(12))
    w[0] |= 1u << 7;  // absolute constants
  if (odd && !Rnd(3))
    w[1] |= 1u << 28;  // predicated
  else if (odd)
    w[2] = (w[2] & ~(31u << 24)) | 10u << 24;  // floor
  return w;
}
static Words Export(Words w, uint32_t reg, uint32_t mask, bool more) {
  w[0] = (w[0] & ~(63u | 63u << 8 | 15u << 16 | 15u << 20 | 1u << 14)) | reg | 1u << 15 | mask << 16;
  if (more)  // ones where both masks are set, zeros where neither is
    w[0] |= uint32_t(rng() & 15) << 20 | uint32_t(Rnd(2)) << 14;
  return w;
}

// The components of a constant or of an element that a plan says it reads.
static uint32_t Reads(const std::vector<AlphaReads::Constant> &list, uint32_t reg) {
  for (const AlphaReads::Constant &c : list)
    if (c.reg == reg)
      return c.components;
  return 0;
}
static uint32_t Reads(const std::vector<AlphaReads::Element> &list, uint32_t usage, uint32_t index) {
  for (const AlphaReads::Element &e : list)
    if (e.usage == usage && e.usage_index == index)
      return e.components;
  return 0;
}
// What the answers cost: no matter where every hash is the same (alpha_proof_test.py's WEAK).
#if defined(RENUT_ALPHA_RULE_WEAK)
#define CHECK_COST(c) ((void)0)
#else
#define CHECK_COST(c) CHECK(c)
#endif
static bool SameBits(const AlphaWritten &a, const AlphaWritten &b) { return std::memcmp(&a, &b, sizeof(a)) == 0; }

struct Bounds {
  float lo[4], hi[4];
};
static Bounds RandomBounds() {
  Bounds b;
  for (int i = 0; i < 4; ++i) {
    const float x = Rnd(3) ? float(Rnd(256)) / 255.0f : Rnd(2) ? 1.0f : Real(-2, 2), y = Rnd(2) ? x : float(Rnd(256)) / 255.0f;
    b.lo[i] = std::min(x, y);
    b.hi[i] = std::max(x, y);
  }
  return b;
}

static void RandomPairs(int pairs) {
  uint64_t told = 0, pixels = 0, refused = 0, positive = 0;
  for (int n = 0; n < pairs; ++n) {
    float vc[8][4], pc[8][4];
    for (auto *bank : {vc, pc})
      for (int i = 0; i < 8; ++i)
        for (int k = 0; k < 4; ++k)
          bank[i][k] = Rnd(3) ? float(Rnd(5)) * 0.25f : Real(-2, 2);
    const std::vector<Definition> vdefs = Rnd(2) ? std::vector<Definition>{{uint32_t(Rnd(8)), {1, 0, 0.5f, 2}}} : std::vector<Definition>{},
                                  pdefs = Rnd(2) ? std::vector<Definition>{{256u + uint32_t(Rnd(8)), {1, 0, 0.5f, 2}}} : std::vector<Definition>{};
    const auto swizzle = [] {
      uint32_t s = 0;
      for (int i = 0; i < 4; ++i)
        s |= uint32_t(Rnd(3) ? i : Rnd(8) == 6 ? 7 : Rnd(6)) << (3 * i);
      return s;
    };
    // The vertex shader: r0 is the vertex's number; elements into r1 and more, twice perhaps.
    std::vector<Code> v;
    for (int i = 0; i < 3; ++i)
      v.push_back({Fetch(uint32_t(1 + i), Rnd(2) ? kFetchXyzw : swizzle()), true, 10, i});
    for (int i = Rnd(9); i > 0; --i)
      v.push_back({RandomAlu(!Rnd(24)), false});
    for (uint32_t o = 0; o < 2; ++o) {
      v.push_back({Export(RandomAlu(false), o, 15, false), false});
      if (!Rnd(3))
        v.push_back({Export(RandomAlu(false), o, uint32_t(rng() & 15), true), false});
      if (!Rnd(3))
        v.push_back({RandomAlu(false), false});
    }
    // The pixel shader: r0 and r1 the interpolators, r2 a texture's, more.
    std::vector<Code> p;
    const uint32_t slots[2] = {uint32_t(Rnd(4)), 5};
    for (uint32_t t = 0; t < 2; ++t)
      p.push_back({TexFetch(2 + t, 0, slots[t], 0, Rnd(2) ? kFetchXyzw : swizzle()), true});
    for (int i = Rnd(9); i > 0; --i)
      p.push_back({RandomAlu(!Rnd(24)), false});
    p.push_back({Export(RandomAlu(false), 0, 15, false), false});
    if (!Rnd(3))
      p.push_back({Export(RandomAlu(false), 0, uint32_t(rng() & 15), true), false});
    if (!Rnd(4))
      p.push_back({Export(RandomAlu(false), 1, 15, false), false});  // (another target's colour)
    std::vector<uint32_t> in = {Link(5, 0, 0), Link(10, 0, 1)}, exported = {Link(10, 0, 1), Link(5, 0, 0)};
    std::vector<uint8_t> vcode = Container(v, vdefs, 1, kVertex, 1, exported), pcode = Container(p, pdefs, 1, kPixel, 1, in);
    // Which inputs are sampled at the centre: 0 none, 1 all, 2 by the pattern.
    const uint32_t control = uint32_t(Rnd(3)), pattern = uint32_t(rng() & 3);
    pcode[15] = uint8_t(control << 2);
    const uint32_t shader = cover::Be32(&pcode[0x18]);
    pcode[shader + 25] = uint8_t(pattern);  // (the high half's low byte)
    const bool centre[2] = {control == 1 || (control == 2 && (pattern & 1)), control == 1 || (control == 2 && (pattern & 2))};
    const auto vs = ScanStraightShader(vcode.data()), ps = ScanStraightShader(pcode.data());
    CHECK(vs && ps);
    if (!vs || !ps)
      continue;
    const AlphaPlan plan = MakeAlphaPlan(vs, ps);
    if (plan.why != AlphaPlan::kFine) {
      ++refused;
      continue;
    }
    for (int draw = 0; draw < 4; ++draw) {
      const Bounds element[3] = {RandomBounds(), RandomBounds(), RandomBounds()};
      const Bounds texture[2] = {RandomBounds(), RandomBounds()};
      const bool multisampled = Rnd(2);
      const auto bank = [](const float (&c)[8][4]) {
        return [&c](uint32_t reg, float out[4]) {
          std::copy(c[reg & 7], c[reg & 7] + 4, out);
          return true;
        };
      };
      const AlphaWritten w = AlphaOf(
          plan, multisampled, bank(vc), bank(pc),
          [&](uint32_t usage, uint32_t index, AlphaWritten out[4]) {
            CHECK(usage == 10 && index < 3);
            for (int i = 0; i < 4; ++i)
              out[i] = {element[index].lo[i], element[index].hi[i]};
            return true;
          },
          [&](uint32_t slot, AlphaWritten &out) {
            CHECK((plan.textures >> slot) & 1);
            const Bounds &b = texture[slot == slots[0] ? 0 : 1];
            out = {b.lo[3], b.hi[3]};
            return true;
          });
      // Port 1732: everything the plan does not name may be anything else.
      const auto other = [&](const float (&c)[8][4], const AlphaReads &reads) {
        return [&](uint32_t reg, float out[4]) {
          const uint32_t named = Reads(reads.constants, reg);
          for (int i = 0; i < 4; ++i)
            out[i] = (named >> i) & 1 ? c[reg & 7][i] : Rnd(9) ? Real(-9, 9) : std::numeric_limits<float>::quiet_NaN();
          return true;
        };
      };
      const AlphaWritten same = AlphaOf(
          plan, multisampled, other(vc, plan.vertex_reads), other(pc, plan.pixel_reads),
          [&](uint32_t usage, uint32_t index, AlphaWritten out[4]) {
            const uint32_t named = Reads(plan.vertex_reads.elements, usage, index);
            for (int i = 0; i < 4; ++i)
              out[i] = (named >> i) & 1 ? AlphaWritten{element[index].lo[i], element[index].hi[i]} : AlphaWritten{Real(-9, 0), Real(0, 9)};
            return true;
          },
          [&](uint32_t slot, AlphaWritten &out) {
            const Bounds &b = texture[slot == slots[0] ? 0 : 1];
            out = {b.lo[3], b.hi[3]};
            return true;
          });
      CHECK(SameBits(w, same));
      if (!(w.lo <= w.hi))
        continue;
      ++told;
      positive += w.lo > 0.0f;
      for (int pixel = 0; pixel < 12; ++pixel) {
        const bool fused = Rnd(2);
        Floats corner[3];
        for (Floats &c : corner)
          Run(v, vdefs, 0, vc, [&](const Code &f, float *out) {
            const Bounds &b = element[f.index];
            for (int i = 0; i < 4; ++i)
              out[i] = Rnd(3) ? Rnd(2) ? b.lo[i] : b.hi[i] : std::clamp(Real(b.lo[i], b.hi[i]), b.lo[i], b.hi[i]);
          }, fused, c);
        // Inside the triangle, or for one sampled at the centre perhaps outside; and what the GPU's plane rounds.
        float b1 = Rnd(4) ? Real(0, 1) : float(Rnd(2)), b2 = Rnd(4) ? Real(0, 1 - b1) : 0.0f;
        const float o1 = b1 + Real(-1, 1), o2 = b2 + Real(-1, 1);
        Floats s;
        for (uint32_t i = 0; i < 2; ++i)
          for (int k = 0; k < 4; ++k) {
            const float a0 = corner[0].out[i][k], a1 = corner[1].out[i][k], a2 = corner[2].out[i][k];
            const bool out = centre[i] && multisampled;
            const float x = a0 + (a1 - a0) * (out ? o1 : b1) + (a2 - a0) * (out ? o2 : b2);
            s.r[i][k] = x + std::max({std::fabs(a0), std::fabs(a1), std::fabs(a2)}) * Real(-0.005, 0.005);
          }
        Run(p, pdefs, 256, pc, [&](const Code &f, float *out) {
          const Bounds &b = texture[((f.w[0] >> 20) & 31) == slots[0] ? 0 : 1];
          for (int i = 0; i < 3; ++i)
            out[i] = Real(-3, 3);
          out[3] = (Rnd(2) ? Rnd(2) ? b.lo[3] : b.hi[3] : Real(b.lo[3], b.hi[3])) + std::max(std::fabs(b.lo[3]), std::fabs(b.hi[3])) * Real(-0.005, 0.005);
        }, fused, s);
        ++pixels;
        CHECK(s.out[0][3] >= w.lo && s.out[0][3] <= w.hi);
      }
    }
  }
  std::printf("%d pairs: %llu refused; %llu draws told (%llu above 0), %llu pixels inside\n", pairs, (unsigned long long)refused,
              (unsigned long long)told, (unsigned long long)positive, (unsigned long long)pixels);
  CHECK(told > uint64_t(pairs) / 2 && refused > uint64_t(pairs) / 100 && positive > 1000);
}

// Port 1732. A pair of shaders with a texture, a vertex colour, and a constant of each stage: alpha = tex.a * v.a * c7.w * c9.y.
static AlphaPlan FadedPlan() {
  const std::vector<uint32_t> links = {Link(5, 0, 0), Link(10, 0, 1)};
  const auto vcode = Container({{Fetch(1, kFetchXyzw), true, 5, 0}, {Fetch(2, kFetchXyzw), true, 10, 0}, {Alu(cover::kMax, 0, 15, {1}, {1}, {0}, true), false},
                                {Alu(cover::kMul, 1, 15, {2}, {7, false}, {0}, true), false}}, {}, 1, kVertex, 1, links);
  const auto pcode = Container({{TexFetch(0, 0, 0), true}, {Alu(cover::kMul, 0, 15, {0}, {1}), false},
                                {Alu(cover::kMul, 0, 15, {0}, {9, false, 0x80}, {0}, true), false}}, {}, 1, kPixel, 1, links);
  return MakeAlphaPlan(ScanStraightShader(vcode.data()), ScanStraightShader(pcode.data()));
}

// What a draw is made of, for the memo's tests.
struct Scene {
  float vertex[256][4] = {}, pixel[256][4] = {};
  AlphaWritten element[4] = {{1, 1}, {1, 1}, {1, 1}, {1, 1}}, texel = {1, 1};
  bool multisampled = true, element_known = true, element_later = false, texel_known = true;
};
struct Memo {
  AlphaMemo memo;
  uint64_t runs = 0;
  AlphaMemo::Said Ask(const AlphaPlan &plan, uint32_t pair, const Scene &s, uint32_t frame, bool zero_drops, AlphaWritten &out, bool &moves) {
    AlphaMemo::Ask &a = memo.AskOf(100 + pair, 200 + pair, &plan, 1, [&](AlphaMemo::Ask &made) { AlphaMemo::Describe(made, plan); });
    const auto texel = [&](uint32_t, AlphaWritten &w) { return w = s.texel, s.texel_known; };
    moves = false;
    return memo.Of(a, s.multisampled, zero_drops, frame, texel,
                   [&](const AlphaMemo::Element &, AlphaWritten w[4], bool &later) {
                     std::copy(s.element, s.element + 4, w);
                     later = s.element_later;
                     return s.element_known;
                   },
                   [&](bool is_pixel, uint32_t reg) { return reinterpret_cast<const uint8_t *>((is_pixel ? s.pixel : s.vertex)[reg]); },
                   [&](AlphaWritten &w) {
                     ++runs;
                     w = Fresh(plan, s);
                     return AlphaMemo::Said::kKnown;
                   }, out, moves);
  }
  static AlphaWritten Fresh(const AlphaPlan &plan, const Scene &s) {
    return AlphaOf(plan, s.multisampled, [&](uint32_t reg, float f[4]) { std::copy(s.vertex[reg], s.vertex[reg] + 4, f); return true; },
                   [&](uint32_t reg, float f[4]) { std::copy(s.pixel[reg], s.pixel[reg] + 4, f); return true; },
                   [&](uint32_t, uint32_t, AlphaWritten out[4]) { std::copy(s.element, s.element + 4, out); return true; },
                   [&](uint32_t, AlphaWritten &out) { out = s.texel; return true; });
  }
};

static void Kept() {
  using Said = AlphaMemo::Said;
  const AlphaPlan plan = FadedPlan();
  CHECK(plan.why == AlphaPlan::kFine && plan.vertex_reads.constants.size() == 1 && plan.pixel_reads.constants.size() == 1);
  CHECK(Reads(plan.vertex_reads.constants, 7) == 8 && Reads(plan.pixel_reads.constants, 9) == 2);  // (0x80: .w takes y)
  CHECK(Reads(plan.vertex_reads.elements, 10, 0) == 8 && plan.vertex_reads.elements.size() == 1);
  {  // A register that nobody writes is no number: such a pair is refused, so what AlphaOf clears besides is no matter.
    const auto vcode = Container({{Fetch(1, kFetchXyzw), true, 5, 0}, {Alu(cover::kMax, 0, 15, {1}, {1}, {0}, true), false}}, {}, 1, kVertex, 1, {Link(5, 0, 0)});
    const auto pcode = Container({{Alu(cover::kMax, 0, 15, {9}, {9}, {0}, true), false}}, {}, 1, kPixel, 1, {Link(5, 0, 0)});
    const AlphaPlan p = MakeAlphaPlan(ScanStraightShader(vcode.data()), ScanStraightShader(pcode.data()));
    const AlphaWritten w = Memo::Fresh(p, {});
    CHECK(p.why != AlphaPlan::kFine && !(w.lo <= w.hi));
  }
  Scene one;
  one.vertex[7][3] = 0.75f;
  one.pixel[9][1] = 0.5f;
  {  // Each number the answer hangs on, and each it does not.
    Memo m;
    AlphaWritten w;
    bool moves;
    CHECK(m.Ask(plan, 0, one, 1, true, w, moves) == Said::kKnown && moves && m.runs == 1 && SameBits(w, Memo::Fresh(plan, one)));
    const auto ask = [&](const Scene &s) {
      const uint64_t before = m.runs;
      CHECK(m.Ask(plan, 0, s, 2, true, w, moves) == Said::kKnown && SameBits(w, Memo::Fresh(plan, s)));
      return m.runs - before;
    };
    CHECK(ask(one) == 0);
    for (int stage = 0; stage < 2; ++stage)
      for (int reg = 0; reg < 256; ++reg)
        for (int k = 0; k < 4; ++k) {
          Scene s = one;
          (stage ? s.pixel : s.vertex)[reg][k] += 0.125f;
          CHECK(ask(s) == uint64_t(stage ? reg == 9 && k == 1 : reg == 7 && k == 3));
        }
    for (int k = 0; k < 4; ++k)
      for (int end = 0; end < 2; ++end) {
        Scene s = one;
        (end ? s.element[k].hi : s.element[k].lo) += end ? 0.5f : -0.5f;
        CHECK(ask(s) == uint64_t(k == 3));
      }
    Scene s = one;
    s.multisampled = false;
    CHECK(ask(s) == 1);
    s = one;
    s.texel.lo = 0.5f;
    CHECK(ask(s) == 1);
    s.texel.hi = 0.75f;
    CHECK(ask(s) == 1 && ask(one) == 0);
    s = one;
    s.vertex[7][3] = -0.0f;  // (its bits, not its value)
    Scene z = one;
    z.vertex[7][3] = 0.0f;
    CHECK(ask(s) == 1 && ask(z) == 1);
    // What says no is not kept, and asks for nothing.
    s = one;
    s.texel_known = false;
    CHECK(m.Ask(plan, 0, s, 2, true, w, moves) == Said::kTexture && !moves);
    s = one;
    s.texel = {0, 1};
    CHECK(m.Ask(plan, 0, s, 2, true, w, moves) == Said::kTexels && !moves);
    CHECK(m.Ask(plan, 0, s, 2, false, w, moves) == Said::kKnown && moves && SameBits(w, Memo::Fresh(plan, s)));
    s = one;
    s.element_known = false;
    CHECK(m.Ask(plan, 0, s, 2, true, w, moves) == Said::kVertices && moves);
    s.element_later = true;
    CHECK(m.Ask(plan, 0, s, 2, true, w, moves) == Said::kLater && moves);
    AlphaPlan none;
    CHECK(m.Ask(none, 1, one, 2, true, w, moves) == Said::kPair && !moves);
    // Another pair of shaders with the same numbers.
    const uint64_t before = m.runs;
    CHECK(m.Ask(plan, 2, one, 2, true, w, moves) == Said::kKnown && m.runs == before + 1);
  }
  {  // More than an answer has room for: refused, whatever the draw.
    AlphaPlan big = plan;
    for (uint32_t i = 0; i < AlphaMemo::kConstants; ++i)
      big.pixel_reads.TakeConstant(20 + i, 1);
    AlphaPlan wide = plan;
    for (uint32_t i = 0; i < 12; ++i)
      wide.pixel_reads.TakeConstant(20 + i, 15);
    AlphaPlan many = plan;
    for (uint32_t i = 0; i < AlphaMemo::kElements; ++i)
      many.vertex_reads.TakeElement(3, uint8_t(i), 1);
    Memo m;
    AlphaWritten w;
    bool moves;
    uint32_t pair = 0;
    for (const AlphaPlan *p : {&big, &wide, &many})
      CHECK(m.Ask(*p, pair++, one, 1, true, w, moves) == Said::kPair && !m.runs);
  }
  // Frames of draws: every answer against one worked out.
  uint64_t asked = 0, waited = 0, again = 0;
  for (int run = 0; run < 60; ++run) {
    Memo m;
    std::vector<Scene> scenes(size_t(1 + Rnd(60)));
    std::vector<uint32_t> pair, still;
    for (Scene &s : scenes) {
      s.vertex[7][3] = float(Rnd(4)) * 0.25f;
      s.pixel[9][1] = float(1 + Rnd(3)) * 0.25f;
      s.texel = {float(1 + Rnd(3)) * 0.25f, 1};
      s.element[3] = {float(Rnd(3)) * 0.5f, 1};
      s.multisampled = Rnd(2);
      pair.push_back(uint32_t(Rnd(30)));
      still.push_back(Rnd(3) != 0);
    }
    const uint32_t start = Rnd(2) ? 1000u : 0xFFFFFFF0u;  // (over the count's end too)
    for (uint32_t f = 0; f < 40; ++f)
      for (size_t i = 0; i < scenes.size(); ++i) {
        Scene &s = scenes[i];
        if (!still[i] && !Rnd(3))
          s.vertex[7][3] = Real(0.1, 1);
        if (!Rnd(40))
          s.pixel[9][0] = Real(0.1, 1);  // (nobody reads it)
        AlphaWritten w;
        bool moves;
        const uint64_t before = m.runs;
        const Said said = m.Ask(plan, pair[i], s, start + f, true, w, moves);
        CHECK(moves && (said == Said::kKnown || said == Said::kWaits));
        ++asked;
        waited += said == Said::kWaits;
        if (said == Said::kKnown)
          CHECK(SameBits(w, Memo::Fresh(plan, s)));
        again += still[i] && f > 1 ? m.runs - before : 0;
      }
    CHECK(m.memo.made == m.runs);
  }
  CHECK_COST(waited == 0 && asked > 20000);  // (few tries were for nothing: nobody had to wait)
  CHECK_COST(again * 2000 < asked);          // (what stands is worked out in its first frames only, whatever moves beside it)
  {  // A pair whose numbers are new at every draw: its first tries, then one every few frames; beside it one that stands.
    Memo m;
    AlphaWritten w;
    bool moves;
    uint64_t late = 0, stood = 0;
    for (uint32_t f = 1; f <= 1000; ++f) {
      Scene s = one;
      for (int d = 0; d < 5; ++d) {
        s.vertex[7][3] = float(f * 5 + uint32_t(d)) / 8192.0f;
        const uint64_t before = m.runs;
        const Said said = m.Ask(plan, 0, s, f, true, w, moves);
        CHECK(moves && (said == Said::kWaits ? m.runs == before : said == Said::kKnown && SameBits(w, Memo::Fresh(plan, s))));
        late += f > 100 ? m.runs - before : 0;
      }
      const uint64_t before = m.runs;
      CHECK(m.Ask(plan, 0, one, f, true, w, moves) == Said::kKnown && SameBits(w, Memo::Fresh(plan, one)));  // (the same shaders: kept)
      stood += m.runs - before;
    }
    CHECK_COST(late >= 900 / AlphaTries::kFrames - 1 && late <= 900 / AlphaTries::kFrames + 1 && stood == 1);
    // It stands from now on: found within a few frames, and never lost again.
    Scene s = one;
    s.vertex[7][3] = 0.3f;
    uint32_t first = 0;
    for (uint32_t f = 1001; f <= 1100; ++f)
      if (m.Ask(plan, 0, s, f, true, w, moves) == Said::kKnown)
        first = first ? first : f;
      else
        CHECK(!first);
    CHECK(first && first <= 1001 + AlphaTries::kFrames);
  }
  {  // Numbers new in every frame that several draws share: worked out once a frame, and that goes on.
    Memo m;
    AlphaWritten w;
    bool moves;
    for (uint32_t f = 1; f <= 1000; ++f) {
      Scene s = one;
      s.vertex[7][3] = float(f) / 8192.0f;
      for (int d = 0; d < 3; ++d)
        CHECK(m.Ask(plan, 0, s, f, true, w, moves) == Said::kKnown && SameBits(w, Memo::Fresh(plan, s)));
    }
    CHECK(m.runs == 1000 && m.memo.waited == 0);
  }
  {  // One scene after another, each with more answers than fit beside the last one's: the new one's find their places, though some of its draws
     // stand in every fourth frame only, and beside them others move at every draw.
    Memo m;
    uint64_t late = 0, drawn = 0;
    uint32_t f = 1;
    for (int scene = 0; scene < 6; ++scene) {
      const int still = scene & 1 ? 300 : 900;
      for (int i = 0; i < 80; ++i, ++f)
        for (int d = 0; d < still + 60; ++d) {
          if (d % 3 == 0 && d < still && (f + uint32_t(d)) % 4)
            continue;
          Scene s = one;
          s.vertex[7][3] = d < still ? float(scene * 1000 + d + 1) / 8192.0f : float(rng() % 1000003 + 8192) / 8192.0f;
          AlphaWritten w;
          bool moves;
          const uint64_t before = m.runs;
          const Said said = m.Ask(plan, uint32_t(d < still ? d % 30 : 30 + 60 * scene + d - still), s, f, true, w, moves);
          CHECK(said == Said::kWaits || (said == Said::kKnown && SameBits(w, Memo::Fresh(plan, s))));
          if (d < still && (scene & 1) && i >= 40)
            ++drawn, late += m.runs != before || said == Said::kWaits;
        }
    }
    std::printf("kept: %llu of %llu draws of the later scenes without an answer\n", (unsigned long long)late, (unsigned long long)drawn);
    CHECK_COST(drawn > 20000 && late * 100 < drawn);
  }
  {  // More pairs and more answers than there is room for: still the right ones.
    Memo m;
    for (uint32_t i = 0; i < 20000; ++i) {
      Scene s = one;
      s.vertex[7][3] = float(Rnd(3)) / 16.0f;
      AlphaWritten w;
      bool moves;
      const Said said = m.Ask(plan, uint32_t(Rnd(i < 10000 ? 900 : 1300)), s, i / 50, true, w, moves);
      CHECK(said == Said::kKnown && SameBits(w, Memo::Fresh(plan, s)));
      CHECK(i != 9999 || (m.memo.asks > 850 && m.memo.asks <= 900));  // (each pair described once while they have room)
    }
    CHECK_COST(m.memo.kept > 2000 && m.memo.asks > 1300);
  }
  {  // Every part of an ask's name counts.
    AlphaMemo m;
    const int x = 0, y = 0;
    const auto of = [&](uint64_t vs, uint64_t ps, const void *entry, uint32_t declaration) {
      return m.AskOf(vs, ps, entry, declaration, [](AlphaMemo::Ask &) {}).serial;
    };
    const uint64_t first = of(1, 2, &x, 3);
    CHECK(first == 1 && of(2, 2, &x, 3) == 2 && of(1, 1, &x, 3) == 3 && of(1, 2, &y, 3) == 4 && of(1, 2, &x, 4) == 5 && of(1, 2, &x, 3) == first);
  }
  AlphaTries t;
  for (uint32_t i = 0; i < AlphaTries::kMost; ++i)
    CHECK(t.Take(5));
  CHECK(!t.Take(5) && t.Take(5 + AlphaTries::kFrames) && !t.Take(5 + AlphaTries::kFrames));
  t.Back();
  CHECK(t.left == 1);
  for (int i = 0; i < 200; ++i)
    t.Back();
  CHECK(t.left == AlphaTries::kMost);
  std::printf("kept: %llu draws asked, %llu that stood worked out again\n", (unsigned long long)asked, (unsigned long long)again);
}

// The forms games use: texture alpha times vertex alpha times a constant, and a colour passed through.
static void Forms() {
  const std::vector<uint32_t> links = {Link(5, 0, 0), Link(10, 0, 1)};
  const auto vcode = Container({{Fetch(1, kFetchXyzw), true, 5, 0}, {Fetch(2, kFetchXyzw), true, 10, 0}, {Alu(cover::kMax, 0, 15, {1}, {1}, {0}, true), false},
                                {Alu(cover::kMul, 1, 15, {2}, {7, false}, {0}, true), false}}, {}, 1, kVertex, 1, links);
  const auto pcode = Container({{TexFetch(0, 0, 0), true}, {Alu(cover::kMul, 0, 15, {0}, {1}, {0}, true), false}}, {}, 1, kPixel, 1, links);
  const auto through = Container({{Alu(cover::kMax, 0, 15, {1}, {1}, {0}, true), false}}, {}, 1, kPixel, 1, links);
  const auto vs = ScanStraightShader(vcode.data()), ps = ScanStraightShader(pcode.data()), pass = ScanStraightShader(through.data());
  CHECK(vs && ps && pass);
  const AlphaPlan both = MakeAlphaPlan(vs, ps), colour = MakeAlphaPlan(vs, pass);
  CHECK(both.why == AlphaPlan::kFine && colour.why == AlphaPlan::kFine && both.textures == 1 && !colour.textures && both.elements);
  CHECK(both.vertex.size() == 2 && both.inputs.size() == 1);  // (nothing of the coordinate)
  const auto ask = [&](const AlphaPlan &p, AlphaWritten texel, AlphaWritten vertex, float constant, bool multisampled) {
    return AlphaOf(p, multisampled, [&](uint32_t reg, float f[4]) { CHECK(reg == 7); std::fill(f, f + 4, constant); return true; },
                   [](uint32_t, float *) { return false; },
                   [&](uint32_t, uint32_t, AlphaWritten out[4]) { std::fill(out, out + 4, vertex); return vertex.lo <= vertex.hi; },
                   [&](uint32_t, AlphaWritten &out) { out = texel; return texel.lo <= texel.hi; });
  };
  const uint32_t greater = 8 | 4;
  CHECK(!AlphaMayDrop(greater, 0.0f, ask(both, {1, 1}, {1, 1}, 1, true)));
  CHECK(!AlphaMayDrop(greater, 0.0f, ask(both, {0.1f, 1}, {0.2f, 0.4f}, 0.3f, true)));
  CHECK(!AlphaMayDrop(greater, 0.9f, ask(both, {1, 1}, {1, 1}, 1, true)));
  CHECK(AlphaMayDrop(greater, 0.0f, ask(both, {0, 1}, {1, 1}, 1, true)));
  CHECK(AlphaMayDrop(greater, 0.0f, ask(both, {1, 1}, {0, 1}, 1, true)));
  CHECK(AlphaMayDrop(greater, 0.0f, ask(both, {1, 1}, {1, 1}, 0, true)));
  CHECK(AlphaMayDrop(greater, 1.0f, ask(both, {1, 1}, {1, 1}, 1, true)));
  CHECK(AlphaMayDrop(greater, 0.0f, ask(both, {1, 0}, {1, 1}, 1, true)));  // (not known)
  CHECK(AlphaMayDrop(greater, 0.0f, ask(both, {1, 1}, {1, 0}, 1, true)));
  CHECK(!AlphaMayDrop(greater, 0.0f, ask(colour, {1, 0}, {0.5f, 0.5f}, 1, true)));
  // Shaders and pairs that are no use: a kill, a depth of its own, an interpolator the vertex shader does not write.
  auto killer = Alu(cover::kMax, 1, 15, {1}, {1});
  killer[2] = (killer[2] & ~(31u << 24)) | 25u << 24;
  CHECK(!ScanStraightShader(Container({{killer, false}, {Alu(cover::kMax, 0, 15, {1}, {1}, {0}, true), false}}, {}, 1, kPixel, 1, links).data()));
  CHECK(!ScanStraightShader(Container({{Alu(cover::kMax, 61, 1, {1}, {1}, {0}, true), false}, {Alu(cover::kMax, 0, 15, {1}, {1}, {0}, true), false}}, {}, 1,
                                      kPixel, 1, links).data()));
  const auto short_vs = Container({{Fetch(1, kFetchXyzw), true, 5, 0}, {Alu(cover::kMax, 0, 15, {1}, {1}, {0}, true), false}}, {}, 1, kVertex, 1, {Link(5, 0, 0)});
  CHECK(MakeAlphaPlan(ScanStraightShader(short_vs.data()), pass).why == AlphaPlan::kInput);
  CHECK(MakeAlphaPlan(nullptr, pass).why == AlphaPlan::kVertexShader && MakeAlphaPlan(vs, nullptr).why == AlphaPlan::kPixelShader);
  // An element whose place is worked out is not one of the draw's own.
  const auto indexed = Container({{Alu(cover::kMul, 0, 1, {0}, {7, false}), false}, {Fetch(2, kFetchXyzw), true, 10, 0},
                                  {Alu(cover::kMax, 1, 15, {2}, {2}, {0}, true), false}}, {}, 1, kVertex, 1, links);
  CHECK(MakeAlphaPlan(ScanStraightShader(indexed.data()), pass).why == AlphaPlan::kOperation);
}

// Stored texels: the range against every texel decoded.
static void Stores() {
  int opaque = 0, holes = 0;
  for (int n = 0; n < 60000; ++n) {
    const AlphaStore store = AlphaStore(1 + Rnd(4));
    const size_t block = store == AlphaStore::kLast8 ? 4 : store == AlphaStore::kBc1 ? 8 : 16;
    std::vector<uint8_t> row(block * size_t(1 + Rnd(4)));
    const int style = Rnd(4);  // how likely it is opaque
    for (uint8_t &b : row)
      b = style == 0 ? 255 : uint8_t(rng());
    if (style == 1)
      for (size_t i = 0; i + 8 <= row.size(); i += block) {
        const uint8_t a = uint8_t(Rnd(256));
        row[i] = a;
        row[i + 1] = Rnd(2) ? a : uint8_t(Rnd(256));
        for (int k = 2; k < 8; ++k)
          row[i + size_t(k)] = Rnd(3) ? 0 : uint8_t(rng());
      }
    int lo = 255, hi = 0;
    for (size_t i = 0; i < row.size(); i += block) {
      const uint8_t *const b = &row[i];
      uint64_t bits;
      if (store == AlphaStore::kLast8) {
        lo = std::min<int>(lo, b[3]);
        hi = std::max<int>(hi, b[3]);
        continue;
      }
      std::memcpy(&bits, b, 8);
      for (int t = 0; t < 16; ++t) {
        int a = 255;
        if (store == AlphaStore::kBc1) {
          const int c0 = b[0] | b[1] << 8, c1 = b[2] | b[3] << 8;
          a = c0 <= c1 && ((bits >> (32 + 2 * t)) & 3) == 3 ? 0 : 255;
        } else if (store == AlphaStore::kBc2) {
          a = int((bits >> (4 * t)) & 15) * 17;
        } else {
          const int i3 = int((bits >> (16 + 3 * t)) & 7);
          a = i3 == 0 ? b[0] : i3 == 1 ? b[1] : b[0] > b[1] ? ((8 - i3) * b[0] + (i3 - 1) * b[1]) / 7
              : i3 == 6 ? 0 : i3 == 7 ? 255 : ((6 - i3) * b[0] + (i3 - 1) * b[1]) / 5;
        }
        lo = std::min(lo, a);
        hi = std::max(hi, a);
      }
    }
    AlphaRange range;
    AlphaOfRow(store, row.data(), row.size(), range);
    CHECK(range.any() && range.lo <= lo && range.hi >= hi);
    // Nothing given away: a zero is only told where one can be, and what is all opaque is known to be.
    CHECK(store == AlphaStore::kBc3 ? range.lo == 0 ? lo == 0 || std::min(row[0], row[1]) == 0 || row.size() > 16 : true : range.lo == lo);
    // (BC3 is told by its blocks' two ends, though none of the texels may take the lower one.)
    bool ends = true;
    for (size_t i = 0; i < row.size() && store == AlphaStore::kBc3; i += block)
      ends &= row[i] == 255 && row[i + 1] == 255;
    CHECK(lo != 255 || range.lo == 255 || !ends);
    opaque += lo == 255;
    holes += lo == 0;
  }
  CHECK(opaque > 5000 && holes > 5000);
  AlphaRange none;
  CHECK(!none.any());
}

// A vertex element's range against each vertex decoded.
static void Elements() {
  int told = 0, unknown = 0;
  for (int n = 0; n < 20000; ++n) {
    const uint32_t words = uint32_t(Rnd(5)), stride = 4 * uint32_t(std::max(words, 1u) + uint32_t(Rnd(4)));
    const uint32_t offset = 4 * uint32_t(Rnd(int(stride / 4 - std::max(words, 1u)) + 1)), count = 1 + uint32_t(Rnd(9));
    const bool is_signed = Rnd(2), is_integer = Rnd(2);
    uint8_t swizzle[4], data[9 * 32];
    for (uint8_t &c : swizzle)
      c = uint8_t(Rnd(8) ? Rnd(int(words ? words : 4u)) : 4 + Rnd(2));
    for (uint32_t i = 0; i < count * stride; i += 4) {
      const uint32_t w = words ? std::bit_cast<uint32_t>(Rnd(60) ? Real(-3, 3) : std::numeric_limits<float>::quiet_NaN()) : uint32_t(rng());
      for (int b = 0; b < 4; ++b)
        data[i + uint32_t(b)] = uint8_t(w >> (24 - 8 * b));
    }
    AlphaWritten out[4];
    CHECK(ElementBounds(data, count, stride, offset, words, is_signed, is_integer, swizzle, out));
    for (int i = 0; i < 4; ++i) {
      float lo = 1e9f, hi = -1e9f;
      bool finite = true;
      for (uint32_t v = 0; v < count; ++v) {
        const uint8_t *const at = data + v * stride + offset;
        float f = swizzle[i] == 5 ? 1.0f : 0.0f;
        if (swizzle[i] < 4 && words) {
          f = std::bit_cast<float>(cover::Be32(at + 4 * swizzle[i]));
        } else if (swizzle[i] < 4) {
          const uint8_t b = uint8_t(cover::Be32(at) >> (8 * swizzle[i]));
          f = is_signed ? float(int8_t(b)) : float(b);
          if (!is_integer)
            f = is_signed ? std::max(f / 127.0f, -1.0f) : f / 255.0f;
        }
        finite &= std::isfinite(f);
        lo = std::min(lo, f);
        hi = std::max(hi, f);
      }
      if (finite)
        CHECK(out[i].lo == lo && out[i].hi == hi);
      else
        CHECK(!(out[i].lo <= out[i].hi));
      ++(finite ? told : unknown);
    }
  }
  CHECK(told > 10000 && unknown > 500);
  const uint8_t none[16] = {}, wide[4] = {0, 1, 2, 3}, first[4] = {0, 0, 0, 0};
  AlphaWritten out[4];
  CHECK(ElementBounds(none, 1, 8, 4, 1, false, false, first, out) && !ElementBounds(none, 1, 8, 8, 1, false, false, first, out) && !ElementBounds(none, 0, 8, 0, 1, false, false, wide, out) &&
        !ElementBounds(none, 1, 8, 0, 2, false, false, wide, out) && !ElementBounds(none, 1, 16, 0, 5, false, false, wide, out));
}

int main(int argc, char **argv) {
  if (argc > 1) {
    std::vector<std::pair<std::string, std::shared_ptr<const StraightShader>>> vs, ps;
    for (int i = 1; i < argc; ++i) {
      std::ifstream f(argv[i], std::ios::binary);
      const std::vector<char> b{std::istreambuf_iterator<char>(f), {}};
      if (b.size() < 64)
        continue;
      const auto *const c = reinterpret_cast<const uint8_t *>(b.data());
      ((c[3] & 1) ? vs : ps).push_back({argv[i], ScanStraightShader(c)});
    }
    for (const auto *list : {&vs, &ps})
      for (const auto &[name, s] : *list) {
        if (!s) {
          std::printf("%s: not a straight line\n", name.c_str());
          continue;
        }
        if (list == &vs)
          continue;
        for (const auto &[vname, v] : vs) {
          const AlphaPlan p = MakeAlphaPlan(v, s);
          if (p.why == AlphaPlan::kFine || ps.size() * vs.size() < 100)
            std::printf("%s with %s: %d (%zu + %zu instructions, textures %X, elements %d)\n", name.c_str(), vname.c_str(), int(p.why),
                        p.pixel.size(), p.vertex.size(), p.textures, int(p.elements));
          if (p.why == AlphaPlan::kFine) {
            for (const bool pixel : {false, true})
              for (const AlphaReads::Constant &c : (pixel ? p.pixel_reads : p.vertex_reads).constants)
                std::printf("  %cc%u:%X", pixel ? 'p' : 'v', c.reg, c.components);
            for (const AlphaReads::Element &e : p.vertex_reads.elements)
              std::printf("  element %u.%u:%X", e.usage, e.usage_index, e.components);
            std::printf("  (%u registers)\n", p.registers);
          }
        }
      }
    return 0;
  }
  Forms();
  Kept();
  Stores();
  Elements();
  RandomPairs(60000);
  std::printf("alpha_rule_test: %s\n", fails ? "FAILED" : "all passed");
  return fails != 0;
}
