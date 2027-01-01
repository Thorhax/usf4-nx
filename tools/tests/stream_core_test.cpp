// Port 1249: sdk/include/rex/ui/stream_core_rule.h.
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/stream_core_test.cpp -o sc && ./sc
#include <cstdio>

#include <rex/ui/stream_core_rule.h>

using rex::ui::NextStreamStep;
using rex::ui::StreamStep;

static int failures = 0;
static void Check(bool ok, const char* what) {
  if (!ok) { ++failures; std::printf("FAIL: %s\n", what); }
}
int main() {
  Check(NextStreamStep(1, false, 7, 0) == StreamStep::kNothing, "nothing attached: nothing");
  Check(NextStreamStep(1, true, 0, 0) == StreamStep::kNothing, "no heavy thread: nothing");
  Check(NextStreamStep(1, true, 7, 0) == StreamStep::kMove, "attached: it leaves the core");
  Check(NextStreamStep(1, true, 7, 7) == StreamStep::kNothing, "once");
  Check(NextStreamStep(1, false, 7, 7) == StreamStep::kBack, "let go: back");
  Check(NextStreamStep(0, true, 7, 0) == StreamStep::kNothing, "0: never");
  Check(NextStreamStep(0, true, 7, 7) == StreamStep::kBack, "0 after it moved: back");
  Check(NextStreamStep(2, false, 7, 0) == StreamStep::kMove, "2: always");
  Check(NextStreamStep(1, true, 0, 7) == StreamStep::kForget, "the thread was closed: forgotten");
  // A run: attached, the heavy thread replaced meanwhile, let go. Every thread moved and still there gets its cores back.
  uint32_t moved = 0;
  int moves = 0, backs = 0;
  const struct { bool attached; uint32_t heavy; } run[] = {{false, 7}, {true, 7}, {true, 7}, {true, 9}, {true, 9}, {false, 9}, {false, 9}};
  for (const auto& at : run)
    for (;;) {
      const StreamStep step = NextStreamStep(1, at.attached, at.heavy, moved);
      if (step == StreamStep::kMove) moved = at.heavy, ++moves;
      if (step == StreamStep::kBack) moved = 0, ++backs;
      if (step == StreamStep::kForget) { moved = 0; continue; }
      break;
    }
  Check(moves == 2 && backs == 1 && moved == 0, "7 moved, 9 took its place and moved, 9 back");
  std::printf("stream_core_test: %s\n", failures ? "FAIL" : "all pass");
  return failures != 0;
}
