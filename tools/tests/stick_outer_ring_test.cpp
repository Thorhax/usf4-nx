// Port 1026: rex/input/stick_outer_ring.h, the sticks' outer ring (Street12-NX).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/stick_outer_ring_test.cpp -o sort && ./sort
#include "rex/input/stick_outer_ring.h"

#include <cstdio>

using namespace rex::input;

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
double Length(int32_t x, int32_t y) { return std::sqrt(double(x) * x + double(y) * y); }
}  // namespace

int main() {
  bool same = true, angle = true, longer = true;
  for (int32_t v = -32768; v <= 32767; ++v) {
    int32_t x = v, y = 12345;
    ApplyOuterRing(x, y, 100);
    same &= x == v && y == 12345;
    ApplyOuterRing(x, y, 0);
    same &= x == v && y == 12345;
  }
  Check(same, "the defaults change no value");
  for (int d = 0; d < 360; ++d) {
    for (int r = 1000; r <= 32000; r += 1000) {
      const double a = d * 3.14159265358979 / 180.0;
      const int32_t x0 = int32_t(std::lround(r * std::cos(a))), y0 = int32_t(std::lround(r * std::sin(a)));
      int32_t x = x0, y = y0;
      ApplyOuterRing(x, y, 88);
      longer &= Length(x, y) + 1.0 >= Length(x0, y0) && Length(x, y) <= kStickFull + 1.0;
      if (r >= 29000) longer &= Length(x, y) >= kStickFull - 1.0;
      angle &= std::abs(double(x) * y0 - double(y) * x0) <= Length(x, y) + Length(x0, y0);
    }
  }
  Check(longer, "88 %: full from there on, never past it");
  Check(angle, "and the direction stays");
  int32_t x = 32767, y = 32767;  // a corner past the ring (HID can give it): not pulled in
  ApplyOuterRing(x, y, 88);
  Check(x == 32767 && y == 32767, "a corner stays");
  if (failures == 0) std::printf("stick_outer_ring_test: ok\n");
  return failures ? 1 : 0;
}
