// Port 933: rex/audio/output_limit.h (audio_output_gain, audio_output_knee; mua2-nx).
//  - a gain of 1 or less never changes a sample (the hard clamp stays as it was);
//  - with a gain, a sample at or below the knee is unchanged, above it the curve rises monotonically, stays under 1, is odd-symmetric and continuous at the knee;
//  - the key values are clamped: NaN / negative gain = 1, gain 0..8, knee 0.5..1 (NaN = 0.75).
//
// Build: clang++ -std=c++20 -O2 -I sdk/include tools/tests/audio_output_limit_test.cpp -o aol && ./aol
#include "rex/audio/output_limit.h"

#include <cmath>
#include <cstdio>
#include <limits>

using namespace rex::audio;

int main() {
  int failures = 0;
  auto fail = [&](const char* what) { std::printf("FAIL: %s\n", what); ++failures; };
  for (float v : {-3.0f, -1.0f, -0.9f, 0.0f, 0.5f, 0.99f, 1.0f, 2.5f})
    if (SoftLimit(v, 1.0f, 0.75f) != v || SoftLimit(v, 0.5f, 0.75f) != v) fail("a gain of 1 or less changes a sample");
  for (float v : {-0.75f, -0.1f, 0.0f, 0.3f, 0.75f})
    if (SoftLimit(v, 2.0f, 0.75f) != v) fail("at or below the knee changes");
  float prev = 0.75f;
  for (float m = 0.76f; m < 20.0f; m += 0.01f) {
    const float out = SoftLimit(m, 2.0f, 0.75f);
    if (!(out > prev) && out != prev) fail("not monotonic");
    if (out >= 1.0f + 1e-6f) fail("reaches past full scale");
    if (SoftLimit(-m, 2.0f, 0.75f) != -out) fail("not odd-symmetric");
    prev = out;
  }
  if (std::fabs(SoftLimit(0.7501f, 2.0f, 0.75f) - 0.7501f) > 1e-3f) fail("a step at the knee");
  if (SoftLimit(1e9f, 2.0f, 0.75f) > 1.0f) fail("a huge sample past full scale");
  if (SoftLimit(std::numeric_limits<float>::infinity(), 2.0f, 0.75f) > 1.0f) fail("infinity past full scale");
  if (SoftLimit(1.5f, 2.0f, 1.0f) != 1.5f) fail("knee 1: no soft limit (the hard clamp only)");
  const double nan = std::numeric_limits<double>::quiet_NaN();
  if (OutputGain(nan) != 1.0f || OutputGain(-2.0) != 1.0f || OutputGain(std::numeric_limits<double>::infinity()) != 1.0f) fail("gain key not sanitised");
  if (OutputGain(2.0) != 2.0f || OutputGain(100.0) != 8.0f || OutputGain(0.0) != 0.0f) fail("gain range");
  if (OutputKnee(nan) != 0.75f || OutputKnee(0.1) != 0.5f || OutputKnee(7.0) != 1.0f || OutputKnee(0.8) != 0.8f) fail("knee range");
  std::printf(failures ? "audio_output_limit_test: %d FAILURE(S)\n" : "audio_output_limit_test: OK\n", failures);
  return failures ? 1 : 0;
}
