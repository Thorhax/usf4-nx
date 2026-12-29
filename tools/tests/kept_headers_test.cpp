// tabletennis-nx (2026-12-29): the kept shadow headers and the bind count (app/src/renut_engine/gpu/d3d/kept_headers_rule.h): an entry that
// answers has the shadow's own words whatever is kept, forgotten and pushed out; the count's byte and the two words at once give what
// one 32-bit add and one store gave.
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/kept_headers_test.cpp -o t.exe && ./t.exe (exit 0: all pass)
#include "renut_engine/gpu/d3d/kept_headers_rule.h"

#include <cstdio>
#include <map>
#include <memory>
#include <random>
#include <vector>

using namespace renut::gpu::native;

static int g_fail = 0;
static void Check(bool ok, const char *what) {
  if (!ok && g_fail++ < 10)
    std::printf("FAIL: %s\n", what);
}
static uint32_t Be(const uint8_t *p) { return __builtin_bswap32(RawAt<uint32_t>(p)); }
static void Put(uint8_t *p, uint32_t v) { v = __builtin_bswap32(v); std::memcpy(p, &v, 4); }

int main() {
  std::mt19937 rng(20261229);
  // The binds: against the 32-bit add on the whole word.
  for (uint32_t i = 0; i < 2000000; ++i) {
    alignas(8) uint8_t a[8], b[8];
    const uint32_t common = i < 65536 ? i << 8 | (rng() & 0xFF0000FF) : rng(), fence = rng();
    Put(a, common), Put(a + 4, rng());
    std::memcpy(b, a, 8);
    if (CountBind(a)) {
      Put(b, common + 0x80000);
      Check((common & 0xFF0000) + 0x80000 < 0x1000000, "a count that runs over is left alone");
    } else {
      Check((common & 0xFF0000) + 0x80000 >= 0x1000000, "only a count that runs over is left alone");
    }
    Check(!std::memcmp(a, b, 8), "one bind more");
    Put(a, common), Put(b, common);
    const uint32_t now = CountUnbind(a, fence);
    std::memcpy(b + 4, &fence, 4);
    Put(b, common - 0x80000);
    Check(now == common - 0x80000 && !std::memcmp(a, b, 8), "one bind less, and the fence");
  }
  // A reference more or less on Renut's own objects: never the first or the last.
  for (uint32_t i = 0; i < 100000; ++i) {
    alignas(8) uint8_t a[8];
    const uint32_t common = rng(), count = i < 1000 ? i % 4 : rng();
    Put(a, common), Put(a + 4, count);
    Check(CountReferenceOf<true>(a) == (count != 0) && Be(a) == common && Be(a + 4) == (count ? count + 1 : 0), "one reference more");
    Put(a + 4, count);
    Check(CountReferenceOf<false>(a) == (count != 1) && Be(a) == common && Be(a + 4) == (count != 1 ? count - 1 : 1), "one reference less");
  }
  // A game's header and its shadow give the same image.
  for (int i = 0; i < 1000; ++i) {
    uint8_t g[40], t[52] = {}, h[32] = {};
    for (uint8_t &x : g) x = uint8_t(rng());
    for (int k = 0; k < 6; ++k) std::memcpy(t + 28 + 4 * k, g + 16 + 4 * k, 4);
    Put(h, ((Be(g) & 0x80000000u) ? 0xC0000000u : 0x20000000u) | 0x100002u);
    std::memcpy(h + 24, g + 12, 8);
    Check(ImageOf<KeptKind::kTexture>(g) == ImageOfShadow<KeptKind::kTexture>(t), "a texture's image");
    Check(ImageOf<KeptKind::kIndices>(g) == ImageOfShadow<KeptKind::kIndices>(h), "an index buffer's image");
    Put(h, 0x100001u);
    Check(ImageOf<KeptKind::kVertices>(g) == ImageOfShadow<KeptKind::kVertices>(h), "a vertex buffer's image");
  }
  // The entries against a plain map of what each shadow holds: random objects, words that change, writers that forget first.
  auto kept = std::make_unique<KeptHeaders>();
  std::map<uint32_t, std::pair<uint32_t, HeaderImage>> all;  // key -> the shadow and its words
  uint64_t asked = 0, answered = 0;
  for (int i = 0; i < 4000000; ++i) {
    const uint32_t n = rng() % 1000;
    const KeptKind kind = KeptKind(1 + n % 3);
    const uint32_t key = KeptHeaders::KeyOf(0xA0010000u + n * 0x130 + (n % 7) * 0x4000, kind);
    const auto it = all.find(key);
    HeaderImage image{{n * 11 + 1, kind == KeptKind::kVertices ? 0u : n & 1, kind == KeptKind::kTexture ? n * 7 : 0u}};
    if (rng() % 64 == 0) image.word[0] ^= rng() % 4;  // set up again in place
    if (it != all.end() && rng() % 256 == 0) {        // another writer (a lock on another thread)
      kept->Forget(key);
      it->second.second = image;
    }
    const auto shadow = [&] {
      switch (kind) {
        case KeptKind::kTexture: return kept->Shadow<KeptKind::kTexture>(key, image);
        case KeptKind::kIndices: return kept->Shadow<KeptKind::kIndices>(key, image);
        default: return kept->Shadow<KeptKind::kVertices>(key, image);
      }
    }();
    ++asked, answered += shadow != 0;
    if (shadow) {
      Check(it != all.end() && it->second.first == shadow && it->second.second == image, "an answer is the shadow, and holds the words");
    } else {
      auto &e = all[key];
      if (!e.first) e.first = 0x40000000u + uint32_t(all.size()) * 64;
      e.second = image;
      kept->Keep(key, e.first, image);
      const KeptHeader *k = kept->Find(key);
      Check(k && k->shadow == e.first && k->image == image, "kept");
    }
  }
  std::printf("1000 objects, 1 of 64 calls with other words: %.1f %% answered\n", 100.0 * answered / asked);
  Check(answered * 100 > asked * 88, "most calls are answered");
  std::printf(g_fail ? "%d failures\n" : "ok\n", g_fail);
  return g_fail != 0;
}
