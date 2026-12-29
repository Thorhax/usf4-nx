// Port 1866: render/taa_rules.h. The settings in their ranges, whatever a file says; the shares and the samples' weights; where a frame's
// other scene lies (fsr3_rules.h Bounds); and its tiles (port 1971).
//   clang++ -std=c++20 -I app/src tools/tests/taa_rules_test.cpp -o t && ./t
#include <cmath>
#include <cstdio>
#include <climits>

#include "renut_engine/gpu/render/fsr3_rules.h"
#include "renut_engine/gpu/render/taa_rules.h"

using namespace renut::gpu::taa;
static int bad = 0;
static void Check(bool ok, const char *what) {
  if (!ok) {
    ++bad;
    std::printf("FAIL: %s\n", what);
  }
}

int main() {
  const int odd[] = {INT_MIN, -1, 0, 1, 2, 7, 8, 32, 33, 50, 99, 100, 101, 1000, INT_MAX};
  for (int a : odd)
    for (int b : odd)
      for (int c : odd) {
        for (const Settings &s : {Settings{a, b, c, a, b, c}, Settings{b, c, a, c, a, b}}) {
          const Shares r = SharesOf(s);
          Check(r.still >= 1.0f / 32 && r.still <= 0.5f, "the still share");
          Check(r.moving >= r.still && r.moving <= 0.5f, "the moving share");
          Check(r.box >= 0.75f && r.box <= 2.0f, "the box");
          Check(r.still_box >= 0.0f && r.still_box <= 1.0f, "the still box");
          Check(r.sharpen_still >= 0.0f && r.sharpen_still <= 1.0f && r.sharpen_moving >= r.sharpen_still && r.sharpen_moving <= 1.25f, "the sharpening");
          for (float motion : {0.0f, 0.1f, 0.25f, 3.0f, 1e9f})
            Check(SharpenOf(r, motion) >= r.sharpen_still && SharpenOf(r, motion) <= r.sharpen_moving, "between standing and moving");
          Check(SharpenOf(r, 0.0f) == r.sharpen_still && std::fabs(SharpenOf(r, 0.25f) - r.sharpen_moving) < 1e-6f, "its two ends");
          Check(r.jitter >= 0.0f && r.jitter <= 1.0f, "the jitter");
        }
      }
  // each setting goes the way its help says
  Settings s, t;
  t.frames = 16;
  Check(SharesOf(t).still < SharesOf(s).still, "more frames, a smaller share");
  t = s, t.motion = 100;
  Check(SharesOf(t).moving > SharesOf(s).moving && SharesOf(t).still == SharesOf(s).still, "clearness in motion");
  t = s, t.ghosting = 100;
  Check(SharesOf(t).box < SharesOf(s).box, "ghost removal");
  // the samples' weights: one in all, the greatest at the sample nearest the pixel's middle, mirrored with the jitter
  for (int i = -10; i <= 10; ++i)
    for (int j = -10; j <= 10; ++j) {
      const float x = 0.05f * i, y = 0.05f * j;
      const auto w = Filter(x, y);
      float sum = 0;
      for (float v : w)
        sum += v, Check(v >= 0.0f, "no weight below 0");
      Check(std::fabs(sum - 1.0f) < 1e-5f, "the weights' sum");
      Check(w[0] >= w[1] && w[0] >= w[2] && w[0] >= w[3] && w[0] >= w[4], "the middle sample is the nearest");
      Check((x > 0) == (w[2] > w[1]) || i == 0, "shifted right (x above 0), the sample to the right lies nearer");
      Check((y > 0) == (w[4] > w[3]) || j == 0, "shifted down, the one below");
      const auto m = Filter(-x, y);
      Check(std::fabs(m[1] - w[2]) < 1e-6f && std::fabs(m[2] - w[1]) < 1e-6f, "mirrored");
      // sharpened: still one in all (a flat part stays as it is), more of the middle and less of the four, each by a fifth of it
      for (float sharp : {0.0f, 0.4f, 0.7f, 1.25f}) {
        const auto q = Filter(x, y, sharp);
        float all = 0;
        for (int k = 0; k < 5; ++k)
          all += q[k], Check(std::fabs(q[k] - (w[k] * (1.0f + sharp) - 0.2f * sharp)) < 1e-6f, "the sharpened share");
        Check(std::fabs(all - 1.0f) < 1e-5f, "the sharpened shares' sum");
        Check(q[0] >= w[0] - 1e-6f || w[0] < 0.2f, "sharper: more of the middle");
      }
    }
  // the part of the picture a scene's draws can have touched
  using renut::gpu::fsr3::Bounds;
  const auto is = [](const Bounds::Rect &q, int l, int o, int u, int d) { return q.left == l && q.top == o && q.right == u && q.bottom == d; };
  Bounds none;
  Check(none.Inside(1280, 720).Empty() && none.Inside(1280, 720).Texels() == 0, "no draw, no area");
  Bounds b;
  b.Add(60.3f, 590.7f, 80.0f, 90.0f);
  Check(is(b.Inside(1280, 720), 60, 590, 141, 681), "a viewport's whole pixels");
  b.Add(200.0f, 700.0f, -40.0f, -50.0f);  // (a flipped viewport)
  Check(is(b.Inside(1280, 720), 60, 590, 200, 700), "two of them");
  b.Add(-500.0f, -500.0f, 5000.0f, 5000.0f);
  Check(is(b.Inside(1280, 720), 0, 0, 1280, 720) && b.Inside(1280, 720).Texels() == 1280 * 720, "held to the picture");
  Bounds out;
  out.Add(2000.0f, 0.0f, 100.0f, 100.0f);
  Check(out.Inside(1280, 720).Empty(), "beside the picture: none");
  Bounds bad_one;
  bad_one.Add(NAN, NAN, 10.0f, 10.0f);
  const auto n = bad_one.Inside(1280, 720);
  Check(n.left >= 0 && n.top >= 0 && n.right <= 1280 && n.bottom <= 720, "no number: nothing outside the picture");
  // Port 1971: the tiles of a part of the picture, all of it and no more
  for (int l = 0; l < 40; ++l)
    for (int r = l + 1; r < 90; ++r) {
      const Tiles t = TilesOf(l, r, r, r + l + 1);
      Check(t.x * kTile <= l && (t.x + 1) * kTile > l && (t.x + t.across) * kTile >= r && (t.x + t.across - 1) * kTile < r, "from side to side");
      Check(t.y * kTile <= r && (t.y + 1) * kTile > r && (t.y + t.down) * kTile >= r + l + 1 && (t.y + t.down - 1) * kTile < r + l + 1, "from top to bottom");
    }
  for (int l = 0; l < 40; ++l)
    for (int r = l + 1; r < 60; ++r) {
      const Halves h = HalvesOf(l, r, r, r + l + 1);
      Check(h.left * 2 <= l && h.right * 2 >= r && h.top * 2 <= r && h.bottom * 2 >= r + l + 1 && h.left * 2 >= l - 1 && h.right * 2 <= r + 1, "each four of the part is looked at");
      const Tiles t = TilesOf(l, r, r, r + l + 1);
      Check(t.Wide() >= t.across && t.Wide() < t.across + 8 && t.Wide() % 8 == 0, "eight tiles at a time");
    }
  Check(TilesPay(128 * 128) && !TilesPay(128 * 128 - 1) && !TilesPay(0) && TilesPay(int64_t(1920) * 1080), "not for a small part");
  // What taa_tiles_ps marks (tools/tests/taa_test.py holds its numbers), against what is left out: every pixel the pass would give a history (its depth
  // or one beside it drawn), and every pixel beside such a one (a history is read between four), must lie in a tile that is found. One lone pixel drawn, at
  // each place about a tile's corner; the pass sees it from one of its own pixels, which has four of the picture's.
  constexpr int kSide = 5 * kTile;
  for (int y = kTile; y < 3 * kTile + 2; ++y)
    for (int x = kTile; x < 3 * kTile + 2; ++x) {
      const int cx = (x / 2) * 2 + 1, cy = (y / 2) * 2 + 1;  // (its four's corner)
      const auto found = [&](int tx, int ty) {
        return (tx == (cx - 3) >> 4 || tx == (cx + 2) >> 4) && (ty == (cy - 3) >> 4 || ty == (cy + 2) >> 4);
      };
      for (int b = -2; b <= 2; ++b)
        for (int a = -2; a <= 2; ++a)
          if (x + a < kSide && y + b < kSide)
            Check(found((x + a) / kTile, (y + b) / kTile), "a pixel whose history is read lies in a tile that is found");
      Check(!found(x / kTile + 2, y / kTile), "a tile far beside it is not");
    }
  std::printf("taa_rules_test: %s\n", bad ? "FAIL" : "ok");
  return bad != 0;
}
