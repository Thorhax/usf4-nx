// Port 1166: the heap walk of app/src/renut_engine/gpu/backend/heap_snapshot.h over a made-up heap of newlib's form: the
// counts against the list it was made from, the vtable key, the growth, and memory that is no chunk.
//   clang++ -std=c++20 -O2 -Iapp/src -Isdk/thirdparty/fmt/include -DFMT_HEADER_ONLY tools/tests/heap_snapshot_test.cpp -o t.exe
#include "renut_engine/gpu/backend/heap_snapshot.h"

#include <cstdio>
#include <cstring>
#include <map>
#include <memory>
#include <random>
#include <vector>

using namespace renut::gpu::heap_snapshot;

static int g_bad = 0;
static void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("wrong: %s\n", what);
    ++g_bad;
  }
}

struct Heap {
  std::vector<uint64_t> words;
  size_t at = 0;  // words used
  bool prev_used = true;
  Heap() : words(4 << 20) { if (Begin() & 15) at = 1; }
  uintptr_t Begin() const { return reinterpret_cast<uintptr_t>(words.data()); }
  uintptr_t Top() const { return Begin() + at * 8; }
  void Chunk(uint64_t size, bool used, uint64_t first) {
    words[at + 1] = size | (prev_used ? 1 : 0);
    words[at + 2] = first;
    at += size / 8;
    prev_used = used;
    words[at + 1] = 1 << 20 | (used ? 1 : 0);  // the top chunk
  }
};

int main() {
  std::mt19937 rng(5);
  constexpr uintptr_t image = 0x7100000000, image_end = image + 0x4000000;
  Heap heap;
  auto table = std::make_unique<Table>();
  std::map<std::pair<uint64_t, uint64_t>, uint32_t> want;
  Totals sum;
  const auto fill = [&](int chunks) {
    for (int i = 0; i < chunks; ++i) {
      const bool used = !heap.prev_used || rng() % 4;  // (free neighbours are always merged)
      const uint64_t size = rng() % 50 == 0 ? 0x2000 + 16 * (rng() % 256) : 32 + 16 * (rng() % 120);
      const bool object = rng() % 2;
      const uint64_t first = object ? image + 16 * (1 + rng() % 40) : rng();
      heap.Chunk(size, used, first);
      if (used) {
        sum.used += size, ++sum.used_blocks;
        ++want[{size, object && size <= 2048 ? (first - image) >> 4 : 0}];
      } else {
        sum.free_bytes += size, ++sum.free_pieces;
        sum.largest_free = std::max(sum.largest_free, size);
      }
    }
  };
  const auto same = [&](const Totals &t) {
    return t.used == sum.used && t.used_blocks == sum.used_blocks && t.free_bytes == sum.free_bytes &&
           t.free_pieces == sum.free_pieces && t.largest_free == sum.largest_free;
  };
  const auto counts = [&](const Totals &t) {
    uint64_t missing = 0;
    size_t found = 0;
    for (const Kind &k : table->kinds) {
      if (!k.count)
        continue;
      const auto it = want.find({k.key & kSizeMask, k.key >> 36});
      if (it == want.end() || it->second != k.count)
        return false;
      ++found;
    }
    for (const auto &[key, n] : want)
      missing += key.first * n;
    for (const Kind &k : table->kinds)
      missing -= (k.key & kSizeMask) * k.count;
    return missing == t.not_counted && (found == want.size() || t.not_counted);
  };

  fill(20000);
  Totals t = Walk(heap.Begin(), heap.Top(), image, image_end, *table);
  Check(same(t) && t.not_walked == 0, "the first walk's totals");
  Check(counts(t), "the first walk's counts");
  Check(Biggest(*table, true) == "nothing over the least", "growth after one walk");

  // A leak: 5,000 objects of one class.
  for (int i = 0; i < 5000; ++i) {
    heap.Chunk(1040, true, image + 0x12340);
    sum.used += 1040, ++sum.used_blocks;
    ++want[{1040, 0x1234}];
  }
  fill(100);
  t = Walk(heap.Begin(), heap.Top(), image, image_end, *table);
  Check(same(t) && counts(t), "the second walk");
  const std::string grown = Biggest(*table, true);
  Check(grown == "5.0 MB = 5000 x 1040 (image+0x12340)", "the leak's line");
  std::printf("grown: %s\n", grown.c_str());

  // Memory that is no chunk ends the walk there.
  const uintptr_t before = heap.Top();
  heap.Chunk(4096, true, 0);
  heap.words[(before - heap.Begin()) / 8 + 1] = 1;
  t = Walk(heap.Begin(), heap.Top(), image, image_end, *table);
  Check(same(t) && t.not_walked == 4096, "a chunk of no size");
  heap.words[(before - heap.Begin()) / 8 + 1] = 1ull << 40 | 1;
  t = Walk(heap.Begin(), heap.Top(), image, image_end, *table);
  Check(same(t) && t.not_walked == 4096, "a chunk past the top");
  t = Walk(0, heap.Top(), image, image_end, *table);
  Check(t.used == 0 && t.not_walked == 0, "no heap yet");

  // More kinds than the table holds: counted as not counted, never lost.
  Heap wide;
  auto small = std::make_unique<Table>();
  uint64_t bytes = 0;
  for (uint64_t i = 0; i < 20000; ++i) {
    wide.Chunk(32 + 16 * (i % 100), true, image + 16 * (1 + i));
    bytes += 32 + 16 * (i % 100);
  }
  t = Walk(wide.Begin(), wide.Top(), image, image_end, *small);
  uint64_t held = 0;
  for (const Kind &k : small->kinds)
    held += (k.key & kSizeMask) * k.count;
  Check(t.used == bytes && t.not_counted > 0 && held + t.not_counted == bytes, "more kinds than places");
  std::printf("heap_snapshot_test: %zu kinds, %llu blocks: %s\n", want.size(), (unsigned long long)sum.used_blocks,
              g_bad ? "FAIL" : "PASS");
  return g_bad ? 1 : 0;
}
