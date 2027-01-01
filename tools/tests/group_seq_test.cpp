// tabletennis-nx (2026-12-29): the mesh draws' list (app/src/renut_engine/gpu/d3d/group_seq.h): a frame like the last one finds every draw where
// it is due, one that lost or gained a few draws finds nearly all, and no call reads or writes past a list.
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/group_seq_test.cpp -o t.exe && ./t.exe (exit 0: all pass)
#include "renut_engine/gpu/d3d/group_seq.h"

#include <cstdio>
#include <memory>
#include <random>
#include <vector>

using renut::gpu::native::GroupDraw;
using renut::gpu::native::GroupSeq;

static int g_fail = 0;
static void Check(bool ok, const char *what) {
  if (!ok && g_fail++ < 10)
    std::printf("FAIL: %s\n", what);
}

int main() {
  std::mt19937 rng(1229);
  auto s = std::make_unique<GroupSeq>();
  const auto frame = [&](const std::vector<uint32_t> &draws) {
    uint32_t found = 0;
    for (const uint32_t key : draws) {
      const GroupDraw *const e = s->Find(key);
      if (e) {
        Check(e->key == key && e->index_struct == key * 3, "the entry is this draw's");
        Check(e >= s->list[s->now ^ 1] && e < s->list[s->now ^ 1] + GroupSeq::kMax, "inside the last list");
        ++found;
      }
      GroupDraw &w = s->Add();
      w = {key, key * 3, 0, 0, 0, 0, 0, 0};
    }
    Check(s->count <= GroupSeq::kMax && s->due <= GroupSeq::kMax, "the places");
    s->Frame();
    return found;
  };
  std::vector<uint32_t> draws;
  for (uint32_t i = 0; i < 530; ++i)
    draws.push_back(0xA0000000u + (rng() % 400) * 0x50);
  Check(frame(draws) == 0, "nothing to go by at first");
  Check(frame(draws) == draws.size(), "the same frame again: every draw");
  uint64_t all = 0, found = 0;
  for (int f = 0; f < 2000; ++f) {
    for (int k = 0; k < 3; ++k) {
      if (rng() & 1) draws.erase(draws.begin() + rng() % draws.size());
      else draws.insert(draws.begin() + rng() % draws.size(), 0xA0000000u + (rng() % 400) * 0x50);
    }
    found += frame(draws), all += draws.size();
  }
  std::printf("three draws of a frame come or go: %.1f %% found\n", 100.0 * found / all);
  Check(found * 100 > all * 95, "nearly all are found");
  // Shorter, empty and too long frames.
  Check(frame({}) == 0, "an empty frame");
  Check(frame(draws) == 0, "after an empty frame");
  std::vector<uint32_t> many;
  for (uint32_t i = 0; i < 5000; ++i) many.push_back(4 + 4 * i);
  frame(many);
  Check(frame(many) == GroupSeq::kMax, "what the list holds of a frame that is too long");
  for (int f = 0; f < 200; ++f) {
    std::vector<uint32_t> any(rng() % 3000);
    for (uint32_t &k : any) k = 4 + 4 * (rng() % 50);
    frame(any);
  }
  std::printf(g_fail ? "%d failures\n" : "ok\n", g_fail);
  return g_fail != 0;
}
