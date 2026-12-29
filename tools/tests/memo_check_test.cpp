// Port 1439 (renut_memo_check): which uses of a kept answer are compared and what is counted and logged
// (renut_engine/gpu/render/memo_check.h), and the page table's own check (page_map.h, sound()).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/memo_check_test.cpp -o t && ./t
#include <cstddef>
#include <cstdint>
#include <memory>
#include <utility>
#define private public  // (the page table is damaged by hand below)
#include "renut_engine/gpu/render/page_map.h"
#undef private
#include "renut_engine/gpu/render/memo_check.h"

#include <cstdio>
#include <cstring>
#include <random>

using namespace renut::gpu;

namespace renut::gpu {
uint64_t g_memo_mark = kMemoUnread;
static uint64_t g_key = 0;
static int g_latched = 0;
uint64_t LatchMemoMark() {
  ++g_latched;
  return g_memo_mark = g_key;
}
}  // namespace renut::gpu

int main() {
  int bad = 0;
  // Every kind has a name of its own.
  for (uint32_t i = 0; i < kMemoKinds; ++i) {
    bad += !kMemoNames[i] || !*kMemoNames[i];
    for (uint32_t j = 0; j < i; ++j)
      bad += !std::strcmp(kMemoNames[i], kMemoNames[j]);
  }
  // Off: no use is due. On: the first use and each n-th after it, each kind by itself.
  for (uint32_t every : {0u, 1u, 2u, 7u, 1000u}) {
    MemoCounts c;
    c.every = every;
    for (uint32_t use = 0; use < 5000; ++use) {
      bad += c.Due(kMemoSurface) != (every && use % every == 0);
      if (use % 3 == 0)
        bad += c.Due(kMemoSampler) != (every && (use / 3) % every == 0);
    }
  }
  // Logged once a kind, counted always; the report at the first, at 1024, each doubling and each 262,144.
  {
    MemoCounts c;
    c.every = 1;
    uint64_t reports = 0, logged = 0, wrong = 0;
    for (uint64_t n = 1; n <= 1u << 20; ++n) {
      const MemoKind kind = MemoKind(n % kMemoKinds);
      const bool same = n % 5000 != 0;
      wrong += !same;
      logged += c.Note(kind, same);
      const bool report = c.ReportDue();
      bad += report != (n == 1 || (n >= 1024 && ((n & (n - 1)) == 0 || n % 262144 == 0)));
      reports += report;
    }
    uint64_t sum = 0, sum_wrong = 0, kinds_wrong = 0;
    for (uint32_t i = 0; i < kMemoKinds; ++i) {
      sum += c.compared[i];
      sum_wrong += c.wrong[i];
      kinds_wrong += c.wrong[i] != 0;
    }
    bad += c.all != 1u << 20 || sum != c.all || c.all_wrong != wrong || sum_wrong != wrong || logged != kinds_wrong ||
           reports != 13;
  }
  // The two lines: the word the logs are searched for in the first alone, every kind in the second, neither longer than its room.
  {
    MemoCounts c;
    c.every = 1;
    for (uint32_t i = 0; i < kMemoKinds; ++i)
      c.compared[i] = c.wrong[i] = UINT64_MAX;
    c.all = c.all_wrong = UINT64_MAX;
    c.every = UINT32_MAX;
    char line[kMemoLine];
    MemoReportText(line, sizeof(line), c);
    bad += std::strlen(line) + 1 >= sizeof(line) || std::strstr(line, "DIFFERENCE") != nullptr;
    for (const char *name : kMemoNames)
      bad += !std::strstr(line, name);
    for (uint32_t i = 0; i < kMemoKinds; ++i) {
      MemoDifferenceText(line, sizeof(line), MemoKind(i), UINT64_MAX, UINT64_MAX, UINT64_MAX);
      bad += std::strlen(line) + 1 >= sizeof(line) || !std::strstr(line, "DIFFERENCE") || !std::strstr(line, kMemoNames[i]);
    }
    for (size_t size : {size_t(1), size_t(40), size_t(200)}) {
      std::memset(line, 'x', sizeof(line));
      MemoReportText(line, size, c);
      bad += std::strlen(line) >= size || line[size] != 'x';
    }
  }
  // The mark: the key is read once; an entry stored with it never has the epoch it is of, nor another of this run.
  for (uint64_t key : {uint64_t(0), kMemoMark}) {
    g_key = key;
    g_memo_mark = kMemoUnread;
    g_latched = 0;
    bad += MemoMark() != key || MemoMark() != key || g_latched != 1;
    for (uint64_t epoch = 1; epoch < 100; ++epoch)
      bad += ((epoch ^ MemoMark()) == epoch) != (key == 0) || (key && (epoch ^ MemoMark()) < 1000000);
  }
  // The page table is sound at every step, and one entry moved, doubled, lost or miscounted is seen.
  std::mt19937 rng(1439);
  static int objects[8];
  for (int round = 0; round < 40; ++round) {
    PageMap<int *> map;
    bad += !map.sound();
    for (int step = 0; step < 400; ++step) {
      if (rng() % 8 == 0)
        map.erase_value(&objects[rng() % 8]);
      else
        map[rng() % (round % 2 ? 64u : 0x20000u)] = &objects[rng() % 8];
      bad += !map.sound();
    }
    map[12345 + round] = &objects[0];
    PageMap<int *>::Entry *used = nullptr, *none = nullptr;
    for (uint32_t i = 0; i <= map.mask_; ++i) {
      PageMap<int *>::Entry &e = map.entries_[i];
      if (e.page == 12345u + round)
        used = &e;
      else if (e.page == UINT32_MAX && map.entries_[(i + map.mask_) & map.mask_].page == UINT32_MAX)
        none = &e;  // (a place after an empty one, not the page's home: no search of 'used' comes here)
    }
    if (!used || !none) {
      ++bad;
      continue;
    }
    const auto keep = *used;
    if (uint32_t(none - map.entries_.get()) != map.Home(keep.page)) {
      *none = keep, *used = {};  // moved
      bad += map.sound();
      *used = keep;  // doubled, and the count wrong
      bad += map.sound();
      ++map.count_;  // doubled
      bad += map.sound();
      --map.count_, *none = {};
      bad += !map.sound();
    }
    *used = {};  // lost
    bad += map.sound();
    *used = keep;
    bad += !map.sound();
  }
  std::printf("memo_check_test: %s\n", bad ? "FAILED" : "ok");
  return bad != 0;
}
