// tools/tests/miss_census_test.cpp: app/src/cpu/miss_census.cpp's timing model (game-code idea 173) on patterns whose waiting time is known.
//   clang++ -std=c++23 -O2 -msse4.1 -Iapp/src -Isdk/thirdparty/simde tools/tests/miss_census_test.cpp -o t.exe && t.exe
#define RENUT_MISS_CENSUS 1
#include <cstdint>
#include <cstddef>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define REX_GUEST_VOLATILE volatile
#define REX_PHYS_HOST_OFFSET(x) 0u
#include "cpu/miss_census.cpp"
#include <cstdio>
void RexMissPrefetch(uint32_t ea);
void RexMissPrefetchFar(uint32_t ea);
static int bad = 0;
static void Say(const char* what, double got, double low, double high) {
  const bool ok = got >= low && got <= high; bad += !ok;
  std::printf("%-78s %8.1f  (%g to %g) %s\n", what, got, low, high, ok ? "ok" : "WRONG");
}
template <class F> static double Cost(int n, F f) { const uint64_t w = t_time.waited + t_time.prefetch_waited; for (int i = 0; i < n; ++i) f(i); return double(t_time.waited + t_time.prefetch_waited - w) / n; }
int main() {
  kMemoryCycles = 240, kWindow = 36, kFills = 6, kFarFills = 16;  // what the ranges below are for
  static RexMissSite next{__FILE__, 1}, pad{__FILE__, 3}, alone{__FILE__, 4}, st{__FILE__, 5, true}, after{__FILE__, 6};
  auto work = [](int n) { for (int k = 0; k < n; ++k) RexMissHit(pad, 0x1000u + 4u * (k & 15)); };
  auto node = [](int i) { return 0x40000000u + uint32_t((i * 7919ull) % 100003) * 4096u; };     // no stride, always cold
  // a list: the next pointer lies in the node: each waits for the one before
  Say("a list, its pointers in cold nodes: a miss a node", Cost(20000, [&](int i) { RexMissHit(next, node(i)); RexMissLoaded(next, node(i), node(i + 1)); work(3); }), 220, 245);
  Say("cold lines with nothing depending on them, 40 accesses apart", Cost(20000, [&](int i) { RexMissHit(alone, node(i) + 64); work(40); }), 120, 180);
  Say("six cold lines side by side: one wait for the six", Cost(20000, [&](int i) { for (int k = 0; k < 6; ++k) RexMissHit(alone, node(i) + 0x40u * (2 * k + 2)); work(60); }), 120, 240);
  Say("a cold store: hidden", Cost(20000, [&](int i) { RexMissHit(st, node(i) + 0x800); work(100); }), 0, 2);
  Say("a cold store, the line read soon after: waits", Cost(20000, [&](int i) { RexMissHit(st, node(i) + 0x900); RexMissHit(after, node(i) + 0x904); work(60); }), 120, 240);
  Say("the list with each node's line asked for 100 accesses before", Cost(20000, [&](int i) { RexMissPrefetch(node(i + 1) + 0xA00); work(100); RexMissHit(next, node(i + 1) + 0xA00); work(5); }), 0, 8);
  Say("asked for 20 accesses before: part of it", Cost(20000, [&](int i) { RexMissPrefetch(node(i + 1) + 0xB00); work(20); RexMissHit(next, node(i + 1) + 0xB00); work(60); }), 40, 200);
  Say("twelve prefetches at once: the buffers are full", Cost(20000, [&](int i) { for (int k = 0; k < 12; ++k) RexMissPrefetch(node(i) + 0xC00 - 0x40 * k * 3 + 0x3000000); work(150); }), 110, 170);
  Say("into the L2 only, 120 accesses before: the L2's 21 cycles at most", Cost(20000, [&](int i) { RexMissPrefetchFar(node(i + 1) + 0x400); work(120); RexMissHit(next, node(i + 1) + 0x400); work(60); }), 0, 21);
  Say("twelve into the L2 at once: no waiting", Cost(20000, [&](int i) { for (int k = 0; k < 12; ++k) RexMissPrefetchFar(node(i) + 0xC00 - 0x40 * k * 3 + 0x3000000); work(150); }), 0, 2);
  std::puts(bad ? "FAIL" : "PASS"); return bad != 0;
}
