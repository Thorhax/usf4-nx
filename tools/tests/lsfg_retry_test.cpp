// Port 1213 (fh1-nx, KazekiKitten): lsfg_retry.h, when frame generation is tried again after a shortage of memory.
//   clang++ -std=c++20 -O2 -static -I app/src tools/tests/lsfg_retry_test.cpp -o t.exe && ./t.exe
#include "renut_engine/gpu/backend/lsfg_retry.h"

#include <cstdio>

using renut::gpu::lsfg_retry::Retry;

static int g_bad = 0;
#define CHECK(x) do { if (!(x)) { std::printf("FAIL %d: %s\n", __LINE__, #x); ++g_bad; } } while (0)

int main() {
  constexpr uint64_t s = Retry::kSecond;
  Retry r;
  CHECK(!r.Waiting(0) && !r.Waiting(~0ull));
  // One shortage after another, each found by the try that the wait before it allowed.
  uint64_t now = 100 * s;
  for (const uint32_t wait : {5u, 10u, 20u, 40u, 60u, 60u, 60u}) {
    CHECK(r.Short(now) == wait);
    CHECK(r.Waiting(now) && r.Waiting(now + wait * s - 1) && !r.Waiting(now + wait * s));
    now += wait * s;
  }
  // It worked for two minutes: the next shortage starts at 5 again; within them, it goes on.
  CHECK(r.Short(now + Retry::kCalm - 1) == 60);
  now += Retry::kCalm - 1 + 60 * s;
  CHECK(r.Short(now + Retry::kCalm) == 5);
  now += Retry::kCalm + 5 * s;
  CHECK(r.Short(now + 1) == 10);
  // Turned off and on: at once, and from 5.
  CHECK(r.Waiting(now + 2));
  r.Forget();
  CHECK(!r.Waiting(now + 2));
  CHECK(r.Short(now + 3) == 5);
  r.Forget();
  r.Forget();
  CHECK(!r.Waiting(0));
  // At the clock's zero (nothing says the first tick is not one).
  Retry z;
  CHECK(z.Short(0) == 5 && z.Waiting(0) && z.Waiting(5 * s - 1) && !z.Waiting(5 * s));
  std::printf(g_bad ? "lsfg_retry_test: %d failed\n" : "lsfg_retry_test: OK\n", g_bad);
  return g_bad ? 1 : 0;
}
