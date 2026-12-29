// Port 1247: sdk/include/rex/input/stick_response_rule.h.
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/stick_response_test.cpp -o sr && ./sr
#include <cstdio>
#include <limits>

#include <rex/input/stick_response_rule.h>

using rex::input::Sane;
using rex::input::ShapeStickAxis;
using rex::input::StickResponse;

static int failures = 0;
static void Check(bool ok, const char* what) {
  if (!ok) { ++failures; std::printf("FAIL: %s\n", what); }
}
int main() {
  const StickResponse none;
  bool same = true;
  for (int32_t v = -32768; v <= 32767; ++v) same &= ShapeStickAxis(v, none) == v;
  Check(same, "the defaults leave every value as it is (-32768 too)");

  const StickResponse responses[] = {{0.06, 0, 0, 1}, {0.06, 0.22, 0, 1}, {0.1, 0.24, 0.1, 1.5}, {0, 0, 0.2, 1},
                                     {0.5, 0.9, 0.5, 4.0}, {0, 0, 0, 0.2}, {0, 0.3, 0, 1}};
  for (const StickResponse& r : responses) {
    int32_t last = 0;
    bool rises = true, mirrored = true, inside = true;
    for (int32_t v = 0; v <= 32767; ++v) {
      const int32_t out = ShapeStickAxis(v, r);
      rises &= out >= last;
      mirrored &= ShapeStickAxis(-v, r) == -out;
      inside &= out >= 0 && out <= 32767;
      last = out;
    }
    Check(rises, "a further push never gives less");
    Check(mirrored, "left is right's mirror");
    Check(inside, "never past the edge");
    Check(ShapeStickAxis(32767, r) == 32767 && ShapeStickAxis(-32768, r) == -32767, "a full push stays full");
    Check(ShapeStickAxis(0, r) == 0, "a centred stick gives 0, with an anti dead zone too");
  }
  const StickResponse peer{0.06, 0.22, 0, 1};
  Check(ShapeStickAxis(1900, peer) == 0, "inside the dead zone: nothing (5.8 %)");
  Check(ShapeStickAxis(2100, peer) > 7200 && ShapeStickAxis(2100, peer) < 7400, "just past it: the anti dead zone's 22 %");
  Check(ShapeStickAxis(29500, {0, 0, 0.1, 1}) == 32767, "the outer dead zone: 90 % is already full");
  Check(ShapeStickAxis(40000, {0.06, 0, 0, 1}) == 32767, "a value past the edge is the edge");

  const double nan = std::numeric_limits<double>::quiet_NaN();
  const StickResponse bad = Sane({nan, 7.0, -1.0, 0.0});
  Check(bad.dead_zone == 0.0 && bad.anti_dead_zone == 0.9 && bad.outer_dead_zone == 0.0 && bad.curve == 0.2, "a bad file's numbers are held");
  Check(Sane({nan, nan, nan, nan}).IsIdentity(), "not a number: as the game has it");
  std::printf("stick_response_test: %s\n", failures ? "FAIL" : "all pass");
  return failures != 0;
}
