// Port 1613: the texture epochs' filter (renut_engine/gpu/render/texture_epoch_filter.h) against the counts it stands for:
// whenever it lets an answer stand without a look at its two buckets' counts, the counts are the answer's; and it does so
// for nearly all answers when few buckets are raised a frame.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/texture_epoch_filter_test.cpp -o t && ./t
#include "renut_engine/gpu/render/texture_epoch_filter.h"

#include <cstdio>
#include <random>
#include <vector>

int main() {
  int failed = 0;
  std::mt19937 rng(11);
  for (const uint32_t raises : {0u, 1u, 6u, 40u, 400u}) {
    static renut::gpu::TextureEpochFilter filter;
    filter = {};
    std::vector<uint32_t> page(4096), va(4096);
    struct Answer {
      uint32_t page, va, page_count, va_count;
      uint64_t frame;
    };
    std::vector<Answer> answers(300);
    uint64_t frame = 5, stood = 0, asked = 0;
    for (Answer &a : answers)
      a = {uint32_t(rng() % 4096), uint32_t(rng() % 4096), 0, 0, frame};
    for (int f = 0; f < 400; ++f) {
      uint32_t left = raises;
      for (int step = 0; step < 900; ++step) {
        if (left && rng() % 900 < raises) {  // (a texture's page and address are raised together, or one of them alone)
          --left;
          const uint32_t p = rng() % 4096, v = rng() % 4096;
          if (rng() & 3)
            ++page[p], filter.Raise(p);
          if (rng() & 3)
            ++va[v], filter.Raise(v);
        }
        Answer &a = answers[rng() % answers.size()];
        const bool same = a.page_count == page[a.page] && a.va_count == va[a.va];
        const bool young = a.frame + 1 >= frame;
        if (young) {
          ++asked;
          if (!filter.MaybeRaised(a.page, a.va)) {
            ++stood;
            if (!same && failed++ < 5)
              std::printf("FAIL: an answer let stand whose counts moved (%u raises a frame)\n", raises);
          }
        }
        // What the draw does next: the answer compared or made, in this frame.
        a.page_count = page[a.page], a.va_count = va[a.va], a.frame = frame;
      }
      filter.NextFrame();
      ++frame;
    }
    if (raises <= 6 && stood * 100 < asked * 95) {
      std::printf("FAIL: only %llu of %llu answers stood with %u raises a frame\n", (unsigned long long)stood,
                  (unsigned long long)asked, raises);
      ++failed;
    }
  }
  std::printf(failed ? "%d failed\n" : "texture_epoch_filter_test: all passed\n", failed);
  return failed != 0;
}
