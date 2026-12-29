// Port 1312 (PES18-NX, 2026-12-27): sdk/include/rex/input/switch/sideways_joycon.h: every set of a single Joy-Con's buttons, against the
// table the driver had before (input_joycon_sideways_shoulders off) and against the places on the Joy-Con (on).
//   clang++ -std=c++20 -I sdk/include tools/tests/sideways_joycon_test.cpp -o t && ./t
#include <bit>
#include <cstdio>
#include <iterator>

#include <rex/input/switch/sideways_joycon.h>

using namespace rex::input::switchpad;
static int failed = 0;
#define CHECK(x) \
  do { if (!(x)) { if (++failed < 20) std::printf("FAILED line %d: %s\n", __LINE__, #x); } } while (0)

struct Entry { uint64_t from, off, on; };
constexpr Entry kLeft[] = {{kPadDown, kPadA, kPadA}, {kPadLeft, kPadB, kPadB}, {kPadRight, kPadX, kPadX}, {kPadUp, kPadY, kPadY},
                           {kPadLeftSL, kPadZL | kPadLeftSL, kPadL | kPadLeftSL}, {kPadLeftSR, kPadZR | kPadLeftSR, kPadR | kPadLeftSR},
                           {kPadL, 0, kPadZL}, {kPadZL, 0, kPadZR}, {kPadMinus, kPadPlus, kPadPlus}, {kPadStickL, kPadStickL, kPadStickL}};
constexpr Entry kRight[] = {{kPadX, kPadA, kPadA}, {kPadA, kPadB, kPadB}, {kPadY, kPadX, kPadX}, {kPadB, kPadY, kPadY},
                            {kPadRightSL, kPadZL | kPadRightSL, kPadL | kPadRightSL}, {kPadRightSR, kPadZR | kPadRightSR, kPadR | kPadRightSR},
                            {kPadR, 0, kPadZL}, {kPadZR, 0, kPadZR}, {kPadPlus, kPadPlus, kPadPlus}, {kPadStickR, kPadStickL, kPadStickL}};

template <size_t N, class F>
void Every(const Entry (&table)[N], F f) {
  for (uint32_t set = 0; set < (1u << N); ++set) {
    uint64_t held = 0, off = 0, on = 0;
    for (size_t i = 0; i < N; ++i)
      if (set >> i & 1) held |= table[i].from, off |= table[i].off, on |= table[i].on;
    CHECK(f(held, false) == off);
    CHECK(f(held, true) == on);
  }
}

// The Xbox 360 buttons a map gives: LB, RB, LT, RT as bits 0 to 3.
struct Map { uint64_t lb = kPadL, rb = kPadR, lt = kPadZL, rt = kPadZR, named = 0; };
static int Press(uint64_t joycon, bool shoulders, const Map& m) {
  const uint64_t held = SidewaysForMap(SidewaysRightJoyCon(joycon, shoulders), m.named, shoulders);
  return !!(held & m.lb) | !!(held & m.rb) << 1 | !!(held & m.lt) << 2 | !!(held & m.rt) << 3;
}

int main() {
  Every(kLeft, SidewaysLeftJoyCon);
  Every(kRight, SidewaysRightJoyCon);

  const Map plain;
  CHECK(Press(kPadRightSL, false, plain) == 4 && Press(kPadRightSR, false, plain) == 8);  // as before: the triggers
  CHECK(Press(kPadR, false, plain) == 0 && Press(kPadZR, false, plain) == 0);
  CHECK(Press(kPadRightSL, true, plain) == 1 && Press(kPadRightSR, true, plain) == 2);  // the shoulders
  CHECK(Press(kPadR, true, plain) == 4 && Press(kPadZR, true, plain) == 8);
  CHECK(Press(kPadRightSL | kPadRightSR | kPadR | kPadZR, true, plain) == 15);

  // An entry that names SL: that button alone, whichever layout, and the others as they were.
  Map lb_sl;
  lb_sl.lb = lb_sl.named = kPadAnySL;
  for (const bool on : {false, true}) {
    CHECK(Press(kPadRightSL, on, lb_sl) == 1);
    CHECK(Press(kPadRightSR, on, lb_sl) == (on ? 2 : 8));
  }
  CHECK(Press(kPadR, true, lb_sl) == 4);
  Map lt_sl;
  lt_sl.lt = lt_sl.named = kPadAnySL | kPadZL;
  CHECK(Press(kPadRightSL, true, lt_sl) == 4 && Press(kPadR, true, lt_sl) == 4 && Press(kPadRightSL, false, lt_sl) == 4);
  Map rb_sr;
  rb_sr.rb = rb_sr.named = kPadAnySR;
  CHECK(Press(kPadRightSR, false, rb_sr) == 2 && Press(kPadRightSR, true, rb_sr) == 2 && Press(kPadRightSL, false, rb_sr) == 4);
  std::printf(failed ? "%d FAILED\n" : "all checks passed\n", failed);
  return failed != 0;
}
