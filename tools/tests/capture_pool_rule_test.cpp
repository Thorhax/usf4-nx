// Port 1440 (2026-12-27): app/src/renut_engine/gpu/backend/capture_pool_rule.h against the test CapturePool::KeepLocked made
// before it, over every edge of the counts and the byte cap.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/capture_pool_rule_test.cpp -o cpr.exe && ./cpr.exe
#include "renut_engine/gpu/backend/capture_pool_rule.h"

#include <cstdio>
#include <initializer_list>

int main() {
  constexpr size_t kMaxFree = 2048, kMaxFreeSmall = 8192;
  long checks = 0, bad = 0;
  for (const bool small : {false, true})
    for (const size_t max_free : {size_t(2048), size_t(4096), size_t(16384)})
      for (const size_t max_held : {size_t(8) << 20, size_t(64) << 20, size_t(512) << 20}) {
        const auto rule = renut::gpu::PoolKeepRule::Make(small, kMaxFreeSmall, max_free, kMaxFree, max_held);
        for (const size_t edge : {size_t(1), kMaxFree, size_t(4096), kMaxFreeSmall, size_t(16384)})
          for (int d = -1; d <= 1; ++d)
            for (const size_t c_held : {size_t(0), size_t(700), size_t(12888)})
              for (long h = -2; h <= 2; ++h) {
                const size_t count = edge + size_t(d), held = max_held - c_held + size_t(h);
                for (const size_t at : {held, size_t(0)}) {
                  const bool drop = small ? count >= kMaxFreeSmall || at + c_held > max_held
                                          : count >= max_free || (count >= kMaxFree && at + c_held > max_held);
                  ++checks;
                  bad += rule.Keeps(count, at, c_held) == drop;
                }
              }
      }
  std::printf("capture_pool_rule_test: %ld checks, %ld wrong\n", checks, bad);
  return bad ? 1 : 0;
}
