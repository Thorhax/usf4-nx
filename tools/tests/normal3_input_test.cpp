// Port 1762 (svr2007-nx): shader_common.h's RENUT_VERTEX_INPUT_NORMAL3 row.
//  - off (the default): no NORMAL3 row; the table is what it was (NORMAL2 as its own switch says);
//  - on with NORMAL2: Normal 2 at location 29 and Normal 3 at 30, and no location twice;
//  - on without NORMAL2, or with a set that takes 30: #error (each such case must fail to compile).
//
// Build: clang++ -std=c++20 -I app/thirdparty/reblue-XenosRecomp/XenosRecomp tools/tests/normal3_input_test.cpp -o nit && ./nit
//        and with -DNORMAL3_ON; with -DNORMAL3_ON -DNORMAL3_ALONE, or -DNORMAL3_ON and one of -DRENUT_VERTEX_INPUTS_POSITION5_6=1,
//        -DRENUT_VERTEX_INPUTS_POSITION5_7=1, -DRENUT_VERTEX_INPUTS_COLORS=1, -DRENUT_VERTEX_INPUT_PSIZE=1 it must not compile
#define SHADER_COMMON_SPEC_CONSTANTS_ONLY
#ifdef NORMAL3_ON
#define RENUT_VERTEX_INPUT_NORMAL3 1
#ifndef NORMAL3_ALONE
#define RENUT_VERTEX_INPUT_NORMAL2 1
#endif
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
  int failures = 0, two = 0, three = 0;
  for (int i = 0; i < g_count; ++i) {
    if (std::strcmp(g_rows[i].usage, "Normal") == 0) {
      two += g_rows[i].index == 2 && g_rows[i].location == 29;
      three += g_rows[i].index == 3 && g_rows[i].location == 30;
    }
    if (g_rows[i].location < 0 || g_rows[i].location > 31) { std::printf("FAIL: location %d\n", g_rows[i].location); ++failures; }
    for (int j = i + 1; j < g_count; ++j)
      if (g_rows[i].location == g_rows[j].location) { std::printf("FAIL: location %d twice\n", g_rows[i].location); ++failures; }
  }
#ifdef NORMAL3_ON
  const int want = 1;
#else
  const int want = 0;
#endif
  if (two != want || three != want) { std::printf("FAIL: NORMAL2 %d, NORMAL3 %d, want %d\n", two, three, want); ++failures; }
  if (failures == 0) std::printf("normal3_input_test: ok (%d rows, NORMAL3 %s)\n", g_count, want ? "on" : "off");
  return failures ? 1 : 0;
}
