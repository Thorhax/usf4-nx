// render/fetch_words_rule.h (tt_fetch_words_kept): against the words themselves, over random devices.
//   clang++ -O2 -std=c++20 tools/tests/fetch_words_test.cpp -o t.exe -static && ./t.exe
#include "../../app/src/renut_engine/gpu/render/fetch_words_rule.h"
#include <cstdio>
#include <random>
using namespace renut::gpu::fetch_words;
int main() {
  std::mt19937 rng(7);
  uint8_t constants[32 * 8] = {}, strides[kStreams + 1] = {};
  strides[kStreams] = 0xEE;  // (not a stream's: never read)
  int bad = 0;
  uint64_t seen[3] = {}, unnamed = 0;
  for (int round = 0; round < 2000000; ++round) {
    uint32_t mask = 0;
    for (uint32_t n = rng() % 6; n; --n)
      mask |= 1u << (rng() % 32);
    Kept k;
    Take(k, constants, strides, mask);
    if (k.named != (mask && std::popcount(mask) <= 4)) ++bad;
    // What the draw behind it changes: other streams' words and strides mostly, one of the mask's at times.
    uint8_t was[sizeof(constants)], was_strides[kStreams];
    std::memcpy(was, constants, sizeof(was));
    std::memcpy(was_strides, strides, sizeof(was_strides));
    for (uint32_t n = rng() % 3; n; --n)
      constants[rng() % sizeof(constants)] ^= uint8_t(1u << (rng() % 8));
    for (uint32_t n = rng() % 2; n; --n)
      strides[rng() % kStreams] ^= uint8_t(1 + rng() % 7);
    bool data = true, all = true;
    for (uint32_t bit = 0; bit < 32; ++bit)
      if ((mask >> bit) & 1) {
        data &= std::memcmp(constants + bit * 8, was + bit * 8, 8) == 0;
        for (uint32_t stream = 0; stream < kStreams; ++stream)  // (vertex fetch constant 64 + bit is stream 95 - (64 + bit)'s)
          if (95 - stream == 64 + bit) all &= strides[stream] == was_strides[stream];
      }
    const Stands want = !k.named ? kNone : !data ? kNone : all ? kAll : kData, got = Ask(k, constants, strides, mask);
    unnamed += !k.named;
    ++seen[got];
    if (got != want && bad++ < 5) std::printf("WRONG mask %08X: %u, should be %u\n", mask, got, want);
  }
  std::printf("%llu stood whole, %llu their data, %llu not (%llu with none or too many)\n", (unsigned long long)seen[2],
              (unsigned long long)seen[1], (unsigned long long)seen[0], (unsigned long long)unnamed);
  if (!seen[0] || !seen[1] || !seen[2]) ++bad;
  std::puts(bad ? "FAILED" : "ALL OK");
  return bad != 0;
}
