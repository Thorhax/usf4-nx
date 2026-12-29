// Port 1549: render/unread_rule.h. The depth of field's shaders of unseen_rule_test.cpp and a few more, with weights of 0 and others: every
// texture the rule says is not needed is replaced by the null texture's zeros and by anything within its bound, and the shader itself (run
// in floats, multiply and add fused or not) must give the same colour; with the weights at 0 it must find them. And the quad that
// Beautiful Katamari draws its blurs with: coordinates from 0 to 2, so not a copy in place.
//   clang++ -std=c++20 -O2 -ffp-contract=off -I app/src/renut_engine/gpu -I tools/tests tools/tests/unread_rule_test.cpp
#define main unseen_rule_test_main
#include "unseen_rule_test.cpp"
#undef main
#include "render/unread_rule.h"

static void Passes() {
  std::mt19937 rng(1549);
  const auto real = [&](double a, double b) { return float(std::uniform_real_distribution<double>(a, b)(rng)); };
  int off = 0, on = 0, left_out = 0, form = 0;
  for (const auto &container : Mixes()) {
    ++form;
    const auto p = ScanPixelProgram(container.data());
    CHECK(p != nullptr);
    if (!p)
      continue;
    for (int run = 0; run < 3000; ++run) {
      // The weight is sat(z * c.x + c.y) and the like: 0 throughout, below 0 for every depth, or one that counts.
      const int kind = run % 3;
      const float a = real(1.5, 40);
      float c[4] = {};
      if (kind == 1)
        c[0] = a, c[1] = -3 * a, c[2] = -a, c[3] = -3 * a;  // (z = 1 - depth, from -1 to 1)
      else if (kind == 2)
        for (float &v : c)
          v = real(-4, 4);
      if (!(rng() % 8))
        c[rng() % 4] = 0;
      const Constants constant = [&](uint32_t r, float *f) { return r == 0 ? (std::copy(c, c + 4, f), true) : false; };
      const TexelBound bounds[3] = {{0, 1}, {rng() % 2 ? 0.0f : -2.0f, 1}, {0, 2}};
      const uint32_t unread = UnreadTextures(*p, constant, [&](uint32_t s) { return bounds[s]; });
      CHECK(!(unread & ~7u) && !(unread & 1u << kSharp));
      if ((kind == 0 && !c[0] && !c[1] && !c[2] && !c[3]) || (kind == 1 && c[0] > 0 && c[1] < 0 && c[2] < 0 && c[3] < 0)) {
        CHECK(unread == (1u << kSoft | 1u << kDepth));
        ++off;
      }
      on += unread == 0;
      left_out += std::popcount(unread);
      if (!unread)
        continue;
      for (int n = 0; n < 6; ++n) {
        float t[3][4], other[3][4], first[4], next[4];
        for (int k = 0; k < 3; ++k)
          for (int i = 0; i < 4; ++i) {
            t[k][i] = real(bounds[k].lo, bounds[k].hi);
            other[k][i] = !((unread >> k) & 1) ? t[k][i] : n ? n == 1 ? bounds[k].lo : n == 2 ? bounds[k].hi : real(bounds[k].lo, bounds[k].hi) : 0.0f;
          }
        Shade(*p, constant, t, n & 1, first);
        Shade(*p, constant, other, n & 1, next);
        CHECK(SameBits(first, next));
      }
    }
    // Not known: no answer that leans on it. A value of the constant nobody gives is not 0 either.
    const Constants zero = [](uint32_t r, float *f) { std::fill(f, f + 4, 0.0f); return r == 0; };
    const auto ask = [&](TexelBound sharp, TexelBound soft, TexelBound depth, const Constants &c) {
      const TexelBound b[3] = {sharp, soft, depth};
      return UnreadTextures(*p, c, [&](uint32_t s) { return b[s]; });
    };
    const TexelBound one{0, 1}, unknown;
    CHECK(!unknown.known() && one.known());
    CHECK(ask(one, one, one, zero) == 6u);
    CHECK(ask(one, one, one, [](uint32_t, float *) { return false; }) == 0u);
    CHECK((ask(one, unknown, one, zero) & 2u) == 0u);      // the soft picture may hold an infinity
    CHECK(ask(one, one, unknown, zero) == 0u);             // the depth may, and 0 times that is not 0: nothing is 0 any more
    CHECK((ask(one, {0.5f, 1}, one, zero) & 2u) == 0u);    // the null texture's 0 is no value of this one
    CHECK((ask(one, {-1, -0.5f}, one, zero) & 2u) == 0u);
    CHECK((ask(unknown, one, one, zero) & 2u) == 0u || form == 2);  // (soft - sharp) * 0
  }
  CHECK(form == 4 && off > 6000 && on > 2000 && left_out > 12000);
  std::printf("passes: %d with a weight of 0, %d that need everything, %d textures left out\n", off, on, left_out);
}

static void Others() {
  const std::vector<uint32_t> in = {Link(5, 0, 0)};
  const uint32_t x = Swz(0, 0, 0, 0);
  const TexelBound one{0, 1};
  const auto ask = [&](std::vector<Code> code, float w) {
    const auto p = ScanPixelProgram(Container(code, {}, 1, kPixel, 1, in).data());
    CHECK(p != nullptr);
    return p ? UnreadTextures(*p, [&](uint32_t, float *f) { std::fill(f, f + 4, w); return true; }, [&](uint32_t) { return one; }) : ~0u;
  };
  const Code scene = {TexFetch(1, 0, 3), true}, glow = {TexFetch(2, 0, 4), true};
  // A glow added by a constant.
  const Code add = {Alu(cover::kMad, 0, 15, {2}, {0, false, x}, {1}, true), false};
  CHECK(ask({scene, glow, add}, 0.0f) == 1u << 4);
  CHECK(ask({scene, glow, add}, 0.25f) == 0u);
  CHECK(ask({scene, glow, add}, -0.0f) == 1u << 4);
  CHECK(ask({scene, glow, add}, NAN) == 0u);
  CHECK(ask({scene, glow, add}, INFINITY) == 0u);
  CHECK(ask({scene, glow, add}, 1e-40f) == 0u);  // (small is not 0)
  // Three colours by a constant, the fourth by another part.
  CHECK(ask({scene, glow, {Alu(cover::kMad, 0, 7, {2}, {0, false, x}, {1}, true), false}, {Alu(cover::kMax, 0, 8, {2}, {2}, {0}, true), false}},
            0.0f) == 0u);
  for (uint32_t alone = 1; alone < 16; alone *= 2)  // (each component alone)
    CHECK(ask({scene, glow, {Alu(cover::kMad, 0, 15 - alone, {2}, {0, false, x}, {1}, true), false},
               {Alu(cover::kMax, 0, alone, {2}, {2}, {0}, true), false}}, 0.0f) == 0u);
  // The place one texture is read at comes out of another: that one is needed.
  const Code moved = {Alu(cover::kAdd, 4, 15, {0}, {2}), false}, far = {TexFetch(1, 4, 3), true}, copy = {Alu(cover::kMax, 0, 15, {1}, {1}, {0}, true), false};
  CHECK(ask({glow, moved, far, copy}, 0.0f) == 0u);
  // ... but not when nothing of what is read there counts.
  CHECK(ask({glow, moved, far, {Alu(cover::kMul, 0, 15, {1}, {0, false, x}, {0}, true), false}}, 0.0f) == (1u << 3 | 1u << 4));
}

// The blurs' quad (a run's log): its positions cover the target, half a pixel out as Direct3D 9 has it, its coordinates go from 0 to 2.
static void Quad() {
  const float at[4][2] = {{-1.0007813f, 1.0013889f}, {-1.0007813f, -0.99861109f}, {0.9992187f, -0.99861109f}, {0.9992187f, 1.0013889f}};
  const float to[4][2] = {{0, 0}, {0, 1}, {1, 1}, {1, 0}};
  CoverVertex v[4];
  CoverValue uv[4][4];
  CoverView view;
  view.x = view.y = 0.5f;
  view.width = 1280;
  view.height = 720;
  view.scissor[2] = view.target[0] = 1280;
  view.scissor[3] = view.target[1] = 720;
  const auto quad = [&](float times) {
    for (int k = 0; k < 4; ++k) {
      v[k] = {};
      v[k].p[0] = {at[k][0], 0};
      v[k].p[1] = {at[k][1], 8e-7f};
      v[k].p[2] = {0, 0};
      v[k].p[3] = {1, 0};
      uv[k][0] = {to[k][0] * times, 0};
      uv[k][1] = {to[k][1] * times, 0};
    }
  };
  quad(1);
  CHECK(CoverRefusal(CoverShape::Fan, v, view) == 0 && CopiesTexelForTexel(CoverShape::Fan, v, uv, view));
  quad(2);
  CHECK(CoverRefusal(CoverShape::Fan, v, view) == 0 && !CopiesTexelForTexel(CoverShape::Fan, v, uv, view));
}

int main() {
  Passes();
  Others();
  Quad();
  std::printf(fails ? "%d checks failed\n" : "unread_rule_test: all passed\n", fails);
  return fails ? 1 : 0;
}
