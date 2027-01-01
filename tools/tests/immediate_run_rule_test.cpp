// Port 1760 (svr2007-nx, 2026-12-27; app/src/renut_engine/gpu/backend/immediate_run_rule.h), the real header: which draws may join
// the waiting one and where their vertices go; that a change of any one byte a draw reads is seen and one it does not read is not;
// and the runs of a random stream of draws against a plain model: the primitives, in order, with their state, are the same.
// Build: clang++ -std=c++20 -O2 -I app/src tools/tests/immediate_run_rule_test.cpp && ./a.out (exit 0: all pass)
#include "renut_engine/gpu/backend/immediate_run_rule.h"

#include <cstdio>
#include <random>
#include <vector>

using namespace renut::gpu;

namespace {
int g_fail = 0;
void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++g_fail;
  }
}
constexpr ImmediateStateLayout kLayout{0x480, 0x780, 0x1780, 0x2780, 0x2A80, 0x2E00, 0x3100};
constexpr uint32_t kMost = 20000;

void Shapes() {
  const ImmediateShape quad{13, 4, 24, 0};
  Check(ImmediateRunAt(quad, 96, quad, kMost) == 96, "a quad joins a quad");
  Check(ImmediateRunAt({13, 8, 24, 0}, 192, quad, kMost) == 192, "behind the run's others");
  Check(!ImmediateRunAt(quad, 96, {13, 4, 28, 0}, kMost), "another stride");
  Check(!ImmediateRunAt(quad, 96, {4, 3, 24, 0}, kMost), "another primitive");
  Check(!ImmediateRunAt(quad, 96, {13, 4, 24, 7}, kMost), "another declaration of the game's own");
  Check(!ImmediateRunAt(quad, 96, {13, 5, 24, 0}, kMost), "no whole quads");
  Check(!ImmediateRunAt({13, 6, 24, 0}, 144, quad, kMost), "a run that does not end with a whole quad");
  Check(!ImmediateRunAt(quad, 96, {13, 0, 24, 0}, kMost), "no vertices");
  Check(!ImmediateRunAt(quad, 100, quad, kMost), "a run whose bytes are not its vertices");
  Check(!ImmediateRunAt({13, 4, 22, 0}, 88, {13, 4, 22, 0}, kMost), "a stride that is no whole number of words");
  Check(ImmediateRunAt(quad, 96, quad, 192) == 96 && !ImmediateRunAt(quad, 96, quad, 191), "the room");
  Check(!ImmediateRunAt(quad, 96, {13, 0x40000000, 24, 0}, kMost), "a count that overflows");
  Check(!ImmediateRunAt({13, 0xFFFC, 4, 0}, 0x3FFF0, {13, 4, 4, 0}, 0xFFFFFFFF), "more than 16-bit indices reach");
  for (const uint32_t p : {5u, 6u, 3u, 8u, 0u, 17u, 18u, 7u})
    Check(!ImmediateRunAt({p, 12, 24, 0}, 288, {p, 12, 24, 0}, kMost), "strips, fans, rectangles, patches never");
  for (const uint32_t p : {1u, 2u, 4u, 13u})
    Check(ImmediateRunAt({p, 12, 24, 0}, 288, {p, 12, 24, 0}, kMost) == 288, "every list");
}

void States() {
  std::mt19937 r(1);
  std::vector<uint8_t> a(kLayout.size), b;
  for (auto &x : a)
    x = uint8_t(r());
  const uint64_t vs = 0x8000000000000005ull, ps = 0x10ull;
  std::vector<uint8_t> read(kLayout.size, 0);
  for (uint32_t i = 0; i < kLayout.size; ++i)
    read[i] = (i >= kLayout.fetch && i < kLayout.vertex_f) || (i >= kLayout.tail && i < kLayout.unread_begin) ||
              i >= kLayout.unread_end || (i >= kLayout.vertex_f && i < kLayout.pixel_f && ((vs >> ((i - kLayout.vertex_f) / 64)) & 1)) ||
              (i >= kLayout.pixel_f && i < kLayout.tail && ((ps >> ((i - kLayout.pixel_f) / 64)) & 1));
  b = a;
  Check(SameImmediateState(kLayout, a.data(), b.data(), vs, ps), "the same device");
  bool ok = true;
  for (uint32_t i = 0; i < kLayout.size; ++i) {
    b[i] ^= 0x10;
    ok &= SameImmediateState(kLayout, a.data(), b.data(), vs, ps) == !read[i];
    b[i] ^= 0x10;
  }
  Check(ok, "every byte that is read, and no other");
}

// A stream of draws: with the rule, the runs' primitives with their states are the draws' own, in order.
void Stream() {
  std::mt19937 r(7);
  struct Prim {
    uint32_t kind, state, id;
    bool operator==(const Prim &) const = default;
  };
  std::vector<Prim> plain, runs;
  struct {
    bool open = false;
    ImmediateShape shape{};
    uint32_t bytes = 0, state = 0;
    std::vector<uint32_t> ids;  // one a vertex: where its bytes lie in the scratch
  } run;
  const auto flush = [&] {
    if (run.open)
      for (uint32_t v = 0; v < run.shape.count; v += RunListVertices(run.shape.primitive) ? RunListVertices(run.shape.primitive) : run.shape.count)
        runs.push_back({run.shape.primitive, run.state, run.ids[v]});
    run.open = false;
  };
  uint32_t id = 0, joined = 0;
  for (int i = 0; i < 200000; ++i) {
    static constexpr uint32_t kKinds[] = {13, 13, 13, 4, 1, 2, 6, 8};
    const uint32_t kind = kKinds[r() % 8], each = RunListVertices(kind) ? RunListVertices(kind) : kind == 8 ? 3 : 4;
    const ImmediateShape s{kind, each * (RunListVertices(kind) ? 1 + r() % 3 : 1), r() % 4 ? 24u : 40u, r() % 50 == 0};
    const uint32_t state = r() % 8 == 0;
    const uint32_t bytes = s.count * s.stride;
    if (r() % 40 == 0)
      flush();  // another call
    uint32_t at = run.open && run.state == state ? ImmediateRunAt(run.shape, run.bytes, s, kMost) : 0;
    if (at) {
      ++joined;
      Check(at == run.bytes && at + bytes <= kMost, "the place");
      run.shape.count += s.count;
      run.bytes += bytes;
    } else {
      flush();
      run.open = true, run.shape = s, run.bytes = bytes, run.state = state;
      run.ids.clear();
    }
    for (uint32_t v = 0; v < s.count; ++v) {
      run.ids.push_back(id + v);
      if (v % each == 0)
        plain.push_back({kind, state, id + v});
    }
    id += s.count;
  }
  flush();
  Check(plain == runs, "the same primitives in the same order with the same state");
  Check(joined > 10000, "runs were made");
}
}  // namespace

int main() {
  Shapes();
  States();
  Stream();
  std::printf("immediate_run_rule_test: %s\n", g_fail ? "FAILED" : "all pass");
  return g_fail != 0;
}
