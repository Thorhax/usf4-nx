// app/src/renut_engine/gpu/render/interval_memo_gate.h (port 760): a memo that answers stays asked; one that does not rests, and is
// tried again; a game that changes is followed both ways.
//   clang++ -std=c++23 -O2 -Iapp/src tools/tests/interval_memo_gate_test.cpp -o t && ./t
#include <cstdint>
#include <cstdio>

#include "renut_engine/gpu/render/interval_memo_gate.h"

using renut::gpu::IntervalMemoGate;
static int bad = 0;
static void Expect(const char* what, bool ok) {
  std::printf("%-78s %s\n", what, ok ? "ok" : "WRONG");
  bad += !ok;
}
struct Run {
  uint64_t asked = 0, rests = 0;
};
// n ranges, one in `every` of them in the memo (0: none).
static Run Go(IntervalMemoGate& g, uint64_t n, uint32_t every) {
  Run r;
  for (uint64_t i = 0; i < n; ++i)
    if (g.Ask()) {
      ++r.asked;
      r.rests += g.Answered(every && i % every == 0);
    }
  return r;
}

int main() {
  constexpr uint64_t w = IntervalMemoGate::kWindow, rest = w * IntervalMemoGate::kRestWindows;
  {
    IntervalMemoGate g;
    const Run r = Go(g, 100 * w, 2);
    Expect("half answered: asked every time", r.asked == 100 * w && r.rests == 0 && !g.resting());
  }
  {
    IntervalMemoGate g;
    const Run r = Go(g, 17 * (w + rest), 0);
    Expect("never answered: one window in seventeen asked", r.asked == 17 * w && r.rests == 17);
    Expect("the window's count is kept for the log", g.last_hits() == 0);
  }
  {
    IntervalMemoGate g;
    Expect("exactly the least share still pays", Go(g, w, IntervalMemoGate::kLeastShare).rests == 0 && !g.resting());
    Expect("one answer fewer does not", [&] {
      uint32_t hits = w / IntervalMemoGate::kLeastShare - 1;
      bool rested = false;
      for (uint64_t i = 0; i < w; ++i)
        if (g.Ask()) rested |= g.Answered(hits && hits--);
      return rested && g.resting() && g.last_hits() == w / IntervalMemoGate::kLeastShare - 1;
    }());
  }
  {
    IntervalMemoGate g;
    Go(g, w, 0);
    Expect("resting: not asked", !g.Ask() && g.resting());
    const Run r = Go(g, rest - 1, 1);
    Expect("to the end of the rest", r.asked == 0 && !g.resting());
    const Run t = Go(g, 10 * w, 1);
    Expect("a scene where it answers: asked from then on", t.asked == 10 * w && t.rests == 0);
    Expect("and back", Go(g, 2 * w, 0).rests == 1);
  }
  std::puts(bad ? "FAIL" : "PASS");
  return bad != 0;
}
