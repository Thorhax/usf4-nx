// Port 1471: rex/input/switch/button_map_rule.h against the question it replaces (is any of this XInput button's Switch buttons down?),
// on random maps (overlapping, empty, several buttons each) and random presses, and SeveralHeld against every possible combination.
// And (port 1312) a single Joy-Con held sideways, from what the pad holds to the XInput buttons, against the driver's own way before port
// 1471 with port 1312 in it, for every key's setting; and the menus' view of it: a combination complete there is never missed.
// Build: clang++ -std=c++20 -O2 -I sdk/include tools/tests/button_map_rule_test.cpp -o button_map_rule_test && ./button_map_rule_test
#include <rex/input/switch/button_map_rule.h>
#include <rex/input/switch/sideways_joycon.h>

#include <cstdio>
#include <iterator>
#include <random>

using rex::input::switchpad::ButtonMap;

// Poll of a controller before port 1471, with port 1312: `kind` 0: a usual pad, 1: a left Joy-Con, 2: a right one, held sideways.
struct Table {
  uint64_t buttons[18] = {}, named = 0;
};
struct Seen {
  uint32_t pressed;
  uint64_t held, menus;
};
static Seen Before(uint64_t held, int kind, bool shoulders, uint64_t menu_combo, bool whole_hidden, const Table& table) {
  using namespace rex::input::switchpad;
  bool sideways = false;
  if (kind == 1) sideways = true, held = SidewaysLeftJoyCon(held, shoulders);
  if (kind == 2) sideways = true, held = SidewaysRightJoyCon(held, shoulders);
  const bool no_combos = sideways && shoulders;
  const uint64_t menus = no_combos ? held & ~kPadShoulders : held;
  const uint64_t combo = no_combos ? 0 : menu_combo;
  if (whole_hidden && combo != 0 && (held & combo) == combo) held &= ~combo;
  const uint64_t first = combo & kPadShoulders;
  if (std::popcount(first) >= 2 && (held & first) == first) held &= ~(combo & ~first);
  if (sideways) held = SidewaysForMap(held, table.named, shoulders);
  uint32_t pressed = 0;
  for (int i = 0; i < 18; ++i)
    if (held & table.buttons[i]) pressed |= 1u << i;
  return {pressed, held, menus};
}
// The same as SwitchInputDriver::PressedButtons and PressedSideways do it.
static Seen Now(uint64_t held, int kind, bool shoulders, uint64_t menu_combo, bool whole_hidden, const ButtonMap& map, bool* menus_asked) {
  using namespace rex::input::switchpad;
  const bool single = kind != 0;
  if (single) held = kind == 1 ? SidewaysLeftJoyCon(held, shoulders) : SidewaysRightJoyCon(held, shoulders);
  const bool no_combos = single && shoulders;
  const uint64_t menus = no_combos ? held & ~kPadShoulders : held;
  const bool several = *menus_asked = SeveralHeld(menus);
  if (several && !no_combos) held = WithoutCombo(held, menu_combo, menu_combo & kPadShoulders, whole_hidden);
  if (single) held = SidewaysForMap(held, map.named, shoulders);
  return {map.Pressed(held), held, menus};
}

static size_t Pads(std::mt19937_64& rng, size_t* bad) {
  using namespace rex::input::switchpad;
  constexpr uint64_t kPlain[18] = {kPadUp, kPadDown, kPadLeft, kPadRight, kPadPlus, kPadMinus, kPadStickL, kPadStickR, kPadL, kPadR, 0, 0,
                                   kPadA, kPadB, kPadX, kPadY, kPadZL, kPadZR};
  constexpr uint64_t kNames[] = {kPadA, kPadB, kPadX, kPadY, kPadL, kPadR, kPadZL, kPadZR, kPadPlus, kPadMinus, kPadStickL, kPadStickR,
                                 kPadUp, kPadDown, kPadLeft, kPadRight, kPadAnySL, kPadAnySR};
  constexpr uint64_t kCombos[] = {kPadA | kPadB | kPadX | kPadY | kPadL | kPadR, kPadL | kPadR | kPadUp, kPadZL | kPadZR | kPadPlus,
                                  kPadA | kPadB, kPadMinus | kPadStickL, 0};
  size_t checks = 0;
  for (int round = 0; round < 40000; ++round) {
    Table table;
    for (int i = 0; i < 18; ++i) table.buttons[i] = kPlain[i];
    for (int n = int(rng() % 4); n > 0; --n) {  // the player's own entries
      uint64_t mask = kNames[rng() % std::size(kNames)];
      if (rng() % 3 == 0) mask |= kNames[rng() % std::size(kNames)];
      table.buttons[rng() % 18] = mask;
      table.named |= mask;
    }
    ButtonMap map;
    map.named = table.named;
    for (int i = 0; i < 18; ++i) map.Add(table.buttons[i], 1u << i);
    const uint64_t combo = kCombos[rng() % std::size(kCombos)];
    for (int k = 0; k < 50; ++k) {
      uint64_t held = rng() & 0xFFFFFFF;  // half of the buttons down, a quarter, an eighth
      for (int thin = k % 3; thin > 0; --thin) held &= rng();
      if (k % 5 == 0) held |= combo;
      const int kind = k % 3;
      const bool shoulders = rng() & 1, whole = rng() & 1;
      bool asked = false;
      const Seen a = Before(held, kind, shoulders, combo, whole, table), b = Now(held, kind, shoulders, combo, whole, map, &asked);
      ++checks;
      *bad += a.pressed != b.pressed || a.held != b.held || a.menus != b.menus;
      // The menus are asked whenever one of their combinations (two buttons or more, none a stick's direction) is complete in what they see.
      *bad += !asked && std::popcount(a.menus & ~kStickDirections) >= 2;
      // A usual pad knows nothing of the new key.
      *bad += kind == 0 && Now(held, 0, !shoulders, combo, whole, map, &asked).pressed != b.pressed;
      // With the shoulders a single Joy-Con holds no combination that needs one of them.
      *bad += kind != 0 && shoulders && (b.menus & kPadShoulders) != 0;
    }
  }
  return checks;
}

int main() {
  std::mt19937_64 rng(1471);
  size_t checks = 0, bad = 0;
  for (int round = 0; round < 20000; ++round) {
    uint64_t table[18];  // 16 XInput buttons, the triggers
    ButtonMap map;
    for (int i = 0; i < 18; ++i) {
      const int n = int(rng() % 4);  // none to three buttons
      table[i] = 0;
      for (int k = 0; k < n; ++k) table[i] |= uint64_t(1) << (rng() % 28);
      map.Add(table[i], 1u << i);
    }
    for (int k = 0; k < 50; ++k) {
      const uint64_t held = rng() & rng() & ((uint64_t(1) << 36) - 1);
      uint32_t want = 0;
      for (int i = 0; i < 18; ++i)
        if (held & table[i]) want |= 1u << i;
      ++checks;
      bad += map.Pressed(held) != want;
    }
  }
  // A combination (two buttons or more, none a stick's direction) held whole always counts as several.
  for (int round = 0; round < 2000000; ++round) {
    uint64_t combo = 0;
    while (std::popcount(combo) < 2 + int(round % 5)) {
      const uint64_t bit = uint64_t(1) << (rng() % 28);
      if (!(bit & rex::input::switchpad::kStickDirections)) combo |= bit;
    }
    const uint64_t held = round & 1 ? rng() & 0xFFFFFFF : combo | (rng() & rng() & 0xFFFFFFF);
    ++checks;
    bad += (held & combo) == combo && !rex::input::switchpad::SeveralHeld(held);
  }
  bad += rex::input::switchpad::SeveralHeld(0) || rex::input::switchpad::SeveralHeld(0xFF0040);
  static_assert(!rex::input::switchpad::SeveralHeld(0x10) && rex::input::switchpad::SeveralHeld(0x11));
  checks += Pads(rng, &bad);
  std::printf("%zu checks, %zu wrong\n", checks, bad);
  return bad != 0;
}
