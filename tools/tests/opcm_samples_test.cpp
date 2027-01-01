// Port 1478 (host code round, 2026-12-27): sdk/src/filesystem/opcm_samples.h against the loops it replaced in opus_pcm.cpp, the NEON form
// through SIMDe as well as the plain one.
//   clang++ -std=c++20 -O2 -static -I sdk/thirdparty/simde tools/tests/opcm_samples_test.cpp -o opcm_samples_test && ./opcm_samples_test
#include <cfenv>
#include <cstdio>
#include <limits>
#include <random>
#include <vector>

#define SIMDE_ENABLE_NATIVE_ALIASES
#if __has_include(<simde/arm/neon.h>)
#include <simde/arm/neon.h>
#else
#include <arm/neon.h>
#endif
#define REX_OPCM_NEON
#include "../../sdk/src/filesystem/opcm_samples.h"

using namespace rex::filesystem::opus_resample;

static int16_t OldTo16(float v) {
  const float s = v * 32768.0f;
  return int16_t(std::lrint(std::clamp(s, -32768.0f, 32767.0f)));
}
static void OldCopy(const std::vector<int16_t>& pcm, size_t skip, bool big, uint8_t* out, size_t length) {
  const size_t have = pcm.size() * 2;
  for (size_t i = 0; i < length; ++i) {
    const size_t k = skip + i;
    if (k >= have) {
      out[i] = 0;
      continue;
    }
    const uint16_t v = uint16_t(pcm[k >> 1]);
    out[i] = uint8_t(((k & 1) != big) ? (v >> 8) : (v & 0xFF));
  }
}

int main() {
  std::mt19937 r(1);
  long wrong = 0, asked = 0;
  std::vector<float> in;
  for (int i = 0; i < 200000; ++i) in.push_back(float(int32_t(r())) / 2147483648.0f * 1.2f);
  for (int i = -40000; i <= 40000; ++i) in.push_back((float(i) + 0.5f) / 32768.0f);  // halves: the rounding mode shows
  for (float f : {0.0f, -0.0f, 1.0f, -1.0f, 1e30f, -1e30f, std::numeric_limits<float>::infinity(),
                  -std::numeric_limits<float>::infinity(), std::numeric_limits<float>::quiet_NaN(), 1e-42f, 32767.5f / 32768.0f, 32766.5f / 32768.0f}) in.push_back(f);
  while (in.size() % 8 != 5) in.push_back(0.25f);
  for (int mode : {FE_TONEAREST, FE_TOWARDZERO, FE_UPWARD, FE_DOWNWARD}) {
    std::fesetround(mode);
    std::vector<int16_t> a(in.size()), b(in.size());
    for (size_t i = 0; i < in.size(); ++i) a[i] = OldTo16(in[i]);
    ToS16(in.data(), b.data(), in.size());
    std::fesetround(FE_TONEAREST);
    for (size_t i = 0; i < in.size(); ++i, ++asked) wrong += a[i] != b[i];
  }
  for (int t = 0; t < 200000; ++t) {
    std::vector<int16_t> pcm(r() % 40);
    for (auto& s : pcm) s = int16_t(r());
    const size_t skip = r() % 24, length = r() % 100;
    const bool big = r() & 1;
    std::vector<uint8_t> a(length + 4, 0xEE), b(length + 4, 0xEE);
    OldCopy(pcm, skip, big, a.data(), length);
    CopySamples(pcm.data(), pcm.size() * 2, skip, big, b.data(), length);
    ++asked;
    wrong += a != b;
  }
  std::printf("opcm_samples_test: %ld asked, %ld wrong: %s\n", asked, wrong, wrong ? "FAIL" : "ok");
  return wrong != 0;
}
