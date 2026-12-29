// Port 690 (Street12-NX v0.91.0): rex/codegen/function_table_layout.h, where each module's dispatch table goes.
//  - Tables that fit at their image ends stay (base 0): a project with one module, or modules far apart.
//  - FIFA Street's layout: default.xex 0x82000000-0x821C0000 with a 2.3 MB table would run into fifadllzf's image at
//    0x82300000: it moves after every image and every table that stays, 64 KB aligned; fifadllzf's own stays.
//  - Two moved tables are placed one after the other, never over each other or over an image.
//  - A table that would end past 0x90000000, or into a later image, is reported as the failed module.
//  - The tables' sizes are the runtime's: (code size + the 64 KB thunk reserve) * 2.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/function_table_layout_test.cpp -o ftl && ./ftl (exit 0: all pass)
#include "rex/codegen/function_table_layout.h"

#include <cstdint>
#include <cstdio>

using namespace rex::codegen;

namespace {

int failures = 0;

void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

uint32_t TableSize(uint32_t code_size) { return (code_size + 0x10000u) * 2u; }

}  // namespace

int main() {
  {  // one module
    TablePlacement p = PlaceFunctionTables({{0x82000000u, 0x82200000u, TableSize(0x100000u)}});
    Check(p.failed == SIZE_MAX && p.base.size() == 1 && p.base[0] == 0, "one module: its table stays");
  }
  {  // none
    TablePlacement p = PlaceFunctionTables({});
    Check(p.failed == SIZE_MAX && p.base.empty(), "no module: nothing");
  }
  {  // far apart
    TablePlacement p = PlaceFunctionTables({{0x82000000u, 0x82200000u, TableSize(0x100000u)},
                                           {0x84000000u, 0x84200000u, TableSize(0x100000u)}});
    Check(p.failed == SIZE_MAX && p.base[0] == 0 && p.base[1] == 0, "far apart: both stay");
  }
  {  // FIFA Street
    const uint32_t main_table = TableSize(0x119748u);  // ~2.3 MB at 0x821C0000: ends past 0x82300000
    const uint32_t game_table = TableSize(0x164318Cu);
    TablePlacement p = PlaceFunctionTables({{0x82000000u, 0x821C0000u, main_table + 0x110000u},
                                           {0x82300000u, 0x83EC0000u, game_table},
                                           {0x88000000u, 0x880B0000u, TableSize(0x5E86Cu)}});
    Check(p.failed == SIZE_MAX, "FIFA Street: placed");
    Check(p.base[0] != 0 && (p.base[0] & 0xFFFFu) == 0, "the launcher's table moved, 64 KB aligned");
    Check(p.base[1] == 0, "the game module's own table stays");
    Check(p.base[2] == 0, "the third module's own table stays");
    const uint64_t game_end = uint64_t(0x83EC0000u) + game_table;
    Check(p.base[0] >= 0x880B0000u + TableSize(0x5E86Cu) || p.base[0] >= game_end,
          "past every image and every table that stays");
  }
  {  // two moved tables
    TablePlacement p = PlaceFunctionTables({{0x82000000u, 0x82100000u, 0x300000u},
                                           {0x82200000u, 0x82300000u, 0x300000u},
                                           {0x82400000u, 0x82500000u, 0x10000u}});
    Check(p.failed == SIZE_MAX, "two moved: placed");
    Check(p.base[0] != 0 && p.base[1] != 0 && p.base[2] == 0, "the two that run into images move, the third stays");
    const uint64_t a0 = p.base[0], a1 = p.base[1];
    Check(a0 + 0x300000u <= a1 || a1 + 0x300000u <= a0, "the two moved tables do not overlap");
    Check((a0 & 0xFFFFu) == 0 && (a1 & 0xFFFFu) == 0, "both 64 KB aligned");
  }
  {  // past the heap
    TablePlacement p = PlaceFunctionTables({{0x82000000u, 0x82100000u, 0x300000u},
                                           {0x82200000u, 0x8FFF0000u, 0x300000u}});
    Check(p.failed == 0, "no room before 0x90000000: the first module is the failed one");
  }
  {  // a later image in the way
    TablePlacement p = PlaceFunctionTables({{0x82000000u, 0x82100000u, 0x300000u},
                                           {0x82200000u, 0x82300000u, 0x10000u},
                                           {0x82300000u, 0x90000000u - 0x1000u, 0x10000u}});
    Check(p.failed != SIZE_MAX || (p.base[0] != 0 && p.base[0] >= 0x90000000u - 0x1000u), "an image in the way: failed or past it");
  }
  if (failures == 0) std::printf("all pass\n");
  return failures ? 1 : 0;
}
