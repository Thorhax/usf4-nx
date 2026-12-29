// Port 1536: render/focus_share.h, the share of a depth of field's picture in which the blurred texture is not seen: against a slow count.
//   clang++ -std=c++20 -O1 -static -I app/src/renut_engine/gpu tools/tests/focus_share_test.cpp
#include "render/focus_share.h"

#include <cmath>
#include <cstdio>
#include <random>
using namespace renut::gpu;
static int fails = 0;
#define CHECK(c) do { if (!(c)) { if (++fails <= 5) std::printf("line %d: %s\n", __LINE__, #c); } } while (0)
int main() {
  const FocusSpec s = ParseFocusSpec("464A90A8C7EB2388:1:2");
  CHECK(s.hash == 0x464A90A8C7EB2388ull && s.sharp == 1 && s.soft == 2);
  for (const char *bad : {"", "464A", "464A:1", "464A:1:", "464A:1:1", "464A:1:2x", "464A:1:32", ":1:2", "x:1:2"})
    CHECK(ParseFocusSpec(bad).hash == 0);
  std::mt19937 rng(1536);
  for (int n = 0; n < 300; ++n) {
    const uint32_t w = 1 + rng() % 90, h = 1 + rng() % 90;
    std::vector<uint32_t> a(w * h), b(w * h), r(w * h);
    const uint32_t cut = rng() % 100, clump = rng() % 3 ? 1 : 16;
    std::vector<uint8_t> soft(w * h);
    for (uint32_t y = 0; y < h; ++y)
      for (uint32_t x = 0; x < w; ++x) {
        const size_t i = y * w + x;
        a[i] = rng() % 4 | rng() << 24;  // (the alpha never counts)
        b[i] = rng() % 4 | rng() << 24;
        soft[i] = x % clump || y % clump ? soft[(y - y % clump) * w + x - x % clump] : rng() % 100 < cut;
        r[i] = ((soft[i] ? b[i] : a[i]) & 0xFFFFFF) | rng() << 24;
      }
    const FocusShare f = MeasureFocus(a.data(), b.data(), r.data(), w, h);
    const auto other = [&](int64_t x, int64_t y) { return x >= 0 && y >= 0 && x < w && y < h && ((r[y * w + x] ^ a[y * w + x]) & 0xFFFFFF); };
    size_t same = 0, alike = 0;
    for (uint32_t y = 0; y < h; ++y)
      for (uint32_t x = 0; x < w; ++x) {
        same += !other(x, y);
        alike += !other(x, y) && !((a[y * w + x] ^ b[y * w + x]) & 0xFFFFFF);
      }
    CHECK(std::fabs(f.sharp - 100.0 * double(same) / (w * h)) < 1e-9 && std::fabs(f.alike - 100.0 * double(alike) / (w * h)) < 1e-9);
    for (int t = 0; t < 3; ++t) {
      const int size = 8 << t;
      int tiles = 0, hit = 0, near = 0;
      for (int ty = 0; ty * size < int(h); ++ty)
        for (int tx = 0; tx * size < int(w); ++tx) {
          bool in = false, around = false;
          for (int y = ty * size - 2; y < ty * size + size + 2; ++y)
            for (int x = tx * size - 2; x < tx * size + size + 2; ++x)
              if (other(x, y)) {
                around = true;
                in |= x >= tx * size && x < tx * size + size && y >= ty * size && y < ty * size + size;
              }
          ++tiles, hit += in, near += around;
        }
      CHECK(std::fabs(f.tiles[t] - 100.0 * hit / tiles) < 1e-9 && std::fabs(f.grown[t] - 100.0 * near / tiles) < 1e-9);
    }
  }
  std::printf(fails ? "%d checks failed\n" : "focus_share_test: all passed\n", fails);
  return fails != 0;
}
