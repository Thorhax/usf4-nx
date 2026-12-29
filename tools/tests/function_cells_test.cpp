// Port 1484 (2026-12-27): rex/system/function_cells.h, the cells in front of FunctionDispatcher's map. 1: with random sets, removals and look-ups
// (addresses that share cells, address 0 and 4, the last address, a function too far away) every look-up gives what the map alone gives.
// 2: four readers beside a writer never get a function that was not the address's own.
//
//   clang++ -std=c++23 -O2 -Isdk/include tools/tests/function_cells_test.cpp -o function_cells_test && ./function_cells_test
#include <rex/system/function_cells.h>

#include <atomic>
#include <cstdio>
#include <mutex>
#include <random>
#include <thread>
#include <unordered_map>
#include <vector>

using rex::runtime::FunctionCells;

int failures = 0;
void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  if (!ok) ++failures;
}

struct Table {  // as the dispatcher uses them
  std::unordered_map<uint32_t, uintptr_t> map;
  FunctionCells near;
  std::mutex mutex;
  uintptr_t anchor = 0x7100123450;
  uint64_t cells = 0;
  uintptr_t Get(uint32_t a, bool count = true) {
    if (uintptr_t f = near.Get(a, anchor)) {
      if (count) ++cells;
      return f;
    }
    std::lock_guard lock(mutex);
    auto it = map.find(a);
    if (it == map.end() || !it->second) return 0;
    near.Put(a, it->second, anchor);
    return it->second;
  }
  void Set(uint32_t a, uintptr_t f) {
    std::lock_guard lock(mutex);
    map[a] = f;
    near.Drop(a);
  }
  void Erase(uint32_t a) {
    std::lock_guard lock(mutex);
    map.erase(a);
    near.Drop(a);
  }
};

int main() {
  {
    Table t;
    std::mt19937_64 rng(1484);
    std::vector<uint32_t> addresses = {0, 4, 8, 0xFC, 0x100, 0x104, 0xFFFFFFFC, 0xFFFFFFFF, 1, 2, 3, 5};
    for (int i = 0; i < 300; ++i) addresses.push_back(0x82000000u + uint32_t(rng() % 0x4000) * 4);
    uint64_t wrong = 0, gets = 0, far = 0;
    for (uint32_t a : addresses) wrong += t.Get(a) != 0;  // nothing is in there yet
    for (int step = 0; step < 3000000; ++step) {
      const uint32_t a = addresses[rng() % 8 ? rng() % 24 : rng() % addresses.size()];
      const uint32_t what = uint32_t(rng() % 100);
      if (what < 4) {
        uintptr_t f = t.anchor + int64_t(int32_t(uint32_t(rng())));
        if (what == 0) f = t.anchor + (int64_t(1) << 31), ++far;       // one too far
        if (what == 1) f = t.anchor - (int64_t(1) << 31);              // the last that fits
        if (what == 2 && rng() % 4 == 0) f = rng() % 2 ? 0 : t.anchor + (int64_t(5) << 32);
        t.Set(a, f);
      } else if (what < 6) {
        t.Erase(a);
      } else {
        const auto it = t.map.find(a);
        wrong += t.Get(a) != (it == t.map.end() ? 0 : it->second);
        ++gets;
      }
    }
    std::printf("  %llu look-ups, %llu from the cells, %llu functions too far, %llu wrong\n", (unsigned long long)gets,
                (unsigned long long)t.cells, (unsigned long long)far, (unsigned long long)wrong);
    Check(!wrong && t.cells > gets / 4, "1: the map's answers");
  }
  {
    Table t;
    std::atomic<bool> stop{false};
    std::atomic<uint64_t> wrong{0}, found{0};
    const auto Function = [&](uint32_t a, uint32_t k) { return (t.anchor & ~uintptr_t(7)) + a % 4096 * 16 + k; };  // k 0..7: which of its functions
    std::vector<std::thread> readers;
    for (int id = 0; id < 4; ++id)
      readers.emplace_back([&, id] {
        std::mt19937 rng(id + 1);
        uint64_t n = 0;
        while (!stop.load(std::memory_order_relaxed)) {
          const uint32_t a = 0x82000000u + rng() % 256 * 4;
          if (const uintptr_t f = t.Get(a, false)) ++n, wrong += (f & ~uintptr_t(7)) != Function(a, 0);
        }
        found += n;
      });
    std::mt19937 rng(99);
    for (int step = 0; step < 400000; ++step) {
      const uint32_t a = 0x82000000u + rng() % 256 * 4;
      if (rng() % 3) t.Set(a, Function(a, rng() % 8));
      else t.Erase(a);
      if (rng() % 16 == 0) {  // what the writer itself set or removed it sees at once
        t.Set(a, Function(a, 5));
        wrong += t.Get(a, false) != Function(a, 5);
        t.Erase(a);
        wrong += t.Get(a, false) != 0;
      }
    }
    stop = true;
    for (auto& r : readers) r.join();
    std::printf("  %llu found beside the writer, %llu wrong\n", (unsigned long long)found.load(), (unsigned long long)wrong.load());
    Check(!wrong.load() && found.load() > 10000, "2: beside a writer");
  }
  std::printf("function_cells_test: %s\n", failures ? "FAIL" : "PASS");
  return failures != 0;
}
