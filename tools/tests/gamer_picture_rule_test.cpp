// Port 1033: app/src/gamer_picture_rule.h (tekken6-nx): the middle square of a gamer picture. Port 1477: which PNGs are decoded: the same as
// with stb_image's own look at the header first, on small PNGs with changed, cut and inserted bytes and chunks.
//
// Build: clang++ -std=c++20 -O2 -static tools/tests/gamer_picture_rule_test.cpp -o gpr && ./gpr
#include "../../app/src/gamer_picture_rule.h"

#include <cstdio>
#include <random>

#define STB_IMAGE_STATIC
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_JPEG
#define STBI_ONLY_PNG
#define STBI_NO_STDIO
#define STBI_NO_HDR
#define STBI_NO_LINEAR
#if defined(__GNUC__)
#pragma GCC diagnostic ignored "-Wunused-function"
#endif
#include "../../sdk/thirdparty/stb/stb_image.h"

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
// Each pixel says where it was: x, y.
std::vector<uint8_t> Make(int w, int h) {
  std::vector<uint8_t> p;
  for (int y = 0; y < h; ++y)
    for (int x = 0; x < w; ++x) p.insert(p.end(), {uint8_t(x), uint8_t(y), 3, 4});
  return p;
}
bool Is(const std::vector<uint8_t>& p, int side, int x0, int y0) {
  if (p.size() != size_t(side) * side * 4) return false;
  for (int y = 0; y < side; ++y)
    for (int x = 0; x < side; ++x) {
      const uint8_t* s = &p[(size_t(y) * side + x) * 4];
      if (s[0] != x0 + x || s[1] != y0 + y || s[2] != 3 || s[3] != 4) return false;
    }
  return true;
}
using Bytes = std::vector<uint8_t>;
void Put32(Bytes& b, uint32_t v) { for (int s = 24; s >= 0; s -= 8) b.push_back(uint8_t(v >> s)); }
void Chunk(Bytes& b, const char* type, const Bytes& data) {  // (stb_image does not look at the CRC)
  Put32(b, uint32_t(data.size()));
  b.insert(b.end(), type, type + 4);
  b.insert(b.end(), data.begin(), data.end());
  Put32(b, 0);
}
Bytes Png(uint32_t w, uint32_t h, uint8_t color, int apple) {
  Bytes b = {137, 80, 78, 71, 13, 10, 26, 10}, head, raw, z = {0x78, 1};
  for (int i = 0; i < apple; ++i) Chunk(b, "CgBI", {1, 2, 3, 4});
  Put32(head, w), Put32(head, h);
  head.insert(head.end(), {8, color, 0, 0, 0});
  Chunk(b, "IHDR", head);
  const int n = color == 6 ? 4 : color == 2 ? 3 : 1;
  for (uint32_t y = 0; y < h; ++y) {
    raw.push_back(0);
    for (uint32_t x = 0; x < w * n; ++x) raw.push_back(uint8_t(x * 7 + y * 31));
  }
  z.insert(z.end(), {1, uint8_t(raw.size()), uint8_t(raw.size() >> 8), uint8_t(~raw.size()), uint8_t(~raw.size() >> 8)});
  z.insert(z.end(), raw.begin(), raw.end());
  Put32(z, 0);
  Chunk(b, "IDAT", apple ? Bytes(z.begin() + 2, z.end()) : z);
  Chunk(b, "IEND", {});
  return b;
}
bool Load(const Bytes& b, Bytes& out) {
  int w = 0, h = 0, n = 0;
  stbi_uc* p = stbi_load_from_memory(b.data(), int(b.size()), &w, &h, &n, 4);
  if (!p) return false;
  out.assign(p, p + size_t(w) * h * 4);
  stbi_image_free(p);
  return true;
}
void Pngs() {
  constexpr int kMost = 8;
  std::mt19937 rng(1477);
  size_t shown = 0, refused = 0, wrong = 0;
  for (int round = 0; round < 60000; ++round) {
    const uint8_t colors[] = {0, 2, 6};
    Bytes b = Png(1 + rng() % 10, 1 + rng() % 10, colors[rng() % 3], round % 7 == 0 ? 1 + rng() % 2 : 0);
    for (int k = int(rng() % 3); k > 0; --k) b[rng() % (rng() % 2 ? 40 : b.size())] ^= uint8_t(1u << (rng() % 8));
    if (round % 11 == 0) b.resize(rng() % b.size());
    if (round % 13 == 0 && b.size() > 40) b.insert(b.begin() + 8 + rng() % 30, uint8_t(rng()));
    if (b.empty()) continue;
    int w = 0, h = 0, n = 0;
    Bytes before, now;
    const bool was = stbi_info_from_memory(b.data(), int(b.size()), &w, &h, &n) && w > 0 && h > 0 && w <= kMost && h <= kMost && Load(b, before);
    bool is;
    if (renut::IsPng(b.data(), b.size()))
      is = renut::PngAtMost(b.data(), b.size(), kMost) && Load(b, now);
    else
      is = was, now = before;  // the other way is as it was
    wrong += was != is || (was && before != now);
    ++(was ? shown : refused);
  }
  Check(wrong == 0 && shown > 10000 && refused > 10000, "PNGs: decoded and refused as before");
  std::printf("%zu decoded, %zu refused, %zu wrong\n", shown, refused, wrong);
}
}  // namespace

int main() {
  Pngs();
  int w = 10, h = 4;
  auto p = Make(w, h);
  renut::CropToSquare(w, h, p);
  Check(w == 4 && h == 4 && Is(p, 4, 3, 0), "wide: the middle columns");
  w = 3, h = 8, p = Make(w, h);
  renut::CropToSquare(w, h, p);
  Check(w == 3 && h == 3 && Is(p, 3, 0, 2), "tall: the middle rows");
  w = h = 5, p = Make(w, h);
  renut::CropToSquare(w, h, p);
  Check(w == 5 && h == 5 && Is(p, 5, 0, 0), "square: as it is");
  w = 10, h = 4, p.assign(8, 1);
  renut::CropToSquare(w, h, p);
  Check(w == 10 && h == 4 && p.size() == 8, "too few bytes: left alone");
  if (failures == 0) std::printf("gamer_picture_rule_test: ok\n");
  return failures ? 1 : 0;
}
