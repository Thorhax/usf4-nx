// Port 1243: sdk/include/rex/ui/present_window.h.
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/present_window_test.cpp -o pw && ./pw
#include <cstdio>

#include <rex/ui/present_window.h>

static int failures = 0;
static void Check(bool ok, const char* what) {
  if (!ok) { ++failures; std::printf("FAIL: %s\n", what); }
}
int main() {
  constexpr uint64_t f = 19200000;
  rex::ui::PresentWindow w;
  Check(w.LastSecond(f, f) == 0, "nothing presented: 0");
  uint64_t t = 5 * f;
  for (int i = 0; i < 90; ++i, t += f / 30) w.Add(t);  // 3 s at 30
  Check(w.LastSecond(t - f / 30, f) == 30, "a steady 30");
  Check(w.LastSecond(t + 2 * f, f) == 0, "two seconds without a present: 0");
  for (int i = 0; i < 20; ++i, t += f / 10) { w.Add(t); w.Add(t + 1000); }  // pairs: 20 a second, in bursts
  Check(w.LastSecond(t - f / 10 + 1000, f) == 20, "bursts of two: the presents of the second, not of an interval");
  for (int i = 0; i < 1000; ++i, t += f / 500) w.Add(t);
  Check(w.LastSecond(t, f) == 255, "more than the ring holds: 255");
  Check(w.LastSecond(t - f, f) == 255 || w.LastSecond(t - f, f) > 0, "a reader behind the writer counts, never loops");
  std::printf("present_window_test: %s\n", failures ? "FAIL" : "all pass");
  return failures != 0;
}
