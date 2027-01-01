// Port 1538: render/unseen_rule.h. Pixel shaders of a depth of field's kind, put together here, with random constants: for every depth of the
// interval the rule gives, the shader itself (run in floats, multiply and add fused or not) must give the same colour to the bit whatever
// the blurred texture holds; and the interval may not miss more than a sliver of the depths where that is so. The reach of a blur's taps
// against a linear filter's own texels.
//   clang++ -std=c++20 -O2 -ffp-contract=off -I app/src/renut_engine/gpu tools/tests/unseen_rule_test.cpp
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <random>

#include "render/unseen_rule.h"
#include "xenos_words.h"

using namespace renut::gpu;

static int fails = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAILED line %d: %s\n", __LINE__, #c); if (++fails > 40) std::exit(1); } } while (0)

using Constants = std::function<bool(uint32_t, float *)>;
constexpr uint32_t kPixel = 0x102A1100u;
constexpr uint32_t kSharp = 0, kSoft = 1, kDepth = 2;

// The shader in plain floats, as a GPU runs it.
static void Shade(const PixelProgram &p, const Constants &constant, const float texel[3][4], bool fused, float out[4]) {
  float r[64][4] = {}, ps = 0;
  const auto mad = [&](float a, float b, float c) { return fused ? std::fma(a, b, c) : a * b + c; };
  const auto sat = [](float v) { return v > 0 ? v < 1 ? v : 1.0f : 0.0f; };
  for (const auto &in : p.code) {
    if (in.fetch) {
      const float *const t = texel[(in.w[0] >> 20) & 31];
      for (int i = 0; i < 4; ++i)
        if (const uint32_t s = (in.w[1] >> (3 * i)) & 7; s < 4)
          r[(in.w[0] >> 12) & 63][i] = t[s];
        else if (s == 4 || s == 5)
          r[(in.w[0] >> 12) & 63][i] = s == 5;
      continue;
    }
    const cover::Alu a(in.w);
    float s[3][4], v[4] = {};
    for (int k = 0; k < 3; ++k) {
      float f[4] = {};
      if (a.temp(k)) {
        std::copy(r[a.reg(k) & 63], r[a.reg(k) & 63] + 4, f);
      } else if (!constant(a.reg(k), f)) {
        for (const auto &l : p.literals)
          if (l.reg == a.reg(k))
            std::copy(l.value, l.value + 4, f);
      }
      for (uint32_t i = 0; i < 4; ++i)
        s[k][i] = (a.negate(k) ? -1.0f : 1.0f) * f[((a.swizzle(k) >> (2 * i)) + i) & 3];
    }
    for (int i = 0; i < 4; ++i) {
      switch (a.vector_op()) {
      case cover::kAdd: v[i] = s[0][i] + s[1][i]; break;
      case cover::kMul: v[i] = s[0][i] * s[1][i]; break;
      case cover::kMax: v[i] = std::max(s[0][i], s[1][i]); break;
      case cover::kMin: v[i] = std::min(s[0][i], s[1][i]); break;
      case cover::kMad: v[i] = mad(s[0][i], s[1][i], s[2][i]); break;
      default: v[i] = NAN; break;
      }
      if (a.vector_saturate())
        v[i] = sat(v[i]);
    }
    float c = ps;
    switch (a.scalar_op()) {
    case cover::kAdds: c = s[2][3] + s[2][0]; break;
    case cover::kMuls: c = s[2][3] * s[2][0]; break;
    case cover::kAddsPrev: c = s[2][3] + ps; break;
    case cover::kRetainPrev: break;
    default: c = NAN; break;
    }
    if (a.scalar_saturate())
      c = sat(c);
    ps = c;
    float *const vd = a.exports() ? out : r[a.vector_dest()], *const sd = a.exports() ? out : r[a.scalar_dest()];
    for (uint32_t i = 0; i < 4; ++i) {
      if ((a.vector_writes() >> i) & 1)
        vd[i] = v[i];
      if ((a.scalar_writes() >> i) & 1)
        sd[i] = c;
      if ((a.ones() >> i) & 1)
        vd[i] = 1;
    }
  }
}

static Words Sat(Words w) { w[0] |= 1u << 24; return w; }
static Words Adds(Words w, Src c, uint32_t dst, uint32_t mask) {  // beside a vector half: dst.mask = c.w + c.x
  w[0] = (w[0] & ~(63u << 8 | 15u << 20 | 63u << 26)) | dst << 8 | mask << 20;
  w[1] = (w[1] & ~(255u | 1u << 24)) | c.swizzle | uint32_t(c.negate) << 24;
  w[2] = (w[2] & ~(255u | 1u << 29)) | c.reg | uint32_t(c.temp) << 29;
  return w;
}

// The forms. The depth in r0.z, the sharp picture in r2, the soft one in r1, k in r3.
static std::vector<std::vector<uint8_t>> Mixes() {
  const uint32_t x = Swz(0, 0, 0, 0), y = Swz(1, 1, 1, 1), z = Swz(2, 2, 2, 2);
  const std::vector<uint32_t> in = {Link(5, 0, 0)};
  const Code depth = {TexFetch(3, 0, kDepth, 0, 0 | 7 << 3 | 7 << 6 | 7 << 9), true}, soft = {TexFetch(1, 0, kSoft), true},
             sharp = {TexFetch(2, 0, kSharp), true};
  const auto make = [&](std::vector<Code> rest) {
    std::vector<Code> code = {depth, soft, sharp};
    code.insert(code.end(), rest.begin(), rest.end());
    return Container(code, {{256 + 255, {1, 0, 0.5f, 2}}}, 1, kPixel, 1, in);
  };
  std::vector<std::vector<uint8_t>> v;
  // As Beautiful Katamari's: z = 1 - depth, k = sat(z * c0.x + c0.y) + sat(z * c0.z + c0.w), out = (soft - sharp) * k + sharp.
  const Code from_one = {Alu(cover::kAdd, 3, 4, {3, true, x, true}, {255, false, x}), false};
  const Code two = {Sat(Alu(cover::kMad, 3, 3, {3, true, z}, {0, false, Swz(0, 2, 0, 0)}, {0, false, Swz(1, 3, 0, 0)})), false};
  const Code difference = {Alu(cover::kAdd, 1, 15, {1}, {2, true, kXyzw, true}), false};
  const Code sum = {Adds(Alu(cover::kMax, 1, 0, {1}, {1}), {3, true, Swz(1, 1, 1, 0)}, 3, 4), false};  // r3.z = r3.x + r3.y
  v.push_back(make({from_one, two, difference, sum, {Alu(cover::kMad, 0, 15, {1}, {3, true, z}, {2}, true), false}}));
  // out = soft * k + sharp * (1 - k)
  v.push_back(make({from_one, two, sum, {Alu(cover::kAdd, 3, 8, {3, true, z, true}, {255, false, x}), false},
                    {Alu(cover::kMul, 1, 15, {1}, {3, true, z}), false},
                    {Alu(cover::kMad, 0, 15, {2}, {3, true, Swz(3, 3, 3, 3)}, {1}, true), false}}));
  // k = max(z * c0.x + c0.y, 0) alone (c254: zeros nobody gives), no upper end
  v.push_back(make({from_one, {Alu(cover::kMad, 3, 4, {3, true, z}, {0, false, x}, {0, false, y}), false},
                    {Alu(cover::kMax, 3, 4, {3, true, z}, {255, false, y}), false}, difference,
                    {Alu(cover::kMad, 0, 15, {1}, {3, true, z}, {2}, true), false}}));
  // k = min(the two): 0 on both sides of a band, two runs of depths to choose from
  v.push_back(make({from_one, two, {Alu(cover::kMin, 3, 4, {3, true, x}, {3, true, y}), false}, difference,
                    {Alu(cover::kMad, 0, 15, {1}, {3, true, z}, {2}, true), false}}));
  return v;
}

static bool SameBits(const float *a, const float *b) {
  for (int i = 0; i < 4; ++i)
    if (!(a[i] == b[i]))  // (0 and -0 are one colour)
      return false;
  return true;
}

static void Depths() {
  std::mt19937 rng(1538);
  const auto real = [&](double a, double b) { return float(std::uniform_real_distribution<double>(a, b)(rng)); };
  int found = 0, none = 0, wide = 0;
  double missed = 0;
  int form = 0;
  for (const auto &container : Mixes()) {
    ++form;
    const auto p = ScanPixelProgram(container.data());
    CHECK(p != nullptr);
    if (!p)
      continue;
    CHECK(p->textures == 7u && p->coordinate == 0);
    for (int run = 0; run < 2000; ++run) {
      // The near blur ends at 'a' of 1 - depth, the far one begins at 'b'; some never do, some overlap.
      const float a = real(-0.2, 1.1), b = real(-0.2, 1.1), sa = std::exp(real(0, 8)), sb = std::exp(real(0, 8));
      const float c[4] = {sa, -sa * a, -sb, sb * b};
      // The band gone (then it is unseen everywhere, each part for another reason: only the parts are proven) or too thin for the steps below.
      const bool apart = form == 4 && b < a + 0.01f;
      const Constants constant = [&](uint32_t r, float *f) { return r == 0 ? (std::copy(c, c + 4, f), true) : false; };
      float lo, hi;
      UnseenDepths(*p, constant, kSoft, kDepth, lo, hi);
      const auto depends = [&](float d) {
        bool other = false;
        for (int fused = 0; fused < 2; ++fused) {
          float t[3][4], first[4], next[4];
          for (int n = 0; n < 3; ++n) {
            for (int i = 0; i < 4; ++i) {
              t[kSharp][i] = n ? t[kSharp][i] : float(rng() % 256) / 255.0f;
              t[kSoft][i] = n ? float(n - 1) : float(rng() % 256) / 255.0f;
              t[kDepth][i] = i ? NAN : d;
            }
            Shade(*p, constant, t, fused, n ? next : first);
            other |= n && !SameBits(first, next);
          }
        }
        return other;
      };
      // The longest run of depths without the soft picture, looked for by brute force.
      constexpr int kSteps = 256;
      int longest = 0, length = 0;
      for (int i = 0; i <= kSteps; ++i) {
        length = depends(float(i) / kSteps) ? 0 : length + 1;
        longest = std::max(longest, length);
      }
      if (lo > hi) {
        ++none;
        CHECK(longest <= 8 || apart);  // (its ends are drawn in by up to 0.01)
        continue;
      }
      ++found;
      CHECK(lo >= 0 && hi <= 1);
      CHECK(UnseenBetween(*p, constant, kSoft, kDepth, lo - 4.7683716e-7f, hi + 4.7683716e-7f));  // room for a filter's rounding
      wide += hi - lo > 0.25f;
      for (int i = 0; i < 24; ++i) {
        const float d = i == 0 ? lo : i == 1 ? hi : i == 2 ? lo - 4.7e-7f : i == 3 ? hi + 4.7e-7f : real(lo, hi);
        CHECK(!depends(d));
      }
      const double miss = double(longest - 1) / kSteps - (hi - lo);
      if (!apart)
        missed = std::max(missed, miss);
      CHECK(miss < 0.001 + 1.0 / kSteps || apart);
    }
    // Which picture is asked about matters, and the depth must be the depth.
    const Constants flat = [](uint32_t r, float *f) { f[0] = f[2] = 0, f[1] = f[3] = -1; return r == 0; };
    float lo, hi;
    UnseenDepths(*p, flat, kSoft, kDepth, lo, hi);
    CHECK(lo == 0.0f && hi == 1.0f);
    UnseenDepths(*p, flat, kSharp, kDepth, lo, hi);
    CHECK(lo > hi);
    UnseenDepths(*p, flat, kSoft, 5, lo, hi);
    CHECK(lo > hi);
    UnseenDepths(*p, flat, kSoft, kSoft, lo, hi);
    CHECK(lo > hi);
    UnseenDepths(*p, [](uint32_t, float *) { return false; }, kSoft, kDepth, lo, hi);
    CHECK(lo > hi);
  }
  CHECK(form == 4 && found > 2000 && none > 500 && wide > 700);
  std::printf("depths: %d intervals, %d without one, %d wider than a quarter; at most %.4f of the depths missed\n", found, none, wide, missed);
}

static void Shaders() {
  const std::vector<uint32_t> in = {Link(5, 0, 0)};
  const uint32_t x = Swz(0, 0, 0, 0);
  const auto scan = [&](std::vector<Code> code, uint32_t outputs = 1, uint32_t exec = 1, uint32_t flags = kPixel) {
    return ScanPixelProgram(Container(code, {}, exec, flags, 1, in, outputs).data());
  };
  const auto mov = [](Src s) { return Alu(cover::kMax, 0, 15, s, s, {0}, true); };
  const Code fetch = {TexFetch(1, 0, 3), true};
  CHECK(scan({fetch, {mov({1}), false}}));
  CHECK(!scan({fetch, {mov({1}), false}}, 3));                                                       // two colours
  CHECK(!scan({fetch, {mov({1}), false}, fetch, fetch, fetch, fetch, {mov({1}), false}}, 1, 3));     // a predicated exec
  CHECK(!scan({fetch, {mov({1}), false}}, 1, 1, 0x102A1101u));                                       // a vertex shader
  CHECK(!scan({{TexFetch(1, 0, 3, 1), true}, {mov({1}), false}}));                                   // an offset
  CHECK(!scan({{TexFetch(1, 0, 3, 0, 0x688, 4), true}, {mov({1}), false}}));                         // a bias
  for (uint32_t op : {20u, 23u, 24u, 27u, 29u})
    CHECK(!scan({fetch, {Alu(op, 2, 15, {1}, {1}), false}, {mov({1}), false}}));                     // predicates, kills, the address
  for (uint32_t op : {23u, 27u, 33u, 35u, 39u})
    CHECK(!scan({fetch, {Alu(cover::kMax, 2, 0, {1}, {1}, {1}, false, op, 2, 1), false}, {mov({1}), false}}));
  Words w = mov({1});
  w[1] |= 1u << 28;
  CHECK(!scan({fetch, {w, false}}));  // a predicate on it
  w = Alu(cover::kMax, 61, 15, {1}, {1}, {0}, true);
  CHECK(!scan({fetch, {w, false}, {mov({1}), false}}));  // the depth's export
  // A mix by a mask the depth has no say in, a soft picture read beside its place, an operation nobody runs: never unseen.
  const Code depth = {TexFetch(3, 0, kDepth), true}, soft = {TexFetch(1, 0, kSoft), true}, sharp = {TexFetch(2, 0, kSharp), true};
  const auto unseen = [&](std::vector<Code> code) {
    const auto p = scan(code);
    CHECK(p != nullptr);
    float lo = 1, hi = 0;
    if (p)
      UnseenDepths(*p, [](uint32_t, float *f) { f[0] = f[2] = 0, f[1] = f[3] = -1; return true; }, kSoft, kDepth, lo, hi);
    return lo <= hi;
  };
  const Code k = {Sat(Alu(cover::kMad, 3, 15, {3, true, x}, {0, false, x}, {0, false, Swz(1, 1, 1, 1)})), false};  // sat(0 * z - 1)
  const Code mix = {Alu(cover::kMad, 0, 15, {1}, {3}, {2}, true), false};
  CHECK(unseen({depth, soft, sharp, k, mix}));
  CHECK(!unseen({depth, soft, sharp, mix}));
  CHECK(!unseen({depth, soft, sharp, k, {Alu(cover::kAdd, 0, 15, {1}, {2}, {0}, true), false}}));
  CHECK(!unseen({depth, soft, sharp, k, {Alu(8, 1, 15, {1}, {1}), false}, mix}));  // frc of it: not run, so not known finite
  CHECK(!unseen({depth, {Alu(cover::kAdd, 4, 15, {0}, {9, false}), false}, {TexFetch(1, 4, kSoft), true}, sharp, k, mix}));
  CHECK(!unseen({{TexFetch(3, 0, kDepth, 0, 0x688), true}, soft, sharp,
                 {Sat(Alu(cover::kMad, 3, 15, {3, true, Swz(1, 1, 1, 1)}, {0, false, x}, {0, false, Swz(1, 1, 1, 1)})), false}, mix}));  // another part of the depth
}

static void Reaches() {
  std::mt19937 rng(153);
  const auto real = [&](double a, double b) { return std::uniform_real_distribution<double>(a, b)(rng); };
  const std::vector<uint32_t> in = {Link(5, 0, 1)};
  int larger = 0;
  for (int run = 0; run < 20000; ++run) {
    const int taps = 1 + int(rng() % 5), w = 16 << (rng() % 8), h = 720;
    std::vector<Code> code;
    float at[5][2];
    for (int t = 0; t < taps; ++t) {
      at[t][0] = float((rng() & 1 ? real(-4, 4) : (int(rng() % 17) - 8) * 0.5) / w);
      at[t][1] = float((rng() & 1 ? real(-4, 4) : (int(rng() % 17) - 8) * 0.5) / h);
      code.push_back({Alu(cover::kAdd, 2 + t, 3, {1}, {4u + t, false}), false});
    }
    for (int t = 0; t < taps; ++t)
      code.push_back({TexFetch(2 + t, 2 + t, 3), true});
    code.push_back({Alu(cover::kMax, 0, 15, {2}, {2}, {0}, true), false});
    const auto p = ScanPixelProgram(Container(code, {}, 1, kPixel, 1, in).data());
    CHECK(p != nullptr);
    Taps t;
    if (!p)
      continue;
    CHECK(TapsOf(*p, [&](uint32_t r, float *f) { return r >= 4 ? (f[0] = at[r - 4][0], f[1] = at[r - 4][1], f[2] = f[3] = 0, true) : false; }, t));
    CHECK(t.slots == 8u);
    const int rx = TapReach(t.x[3], float(w)), ry = TapReach(t.y[3], float(h));
    int need_x = 0, need_y = 0;
    for (int k = 0; k < taps; ++k)
      for (int axis = 0; axis < 2; ++axis) {
        const int size = axis ? h : w, pixel = 5 + int(rng() % 6);
        // Where the GPU looks: the coordinate rounded to a float, then to 1/256 of a texel.
        const float u = float((pixel + 0.5) / size) + at[k][axis];
        const double place = std::floor((double(u) * size - 0.5) * 256 + 0.5) / 256;
        const int low = int(std::floor(place));
        int far = std::abs(low - pixel);
        if (place != low)
          far = std::max(far, std::abs(low + 1 - pixel));
        (axis ? need_y : need_x) = std::max(axis ? need_y : need_x, far);
      }
    CHECK(rx >= need_x && ry >= need_y && rx <= need_x + 2 && ry <= need_y + 2);
    larger += rx > need_x + 1;
  }
  CHECK(larger < 6000);
  // A place that is not the coordinate and a known offset: refused.
  const auto refused = [&](std::vector<Code> code) {
    const auto p = ScanPixelProgram(Container(code, {}, 1, kPixel, 1, in).data());
    Taps t;
    return p && !TapsOf(*p, [](uint32_t r, float *f) { std::fill(f, f + 4, 0.5f); return r != 9; }, t);
  };
  const Code tap = {TexFetch(2, 2, 3), true}, end = {Alu(cover::kMax, 0, 15, {2}, {2}, {0}, true), false};
  CHECK(!refused({{Alu(cover::kAdd, 2, 3, {1}, {4, false}), false}, tap, end}));
  CHECK(refused({{Alu(cover::kAdd, 2, 3, {1}, {9, false}), false}, tap, end}));                        // a constant nobody knows
  CHECK(refused({{Alu(cover::kMul, 2, 3, {1}, {4, false}), false}, tap, end}));                        // half the coordinate
  CHECK(refused({{Alu(cover::kAdd, 2, 3, {1, true, Swz(1, 0, 2, 3)}, {4, false}), false}, tap, end}));  // turned round
  CHECK(refused({{Alu(cover::kAdd, 2, 3, {0}, {4, false}), false}, tap, end}));                        // another input
  CHECK(refused({{TexFetch(2, 1, 5), true}, tap, end}));                                              // a place out of a texture
}

int main() {
  Depths();
  Shaders();
  Reaches();
  std::printf(fails ? "%d checks failed\n" : "unseen_rule_test: all passed\n", fails);
  return fails ? 1 : 0;
}
