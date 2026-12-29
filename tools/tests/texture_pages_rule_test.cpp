// tabletennis-nx (2026-12-29, tt_texture_page_hashes): a texture's whole hash by its written pages
// (renut_engine/gpu/render/texture_pages_rule.h).
//   clang++ -std=c++20 -O2 -static -I app/src tools/tests/texture_pages_rule_test.cpp -o t && ./t
// A model: guest memory, a card a page (a store marks its first byte's page only), the pages' serials, intervals; a store may
// mark its card in one interval and land its bytes in the next. Two textures' checks run over it, one by its pages, one hashing
// everything, and must say the same: the same content, the same hash as every page hashed afresh.
#include "renut_engine/gpu/render/texture_pages_rule.h"

#include <cstdio>
#include <cstring>
#include <random>

using namespace renut::gpu;

constexpr uint32_t kPages = 40;
struct World {
  std::vector<uint8_t> bytes = std::vector<uint8_t>(kPages * 4096);
  std::vector<uint8_t> written = std::vector<uint8_t>(kPages);
  std::vector<uint32_t> serial = std::vector<uint32_t>(kPages);
  uint32_t interval = 1;
  uint64_t hashed = 0;

  // The cards' check: the range's pages and the one before.
  bool Clean(uint32_t page, uint32_t size, uint32_t proven) {
    bool clean = true;
    for (uint32_t p = page - 1; p <= page + (size - 1) / 4096; ++p) {
      if (written[p]) {
        written[p] = 0;
        serial[p] = interval;
      }
      clean &= serial[p] < proven;
    }
    return clean;
  }
  uint32_t Next(uint32_t from, uint32_t to, uint32_t since) const {
    while (from <= to && serial[from] < since)
      ++from;
    return from;
  }
  static uint64_t Hash(const void *data, size_t n) {
    uint64_t h = 0xCBF29CE484222325ull;
    for (size_t i = 0; i < n; ++i)
      h = (h ^ static_cast<const uint8_t *>(data)[i]) * 0x100000001B3ull;
    return h ^ h >> 29;
  }
  uint64_t Page(uint32_t page, uint32_t from, uint32_t size, uint64_t seed) {
    hashed += size;
    return Hash(&bytes[page * 4096 + from], size) * 31 + seed * 0x9E3779B97F4A7C15ull;
  }
};

struct Checked {
  uint32_t pages[2], sizes[2];
  TexturePages kept;
  bool spill = true;
  uint32_t proven = UINT32_MAX;
  uint64_t hash = 0;
  uint32_t lines = 0;
  bool ahead = true;  // each page hashed was asked for: last, or as the one before the last

  // As HashAgain: true when the content is another than at the last check.
  bool Changed(World &w) {
    bool clean = proven != UINT32_MAX;
    for (int i = 0; i < 2; ++i)
      if (pages[i] && sizes[i])
        clean &= w.Clean(pages[i], sizes[i], proven);
    proven = w.interval;
    if (clean)
      return false;
    const auto next = [&](uint32_t a, uint32_t b, uint32_t s) { return w.Next(a, b, s); };
    const auto page = [&](uint32_t p, uint32_t f, uint32_t n, uint64_t s) { return w.Page(p, f, n, s); };
    kept.SetExtent(pages, sizes);
    const uint64_t was = hash;
    std::vector<uint32_t> asked;
    const auto ask = [&](uint32_t p, uint32_t bytes) { asked.push_back(p), lines = bytes; };
    const auto hashed = [&](uint32_t p, uint32_t f, uint32_t n, uint64_t s) {
      ahead &= !asked.empty() && (asked.back() == p || (asked.size() > 1 && asked[asked.size() - 2] == p));
      ahead &= asked.back() != p || f + n <= lines;
      return page(p, f, n, s);
    };
    hash = kept.Same(w.interval, spill, next, ask, hashed) ? kept.whole : kept.TakeWhole(w.interval, false, next, page, World::Hash);
    return hash != was;
  }
  std::vector<uint8_t> Bytes(const World &w) const {
    std::vector<uint8_t> b;
    for (int i = 0; i < 2; ++i)
      if (pages[i])
        b.insert(b.end(), &w.bytes[pages[i] * 4096], &w.bytes[pages[i] * 4096] + sizes[i]);
    return b;
  }
};

int main() {
  int bad = 0;
  const auto expect = [&](bool ok, const char *what) {
    if (!ok && ++bad < 20)
      std::printf("FAIL: %s\n", what);
  };
  {  // which pages: a written page and the one behind it, each once, in order, within the range
    std::mt19937 rng(1);
    for (int round = 0; round < 20000; ++round) {
      const uint32_t first = 1 + rng() % 8, last = first + rng() % 8;
      bool written[20];
      for (bool &w : written)
        w = rng() % 4 == 0;
      std::vector<uint32_t> want, got;
      for (uint32_t p = first; p <= last; ++p)
        if (written[p] || written[p - 1])
          want.push_back(p);
      ForPagesWritten(first, last, [&](uint32_t a, uint32_t b) {
        while (a <= b && !written[a])
          ++a;
        return a;
      }, [&](uint32_t p, bool front) {
        got.push_back(p);
        expect(front == !written[p], "only the page before it was written");
        return true;
      });
      expect(want == got, "the pages that may have been written");
    }
  }
  {  // a neighbour that writes the texture's last page behind its end, every interval: that page's part alone is hashed
    World w;
    Checked t{{4, 0}, {5 * 4096 + 100, 0}};
    t.Changed(w);
    for (int i = 0; i < 100; ++i) {
      ++w.interval;
      w.bytes[9 * 4096 + 200] = uint8_t(i);
      w.written[9] = 1;
      w.hashed = 0;
      expect(!t.Changed(w), "the neighbour's bytes are not the texture's");
      expect(w.hashed == 100 || i == 0, "only the texture's part of the shared page is read");
    }
    ++w.interval;
    w.hashed = 0;
    w.bytes[6 * 4096] ^= 1;
    w.written[5] = 1;  // a store that began in the page before
    expect(t.Changed(w), "a store that ran into the page is seen");
  }
  {  // a neighbour that writes the page in front of the texture, every interval: the first bytes alone are read
    World w;
    Checked t{{4, 0}, {5 * 4096, 0}};
    t.Changed(w);
    for (int i = 0; i < 100; ++i) {
      ++w.interval;
      w.bytes[3 * 4096 + 200] = uint8_t(i);
      w.written[3] = 1;
      w.hashed = 0;
      expect(!t.Changed(w), "the page in front is not the texture's");
      expect(w.hashed == kTextureSpillBytes || i == 0, "only what a store may reach is read");
    }
    ++w.interval;
    w.bytes[4 * 4096 + kTextureSpillBytes - 1] ^= 1;
    w.written[3] = 1;
    expect(t.Changed(w), "the last byte a mark speaks for");
  }
  std::mt19937 rng(2912);
  uint64_t checks = 0, changes = 0, read = 0, whole = 0;
  for (int round = 0; round < 3000; ++round) {
    World w;
    for (uint8_t &b : w.bytes)
      b = uint8_t(rng() % 2);
    Checked t[2];
    t[0] = {{1 + uint32_t(rng() % 10), 0}, {1 + uint32_t(rng() % (12 * 4096)), 0}};
    t[0].spill = rng() % 4 != 0;
    t[1] = {{1 + uint32_t(rng() % 10), 25 + uint32_t(rng() % 5)}, {1 + uint32_t(rng() % (12 * 4096)), 1 + uint32_t(rng() % (9 * 4096))}};
    std::vector<uint8_t> held[2];
    struct Late { uint32_t at; uint8_t value; };
    std::vector<Late> late;  // card marked, bytes under way
    for (int step = 0; step < 60; ++step) {
      for (uint32_t n = rng() % 4; n--;) {
        // (one mark for a group of up to 256 bytes, as the generated code has them; many of them over a page's end)
        const uint32_t size = 1u << rng() % 9, at = rng() % 3 ? rng() % (kPages * 4096 - 256) : (1 + rng() % (kPages - 2)) * 4096 - rng() % size;
        w.written[at >> 12] = 1;
        for (uint32_t i = rng() % 2 ? 0 : size - 1; i < size; ++i) {  // (or its last byte alone is another one)
          const uint8_t value = uint8_t(rng() % 2);
          if (rng() % 8 == 0)
            late.push_back({at + i, value});
          else
            w.bytes[at + i] = value;
        }
      }
      const int who = int(rng() % 2);
      Checked &c = t[who];
      const std::vector<uint8_t> now = c.Bytes(w);
      w.hashed = 0;
      const bool changed = c.Changed(w), really = now != held[who];
      ++checks;
      changes += changed;
      read += w.hashed;
      whole += now.size();
      expect(changed == really, "the check sees what changed, and nothing else");
      expect(c.ahead, "a page is asked for before the one in front of it is hashed, and no further ahead");
      held[who] = now;
      if (c.kept.interval != UINT32_MAX) {
        TexturePages fresh;
        fresh.SetExtent(c.pages, c.sizes);
        const uint64_t all = fresh.TakeWhole(w.interval, true, [&](uint32_t, uint32_t to, uint32_t) { return to + 1; },
                                             [&](uint32_t p, uint32_t f, uint32_t n, uint64_t s) { return w.Page(p, f, n, s); }, World::Hash);
        expect(all == c.hash && fresh.hashes == c.kept.hashes, "the kept hashes are the memory's");
      }
      if (rng() % 2) {  // a kick; what was under way has landed when the next interval's checks run
        ++w.interval;
        for (const Late &l : late)
          w.bytes[l.at] = l.value;
        late.clear();
      }
    }
  }
  std::printf("%llu checks, %llu changes, %.1f %% of the bytes read\n", (unsigned long long)checks, (unsigned long long)changes,
              100.0 * double(read) / double(whole));
  std::printf("texture_pages_rule_test: %s\n", bad ? "FAILED" : "OK");
  return bad ? 1 : 0;
}
