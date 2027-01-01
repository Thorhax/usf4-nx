// Port 1132: which queued shader compile the uam thread takes next (app/thirdparty/plume/plume_deko3d_compile_order.h).
//   clang++ -std=c++20 -O2 -I app/thirdparty/plume tools/tests/compile_order_test.cpp -o compile_order_test && ./compile_order_test
#include "plume_deko3d_compile_order.h"

#include <algorithm>
#include <cstdio>
#include <vector>

namespace {
struct Job {
  bool async = false, cached = false, drawWaits = false, urgent = false, background = false, raw = false, rawRests = false;
  int id = 0;
};
int bad = 0;
void Expect(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++bad;
  }
}
// the rule before port 1132, as plume_deko3d.cpp had it
size_t OldPick(const std::vector<Job *> &queue, bool hurry, uint64_t rest, uint64_t now) {
  for (size_t i = 0; i < queue.size(); ++i) {
    const Job *j = queue[i];
    if ((j->async && j->cached) || (!j->async && (j->drawWaits || j->urgent || hurry)))
      return i;
  }
  return rest <= now ? 0 : plume::Deko3DCompilePick::None;
}
}  // namespace

int main() {
  using plume::Deko3DCompilePick;
  using plume::Deko3DPickCompile;
  Job waited{.drawWaits = true}, urgent{.urgent = true}, prebuild{}, read{.async = true, .cached = true}, draw{.async = true},
      back{.async = true, .background = true};
  Job *kinds[] = {&waited, &urgent, &prebuild, &read, &draw, &back};

  // Port 1119: a raw compile (LSFG's chain) goes at once in the menu; beside the game it waits out the rest whoever hurries, and a
  // game's compile that may start goes ahead of it.
  {
    Job now{.raw = true}, rests{.raw = true, .rawRests = true};
    for (const bool turns : {false, true}) {
      Expect(Deko3DPickCompile(std::vector<Job *>{&back, &now}, turns, false, false, 500, 500, 100).index == 1, "raw: at once");
      const auto waits = Deko3DPickCompile(std::vector<Job *>{&rests}, turns, true, false, 500, 20, 100);
      Expect(waits.index == Deko3DCompilePick::None && waits.restNs == 400, "raw, resting: hurry is not for it");
      Expect(Deko3DPickCompile(std::vector<Job *>{&rests, &waited}, turns, false, false, 500, 20, 100).index == 1, "raw, resting: a draw first");
      Expect(Deko3DPickCompile(std::vector<Job *>{&rests}, turns, false, false, 50, 20, 100).index == 0, "raw, resting: after the rest");
    }
  }

  // Every queue of up to four jobs, any order: without turns the old rule exactly; with turns, a waited-for draw or a read
  // at once whatever is due, a draw's or urgent one never behind the long rest, and never nothing without a rest to wait for.
  for (int n = 1; n <= 4; ++n) {
    int total = 1;
    for (int i = 0; i < n; ++i)
      total *= 6;
    for (int code = 0; code < total; ++code) {
      std::vector<Job *> queue;
      bool at_once = false, turn = false, has_wait = false;
      for (int i = 0, c = code; i < n; ++i, c /= 6) {
        queue.push_back(kinds[c % 6]);
        at_once |= c % 6 == 0 || c % 6 == 3;
        turn |= c % 6 == 1 || c % 6 == 4;
        has_wait |= c % 6 <= 2;
      }
      for (int state = 0; state < 32; ++state) {
        const bool hurry = state & 1, drawsTurn = state & 2;
        const uint64_t rest = state & 4 ? 500 : 50, drawsRest = state & 8 ? 200 : 20, now = 100;
        const Deko3DCompilePick off = Deko3DPickCompile(queue, false, hurry, drawsTurn, rest, drawsRest, now);
        Expect(off.index == OldPick(queue, hurry, rest, now), "without turns: the old rule");
        Expect(off.index != Deko3DCompilePick::None || off.restNs == rest - now, "without turns: the old rest");
        Expect(!off.tookTurn, "without turns: no turn");
        const Deko3DCompilePick on = Deko3DPickCompile(queue, true, hurry, drawsTurn, rest, drawsRest, now);
        if (at_once || (hurry && has_wait)) {
          Expect(on.index != Deko3DCompilePick::None && !on.tookTurn, "with turns: at once");
          const Job *j = queue[on.index];
          Expect(j->cached || j->drawWaits || (hurry && !j->async), "with turns: the one that cannot wait");
        } else if (turn) {
          if (drawsRest > now)
            Expect(on.index == Deko3DCompilePick::None && on.restNs == drawsRest - now, "with turns: the short rest only");
          else
            Expect(on.index != Deko3DCompilePick::None && on.tookTurn &&
                       (on.draws ? queue[on.index] == &draw : queue[on.index] == &urgent), "with turns: a turn's own kind");
        } else {
          Expect(on.index == (rest <= now ? 0 : Deko3DCompilePick::None), "with turns: the others wait out the whole rest");
        }
        Expect(on.index != Deko3DCompilePick::None || on.restNs > 0, "nothing to start only with a rest to wait for");
      }
    }
  }
  Expect(Deko3DPickCompile(std::vector<Job *>{}, true, false, false, 0, 0, 1).index == Deko3DCompilePick::None, "empty");

  // The starvation: an urgent compile (1 s each) queued again as soon as one is done, and 10 compiles for draws. With a 10 %
  // share the old rule never starts one of the ten; with turns they are done after 10 urgent ones.
  for (const bool turns : {false, true}) {
    std::vector<Job *> queue{&urgent};
    for (int i = 0; i < 10; ++i)
      queue.push_back(&draw);
    uint64_t now = 0, rest = 0, drawsRest = 0;
    bool drawsTurn = false;
    int urgentDone = 0, drawsDone = 0;
    while (now < 60'000'000'000ull && drawsDone < 10) {
      const Deko3DCompilePick p = Deko3DPickCompile(queue, turns, false, drawsTurn, rest, drawsRest, now);
      if (p.index == Deko3DCompilePick::None) {
        now += p.restNs;
        continue;
      }
      if (p.tookTurn)
        drawsTurn = !p.draws;
      const uint64_t ns = 1'000'000'000ull;
      now += ns;
      drawsRest = now + plume::Deko3DDrawsRestNs(ns);
      rest = std::min<uint64_t>(std::max(rest, now) + ns * 9, now + 60'000'000'000ull);
      if (queue[p.index] == &urgent) {
        ++urgentDone;  // and the next one comes at once
      } else {
        ++drawsDone;
        queue.erase(queue.begin() + ptrdiff_t(p.index));
      }
    }
    if (turns)
      Expect(drawsDone == 10 && urgentDone <= 11 && now < 27'000'000'000ull, "with turns the draws' ten are done in 27 s");
    else
      Expect(drawsDone == 0, "without turns none of the ten in a minute (what the port is for)");
  }
  Expect(plume::Deko3DDrawsRestNs(4000) == 1000 && plume::Deko3DDrawsRestNs(40'000'000'000ull) == 1'000'000'000ull, "the short rest");
  std::printf("compile_order_test: %s\n", bad ? "FAILED" : "OK");
  return bad ? 1 : 0;
}
