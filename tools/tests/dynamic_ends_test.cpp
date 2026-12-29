// The live ends as four words (renut_engine/gpu/render/dynamic_ends.h) against the walk over the noted ends they stand for.
//   clang++ -std=c++20 -O2 -static -I app/src tools/tests/dynamic_ends_test.cpp -o t && ./t
#include "renut_engine/gpu/render/dynamic_ends.h"

#include <cstdio>
#include <random>

using namespace renut::gpu::dynamic_ends;

int main() {
  constexpr uint64_t kWindow = 8;
  struct Note {
    uint32_t end = 0;
    uint64_t frame = UINT64_MAX;
  } notes[kEnds];
  const auto recent = [&](uint64_t noted, uint64_t frame) { return noted != UINT64_MAX && frame >= noted && frame - noted < kWindow; };
  std::mt19937 rng(5);
  Live live;
  uint64_t frame = 20, gated = 0, asked = 0;
  int failed = 0;
  // Few places, so that ends meet: addresses and sizes of a handful of pages, the words' other bits at random.
  const auto word0 = [&] { return (rng() % 6) << 12 | (rng() & 3u); };
  const auto word1 = [&] { return (rng() % 6) << 12 | (rng() & 0xFC000003u); };
  for (int i = 0; i < 2000000; ++i) {
    if (rng() % 16 == 0) {  // a note, as NoteDynamicEnd's (an end of 0 is none)
      if (const uint32_t end = FetchEnd(word0(), word1())) {
        notes[rng() % kEnds] = {end, frame};
        live.Forget();
      }
    }
    if (rng() % 8 == 0)
      frame = rng() % 64 == 0 ? rng() % 40 : frame + 1;  // (a count that went back: a reset)
    if (live.frame != frame)
      MakeLive(live, frame, [&](uint32_t k) { return notes[k].end; }, [&](uint32_t k) { return recent(notes[k].frame, frame); });
    uint32_t words[3][4];
    for (auto &w : words)
      w[0] = word0(), w[1] = word1(), w[2] = rng(), w[3] = rng();
    const uint32_t n = rng() % 4;
    bool want = false;
    for (uint32_t s = 0; s < n; ++s)
      for (const Note &e : notes)
        want |= e.end == FetchEnd(words[s][0], words[s][1]) && recent(e.frame, frame);
    ++asked, gated += want;
    if (Gated(live, words, n) != want && failed++ < 10)
      std::printf("FAIL: draw %d: want %d\n", i, want);
  }
  if (!gated || gated == asked)
    std::printf("FAIL: the cases do not reach both answers\n"), ++failed;
  std::printf(failed ? "dynamic_ends: %d wrong\n" : "dynamic_ends: ok (%d wrong)\n", failed);
  return failed != 0;
}
