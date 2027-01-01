// Port 820: shader_common.h's RENUT_VERTEX_INPUT_PSIZE rows (mua-nx).
//  - off (the default): no PointSize row, 29-31 stay free for the other sets;
//  - on: PointSize 0-2 at locations 29-31, and nothing else at those locations;
//  - on together with NORMAL2 (or another 29-31 set): #error (checked by compiling that case: it must fail).
//
// Build: clang++ -std=c++20 -I app/thirdparty/reblue-XenosRecomp/XenosRecomp tools/tests/psize_inputs_test.cpp -o pit && ./pit
//        (with -DPSIZE_ON=1 the "on" checks run)
#define SHADER_COMMON_SPEC_CONSTANTS_ONLY
#ifdef PSIZE_ON
#define RENUT_VERTEX_INPUT_PSIZE 1
#endif
#include "shader_common.h"

#include <cstdio>
#include <cstring>

namespace {
struct Row { const char* usage; int index; int location; };
Row g_rows[64];
int g_count = 0;
#define ROW(u, i, l) g_rows[g_count++] = {#u, i, l};
}  // namespace

int main() {
  RENUT_VERTEX_INPUT_LOCATIONS(ROW)
  int failures = 0, point_size = 0;
  for (int i = 0; i < g_count; ++i) {
    if (std::strcmp(g_rows[i].usage, "PointSize") == 0) {
      ++point_size;
      if (g_rows[i].location != 29 + g_rows[i].index) { std::printf("FAIL: PointSize %d at %d\n", g_rows[i].index, g_rows[i].location); ++failures; }
    }
    for (int j = i + 1; j < g_count; ++j)
      if (g_rows[i].location == g_rows[j].location) { std::printf("FAIL: location %d twice\n", g_rows[i].location); ++failures; }
  }
#ifdef PSIZE_ON
  if (point_size != 3) { std::printf("FAIL: on: %d PointSize rows\n", point_size); ++failures; }
#else
  if (point_size != 0) { std::printf("FAIL: off: %d PointSize rows\n", point_size); ++failures; }
#endif
  if (failures == 0) std::printf("psize_inputs_test: ok (%d rows, %d PointSize)\n", g_count, point_size);
  return failures ? 1 : 0;
}
