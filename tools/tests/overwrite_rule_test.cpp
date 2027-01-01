// Port 1076: the proof that a draw writes every pixel of its target (renut_engine/gpu/render/overwrite_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/overwrite_rule_test.cpp -o overwrite_rule_test && ./overwrite_rule_test
#include "renut_engine/gpu/render/overwrite_rule.h"

#include <cstdio>
#include <limits>

using namespace renut::gpu;

static int g_bad = 0;
static void Expect(bool ok, const char *what) {
  if (!ok && ++g_bad < 20)
    std::printf("FAIL: %s\n", what);
}

// Whether a point strictly inside is in one of the two triangles.
static bool Inside(const float (&x)[6], const float (&y)[6], float px, float py) {
  for (int k = 0; k < 6; k += 3) {
    const auto side = [&](int a, int b) { return (x[b] - x[a]) * (py - y[a]) - (y[b] - y[a]) * (px - x[a]); };
    const float s0 = side(k, k + 1), s1 = side(k + 1, k + 2), s2 = side(k + 2, k);
    if ((s0 >= 0 && s1 >= 0 && s2 >= 0) || (s0 <= 0 && s1 <= 0 && s2 <= 0))
      if (s0 != 0 || s1 != 0 || s2 != 0)
        return true;
  }
  return false;
}

int main() {
  OverwriteState ok;
  ok.blend_control = 0x00010001;
  ok.color_mask = 0xF;
  Expect(OverwriteStateOk(ok), "an opaque pass");
  const auto with = [&](auto set) {
    OverwriteState s = ok;
    set(s);
    return OverwriteStateOk(s);
  };
  Expect(!with([](OverwriteState &s) { s.shader_kills = true; }), "a kill");
  Expect(!with([](OverwriteState &s) { s.mode_control = 2; }), "culling");
  Expect(!with([](OverwriteState &s) { s.clip_control = 1; }), "a clip plane");
  Expect(!with([](OverwriteState &s) { s.color_control = 8 | 4; }), "the alpha test");
  Expect(with([](OverwriteState &s) { s.color_control = 8 | 7; }), "an alpha test that always passes");
  Expect(!with([](OverwriteState &s) { s.color_control = 16; }), "alpha to coverage");
  Expect(!with([](OverwriteState &s) { s.depth_bound = true; s.depth_control = 2 | 3 << 4; }), "a depth test");
  Expect(with([](OverwriteState &s) { s.depth_bound = true; s.depth_control = 2 | 7 << 4; }), "a depth test that always passes");
  Expect(with([](OverwriteState &s) { s.depth_control = 2 | 3 << 4; }), "a depth test without a depth target");
  Expect(!with([](OverwriteState &s) { s.depth_bound = true; s.depth_control = 1; }), "stencil");
  Expect(!with([](OverwriteState &s) { s.blend_control = 0x00010106; }), "blending");
  Expect(!with([](OverwriteState &s) { s.color_mask = 0x7; }), "alpha masked off");

  // every way two triangles can pick corners of a square: accepted ones cover all of it (a grid of points), refused ones not
  Rectangle r;
  int accepted = 0;
  for (uint32_t pick = 0; pick < 4096; ++pick) {
    float x[6], y[6];
    for (int i = 0; i < 6; ++i) {
      const uint32_t c = pick >> (2 * i) & 3;
      x[i] = c & 1 ? 1.0f : -1.0f;
      y[i] = c & 2 ? 1.0f : -1.0f;
    }
    bool all = true;
    for (int gy = 0; gy < 8 && all; ++gy)
      for (int gx = 0; gx < 8 && all; ++gx)
        all = Inside(x, y, -0.93f + 0.26f * float(gx), -0.91f + 0.25f * float(gy));
    const bool said = WholeRectangle(x, y, r);
    accepted += said;
    Expect(said == all, "accepted exactly when the two triangles cover the square");
    if (said)
      Expect(r.x0 == -1.0f && r.x1 == 1.0f && r.y0 == -1.0f && r.y1 == 1.0f, "its edges");
  }
  Expect(accepted == 4 * 36, "four facing pairs, six orders each");
  {
    const float x[6] = {-1, 1, 1, -1, 1, -1}, y[6] = {-1, -1, 1, -1, 1, 0.99f};
    Expect(!WholeRectangle(x, y, r), "a corner that is off");
    const float nan = std::numeric_limits<float>::quiet_NaN();
    const float xn[6] = {-1, 1, 1, -1, 1, nan}, yn[6] = {-1, -1, 1, -1, 1, 1};
    Expect(!WholeRectangle(xn, yn, r), "no number");
    const float xf[6] = {-1, 100, 100, -1, 100, -1}, yf[6] = {-1, -1, 1, -1, 1, 1};
    Expect(!WholeRectangle(xf, yf, r), "far outside");
  }

  Expect(CoversPixels(0, 0, 1280, 720, 1280, 720), "edge to edge");
  Expect(CoversPixels(0.4f, 0.4f, 1279.6f, 719.6f, 1280, 720), "centres inside");
  Expect(!CoversPixels(0.5f, 0, 1280, 720, 1280, 720) && !CoversPixels(0, 0, 1279.5f, 720, 1280, 720) &&
             !CoversPixels(0, 1, 1280, 720, 1280, 720) && !CoversPixels(0, 0, 1280, 719, 1280, 720),
         "an edge on a centre or past it");
  Expect(!CoversPixels(0, 0, 0, 0, 0, 0), "nothing");
  std::printf(g_bad ? "overwrite_rule_test: %d failed\n" : "overwrite_rule_test: ALL OK\n", g_bad);
  return g_bad != 0;
}
