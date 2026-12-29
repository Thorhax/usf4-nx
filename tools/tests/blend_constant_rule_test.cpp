// Port 1104: the blend constant and its factors (renut_engine/gpu/render/blend_constant_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/blend_constant_rule_test.cpp -o t && ./t
// Every pair of colour factors on two render targets that reads the constant: what the host's factor reads from the
// constant it is given against what the Xenos reads.
#include "renut_engine/gpu/render/blend_constant_rule.h"

#include <cstdio>
#include <initializer_list>

using namespace renut::gpu;

int main() {
  int failed = 0, unmet = 0;
  const float constant[4] = {0.1f, 0.2f, 0.3f, 0.4f};
  for (int separate = 0; separate < 2; ++separate)
    for (uint32_t a = 0; a < 20; ++a)
      for (uint32_t b = 0; b < 20; ++b)
        for (uint32_t alpha : {0u, 12u, 15u}) {
          const uint32_t controls[2] = {a | 1u << 8 | alpha << 16, 1u | b << 8};
          const BlendConstantUse use = BlendConstantUseOf(controls, 2);
          const auto reads = [](uint32_t f) { return f >= 12 && f <= 15; };
          if (use.used != (reads(a) || reads(b) || reads(alpha))) {
            std::printf("FAIL: used %u %u %u\n", a, b, alpha);
            ++failed;
          }
          if (BlendConstantUnmet(use, separate)) {
            ++unmet;
            if (separate || !((a >> 1 == 6 && b >> 1 == 7) || (a >> 1 == 7 && b >> 1 == 6))) {
              std::printf("FAIL: unmet %u %u\n", a, b);
              ++failed;
            }
            continue;
          }
          const bool replicate = BlendConstantReplicates(use, separate);
          const float host[4] = {replicate ? constant[3] : constant[0], replicate ? constant[3] : constant[1],
                                 replicate ? constant[3] : constant[2], constant[3]};
          for (uint32_t f : {a, b}) {
            if (!reads(f))
              continue;
            for (int c = 0; c < 3; ++c) {
              const float xenos = f >= 14 ? constant[3] : constant[c];
              const float got = f >= 14 && separate ? host[3] : host[c];
              if (got != xenos) {
                std::printf("FAIL: factors %u %u channel %d (separate %d)\n", a, b, c, separate);
                ++failed;
              }
            }
          }
          if (host[3] != constant[3])
            ++failed;
        }
  const uint32_t beyond[2] = {1u | 1u << 8, 14u};  // a target the draw does not have
  if (BlendConstantUseOf(beyond, 1).used || !unmet)
    ++failed;
  std::printf(failed ? "%d failed\n" : "blend_constant_rule_test: all passed\n", failed);
  return failed != 0;
}
