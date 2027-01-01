// Port 1767 (svr2007-nx, 2026-12-27), the real header app/src/renut_engine/gpu/render/half_layer_rule.h: layers blended into a target of
// their own and laid over the scene in one pass, against the same layers blended into the scene one by one.
// Build: clang++ -std=c++20 -O2 -I app/src tools/tests/half_layer_rule_test.cpp && ./a.out
#include "renut_engine/gpu/render/half_layer_rule.h"

#include <cstdio>
#include <cstdlib>
#include <vector>

using namespace renut::gpu::half_layers;

namespace {
int g_bad = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++g_bad;
  }
}
struct Texel {
  double c, a;
};
constexpr double kConstant = 0.35, kConstantAlpha = 0.6;
double Factor(uint32_t f, const Texel& s, const Texel& d, bool alpha) {
  switch (f) {
    case 0: return 0;
    case 1: return 1;
    case 4: return alpha ? s.a : s.c;
    case 5: return 1 - (alpha ? s.a : s.c);
    case 6: return s.a;
    case 7: return 1 - s.a;
    case 8: return alpha ? d.a : d.c;
    case 9: return 1 - (alpha ? d.a : d.c);
    case 10: return d.a;
    case 11: return 1 - d.a;
    case 12: return alpha ? kConstantAlpha : kConstant;
    case 13: return 1 - (alpha ? kConstantAlpha : kConstant);
    case 14: return kConstantAlpha;
    case 15: return 1 - kConstantAlpha;
    default: return 0.5;
  }
}
double Operation(uint32_t op, double s, double d) { return op == 0 ? s + d : op == 1 ? s - d : op == 2 ? std::min(s, d) : op == 3 ? std::max(s, d) : d - s; }
Texel Blend(uint32_t w, const Texel& s, const Texel& d) {
  const uint32_t a = w >> 16;
  return {Operation(w >> 5 & 7, s.c * Factor(w & 31, s, d, false), d.c * Factor(w >> 8 & 31, s, d, false)),
          Operation(a >> 5 & 7, s.a * Factor(a & 31, s, d, true), d.a * Factor(a >> 8 & 31, s, d, true))};
}
double Random() { return double(std::rand()) / RAND_MAX; }
}  // namespace

int main() {
  Check(LayerBlend(0x01060106u) == 0x01000106u && LayerBlend(0x07060706u) == 0x07000706u, "svr2007-nx's two blends");
  // Every pair of factors and operation: refused, or the same picture for any mix of the accepted ones.
  std::vector<uint32_t> accepted;
  for (uint32_t s = 0; s < 32; ++s)
    for (uint32_t op = 0; op < 5; ++op)
      for (uint32_t d = 0; d < 32; ++d) {
        const uint32_t w = s | op << 5 | d << 8;
        const uint32_t both = w | w << 16;
        if (LayerBlend(both))
          accepted.push_back(both);
        Check(LayerBlend(both) == LayerBlend(w | 0x00010000u), "the game's own alpha half plays no part");
        if (op || s == 0 || (s >= 8 && s <= 11) || s >= 16 || (d != 1 && d != 7))
          Check(!LayerBlend(both), "reads the scene, or is no sum: refused");
      }
  Check(accepted.size() == 2 * 9, "nine source factors, two destinations");
  double worst = 0;
  for (int run = 0; run < 20000; ++run) {
    Texel scene{Random(), Random()}, small{0, 1};
    const double before = scene.c;
    for (int n = 1 + run % 40; n > 0; --n) {
      const uint32_t w = accepted[size_t(std::rand()) % accepted.size()];
      const Texel s{Random() * 0.3, Random()};
      scene = Blend(w, s, scene);
      small = Blend(LayerBlend(w), s, small);
    }
    worst = std::max(worst, std::abs(before * small.a + small.c - scene.c));
  }
  Check(worst < 1e-12, "one pass gives what the layers one by one give");

  Check(LayerDepth(0x00300332u) && LayerDepth(0u) && LayerDepth(4u), "tested only; no depth at all; the write bit without the test");
  Check(!LayerDepth(6u) && !LayerDepth(0x00300333u) && !LayerDepth(1u), "depth writes, stencil");

  for (const uint32_t w : {640u, 641u, 1280u, 1919u}) {
    const uint32_t h = w * 9 / 16;
    const Rect all = HalfScissor({0, 0, int32_t(w), int32_t(h)}, w, h);
    Check(all.left == 0 && all.top == 0 && all.right == int32_t(Half(w)) && all.bottom == int32_t(Half(h)), "the whole target");
    for (int i = 0; i < 200; ++i) {
      const int32_t l = std::rand() % int32_t(w), t = std::rand() % int32_t(h);
      const Rect in{l, t, l + 1 + std::rand() % (int32_t(w) - l), t + 1 + std::rand() % (int32_t(h) - t)};
      const Rect r = HalfScissor(in, w, h);
      const double f = double(Half(w)) / w;
      Check(r.left <= in.left * f && r.right >= std::min(in.right * f, double(Half(w))) && r.left >= in.left * f - 1 && r.right <= in.right * f + 1 &&
                r.right > r.left && r.bottom > r.top && r.right <= int32_t(Half(w)) && r.bottom <= int32_t(Half(h)),
            "no pixel of the scissor lost, none past the target");
    }
  }

  Gate g;
  const auto frame = [&g](uint64_t n, int layers, uint32_t many) {
    bool open = false;
    for (int i = 0; i < layers; ++i) {
      g.Layer(n, many);
      open |= g.MayOpen();
    }
    return open;
  };
  uint64_t n = 100;
  Check(!frame(n, 50, 8), "the first frame is drawn whole");
  Check(frame(++n, 1, 8), "after a frame of many");
  for (uint32_t i = 0; i + 1 < Gate::kHoldFrames; ++i)
    Check(frame(++n, 1, 8), "held on");
  Check(!frame(++n, 1, 8), "and over");
  Check(!frame(++n, 7, 8) && !frame(++n, 7, 8), "seven of eight");
  frame(++n, 50, 8);
  frame(++n, 1, 8);
  Check(!frame(n + 200, 1, 8), "a long time without any");
  Gate always;
  g = always;
  Check(frame(5, 1, 0), "0: always");
  g.Opened();
  Check(g.MayOpen(), "a second pass");
  g.Opened();
  Check(!g.MayOpen(), "no third in a frame");
  // Port 1953: a scene whose layers need two passes in one frame and three in the next: small in its first frames, then whole for good.
  for (const uint32_t many : {0u, 8u}) {
    Gate s;
    uint64_t f = 1000;
    const auto passes = [&](uint64_t at, int wanted) {  // how many of the frame's groups of ten layers were small
      int small = 0;
      for (int p = 0; p < wanted; ++p) {
        bool open = false;
        for (int i = 0; i < 10; ++i) {
          s.Layer(at, many);
          if (!open && s.MayOpen())
            s.Opened(), open = true;
        }
        small += open;
      }
      return small;
    };
    passes(f, 2);
    Check(passes(++f, 2) == 2 && passes(++f, 2) == 2, "two passes: small");
    Check(passes(++f, 3) == 2, "the third is whole");
    int changes = 0;
    for (int i = 0; i < 1000; ++i)
      changes += passes(++f, 1 + std::rand() % 4) != 0;
    Check(changes == 0, "and from then on all of them");
    Check(passes(f += Gate::kHoldFrames + 1, 2) == (many ? 0 : 2), "the next scene");
    Check(passes(++f, 2) == 2, "is small again");
    if (!many)
      continue;
    passes(++f, 3);
    for (uint32_t i = 0; i <= Gate::kHoldFrames; ++i) {  // few layers, and never a gap
      s.Layer(++f, many);
      Check(!s.MayOpen(), "whole while it fades");
    }
    passes(++f, 1);
    Check(passes(++f, 1) == 1, "and small after it");
  }
  std::printf("half_layer_rule_test: %s (worst difference %.1e)\n", g_bad ? "FAIL" : "PASS", worst);
  return g_bad ? 1 : 0;
}
