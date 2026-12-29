// Port 1190 (mf2_nx, MasaGratoR): the half-frame targets, the kept targets' end and the spike's timer.
//   clang++ -std=c++20 -O2 -static -I app/src tools/tests/mf2_target_rules_test.cpp -o t && ./t
#include <cstdio>

#include "renut_engine/gpu/render/cpu_spike.h"
#include "renut_engine/gpu/render/half_target_rule.h"

using namespace renut::gpu;
static int failed = 0;
#define CHECK(x) do { if (!(x)) { std::printf("FAILED line %d: %s\n", __LINE__, #x); ++failed; } } while (0)

int main() {
  CHECK(IsHalfFrameTarget(640, 360, 720) && IsHalfFrameTarget(640, 368, 720));    // colour, and a depth rounded to a tile
  CHECK(IsHalfFrameTarget(512, 300, 600));                                        // PGR3's 1024x600 frame
  CHECK(!IsHalfFrameTarget(1280, 720, 720) && !IsHalfFrameTarget(320, 180, 720)); // the frame, the post buffers (their own rule)
  CHECK(!IsHalfFrameTarget(512, 512, 720) && !IsHalfFrameTarget(640, 480, 720) && !IsHalfFrameTarget(1280, 360, 720));
  CHECK(!IsHalfFrameTarget(640, 359, 720) && !IsHalfFrameTarget(640, 376, 720) && !IsHalfFrameTarget(360, 360, 720));
  CHECK(!IsHalfFrameTarget(0, 0, 0) && !IsHalfFrameTarget(0, 0, 720) && !IsHalfFrameTarget(0xFFFFFFFFu, 360, 720));
  // 250 ms as before; frames with the key: a stall of any length ages nothing
  CHECK(!KeptTargetExpired(1000, 1250, 0) && KeptTargetExpired(1000, 1251, 0));
  CHECK(!KeptTargetExpired(100, 108, 8) && KeptTargetExpired(100, 109, 8));
  cpu_spike::Timer t;
  CHECK(!t.Due(100, 5000) && !t.Due(5099, 5000) && t.Due(5100, 5000) && !t.Due(5101, 5000) && t.Due(20000, 5000) && !t.Due(20001, 5000));
  std::printf(failed ? "mf2_target_rules_test: %d FAILED\n" : "mf2_target_rules_test: OK\n", failed);
  return failed != 0;
}
