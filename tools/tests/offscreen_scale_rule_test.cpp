// Port 835 (pes13-nx): app/src/renut_engine/gpu/render/offscreen_scale_rule.h, IsScreenShaped.
//  - the screens (1280x720, 1920x1080, the tiles' 1280x736, 1024x576) are screen-shaped;
//  - PES's shadow colour target (1024x1024), its atlases (512x512, 512x128), a tall target and anything under
//    640x360 are not; the 4:3 640x480 is the edge case (not);
//  - the largest sizes do not overflow.
// Build: clang++ -std=c++20 -O2 -I app/src tools/tests/offscreen_scale_rule_test.cpp -o osr && ./osr
#include "renut_engine/gpu/render/offscreen_scale_rule.h"

#include <cstdio>

using renut::gpu::IsLutStrip;
using renut::gpu::IsOffscreenMultisampled;
using renut::gpu::IsScreenShaped;
using renut::gpu::IsSquareDepth;
using renut::gpu::ShadowTakesSceneScale;

namespace {
int failures = 0;
void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
}  // namespace

int main() {
  Check(IsScreenShaped(1280, 720), "1280x720");
  Check(IsScreenShaped(1920, 1080), "1920x1080");
  Check(IsScreenShaped(1280, 736), "the tiles' 1280x736");
  Check(IsScreenShaped(1024, 576), "1024x576");
  Check(IsScreenShaped(640, 360), "640x360 (the smallest)");
  // port 1068: the strips of colour-grading slices, both ways, and nothing a game draws its picture into
  Check(IsLutStrip(512, 16) && IsLutStrip(1024, 32) && IsLutStrip(256, 16), "the wide strips");
  Check(IsLutStrip(16, 512) && IsLutStrip(32, 1024) && IsLutStrip(16, 256), "the tall strips");
  Check(!IsLutStrip(1280, 720) && !IsLutStrip(640, 360) && !IsLutStrip(512, 512) && !IsLutStrip(1280, 64) &&
            !IsLutStrip(128, 16) && !IsLutStrip(32, 32) && !IsLutStrip(1, 1), "other targets");
  Check(!IsLutStrip(0, 1024) && !IsLutStrip(1024, 0), "no size");
  // port 1069: the shadow maps with the scene above 720 lines only
  Check(ShadowTakesSceneScale(true, 3, 2) && ShadowTakesSceneScale(true, 5, 4), "above 720 lines");
  Check(!ShadowTakesSceneScale(true, 1, 1) && !ShadowTakesSceneScale(true, 17, 20) && !ShadowTakesSceneScale(false, 3, 2),
        "at 720, below it, and with the key off");
  // port 1270: square depth targets, with the key only, and never a colour target
  Check(IsSquareDepth(true, true, 800, 800) && IsSquareDepth(true, true, 512, 512), "Max Payne 3's shadow maps");
  Check(!IsSquareDepth(false, true, 800, 800) && !IsSquareDepth(true, false, 800, 800) && !IsSquareDepth(true, true, 1280, 720) &&
            !IsSquareDepth(true, true, 0, 0), "the key off, a colour target, the scene's depth, no size");
  Check(!IsScreenShaped(1024, 1024), "the shadow colour target");
  Check(!IsScreenShaped(512, 512) && !IsScreenShaped(512, 128), "the atlases");
  Check(!IsScreenShaped(640, 480), "4:3");
  Check(!IsScreenShaped(639, 360) && !IsScreenShaped(640, 359), "under the smallest");
  Check(!IsScreenShaped(720, 1280), "tall");
  Check(!IsScreenShaped(0, 0), "zero");
  Check(IsScreenShaped(0xFFFFFFF0u, 0xFFFFFFF0u / 16 * 9), "huge sizes do not overflow");
  Check(!IsScreenShaped(0xFFFFFFFFu, 4096), "huge and flat");
  // port 2025: multisampled targets, but for the scene's bands
  Check(IsOffscreenMultisampled(256, 256, 1280) && IsOffscreenMultisampled(1024, 1024, 1280), "a cube face, a shadow target");
  Check(!IsOffscreenMultisampled(1280, 384, 1280) && !IsOffscreenMultisampled(1280, 736, 1280) && !IsOffscreenMultisampled(640, 368, 1280) &&
            !IsOffscreenMultisampled(2048, 2048, 1280), "the scene's bands, its half size, wider than the screen");
  if (failures) return 1;
  std::printf("offscreen_scale_rule_test: ok\n");
  return 0;
}
