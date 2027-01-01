// Game-code ideas 238 and 239: the inline clock read (rex/chrono/guest_clock.h) gives floor(d * num / den) for every host count
// it answers, and answers none past its span.
//   clang++ -std=c++23 -O2 -static -I sdk/include -I sdk/thirdparty/fmt/include -I sdk/thirdparty/spdlog/include \
//     tools/tests/guest_clock_line_test.cpp -o t && ./t
#include <cstdio>
#include <random>

#include <rex/chrono/guest_clock.h>

int main() {
  using namespace rex::chrono;
  std::mt19937_64 rnd(238);
  long checked = 0, wrong = 0;
  const auto floor_of = [](uint64_t d, uint64_t num, uint64_t den) {  // without a 128-bit division
    return d / den * num + uint64_t(d % den * num / den);
  };
  const auto line_of = [](uint64_t host, uint64_t guest, uint64_t num, uint64_t den) {
    static GuestClockLine lines[4096];
    static int n = 0;
    GuestClockLine& l = lines[n++ & 4095];
    const TickBase base{host, guest, num, den, ~uint64_t(0) / num, 0};
    l.Set(base);
    l.span.store(l.most);
    return &l;
  };
  // the console's own ratio (50 MHz / 19.2 MHz), the PC's, whole ones, scaled time, and others
  const uint64_t ratios[][2] = {{125, 48}, {5, 1}, {1, 1}, {1, 2}, {1, 3}, {2, 3}, {625, 48}, {125, 480}, {3, 1000000007}, {1000000007, 3}, {49875, 19200}, {999983, 1000003}};
  for (const auto& r : ratios) {
    const GuestClockLine* l = line_of(1000, 77, r[0], r[1]);
    const auto check = [&](uint64_t d) {
      uint64_t out = 0;
      const bool answered = GuestClockAt(*l, 1000 + d, out);
      ++checked;
      if (answered != (d <= l->most) || (answered && out != 77 + floor_of(d, r[0], r[1]))) {
        if (++wrong < 10) std::printf("%llu / %llu, d %llu: %llu\n", (unsigned long long)r[0], (unsigned long long)r[1], (unsigned long long)d, (unsigned long long)out);
      }
    };
    for (uint64_t d = 0; d < 200000; ++d) check(d);
    for (int k = 0; k < 300000; ++k) {
      const uint64_t d = rnd() >> (rnd() % 60);
      check(d);
      check(d / r[1] * r[1]);  // where the quotient steps
      check(d / r[1] * r[1] + r[1] - 1);
    }
    for (uint64_t d = 0; d < 3 * r[1] && d < 3000; ++d) check(l->most - d);
    check(l->most + 1);
    if (l->most < (uint64_t(1) << 40) && r[0] < 1000 && r[1] < 1000) ++wrong, std::printf("a span of %llu only\n", (unsigned long long)l->most);
  }
  GuestClockLine off;
  uint64_t out;
  if (GuestClockAt(off, 5, out)) ++wrong, std::puts("a line that was never set answers");
  const GuestClockLine* l = line_of(1000, 0, 125, 48);
  if (GuestClockAt(*l, 999, out)) ++wrong, std::puts("a count from before the base is answered");
  std::printf("%ld counts, %ld wrong: %s\n", checked, wrong, wrong ? "FAIL" : "PASS");
  return wrong != 0;
}
