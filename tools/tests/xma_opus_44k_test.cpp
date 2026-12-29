// Port 1475 (host code round, 2026-12-27): sdk/include/rex/audio/xma/opus_44k.h (its NEON through simde's) against the loop that was in
// XmaContext::DecodeXmoFrame, bit for bit: one and two channels, frames at the stream's start, inside it and past its end, with and without
// samples to skip.
//
//   export PATH=/c/devkitPro/msys2/clang64/bin:$PATH
//   clang++ -std=c++20 -O2 -ffp-contract=off -I sdk/thirdparty/simde -I sdk/include tools/tests/xma_opus_44k_test.cpp -o out/xma_opus_44k_test.exe
#define SIMDE_ARM_NEON_A32V7_ENABLE_NATIVE_ALIASES
#define SIMDE_ARM_NEON_A64V8_ENABLE_NATIVE_ALIASES
#include <simde/arm/neon.h>
#define REX_OPUS_44K_NEON
#include <rex/audio/xma/opus_44k.h>

#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

using namespace rex::audio::xma;

int main() {
  constexpr uint32_t kFrame = 512;
  static const ResampleTable rt;
  std::mt19937_64 rng(1475);
  int bad = 0;
  uint32_t inside = 0, edge = 0;
  for (int round = 0; round < 6000 && bad < 10; ++round) {
    const int channels = 1 + int(rng() % 2);
    const uint32_t pre_skip = rng() % 3 ? 312 : uint32_t(rng() % 960);
    const uint64_t n0 = (rng() % 4 ? rng() % 200000 : rng() % 3) * kFrame;
    // the stream samples held, as DecodeXmoFrame keeps them; or fewer
    const uint64_t first = n0 * kResampleUp / kResampleDown + pre_skip, last = (n0 + kFrame - 1) * kResampleUp / kResampleDown + pre_skip;
    uint64_t start = first >= uint64_t(kResampleTaps - 1) ? first - (kResampleTaps - 1) : 0, end = last + kResampleTaps + 1 + rng() % 900;
    if (rng() % 4 == 0) start += rng() % 40;
    if (rng() % 4 == 0) end = start + rng() % (end - start + 1);
    end += start > end ? start - end : 0;
    ++(start <= first - (kResampleTaps - 1) && end > last + kResampleTaps ? inside : edge);
    std::vector<float> in(size_t(end - start) * channels);
    for (float& x : in) x = float(int32_t(uint32_t(rng()))) / float(1u << 31) * (rng() % 50 ? 1.0f : 1e-30f);
    float planes[2][kFrame], got[2][kFrame] = {};
    for (uint32_t i = 0; i < kFrame; ++i) {  // DecodeXmoFrame's loop before port 1475
      const uint64_t num = (n0 + i) * kResampleUp;
      const int64_t ip = int64_t(num / kResampleDown) + pre_skip;
      const float* w = rt.w[num % kResampleDown];
      float acc0 = 0.0f, acc1 = 0.0f;
      for (int k = 0; k < 2 * kResampleTaps; ++k) {
        const int64_t at = ip + k - (kResampleTaps - 1);
        if (at < int64_t(start) || at >= int64_t(end)) continue;
        const float* f = in.data() + size_t(at - int64_t(start)) * channels;
        acc0 += w[k] * f[0];
        if (channels == 2) acc1 += w[k] * f[1];
      }
      planes[0][i] = acc0;
      planes[1][i] = acc1;
    }
    Resample44k(rt, in.data(), int64_t(start), int64_t(end), n0, pre_skip, channels, kFrame, got[0], got[1]);
    if (std::memcmp(planes[0], got[0], sizeof(got[0])) != 0 || (channels == 2 && std::memcmp(planes[1], got[1], sizeof(got[1])) != 0)) {
      std::printf("differs: round %d, %d channels, n0 %llu, skip %u, [%llu, %llu)\n", round, channels, (unsigned long long)n0, pre_skip,
                  (unsigned long long)start, (unsigned long long)end);
      ++bad;
    }
  }
  std::printf("%s: %u frames inside the stream, %u at its ends\n", bad ? "FAIL" : "ok", inside, edge);
  return bad ? 1 : 0;
}
