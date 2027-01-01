// tabletennis-nx (2026-12-29): a cached copy's check by its written pages (renut_engine/gpu/render/copy_pages_rule.h).
//   clang++ -std=c++20 -O2 -static -I app/src tools/tests/copy_pages_rule_test.cpp -o t && ./t
// A model: guest memory, a mark a page (a store marks its first byte's page only) with the interval it was found in, ranges that begin and
// end anywhere. The answer by the pages must be that of all the bytes compared, with stores over a page's end among them.
#include "renut_engine/gpu/render/copy_pages_rule.h"

#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

using namespace renut::gpu;
constexpr uint32_t kPages = 24;
static std::vector<uint8_t> memory(kPages * 4096);
static uint32_t serial[kPages], interval = 1;
static uint64_t hashed = 0;
static int bad = 0;
static void Expect(bool ok, const char *what) {
  if (!ok && ++bad < 20)
    std::printf("FAIL: %s\n", what);
}

struct Range {
  uint32_t offset;
  size_t size;
  uint32_t proven = 0;
  std::vector<uint8_t> bytes;
  std::vector<uint64_t> hashes;
  uint64_t Hash(size_t begin, size_t end) const {
    Expect(begin < end && end <= size, "within the range");
    hashed += end - begin;
    uint64_t h = 0xCBF29CE484222325ull;
    for (size_t i = begin; i < end; ++i)
      h = (h ^ memory[offset + i]) * 0x100000001B3ull;
    return h ^ h >> 29;
  }
  void Take() {
    const size_t n = ((offset + size - 1) >> 12) - (offset >> 12) + 1;
    hashes.resize(2 * n);
    Expect(copy_pages::Take(offset, size, Hash(0, size), hashes.data(), hashes.data() + n, [&](size_t a, size_t b) { return Hash(a, b); }), "taken");
    bytes.assign(&memory[offset], &memory[offset] + size);
    proven = interval;
  }
  bool Same(bool spill) const {
    return copy_pages::Same(offset, size, spill, hashes.data(), hashes.data() + hashes.size() / 2, [&](uint32_t from, uint32_t to) {
      while (from <= to && serial[from] < proven)
        ++from;
      return from;
    }, [&](size_t a, size_t b) { return Hash(a, b); });
  }
  bool Really() const { return std::memcmp(bytes.data(), &memory[offset], size) == 0; }
};
static void Store(uint32_t at, uint32_t n, uint32_t changed) {  // 'n' bytes, of them the last 'changed' become others
  serial[at >> 12] = interval;
  for (uint32_t i = n - changed; i < n; ++i)
    memory[at + i] ^= 1;
}

int main() {
  for (const bool spill : {true, false}) {
    // The store this rule is for: it begins in the last bytes of an inner page and changes the next page's first bytes alone.
    Range r{2 * 4096 + 512, 5 * 4096};
    ++interval;
    r.Take();
    ++interval;
    Store(5 * 4096 - 4, 8, 4);
    Expect(!r.Really() && !r.Same(spill), "a store over the border of two inner pages");
    r.Take();
    ++interval;
    Store(5 * 4096 - 4, 8, 0);
    hashed = 0;
    Expect(r.Same(spill) && hashed == 4096 + (spill ? kTextureSpillBytes : 4096), "the same bytes again: that page and what the store may reach");
    // The page in front of the range: its stores reach no byte of it where it begins behind the first 256.
    ++interval;  // (the interval of the hashes counts itself)
    r.Take();
    ++interval;
    Store(2 * 4096 - 4, 8, 8);
    hashed = 0;
    Expect(r.Same(spill) && hashed == (spill ? 0 : 4096 - 512), "a range that begins further in");
    Range near{2 * 4096 + 252, 3 * 4096};
    near.Take();
    ++interval;
    Store(2 * 4096 - 4, 260, 4);
    Expect(!near.Really() && !near.Same(spill), "the last bytes a mark speaks for");
    Range zero{0, 9000};  // (no page before it)
    zero.Take();
    ++interval;
    Store(3, 1, 1);
    Expect(!zero.Same(spill), "memory's first page");
  }
  for (int behind = 0; behind < 9; ++behind) {  // a store of another thread while the hashes are taken (four pages, two hashes each, the whole one)
    const Range r{4096, 4 * 4096};
    const uint64_t whole = r.Hash(0, r.size);
    uint64_t pages[4], heads[4];
    int n = 0;
    const bool taken = copy_pages::Take(r.offset, r.size, whole, pages, heads, [&](size_t a, size_t b) {
      const uint64_t h = r.Hash(a, b);
      if (n++ == behind)
        memory[4096 + 9000] ^= 1;
      return h;
    });
    Expect(taken == (behind == 8), "hashes of other bytes are not kept");
  }
  std::mt19937 rng(2912);
  uint64_t checks = 0, changes = 0, over = 0, read = 0, whole = 0;
  std::vector<Range> ranges;
  for (int i = 0; i < 40; ++i) {
    const uint32_t offset = i % 8 ? rng() % (12 * 4096) : rng() % 5000;
    ranges.push_back({offset, 1 + rng() % (kPages * 4096 - offset)});
    ranges.back().Take();
  }
  for (int step = 0; step < 400000; ++step) {
    if (rng() % 4 == 0)
      ++interval;
    for (uint32_t n = rng() % 3; n--;) {
      const uint32_t size = 1u + rng() % 256;
      uint32_t at = rng() % (kPages * 4096 - 256);
      if (rng() % 2)
        at = (1 + rng() % (kPages - 2)) * 4096 - 1 - rng() % size;
      const uint32_t changed = rng() % 40 ? 0 : 1 + rng() % size;
      Store(at, size, changed);
      over += changed && at >> 12 != (at + size - 1) >> 12;
    }
    Range &r = ranges[rng() % ranges.size()];
    hashed = 0;
    const bool really = r.Really(), same = r.Same(rng() % 4 != 0);
    Expect(same == really, "the pages say what the bytes say");
    ++checks, changes += !really, read += hashed, whole += r.size;
    if (same)
      r.proven = interval;
    else
      r.Take();
  }
  std::printf("%llu checks, %llu changes, %llu changing stores over a page's end, %.0f %% of the bytes read: %s\n", (unsigned long long)checks,
              (unsigned long long)changes, (unsigned long long)over, 100.0 * double(read) / double(whole), bad ? "WRONG" : "ok");
  Expect(changes > 5000 && checks - changes > 5000 && over > 2000, "enough of each");
  return bad != 0;
}
