// Port 1186 (mf2_nx, MasaGratoR): uam's nv50_ir_pool.h: blocks of every size apart, aligned and kept, chunks given back.
//
// clang++ -std=c++20 -O2 -static -I app/thirdparty/uam/mesa-imported tools/tests/uam_pool_test.cpp
#include "../../app/thirdparty/uam/mesa-imported/codegen/nv50_ir_pool.cpp"

#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <list>
#include <random>
#include <thread>
#include <unordered_set>
#include <vector>

namespace {
std::atomic<long> g_big{0};  // operator new blocks alive
std::atomic<int> bad{0};
void expect(bool ok, const char *what) {
  if (!ok && ++bad < 10) std::printf("FAIL: %s\n", what);
}
}  // namespace
void *operator new(size_t n) {
  ++g_big;
  if (void *p = std::malloc(n ? n : 1)) return p;
  std::abort();
}
void operator delete(void *p) noexcept {
  if (p) --g_big, std::free(p);
}
void operator delete(void *p, size_t) noexcept { operator delete(p); }

namespace {
struct Block {
  uint8_t *p;
  size_t size;
  uint8_t fill;
};

void Run(uint32_t seed) {
  std::mt19937 rng(seed);
  for (int round = 0; round < 20; ++round) {
    std::vector<Block> live;
    for (int i = 0; i < 20000; ++i) {
      if (live.size() < 3000 && rng() % 5 < 3) {
        const size_t size = rng() % 40 == 0 ? rng() % 3000 : rng() % 200;
        auto *p = static_cast<uint8_t *>(nv50_ir::poolAllocate(size));
        expect(p && !(uintptr_t(p) & 15), "a block, 16-byte aligned");
        const uint8_t fill = uint8_t(rng());
        std::memset(p, fill, size);
        live.push_back({p, size, fill});
      } else if (!live.empty()) {
        const size_t k = rng() % live.size();
        const Block b = live[k];
        for (size_t j = 0; j < b.size; ++j)
          if (b.p[j] != b.fill) {
            expect(false, "a block nobody else wrote");
            break;
          }
        nv50_ir::poolRelease(b.p, b.size);
        live[k] = live.back();
        live.pop_back();
      }
      if (i % 5000 == 0) nv50_ir::poolTrim();  // with blocks in use: nothing given back
    }
    for (const Block &b : live) nv50_ir::poolRelease(b.p, b.size);
    nv50_ir::poolRelease(nullptr, 16);
    nv50_ir::poolTrim();
  }
  {  // the containers it serves, moved and copied
    std::deque<int, nv50_ir::PoolAllocator<int>> d;
    std::list<int, nv50_ir::PoolAllocator<int>> l;
    std::unordered_set<int, std::hash<int>, std::equal_to<int>, nv50_ir::PoolAllocator<int>> s;
    for (int i = 0; i < 5000; ++i) d.push_back(i), l.push_front(i), s.insert(i * 7);
    auto d2 = d;
    auto l2 = std::move(l);
    for (int i = 0; i < 5000; ++i) {
      expect(d2[size_t(i)] == i && s.count(i * 7) == 1 && l2.back() == i, "the containers' values");
      l2.pop_back();
    }
  }
  nv50_ir::poolTrim();
}
}  // namespace

int main() {
  const long before = g_big;
  Run(1);
  expect(g_big == before, "every chunk given back");
  std::thread a(Run, 2), b(Run, 3);
  a.join(), b.join();
  expect(g_big <= before + 1, "every chunk given back by each thread");
  void *kept = nv50_ir::poolAllocate(40);
  nv50_ir::poolTrim();
  std::memset(kept, 5, 40);
  expect(g_big == before + 1, "the chunk of a block in use stays");
  nv50_ir::poolRelease(kept, 40);
  nv50_ir::poolTrim();
  expect(g_big == before, "and goes after it");
  std::printf("uam_pool_test: %s\n", bad ? "FAILED" : "OK");
  return bad ? 1 : 0;
}
