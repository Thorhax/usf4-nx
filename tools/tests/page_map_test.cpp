// Port 1435: the page table of render/textures.cpp (renut_engine/gpu/render/page_map.h) against std::unordered_map.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/page_map_test.cpp -o t && ./t
#include "renut_engine/gpu/render/page_map.h"

#include <cstdio>
#include <random>
#include <unordered_map>

int main() {
  int bad = 0;
  std::mt19937 rng(1435);
  static int objects[64];
  for (int round = 0; round < 60; ++round) {
    renut::gpu::PageMap<int *> map;
    std::unordered_map<uint32_t, int *> model;
    const uint32_t span = round % 3 == 0 ? 40u : round % 3 == 1 ? 3000u : 0x100000u;
    const auto page = [&] { return round % 5 == 4 ? (rng() % span) * 256u & 0xFFFFFu : rng() % span; };
    bad += !map.empty() || map.find(7) != nullptr;
    for (int step = 0; step < 6000; ++step) {
      const uint32_t p = page();
      switch (rng() % 16) {
      case 0: {
        int *gone = &objects[rng() % 64];
        const size_t n = std::erase_if(model, [gone](const auto &e) { return e.second == gone; });
        bad += map.erase_value(gone) != n;
        break;
      }
      case 1: case 2: case 3: {
        int *value = &objects[rng() % 64];
        int *&a = map[p], *&b = model[p];
        bad += a != b;
        a = b = value;
        break;
      }
      default: {
        int **a = map.find(p);
        const auto b = model.find(p);
        bad += (a != nullptr) != (b != model.end()) || (a && *a != b->second);
      }
      }
      bad += map.size() != model.size() || map.empty() != model.empty();
    }
    for (const auto &[p, value] : model)
      bad += !map.find(p) || *map.find(p) != value;
    // Port 2024: next() gives every entry once a round and then null, wherever the last round stopped.
    uint32_t at = 0;
    for (int again = 0; again < 2; ++again) {
      std::unordered_multimap<int *, int> seen;
      size_t n = 0;
      while (int **value = map.next(at))
        seen.emplace(*value, 0), ++n;
      bad += n != model.size() || at != 0;
      for (const auto &[p, value] : model)
        bad += !seen.contains(value);
    }
    at = 0xFFFFFFF0u;
    bad += map.next(at) != nullptr || at != 0;
  }
  std::printf("page_map_test: %s\n", bad ? "FAILED" : "ok");
  return bad != 0;
}
