// Port 799 (2026-12-15): the memory model's new parts (app/src/cpu/miss_model.h), each alone, and the model as it was when none is set.
// 1. Defaults: a thread's clock goes on by 2 and 3 cycles in turn, a miss costs the memory's trip, an L2 hit 21, nothing for a TLB.
// 2. kCore16: 48 sixteenths are 3 cycles an access, exactly.
// 3. kPrefetchCost: a prefetch moves the clock by that much.
// 4. The TLBs (kPageBits, kTlbFrom): a page's first access pays the walk, the next none; 32 pages stay in the first TLB, the 33rd
//    is in the second (kTlb2Cycles); below kTlbFrom nothing is paid.
// 5. kPrefetchTlb: 1 drops a prefetch that would walk (its line never comes), 2 makes the thread wait for the walk.
// 6. kQueueCycles: a trip to the memory is that much longer for each line already on its way.
// 7. kFarExtra: only a line that a prefetch of the L2 brought costs more than an L2 hit.
// 8. kStrideConf: with 1, the second step of a stride is already the processor's own prefetch.
//
//   clang++ -std=c++23 -O2 -Iapp/src tools/tests/miss_model_test.cpp -o miss_model_test && ./miss_model_test
#include "cpu/miss_model.h"

#include <cstdio>
#include <memory>

using namespace renut::miss;

static int g_fail = 0;
static void Check(bool ok, const char* what) {
  std::printf("%s  %s\n", ok ? "ok  " : "FAIL", what);
  g_fail += !ok;
}

struct NoTag {};
using T = Thread<NoTag>;

// Everything back to the model as it was.
static void Defaults() {
  kCore16 = 40, kPrefetchCost = 2, kPageBits = 0, kTlbFrom = 0, kTlb2Cycles = 6, kWalkCycles = 40, kPrefetchTlb = 0;
  kQueueCycles = 0, kFarExtra = 0, kStrideConf = 2, kStrideRange = 32, kL2Cycles = 21, kMemoryCycles = 160, kFills = 10;
}
static uint64_t Ready(T& t, L2& l2, Stride& s, uint32_t ea) { return t.Access(l2, s, ea).ready - t.cycles; }

int main() {
  // 1. the defaults
  {
    Defaults();
    auto l2 = std::make_unique<L2>();
    Stride s;
    T t;
    for (int k = 0; k < 4; ++k) t.Next([](const NoTag&, uint64_t) {});
    Check(t.cycles == 10, "defaults: four accesses move the clock by 3 + 2 + 3 + 2");
    Check(Ready(t, *l2, s, 0xA0001000u) == 160, "defaults: a miss in both caches is the memory's 160 cycles");
    Stride s2;
    T u;
    u.Access(*l2, s2, 0xA0001000u);  // in the L2 now, and in u's L1; another thread has only the L2
    T v;
    Check(Ready(v, *l2, s2, 0xA0001000u) == 21, "defaults: another thread finds it in the L2: 21 cycles");
  }
  // 2. kCore16
  {
    Defaults();
    kCore16 = 48;
    T t;
    for (int k = 0; k < 10; ++k) t.Next([](const NoTag&, uint64_t) {});
    Check(t.cycles == 30, "kCore16 48: ten accesses are 30 cycles");
  }
  // 3. kPrefetchCost
  {
    Defaults();
    kPrefetchCost = 7;
    auto l2 = std::make_unique<L2>();
    T t;
    t.Prefetch(*l2, 0xA0002000u);
    Check(t.cycles == 7 && t.prefetches == 1, "kPrefetchCost 7: a prefetch moves the clock by 7");
  }
  // 4. the TLBs
  {
    Defaults();
    kPageBits = 12, kWalkCycles = 50, kTlb2Cycles = 6, kTlbFrom = 0xE0000000u;
    auto l2 = std::make_unique<L2>();
    Stride s;
    T t;
    Check(Ready(t, *l2, s, 0xE0010000u) == 50 + 160, "TLB: a page's first access walks first (50), then the memory");
    Check(Ready(t, *l2, s, 0xE0010040u) == 160, "TLB: the next access of that page pays no walk");
    for (uint32_t p = 1; p <= 32; ++p) t.Access(*l2, s, 0xE0010000u + (p << 12));  // 32 more pages: the first one leaves the first TLB
    t.cycles += 10000;  // their lines are in: no fill buffer is busy
    const uint64_t r = Ready(t, *l2, s, 0xE0010080u);
    Check(r == 6 + 160, "TLB: after 32 other pages the first is in the second TLB (6)");
    Check(Ready(t, *l2, s, 0xA0400000u) == 160, "TLB: below kTlbFrom (the guest's 2 MB blocks) nothing is paid");
  }
  // 5. kPrefetchTlb
  {
    Defaults();
    kPageBits = 12, kWalkCycles = 50, kTlbFrom = 0xE0000000u, kPrefetchTlb = 1;
    auto l2 = std::make_unique<L2>();
    T t;
    t.Prefetch(*l2, 0xE0100000u);
    Check(t.fetched == 0, "kPrefetchTlb 1: a prefetch that would walk is dropped (nothing fetched)");
    kPrefetchTlb = 2;
    T u;
    u.Prefetch(*l2, 0xE0200000u);
    Check(u.cycles == 2 + 50 && u.fetched == 1, "kPrefetchTlb 2: the thread waits for the walk, the line comes");
  }
  // 6. kQueueCycles
  {
    Defaults();
    kQueueCycles = 9;
    auto l2 = std::make_unique<L2>();
    Stride s1, s2, s3;
    T t;
    t.Access(*l2, s1, 0xA0010000u);
    t.Access(*l2, s2, 0xA0020000u);
    Check(Ready(t, *l2, s3, 0xA0030000u) == 160 + 2 * 9, "kQueueCycles 9: the third trip waits behind two others (+18)");
  }
  // 7. kFarExtra
  {
    Defaults();
    kFarExtra = 33;
    auto l2 = std::make_unique<L2>();
    Stride s;
    T t;
    t.PrefetchFar(*l2, 0xA0050000u);
    t.cycles += 1000;  // long after it came
    Check(Ready(t, *l2, s, 0xA0050000u) == 21 + 33, "kFarExtra 33: a line a far prefetch brought costs 21 + 33");
    T u;
    Stride s2;
    u.Access(*l2, s2, 0xA0060000u);  // brought by a demand miss of u
    T v;
    v.cycles = 5000;
    Check(Ready(v, *l2, s2, 0xA0060000u) == 21, "kFarExtra: a line a load brought is a plain L2 hit (21)");
  }
  // 8. kStrideConf
  {
    Defaults();
    kStrideConf = 1;
    auto l2 = std::make_unique<L2>();
    Stride s;
    T t;
    t.Access(*l2, s, 0xA0100000u);
    t.Access(*l2, s, 0xA0100040u);  // the first step: in the L2 for the processor's prefetcher only from the second step on (conf 1 here)
    const uint64_t r = Ready(t, *l2, s, 0xA0100080u);
    Check(r == 21, "kStrideConf 1: the second step of a stride is already in the L2");
  }
  std::printf("%s\n", g_fail ? "FAILED" : "ALL OK");
  return g_fail ? 1 : 0;
}
