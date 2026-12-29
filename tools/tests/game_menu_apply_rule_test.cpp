// Port 1980: when the game menu takes the choice of a heavy row (app/src/game_menu_apply_rule.h).
// clang++ -std=c++20 -I app/src tools/tests/game_menu_apply_rule_test.cpp -o t && ./t
#include "game_menu_apply_rule.h"

#include <cstdio>
#include <vector>

static int g_bad = 0;
#define CHECK(x) ((x) ? (void)0 : (void)(std::printf("line %d: %s\n", __LINE__, #x), ++g_bad))

// Presses at these times; the menu drawn sixty times a second. The times a choice was taken, and the press it was of.
struct Taken {
  double at;
  int press;
};
static std::vector<Taken> Run(const std::vector<double>& presses, double until) {
  blur::HeavyChoices h;
  std::vector<Taken> taken;
  size_t next = 0;
  int shown = -1;
  for (int f = 0; f / 60.0 < until; ++f) {
    const double now = 100.0 + f / 60.0;
    if (next < presses.size() && 100.0 + presses[next] <= now) {
      shown = int(next++);
      if (h.Press(now)) taken.push_back({now - 100.0, shown});
    }
    if (h.Due(now)) taken.push_back({now - 100.0, shown});
  }
  CHECK(!h.waiting());
  return taken;
}

int main() {
  // The very first press of a session, at time 0 too.
  {
    blur::HeavyChoices h;
    CHECK(!h.Due(0.0));
    CHECK(h.Press(0.0));
    CHECK(!h.Due(5.0));
  }
  // One press: at once, once.
  auto t = Run({0.5}, 3.0);
  CHECK(t.size() == 1 && t[0].press == 0 && t[0].at < 0.52);
  // Two far apart: each at once.
  t = Run({0.5, 1.0}, 3.0);
  CHECK(t.size() == 2 && t[1].press == 1 && t[1].at < 1.02);
  // Three quick ones: the first at once, then the last once they have rested; never the one between.
  t = Run({0.5, 0.65, 0.8}, 3.0);
  CHECK(t.size() == 2 && t[0].press == 0 && t[1].press == 2 && t[1].at >= 1.08 && t[1].at < 1.15);
  // A held direction: a press, ImGui's delay, then twenty a second for two seconds: two choices taken, the second the one shown.
  std::vector<double> held{0.5};
  for (int i = 0; i < 40; ++i) held.push_back(0.775 + i * 0.05);
  t = Run(held, 5.0);
  CHECK(t.size() == 2 && t[0].press == 0 && t[1].press == 40);
  // Whatever the presses: what is shown is taken within the rest, and no two are taken closer than that.
  for (unsigned seed = 1; seed <= 400; ++seed) {
    unsigned x = seed * 2654435761u;
    std::vector<double> p;
    double at = 0.1;
    for (int i = 0; i < 30; ++i) {
      x = x * 1664525u + 1013904223u;
      at += 0.02 + double(x >> 16 & 1023) / 1023.0 * (seed % 3 ? 0.4 : 1.0);
      p.push_back(at);
    }
    t = Run(p, at + 1.0);
    CHECK(!t.empty() && t.back().press == 29 && t.back().at <= at + blur::HeavyChoices::kRestS + 0.05);
    for (size_t i = 1; i < t.size(); ++i) CHECK(t[i].at - t[i - 1].at >= blur::HeavyChoices::kRestS - 0.02);
  }
  // Closing the menu: nothing is left to take.
  {
    blur::HeavyChoices h;
    (void)h.Press(1.0), (void)h.Press(1.1);
    CHECK(h.waiting());
    h.Forget();
    CHECK(!h.waiting() && !h.Due(9.0));
  }
  std::printf(g_bad ? "FAILED\n" : "ok\n");
  return g_bad != 0;
}
