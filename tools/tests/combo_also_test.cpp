// Port 934: rex/input/switch/combo_also.h, input_menu_combo_also (mua2-nx).
//  - a key that is empty (0) or names one button changes nothing;
//  - the whole set held: none of its buttons reaches the game, until every one is up;
//  - one button pressed alone: held back for wait_ms, then it reaches the game; if the rest follows inside the wait it never does;
//  - wait_ms 0: a single button reaches the game at once; other buttons are never touched.
//
// Build: clang++ -std=c++20 -O2 -I sdk/include tools/tests/combo_also_test.cpp -o cat && ./cat
#include "rex/input/switch/combo_also.h"

#include <cstdio>

using namespace rex::input::switchpad;

int main() {
  int failures = 0;
  auto fail = [&](const char* what) { std::printf("FAIL: %s\n", what); ++failures; };
  constexpr uint64_t PLUS = 1u << 10, MINUS = 1u << 11, A = 1u << 0, ALSO = PLUS | MINUS;
  {
    ComboAlso s;
    if (ApplyComboAlso(s, PLUS | A, 0, 0, 80) != (PLUS | A)) fail("empty key changes buttons");
    if (ApplyComboAlso(s, PLUS | A, PLUS, 0, 80) != (PLUS | A)) fail("one-button set changes buttons");
  }
  {  // plus alone: held back 80 ms, then reaches the game
    ComboAlso s;
    if (ApplyComboAlso(s, PLUS | A, ALSO, 1000, 80) != A) fail("part not held back at first");
    if (ApplyComboAlso(s, PLUS | A, ALSO, 1079, 80) != A) fail("part released early");
    if (ApplyComboAlso(s, PLUS | A, ALSO, 1080, 80) != (PLUS | A)) fail("part not released at the wait");
    if (ApplyComboAlso(s, PLUS | A, ALSO, 5000, 80) != (PLUS | A)) fail("part held back again");
    if (ApplyComboAlso(s, A, ALSO, 5001, 80) != A || s.mode != 0) fail("not reset when up");
  }
  {  // the rest follows inside the wait: never reaches the game, until both are up
    ComboAlso s;
    ApplyComboAlso(s, PLUS, ALSO, 0, 80);
    if (ApplyComboAlso(s, PLUS | MINUS | A, ALSO, 30, 80) != A) fail("whole set reached the game");
    if (ApplyComboAlso(s, MINUS | A, ALSO, 400, 80) != A) fail("a leftover button reached the game while the set was released");
    if (ApplyComboAlso(s, A, ALSO, 500, 80) != A || s.mode != 0) fail("not reset");
    if (ApplyComboAlso(s, PLUS | MINUS, ALSO, 9000, 80) != 0) fail("whole set from nothing reached the game");
  }
  {  // wait 0
    ComboAlso s;
    if (ApplyComboAlso(s, MINUS | A, ALSO, 0, 0) != (MINUS | A)) fail("wait 0 held a single button back");
    if (ApplyComboAlso(s, PLUS | MINUS | A, ALSO, 1, 0) != A) fail("wait 0: whole set reached the game");
  }
  std::printf(failures ? "combo_also_test: %d FAILURE(S)\n" : "combo_also_test: OK\n", failures);
  return failures ? 1 : 0;
}
