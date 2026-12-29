// Port 1443 (host code round, 2026-12-27): the ring cleaner's queue (backend/job_ring.h) against std::deque: empty, one, full,
// grown while its places are wrapped round, more in it than is taken; with a job that owns memory, one that is plain bytes and
// one that can only be moved. The class with its threads: tools/tests/ring_cleaner_order_test.py.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/job_ring_test.cpp -o jr.exe && ./jr.exe
#include "renut_engine/gpu/backend/job_ring.h"

#include <cstdint>
#include <cstdio>
#include <deque>
#include <memory>
#include <random>
#include <string>
#include <utility>

namespace {

int g_bad = 0;

void Check(bool ok, const char *what) {
  if (!ok && ++g_bad <= 10)
    std::printf("FAIL: %s\n", what);
}

struct Plain {
  uint64_t a, b;
  bool operator==(const Plain &) const = default;
};

template <typename T, typename Make>
void Against(const Make &make, const char *what) {
  std::minstd_rand r(7);
  for (int share = 1; share <= 7; ++share) {  // of 8 steps, those that put one in: a queue that stays short, and one that grows
    renut::gpu::JobRing<T> ring;
    std::deque<T> model;
    uint64_t n = 0;
    Check(ring.empty() && ring.size() == 0, what);
    for (int step = 0; step < 20000; ++step) {
      if (int(r() % 8) < share) {
        ring.push_back(make(n));
        model.push_back(make(n));
        ++n;
      } else if (!model.empty()) {
        Check(ring.front() == model.front(), what);
        Check(ring.Take() == model.front(), what);
        model.pop_front();
      }
      Check(ring.size() == model.size() && ring.empty() == model.empty(), what);
    }
    while (!model.empty()) {
      Check(!ring.empty() && ring.Take() == model.front(), what);
      model.pop_front();
    }
    Check(ring.empty() && ring.size() == 0, what);
  }
  for (uint32_t taken = 0; taken <= 40; ++taken) {  // exactly full, its first place anywhere, then one more
    renut::gpu::JobRing<T> ring;
    for (uint32_t i = 0; i < taken; ++i) {
      ring.push_back(make(1000 + i));
      Check(ring.Take() == make(1000 + i) && ring.empty(), what);
    }
    for (uint32_t i = 0; i < 65; ++i)
      ring.push_back(make(i));
    for (uint32_t i = 0; i < 65; ++i)
      Check(ring.size() == 65 - i && ring.Take() == make(i), what);
    Check(ring.empty(), what);
  }
}

}  // namespace

int main() {
  Against<std::string>([](uint64_t n) { return "a job with memory of its own, number " + std::to_string(n); }, "a string");
  Against<Plain>([](uint64_t n) { return Plain{n, ~n}; }, "plain bytes");
  {
    renut::gpu::JobRing<std::unique_ptr<int>> ring;
    auto owned = std::make_shared<int>(0);
    for (int i = 0; i < 40; ++i)
      ring.push_back(std::make_unique<int>(i));
    for (int i = 0; i < 40; ++i) {
      const auto p = ring.Take();
      Check(p && *p == i, "a job that can only be moved");
    }
    renut::gpu::JobRing<std::shared_ptr<int>> held;
    held.push_back(std::shared_ptr<int>(owned));
    (void)held.Take();
    Check(owned.use_count() == 1, "a taken job leaves nothing behind in its place");
  }
  std::printf(g_bad ? "%d wrong\n" : "job ring: ok\n", g_bad);
  return g_bad != 0;
}
