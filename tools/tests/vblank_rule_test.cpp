// Port 1106: the vertical blank's grid and its device words (gpu/guest/vblank_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/vblank_rule_test.cpp && ./a.exe
#include <cstdio>

#include "renut_engine/gpu/guest/vblank_rule.h"

using namespace renut::gpu::vblank;

static int failed = 0;
#define CHECK(x) \
  do { if (!(x)) { std::printf("FAILED line %d: %s\n", __LINE__, #x); ++failed; } } while (0)

int main() {
  constexpr uint32_t kSize = 0x5700;
  CHECK(Usable({0x4088, 0x408C, 0x4098}, kSize));   // 2.0.5632
  CHECK(Usable({0x4090, 0x4094, 0x40A0}, kSize));   // 2.0.6132
  CHECK(Usable({0x40A0, 0x40A4, 0x40B0}, 0x5E00));  // 2.0.8276
  CHECK(!Usable({0, 0x408C, 0x4098}, kSize));
  CHECK(!Usable({0x4088, 0x4088, 0x4098}, kSize));
  CHECK(!Usable({0x4088, 0x408C, 0x4088}, kSize));
  CHECK(!Usable({0x4089, 0x408C, 0x4098}, kSize));
  CHECK(!Usable({0x4088, 0x5700, 0x4098}, kSize));
  CHECK(Usable({0x4088, 0x56FC, 0x4098}, kSize));
  CHECK(!Usable({0x4088, 0x408C, 0x4098}, 0));

  CHECK(PeriodNs(60.0) == 16666666);
  CHECK(PeriodNs(50.0) == 20000000);
  CHECK(PeriodNs(0.0) == 16666666);
  CHECK(PeriodNs(-1.0) == 16666666);
  CHECK(PeriodNs(100000.0) == 16666666);

  // On time: the grid never drifts, whatever the wake-up's lateness.
  constexpr int64_t p = 1000;
  int64_t due = p;
  for (int i = 0; i < 1000; ++i)
    due = NextDue(due, due + i % 700, p);
  CHECK(due == p * 1001);
  // Three refreshes late: the missed ones come at once, and the grid stays.
  int blanks = 0;
  due = 5000;
  int64_t now = 8200;
  while (now >= due) {
    due = NextDue(due, now, p);
    ++blanks;
  }
  CHECK(blanks == 4 && due == 9000);
  // A second late: one blank, a new grid.
  blanks = 0;
  due = 5000;
  now = 1005000;
  while (now >= due) {
    due = NextDue(due, now, p);
    ++blanks;
  }
  CHECK(blanks == 1 && due == now + p);

  if (!failed)
    std::printf("vblank_rule_test: all passed\n");
  return failed != 0;
}
