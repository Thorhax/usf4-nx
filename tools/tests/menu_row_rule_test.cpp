// Port 1318 (PES18-NX, 2026-12-27): app/src/menu_row_rule.h.
//   clang++ -std=c++20 -I app/src tools/tests/menu_row_rule_test.cpp -o t && ./t
#include <cstdio>

#include "menu_row_rule.h"

using blur::KeyListed;
static_assert(!KeyListed("", "frame_cap") && !KeyListed("frame_cap", "") && !KeyListed(",,", ""));
static_assert(KeyListed("frame_cap", "frame_cap") && KeyListed(" a , frame_cap\t,b", "frame_cap") && KeyListed("a,b", "b"));
static_assert(!KeyListed("frame_cap_x,xframe_cap", "frame_cap") && !KeyListed("frame cap", "frame_cap"));
int main() { std::puts("all checks passed"); }
