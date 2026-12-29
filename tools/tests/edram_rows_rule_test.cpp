// Port 1074: EDRAM views of one pitch whole tile rows apart (renut_engine/gpu/render/edram_rows_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/edram_rows_rule_test.cpp -o edram_rows_rule_test && ./edram_rows_rule_test
#include "renut_engine/gpu/render/edram_rows_rule.h"

#include <cstdio>
#include <vector>

using namespace renut::gpu;

static int g_bad = 0;
static void Expect(bool ok, const char *what) {
  if (!ok && ++g_bad < 20)
    std::printf("FAIL: %s\n", what);
}

// The sample a pixel's first sample lies in: tile * 1280 + the place inside the tile.
static int64_t Sample(uint32_t pitch, uint32_t msaa, int32_t base, uint32_t x, uint32_t y) {
  const uint32_t sx = msaa == 2 ? 2 : 1, sy = msaa >= 1 ? 2 : 1;
  const uint32_t columns = (pitch * sx + 79) / 80, px = x * sx, py = y * sy;
  return int64_t(base + int32_t(py / 16 * columns + px / 80)) * 1280 + (py % 16) * 80 + px % 80;
}

int main() {
  // the finding: the clear through the view at 1328 (1280x720) reaches the scene's depth at 1312, 16 rows further down in it
  const EdramRowShift nfsmw = EdramRowShiftOf(1280, 0, 1328, 1312);
  Expect(nfsmw.same_memory && nfsmw.rows == -16, "NFSMW: rows -16 (y of the clear is y + 16 of the scene's depth)");
  Expect(EdramRowShiftOf(1280, 0, 1312, 1328).rows == 16, "and the other way round");
  Expect(EdramRowShiftOf(1024, 0, 0, 13).same_memory && !EdramRowShiftOf(1024, 0, 0, 12).same_memory,
         "1024 takes 13 tiles a row");
  Expect(!EdramRowShiftOf(1280, 0, 5, 5).same_memory && !EdramRowShiftOf(0, 0, 0, 16).same_memory &&
             !EdramRowShiftOf(1280, 3, 0, 16).same_memory && !EdramRowShiftOf(1280, 0, -16, 0).same_memory &&
             !EdramRowShiftOf(1280, 0, 0, 4096).same_memory,
         "the same view, and no views");
  Expect(EdramViewFits(1280, 0, 1328, 720) && !EdramViewFits(1280, 0, 1328, 721) && EdramViewFits(1280, 2, 0, 512) &&
             !EdramViewFits(1280, 2, 0, 520) && !EdramViewFits(1280, 0, 2040, 64),
         "1328 + 16 x 45 tiles is the EDRAM's end");

  // the model: every pixel of one view is the pixel the shift says of the other, and views the rule refuses share no such rows
  for (uint32_t msaa = 0; msaa <= 2; ++msaa)
    for (const uint32_t pitch : std::vector<uint32_t>{80, 160, 320, 512, 640, 1024, 1120, 1280})
      for (int32_t diff = -40; diff <= 40; ++diff) {
        const int32_t base = 400, other = base + diff;
        const EdramRowShift shift = EdramRowShiftOf(pitch, msaa, base, other);
        if (!shift.same_memory) {
          // the sample of the other view's first pixel is not at column 0 of the first view (or it is the same view)
          const uint32_t sx = msaa == 2 ? 2 : 1, columns = (pitch * sx + 79) / 80;
          Expect(diff == 0 || diff % int32_t(columns) != 0, "refused only when no whole rows apart");
          continue;
        }
        for (uint32_t y = 0; y < 128; y += 3)
          for (uint32_t x = 0; x < pitch; x += 7) {
            const int32_t oy = int32_t(y) - shift.rows;
            if (oy < 0)
              continue;
            Expect(Sample(pitch, msaa, base, x, y) == Sample(pitch, msaa, other, x, uint32_t(oy)), "the same sample");
          }
      }
  std::printf(g_bad ? "edram_rows_rule_test: %d failed\n" : "edram_rows_rule_test: ALL OK\n", g_bad);
  return g_bad != 0;
}
