// Port 1289: the clears of a multisampled target held until it is used (app/thirdparty/plume/plume_deko3d_sunk_clear.h).
//   clang++ -std=c++20 -O2 -I app/thirdparty/plume tools/tests/sunk_clear_test.cpp -o sunk_clear_test && ./sunk_clear_test
#include "plume_deko3d_sunk_clear.h"

#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

using plume::Deko3DSunkClears;
using Rect = Deko3DSunkClears::Rect;

static int bad = 0;
static void expect(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++bad;
  }
}

constexpr int W = 12, H = 8;
struct Image {  // two planes of words
  uint32_t plane[2][H][W] = {};
  void Clear(const Rect &r, uint32_t planes, const uint32_t (&v)[4]) {
    for (int p = 0; p < 2; ++p)
      if (planes >> p & 1)
        for (int y = r.top; y < r.bottom; ++y)
          for (int x = r.left; x < r.right; ++x)
            plane[p][y][x] = v[p];
  }
};

int main() {
  // Katamari's frame at 4x: four strips cleared in the last resolve, the whole target when the next pass starts. One clear is sent.
  {
    Deko3DSunkClears h;
    uint32_t dropped = 0;
    const uint32_t zero[4] = {0, 0, 0, 0}, opaque[4] = {0, 0, 0, 0x3F800000u};
    for (int i = 0; i < 4; ++i)
      expect(h.Hold({i * 320, 0, (i + 1) * 320, 720}, 1, zero, dropped), "a strip is held");
    expect(h.count == 1 && h.clears[0].rect.Holds({0, 0, 1280, 720}), "four strips of one value are one clear");
    expect(h.Hold({0, 0, 1280, 720}, 1, opaque, dropped), "the whole clear is held");
    expect(h.count == 1 && dropped == 4 && h.clears[0].value[3] == 0x3F800000u, "the strips are never sent");
  }
  {  // depth and stencil: a clear of one plane leaves the other's
    Deko3DSunkClears h;
    uint32_t dropped = 0;
    const uint32_t a[4] = {1, 2, 0, 0}, b[4] = {5, 0, 0, 0};
    h.Hold({0, 0, 12, 8}, 3, a, dropped);
    h.Hold({0, 0, 12, 8}, 1, b, dropped);
    expect(h.count == 2 && h.clears[0].planes == 2 && h.clears[1].planes == 1 && dropped == 0, "the stencil's clear stays");
    expect(!h.Within(12, 7) && h.Within(12, 8), "Within");
  }
  {  // port 1530: the depth's half sent, the stencil's stays, and the next whole clear covers it
    Deko3DSunkClears h;
    uint32_t dropped = 0;
    const uint32_t a[4] = {1, 2, 0, 0}, s[4] = {0, 2, 0, 0};
    h.Hold({0, 0, 6, 8}, 3, a, dropped);
    h.Hold({6, 0, 12, 8}, 1, a, dropped);
    expect(h.Planes() == 3, "Planes");
    h.Leave(Deko3DSunkClears::kStencil);
    expect(h.count == 1 && h.clears[0].planes == 2 && h.clears[0].rect.right == 6 && h.Planes() == 2, "the stencil's clear alone stays");
    h.Hold({6, 0, 12, 8}, 2, s, dropped);
    expect(h.count == 1 && h.clears[0].rect.Holds({0, 0, 12, 8}) && dropped == 1, "the next strip of the same stencil is one with it");
    h.Hold({0, 0, 12, 8}, 3, a, dropped);
    expect(h.count == 1 && h.clears[0].planes == 3 && dropped == 2, "a whole clear covers it");
    h.Leave(0);
    expect(!h.count && !h.Planes(), "nothing stays");
  }
  // Random clears, draws and reads against an image where every clear is made at once.
  uint64_t made = 0, sent = 0, uses = 0, full = 0;
  for (uint32_t seed = 1; seed <= 2000; ++seed) {
    std::mt19937 rng(seed);
    Image now, later;
    Deko3DSunkClears h;
    uint32_t dropped = 0, held = 0, out = 0;
    const auto send = [&] {
      for (uint32_t i = 0; i < h.count; ++i)
        later.Clear(h.clears[i].rect, h.clears[i].planes, h.clears[i].value);
      out += h.count;
      h.count = 0;
    };
    const auto send_depth = [&] {  // port 1530: only the first plane's
      for (uint32_t i = 0; i < h.count; ++i)
        later.Clear(h.clears[i].rect, h.clears[i].planes & 1, h.clears[i].value);
      const uint32_t before = h.count;
      h.Leave(2);
      out += before - h.count;
    };
    const auto clear = [&](const Rect &r, uint32_t planes, uint32_t value) {
      const uint32_t v[4] = {value, value + 100, 0, 0};
      now.Clear(r, planes, v);
      if (r.Empty())
        return;
      ++held;
      if (!h.Hold(r, planes, v, dropped)) {
        ++full;
        send();
        expect(h.Hold(r, planes, v, dropped), "room after sending");
      }
    };
    for (int step = 0; step < 60; ++step) {
      switch (rng() % 9) {
      case 0: case 1: {  // strips
        const uint32_t v = rng() % 3, planes = 1 + rng() % 3;
        for (int i = 0; i < 4; ++i)
          clear({i * 3, 0, i * 3 + 3, H}, planes, rng() % 5 ? v : v + 1);
        break;
      }
      case 2: clear({0, 0, W, H}, 1 + rng() % 3, rng() % 3); break;
      case 3: case 4: {
        const int x = int(rng() % W), y = int(rng() % H);
        clear({x, y, x + int(rng() % (W - x + 1)), y + int(rng() % (H - y + 1))}, 1 + rng() % 3, rng() % 3);
        break;
      }
      case 5: {  // a draw: some texels, after what is held
        send();
        for (int k = 0; k < 9; ++k) {
          const int p = int(rng() % 2), x = int(rng() % W), y = int(rng() % H);
          now.plane[p][y][x] = later.plane[p][y][x] = 1000 + rng() % 50;
        }
        break;
      }
      case 6: {  // written whole by something else (discardTexture): what it covers is dropped
        const Rect r{0, 0, W, H};
        const uint32_t v[4] = {77, 78, 0, 0};
        const uint32_t before = h.count;
        const uint32_t gone = h.Cover(r, 3);
        expect(gone == before && !h.count, "a whole write drops everything held");
        dropped += gone;
        now.Clear(r, 3, v);
        later.Clear(r, 3, v);
        break;
      }
      case 7:  // a draw that looks at the first plane alone
        send_depth();
        expect(std::memcmp(now.plane[0], later.plane[0], sizeof(now.plane[0])) == 0, "the plane that was sent");
        now.plane[0][rng() % H][rng() % W] = 7;
        std::memcpy(later.plane[0], now.plane[0], sizeof(now.plane[0]));
        break;
      default:  // a read
        send();
        ++uses;
        if (std::memcmp(&now, &later, sizeof(now)) != 0) {
          expect(false, "a read sees what clears made at once leave");
          step = 60;
        }
      }
    }
    send();
    expect(std::memcmp(&now, &later, sizeof(now)) == 0, "the end's texels");
    expect(out + dropped == held, "every clear is sent or dropped");
    made += held;
    sent += out;
  }
  expect(full > 100, "the list was full at times");
  std::printf("sunk_clear_test: %s (%llu clears, %llu sent, %llu reads compared, full %llu times)\n", bad ? "WRONG" : "all ok",
              (unsigned long long)made, (unsigned long long)sent, (unsigned long long)uses, (unsigned long long)full);
  return bad != 0;
}
