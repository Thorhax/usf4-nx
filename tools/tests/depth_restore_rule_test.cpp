// Port 1262 (MPayne3-nx, 2026-12-26): app/src/renut_engine/gpu/render/depth_restore_rule.h, when the EDRAM depth restore is
// drawn.
//  - DrawUsesDepth: every depth control word's bits against the written-out rule.
//  - The restore drawn at once against the held one, over 200,000 random runs of two colour targets of different sizes and a
//    depth target over one EDRAM: draws (with and without a use of the depth), clears (whole, one plane, part), resolves, a
//    colour target going: every read of the depth gives the same words, and the write order is the same. The only
//    difference allowed, and counted: the held source was drawn into again and the restores drawn at once never took those
//    newer words (a resolve before the next draw; another colour target drawn after it): the held one has them.
//  - Fewer restores drawn, never more.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/depth_restore_rule_test.cpp -o drr && ./drr (exit 0: all pass)
#include "renut_engine/gpu/render/depth_restore_rule.h"

#include <cstdio>
#include <random>

using namespace renut::gpu;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok && ++failures <= 20)
    std::printf("FAIL: %s\n", what);
}

// Two parts of the depth target (colour 0 covers both, colour 1 the first only), two planes a part.
struct Image {
  int part[2][2] = {};
  bool operator==(const Image &) const = default;
};

struct Side {
  bool lazy = false;
  Image depth;
  int colour[2][2] = {};  // colour target, part
  bool alive[2] = {true, true};
  uint64_t seq = 0, colour_seq[2] = {}, depth_seq = 0, restored_from = 0;
  int held = -1;
  uint64_t held_seq = 0;  // (the test's own: the source's write when it was held)
  int drawn = 0;

  int Source() const {  // DepthRestoreSourceLocked
    int best = -1;
    for (int c = 0; c < 2; ++c)
      if (alive[c] && colour_seq[c] > depth_seq && colour_seq[c] > restored_from &&
          (best < 0 || colour_seq[c] > colour_seq[best]))
        best = c;
    return best;
  }
  void Draw(int c) {  // RestoreDepthFromColorLocked, less the write order
    if (held == c)
      held = -1;
    for (int part = 0; part < (c == 0 ? 2 : 1); ++part)
      for (int plane = 0; plane < 2; ++plane)
        depth.part[part][plane] = colour[c][part] * 2 + plane;
    restored_from = colour_seq[c];
    ++drawn;
  }
  void Restore(int c) {
    Draw(c);
    depth_seq = ++seq;
  }
  void Settle() {
    if (held >= 0)
      Draw(held);
  }
  void Gather(bool uses) {
    const int source = Source();
    const DepthRestoreStep step = DepthRestoreStepOf(lazy, uses, held >= 0, source >= 0, source >= 0 && source == held);
    if (step.draw_held)
      Settle();
    if (step.draw_source)
      Restore(source);
    if (step.hold_source) {
      held = source;
      held_seq = restored_from = colour_seq[source];
      depth_seq = ++seq;
    }
  }
  void Clear(uint32_t flags, bool whole, int value) {
    if (held >= 0) {
      if (DepthRestoreDropped(true, flags, whole)) {
        held = -1;
      } else {
        Settle();
      }
    }
    for (int part = 0; part < (whole ? 2 : 1); ++part)
      for (int plane = 0; plane < 2; ++plane)
        if (flags & (0x10u << plane))
          depth.part[part][plane] = value;
    depth_seq = ++seq;
  }
};

}  // namespace

int main() {
  for (uint32_t dc = 0; dc < 256; ++dc) {
    const bool stencil = dc & 1, z = dc & 2, writes = dc & 4, always = ((dc >> 4) & 7) == 7;
    Check(DrawUsesDepth(dc) == (stencil || (z && (writes || !always))), "DrawUsesDepth");
  }
  Check(DepthRestoreDropped(true, 0x30, true), "whole clear drops");
  Check(!DepthRestoreDropped(true, 0x10, true) && !DepthRestoreDropped(true, 0x20, true), "one plane does not");
  Check(!DepthRestoreDropped(true, 0x30, false) && !DepthRestoreDropped(false, 0x30, true), "part or key off does not");

  std::mt19937 rng(1262);
  long eager_drawn = 0, lazy_drawn = 0, reads = 0, newer = 0;
  for (int run = 0; run < 200000; ++run) {
    Side a, b;
    b.lazy = true;
    int next = 100;
    // The held source has words the restores at once did not take: brought to them before what comes next.
    const auto take_newer = [&] {
      if (b.held < 0 || b.colour_seq[b.held] <= b.held_seq)
        return;
      ++newer;
      a.Draw(b.held);
    };
    for (int op = 0; op < 24; ++op) {
      const int what = int(rng() % 10), c = int(rng() % 2);
      if (what < 3) {  // a draw into a colour target, the depth target not bound
        if (!a.alive[c])
          continue;
        const int part = int(rng() % 2), value = next++;
        for (Side *s : {&a, &b}) {
          s->colour[c][c == 0 ? part : 0] = value;
          s->colour_seq[c] = ++s->seq;
        }
      } else if (what < 7) {  // a draw with the depth target bound, using it or not, writing part of it or not
        const bool uses = rng() % 2, writes = uses && rng() % 2;
        const int value = next++;
        if (b.Source() != b.held)
          take_newer();
        for (Side *s : {&a, &b}) {
          s->Gather(uses);
          if (writes) {
            s->depth.part[0][0] = value;
            s->depth_seq = ++s->seq;
          }
        }
        if (uses) {
          ++reads;
          Check(a.depth == b.depth, "a draw's depth");
          Check(b.held < 0, "nothing held after a use");
        }
      } else if (what < 8) {  // a clear (it gathers its targets first)
        const uint32_t flags = (1 + rng() % 3) << 4;
        const bool whole = rng() % 2;
        const int value = next++;
        if (b.Source() != b.held)
          take_newer();
        a.Gather(true);
        b.Gather(false);
        a.Clear(flags, whole, value);
        b.Clear(flags, whole, value);
        Check(a.depth == b.depth, "after a clear");
      } else if (what < 9) {  // a resolve of the depth target: it gathers nothing
        take_newer();
        b.Settle();
        ++reads;
        Check(a.depth == b.depth, "a resolve's depth");
      } else if (rng() % 8 == 0 && a.alive[c]) {  // a colour target goes (RetireTarget)
        if (b.held == c) {
          take_newer();
          b.Settle();
        }
        a.alive[c] = b.alive[c] = false;
      }
      Check(a.seq == b.seq && a.depth_seq == b.depth_seq, "the write order");
    }
    eager_drawn += a.drawn;
    lazy_drawn += b.drawn;
    Check(b.drawn <= a.drawn, "never more restores");
  }
  std::printf("%ld reads the same, %ld times newer words; restores drawn %ld at once, %ld held\n", reads, newer,
              eager_drawn, lazy_drawn);
  Check(lazy_drawn < eager_drawn, "fewer restores");
  std::printf(failures ? "%d FAILED\n" : "depth_restore_rule_test: all pass\n", failures);
  return failures ? 1 : 0;
}
