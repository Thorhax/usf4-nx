// Port 1403 and 1405 (host code round, 2026-12-27): the header list (app/src/renut_engine/gpu/d3d/header_seq.h). A frame that repeats
// the last one asks for every header from the third on before its call; the usual step (Step) and the search (Note) leave
// the same list and the same place; nothing is read or written past a list whatever the calls are (guard words, and both
// places inside the arrays), and with several threads at once (the reference counts' list) they stay inside too.
// Port 1643 (speed round, 2026-12-27): on frames that change by a few meshes the place that stays (a call the last frame did not
// have is passed by) keeps the guess where the one that moved on lost it.
// Port 1725: a jump that no call follows is taken back (the setters' list).
// Port 1726: the reference counts' list keeps its place when it knows an AddRef from a Release, by mesh and by slot.
// Build: clang++ -std=c++20 -O2 -pthread -I app/src tools/tests/header_seq_test.cpp && ./a.out (exit 0: all pass)
#include "renut_engine/gpu/d3d/header_seq.h"

#include <algorithm>
#include <cstdio>
#include <memory>
#include <random>
#include <set>
#include <thread>
#include <vector>

using renut::gpu::native::HeaderSeq;
using renut::gpu::native::HeaderWords;

namespace {
int g_fail = 0;
void Check(bool ok, const char *what) {
  if (!ok && g_fail++ < 10)
    std::printf("FAIL: %s\n", what);
}
struct Guarded {
  uint32_t before[16];
  HeaderWords words;
  uint32_t after[16];
  HeaderSeq seq{words};
};
std::unique_ptr<Guarded> Make(int stay = 2) {
  auto g = std::make_unique<Guarded>();
  for (uint32_t &w : g->before) w = 0xA5A5A5A5;
  for (uint32_t &w : g->after) w = 0xA5A5A5A5;
  g->seq.is.prefetch = 1;
  g->seq.is.two = 1;
  g->seq.is.stay = int8_t(stay);
  return g;
}
template <class List>
bool Inside(const List &s, const uint32_t *p) {
  const ptrdiff_t at = p - s.words;
  return (at >= 0 && at <= ptrdiff_t(List::kMax)) || (at >= ptrdiff_t(List::kList) && at <= ptrdiff_t(List::kList + List::kMax));
}
void Bounds(const Guarded &g) {
  for (const uint32_t w : g.before) Check(w == 0xA5A5A5A5, "the word before");
  for (const uint32_t w : g.after) Check(w == 0xA5A5A5A5, "the word after");
  Check(Inside(g.seq, g.seq.read) && Inside(g.seq, g.seq.write), "the places");
  Check((g.seq.write >= g.seq.words + HeaderSeq::kList) == (g.seq.cur != g.seq.words), "the list that is written");
  Check((g.seq.read >= g.seq.words + HeaderSeq::kList) != (g.seq.cur != g.seq.words), "the list that is read");
}
// The setters' way: the short step when the list says so, else the search. True: the step.
bool Call(HeaderSeq &s, uint32_t va, std::set<uint32_t> *asked) {
  uint32_t ahead;
  if (va && s.Step(va, &ahead)) {
    if (ahead) asked->insert(ahead);
    return true;
  }
  const HeaderSeq::Ahead a = s.Note(va);
  if (a.next) asked->insert(a.next);
  if (a.next2) asked->insert(a.next2);
  return false;
}
// A level's frames: 150 of 400 meshes in sight, each some headers of its own and some that many share; a part of them
// changes from frame to frame. The share of calls whose header was asked for in time, and of those that searched.
// 'counts': the reference counts' list instead: each mesh's headers counted up and the mesh's before it down (1), or slot by slot,
// the new one up and the slot's last one down (2); 'which': a Release's entry is told from an AddRef's.
struct Share {
  double asked = 0, searched = 0;
};
Share Level(int stay, double change, uint32_t seed, int counts = 0, bool which = true) {
  std::mt19937 rng(seed);
  std::vector<std::vector<uint32_t>> mesh(400);
  for (uint32_t i = 0; i < 400; ++i) {
    const uint32_t k = 2 + rng() % 8;
    for (uint32_t j = 0; j < k; ++j) mesh[i].push_back(rng() % 10 < 3 ? 0x100000 + rng() % 60 * 64 : 0x1000 + (i * 16 + j) * 64);
  }
  std::set<uint32_t> sight;
  while (sight.size() < 150) sight.insert(rng() % 400);
  auto g = Make(stay);
  uint64_t calls = 0, asked = 0, searched = 0;
  for (int f = 0; f < 40; ++f) {
    std::set<uint32_t> near;
    const auto one = [&](uint32_t va, bool down = false) {
      if (f) ++calls, asked += near.count(va) || near.count(va + 1);
      const bool step = Call(g->seq, va + (down && which), &near);
      if (f) searched += !step;
      near.insert(va);
    };
    const std::vector<uint32_t> *held = nullptr;
    uint32_t slot[16] = {};
    for (const uint32_t m : sight) {
      for (size_t k = 0; k < mesh[m].size(); ++k) {
        one(mesh[m][k]);
        if (counts == 2 && slot[k]) one(slot[k], true);
        slot[k] = mesh[m][k];
      }
      if (counts == 1 && held)
        for (const uint32_t va : *held) one(va, true);
      held = &mesh[m];
    }
    Bounds(*g);
    g->seq.Frame();
    Bounds(*g);
    for (int e = 0; e < int(150 * change); ++e) {
      if (rng() & 1) {
        auto it = sight.begin();
        std::advance(it, rng() % sight.size());
        sight.erase(it);
      } else {
        sight.insert(rng() % 400);
      }
    }
    if (f % 10 == 9) {  // twenty in a row come or go
      const uint32_t first = rng() % 380;
      for (uint32_t m = first; m < first + 20; ++m) (f % 20 == 9) ? (void)sight.erase(m) : (void)sight.insert(m);
    }
  }
  return {double(asked) / calls, double(searched) / calls};
}
}  // namespace

int main() {
  std::mt19937 rng(1403);
  for (const int stay : {2, 1, 0}) {  // the same frame again
    auto g = Make(stay);
    std::vector<uint32_t> frame;
    for (uint32_t i = 0; i < 3000; ++i) frame.push_back(0x1000 + i * 64);
    std::set<uint32_t> asked;
    for (const uint32_t va : frame) Call(g->seq, va, &asked);
    Check(asked.empty(), "a first frame has nothing to go by");
    g->seq.Frame();
    for (size_t i = 0; i < frame.size(); ++i) {
      Check(*g->seq.read == frame[i], "a repeated frame follows");
      Check(i < 2 || asked.count(frame[i]), "asked for before its call");
      Check(Call(g->seq, frame[i], &asked), "the short step");
    }
    Check(asked.size() == frame.size() - 2, "and nothing else");
    Bounds(*g);
  }
  for (const int stay : {2, 1, 0}) {  // frames that change; Step and Note agree, open and closed
    auto a = Make(stay), b = Make(stay), c = Make(stay);
    c->seq.Short(false);
    std::vector<uint32_t> frame;
    for (uint32_t i = 0; i < 400; ++i) frame.push_back((1 + rng() % 300) * 64);
    for (int f = 0; f < 300; ++f) {
      std::set<uint32_t> unused;
      for (const uint32_t va : frame) {
        Call(a->seq, va, &unused);
        b->seq.Note(va);
        Check(!Call(c->seq, va, &unused), "closed: no short step");
        const auto at = [](const auto &g, const uint32_t *p) { return p - g->seq.words; };
        Check(at(a, a->seq.write) == at(b, b->seq.write) && at(a, a->seq.read) == at(b, b->seq.read), "the same place");
        Check(at(a, a->seq.write) == at(c, c->seq.write) && at(a, a->seq.read) == at(c, c->seq.held), "the same place, closed");
        Bounds(*a);
      }
      const size_t n = a->seq.write - a->seq.cur;
      Check(n == frame.size(), "every call");
      for (size_t k = 0; k < n; ++k) Check(a->seq.cur[k] == frame[k] && b->seq.cur[k] == frame[k], "the same list");
      if (f % 7 == 3) {  // (closed and opened again in the middle of things: the same place)
        a->seq.Short(false);
        Check(!*a->seq.read, "closed at a zero");
        a->seq.Short(true);
        a->seq.Short(true);
      }
      a->seq.Frame();
      b->seq.Frame();
      c->seq.Frame();
      for (int e = 0; e < 8; ++e) {
        const size_t at = rng() % frame.size();
        if (rng() & 1) frame.insert(frame.begin() + at, (1 + rng() % 300) * 64);
        else frame.erase(frame.begin() + at);
      }
      if (f % 50 == 49) frame.resize(1 + rng() % 500, 64);
    }
  }
  for (const int stay : {2, 1, 0}) {  // more calls than a list holds
    auto g = Make(stay);
    std::set<uint32_t> unused;
    for (int f = 0; f < 3; ++f) {
      for (uint32_t i = 0; i < HeaderSeq::kMax + 1000; ++i) Call(g->seq, 64 + (i % 5000) * 64, &unused);
      Check(g->seq.write == g->seq.cur + HeaderSeq::kMax, "full");
      Bounds(*g);
      g->seq.Frame();
      Bounds(*g);
    }
    for (int f = 0; f < 3; ++f) {  // and frames with none
      g->seq.Frame();
      Call(g->seq, 64, &unused);
      Bounds(*g);
    }
  }
  for (uint32_t at = 0; at < 40; ++at) {  // the search: the nearest of what follows, up to the end, never over it
    for (uint32_t n = 0; n < 90; ++n) {
      auto g = Make();
      for (uint32_t i = 0; i < n; ++i) g->seq.Note(64 * (1 + i));
      g->seq.Frame();
      for (uint32_t i = 0; i < std::min(at, n); ++i) g->seq.Note(64 * (1 + i));
      const uint32_t *const from = g->seq.read;
      const uint32_t want = 64 * (1 + rng() % 100), index = want / 64 - 1;
      const uint32_t left = n > at ? n - at : 0;
      for (uint32_t call = 1; call <= 9; ++call) {
        const auto ahead = g->seq.Note(want);
        const uint32_t reach = call % 8 ? 16 : 64;
        const bool there = left && index >= at && index < n && index - at < reach;
        // (sixty-four: in steps of sixteen, no further than one that holds the end)
        if (there) {
          Check(g->seq.read == from + (index - at) + 1, "found where it is");
          Check(ahead.next == (index + 1 < n ? want + 64 : 0) && ahead.next2 == (index + 2 < n ? want + 128 : 0), "and the next two");
          break;
        }
        Check(g->seq.read == from && !ahead.next && !ahead.next2, "not there: the place stays");
      }
      Bounds(*g);
    }
  }
  for (const double change : {0.02, 0.06, 0.15}) {
    Share now, then;
    for (uint32_t seed = 1; seed <= 4; ++seed) {
      const Share a = Level(2, change, seed), b = Level(0, change, seed);
      now.asked += a.asked / 4, now.searched += a.searched / 4, then.asked += b.asked / 4, then.searched += b.searched / 4;
    }
    std::printf("%2.0f %% of the meshes change: asked for in time %.1f %% (it moved on: %.1f %%), searched %.1f %% (%.1f %%)\n", change * 100,
                now.asked * 100, then.asked * 100, now.searched * 100, then.searched * 100);
    Check(now.asked > then.asked && now.searched < then.searched / 2, "the place that stays guesses more and searches less");
  }
  for (const int counts : {0, 1, 2}) {  // port 1725 against 1643 (the setters), port 1726 against 1643 (the counts, by mesh, by slot)
    for (const double change : {0.02, 0.06, 0.15}) {
      Share now, then;
      for (uint32_t seed = 1; seed <= 4; ++seed) {
        const Share a = counts ? Level(1, change, seed, counts) : Level(2, change, seed), b = Level(1, change, seed, counts, false);
        now.asked += a.asked / 4, now.searched += a.searched / 4, then.asked += b.asked / 4, then.searched += b.searched / 4;
      }
      std::printf("%s, %2.0f %%: asked for in time %.1f %% (before %.1f %%), searched %.1f %% (%.1f %%)\n",
                  counts == 2 ? "counts by slot" : counts ? "counts by mesh" : "setters", change * 100, now.asked * 100,
                  then.asked * 100, now.searched * 100, then.searched * 100);
      Check(now.searched < then.searched * (counts ? 0.75 : 1.0), "it searches less");
      Check(now.asked >= then.asked - (counts == 1 ? 0.02 : 0.0), "and asks for as many in time (by mesh: nearly)");
    }
  }
  {  // one new call whose header stands five calls on: the place comes back
    auto g = Make();
    for (uint32_t i = 1; i <= 12; ++i) g->seq.Note(i * 64);
    g->seq.Frame();
    std::set<uint32_t> unused;
    for (uint32_t i = 1; i <= 3; ++i) Check(Call(g->seq, i * 64, &unused), "as the frame before");
    Check(!Call(g->seq, 8 * 64, &unused), "the new call");
    Check(!Call(g->seq, 4 * 64, &unused), "the one that was due: found behind the jump");
    for (uint32_t i = 5; i <= 12; ++i) Check(Call(g->seq, i * 64, &unused), "and the rest as before");
  }
  {  // three threads call, one of them swaps too, and closes and opens the short way
    struct Switches {
      int8_t prefetch = 1, two = 1, stay = 2;
    };
    using Shared = renut::gpu::native::HeaderList<Switches, true>;
    auto words = std::make_unique<HeaderWords>();  // (zeros)
    auto s = std::make_unique<Shared>(*words);
    std::atomic<bool> bad{false};
    const auto calls = [&](uint32_t seed, bool swaps) {
      std::mt19937 r(seed);
      for (int i = 0; i < 3000000; ++i) {
        const uint32_t va = 64 + (r() % 7) * 64;
        uint32_t ahead;
        if (!s->Step(va, &ahead)) s->Note(va);
        if (!Inside(*s, Shared::Get(s->read)) || !Inside(*s, Shared::Get(s->write))) bad = true;
        if (swaps && r() % 9000 == 0) s->Frame();
        if (swaps && r() % 5000 == 0) s->Short(r() & 1);
      }
    };
    std::thread t1(calls, 1, false), t2(calls, 2, false);
    calls(3, true);
    t1.join();
    t2.join();
    Check(!bad, "three threads");
    for (uint32_t k = 0; k < Shared::kPad; ++k)
      Check(!words->a[Shared::kMax + k] && !words->b[Shared::kMax + k], "the zeros after a full list");
  }
  if (!g_fail)
    std::printf("header_seq_test: all pass\n");
  return g_fail ? 1 : 0;
}
