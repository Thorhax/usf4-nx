// Port 952 (hydro-thunder-nx): backend/rcas_rule.h, renut_rcas.
//  - RcasScale: 2^-stops for 0 to 2 stops, held at both ends, NaN and infinities safe (never a weight that makes 1 - 4 w zero);
//  - RcasFlat: a negative, NaN or 1-and-over test value is zero (never takes the early out);
//  - RcasApplies: only the key on, the texel-load sampler, no diagnostic view, not FSR Full, a source with pixels.
// The constexpr cases are static_asserts, so a syntax-only compile runs them.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/rcas_rule_test.cpp -o rcas && ./rcas
#include "renut_engine/gpu/backend/rcas_rule.h"

#include <cmath>
#include <cstdio>
#include <limits>

using namespace banjo::renut_gpu;

static_assert(kPresentRcasSampler == kPresentTexelLoadSampler - 1);
static_assert(RcasApplies(true, kPresentTexelLoadSampler, false, 0, 1280, 720));
static_assert(RcasApplies(true, kPresentTexelLoadSampler, false, 5, 1, 1));
static_assert(!RcasApplies(false, kPresentTexelLoadSampler, false, 0, 1280, 720));
static_assert(!RcasApplies(true, 7u, false, 0, 1280, 720));
static_assert(!RcasApplies(true, kPresentTexelLoadSampler, false, 7, 1280, 720));  // port 1341: FSR 3.1 has its own
static_assert(!RcasApplies(true, kPresentRcasSampler, false, 0, 1280, 720));
static_assert(!RcasApplies(true, kPresentTexelLoadSampler, true, 0, 1280, 720));
static_assert(!RcasApplies(true, kPresentTexelLoadSampler, false, 2, 1280, 720));
static_assert(!RcasApplies(true, kPresentTexelLoadSampler, false, 0, 0, 720));
static_assert(!RcasApplies(true, kPresentTexelLoadSampler, false, 0, 1280, 0));

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char *what) {
    if (!ok) {
      std::printf("FAIL: %s\n", what);
      ++failures;
    }
  };
  const double nan = std::numeric_limits<double>::quiet_NaN(), inf = std::numeric_limits<double>::infinity();
  check(RcasScale(0.0) == 1.0f && RcasScale(1.0) == 0.5f && RcasScale(2.0) == 0.25f, "0, 1 and 2 stops");
  check(RcasScale(-1.0) == 1.0f && RcasScale(-inf) == 1.0f, "below the range is held at the strongest");
  check(RcasScale(3.0) == 0.25f && RcasScale(inf) == 0.25f, "above the range is held at a quarter");
  check(RcasScale(nan) == 0.5f, "NaN is the default of one stop");
  for (double s = -1.0; s <= 3.0; s += 0.125) {
    const float w = RcasScale(s);
    // the shader's weight is at most 0.1875 * scale: 1 - 4 * weight stays at 0.25 or more
    check(w >= 0.25f && w <= 1.0f && 1.0f - 4.0f * 0.1875f * w >= 0.25f - 1e-6f, "the scale keeps 1 - 4 w away from zero");
    check(RcasScale(s) >= RcasScale(s + 0.125) - 1e-7f, "monotonic: more stops, a weaker filter");
  }
  check(RcasFlat(0.03125f) == 0.03125f && RcasFlat(0.0f) == 0.0f, "a good flat value is kept");
  check(RcasFlat(-0.5f) == 0.0f && RcasFlat(1.0f) == 0.0f && RcasFlat(7.0f) == 0.0f &&
            RcasFlat(std::numeric_limits<float>::quiet_NaN()) == 0.0f,
        "a bad flat value is zero");
  std::printf(failures ? "rcas_rule_test: %d FAILURE(S)\n" : "rcas_rule_test: OK\n", failures);
  return failures ? 1 : 0;
}
