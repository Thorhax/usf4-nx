// Port 1540: sdk/src/core/mem_where_rule.h, the arithmetic of the probe renut_mem_where, against a simulated DRAM (ranks, channels,
// banks, open rows), a simulated kernel (a thread's time is added when it leaves its core) and simulated frames of a GPU.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/src/core tools/tests/mem_where_test.cpp -o mw && ./mw
// -DBREAK=1 to 3 breaks one thing each on purpose: the test has to fail.
#include "mem_where_rule.h"

#include <cstdio>
#include <map>
#include <set>

using namespace rex::where;
#ifndef BREAK
#define BREAK 0
#endif

static int failures = 0;
static void Check(bool ok, const char* what) {
  if (!ok) std::printf("FAIL: %s\n", what), ++failures;
}
static bool Near(double a, double b, double by) { return std::fabs(a - b) <= by; }

// A memory with the public map: a line of the open row 60 ns after the bank is free, another row 40 more.
struct Dram {
  std::map<int, std::pair<uint64_t, double>> bank;  // the open row, when it is free
  double Read(uint64_t pa, double at) {
    const DramPlace p = PlaceOf(pa, 0x80000000ull);
    auto& b = bank[p.rank << 4 | p.channel << 3 | p.bank];
    const uint64_t row = pa >> 15;
    const double from = std::max(at, b.second);
    const double cost = b.first == row ? 60 : 100;
    b = {row, from + cost};
    return from + cost;
  }
};

static void Places() {
  Rng rng;
  // the map: sixteen even shares, a rank by bit 31, a granule of 1 KB in one place
  int count[2][2][8] = {};
  for (int i = 0; i < 160000; i++) {
    const uint64_t pa = kDramBase + (rng.next() % 0x100000000ull & ~63ull);
    const DramPlace p = PlaceOf(pa, 0x80000000ull), q = PlaceOf(pa & ~1023ull, 0x80000000ull);
    count[p.rank][p.channel][p.bank]++;
    if (p.rank != q.rank || p.channel != q.channel || p.bank != q.bank) return Check(false, "a granule in one place");
  }
  for (auto& r : count) for (auto& c : r) for (int n : c) Check(Near(n, 5000, 400), "even shares of the banks");
  Check(PlaceOf(0xFFFFFFC0ull, 0x80000000ull).rank == 0 && PlaceOf(0x100000000ull, 0x80000000ull).rank == 1, "the ranks' edge");

  // the bits of the public masks, one by one
  static const int kBits[4][13] = {{10, 13, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26}, {10, 14, 16, 17, 18, 20, 22, 25, 26, 27, 29, 30, -1},
                                   {11, 13, 17, 20, 21, 22, 24, 27, 28, 29, -1, -1, -1}, {12, 18, 19, 20, 23, 24, 25, 27, 30, -1, -1, -1, -1}};
  for (int bit = 6; bit < 27; bit++) {
    const DramPlace p = PlaceOf(kDramBase + (1ull << bit), 0x80000000ull);
    bool in[4] = {};
    for (int m = 0; m < 4; m++) for (int b : kBits[m]) in[m] |= b == bit;
    Check(p.channel == in[0] && p.bank == (in[1] | in[2] << 1 | in[3] << 2), "a bit of the address in the masks");
  }

  // runs: random pieces of a layout against a page table
  for (int round = 0; round < 200; round++) {
    std::vector<uint64_t> table;  // physical 2 MB block of each virtual one
    uint64_t at = rng.next() % 1500;
    for (int i = 0; i < 300; i++) {
      if (rng.next() % 12 == 0) at = rng.next() % 1500;
      table.push_back(at++ % 2048);
    }
    std::vector<Run> runs;
    for (size_t i = 0; i < table.size(); i++) AddRun(runs, 0x4000000000ull + i * kBlock, kDramBase + table[i] * kBlock, kBlock);
    const uint64_t rank_size = 1024 * kBlock, lo = 0x4000000000ull + (rng.next() % 100) * kBlock + 4096, hi = 0x4000000000ull + (150 + rng.next() % 150) * kBlock - 4096;
    uint64_t want[2] = {}, got[2];
    bool have[2] = {};
    for (size_t i = 0; i < table.size(); i++) {
      const uint64_t a = std::max(lo, 0x4000000000ull + i * kBlock), b = std::min(hi, 0x4000000000ull + (i + 1) * kBlock);
      if (a >= b) continue;
      want[table[i] >= 1024] += b - a;
      have[table[i] >= 1024] |= b - a == kBlock;
    }
    RankBytes(runs, lo, hi, rank_size, got);
    Check(got[0] == want[0] && got[1] == want[1], "bytes by rank");
    for (unsigned r = 0; r < 2; r++) {
      const uint64_t b = PickBlock(runs, lo, hi, r, rank_size);
      Check((b != 0) == have[r], "a block is found where there is one");
      if (!b) continue;
      const size_t i = (b - 0x4000000000ull) / kBlock;
      Check(b % kBlock == 0 && b >= lo && b + kBlock <= hi && (table[i] >= 1024) == (r == 1), "the block picked lies in the range and the rank");
    }
  }
  // what is not in line with 2 MB is never picked as a block
  std::vector<Run> odd;
  AddRun(odd, 0x4000000000ull, kDramBase + 0x1000, 64 * kBlock);
  Check(PickBlock(odd, 0x4000000000ull, 0x4000000000ull + 64 * kBlock, 0, 0x80000000ull) == 0, "a crooked piece is no block");
}

static void Lists() {
  Rng rng;
  for (int round = 0; round < 50; round++) {
    uint32_t at[512];
    PickLines(at, 512, rng);
    std::set<uint32_t> sets;
    bool in = true;
    for (uint32_t x : at) sets.insert(x >> 6 & 2047), in &= x < kBlock && x % 64 == 0;
    Check(in && sets.size() == 512, "512 lines in as many sets");
  }
  // pairs: every kind is what it says, and the simulated memory gives the order of prices the probe looks for
  double price[kPairKinds];
  for (int kind = 0; kind < kPairKinds; kind++) {
    static uint32_t p[256][2];
    const uint64_t pa = kDramBase + 777 * kBlock;
    PickPairs(PairKind(kind), pa, p, 256, rng);
    std::set<uint32_t> lines;
    Dram d;
    double t = 0;
    for (auto& x : p) {
      lines.insert(x[0]), lines.insert(x[1]);
#if BREAK == 1
      x[1] = (x[0] + 64) % kBlock;
#endif
      const double a = d.Read(pa + x[0], t), b = d.Read(pa + x[1], t);
      t = std::max(a, b);
    }
    Check(lines.size() == 512, "no line twice");
    price[kind] = t / 256;
  }
  Check(price[kSameBank] > price[kSameRow] + 25 && price[kSameRow] > price[kOtherBank] + 25 && Near(price[kOtherBank], price[kOtherChannel], 8),
        "one bank, two rows is dearest; other banks and channels work at once");
}

static void Numbers() {
  Spread s;
  for (int i = 0; i < 1000; i++) s.add(i);
  Check(Near(s.mean(), 499.5, 0.01) && Near(s.at(0.5), 500, 6) && Near(s.at(0.9), 900, 6), "mean, half, nine tenths");
  Spread two;
  for (int i = 0; i < 100; i++) two.add(i < 60 ? 105 : 905);
  Check(Near(two.at(0.5), 105, 6) && Near(two.at(0.7), 905, 6), "two heaps");
  s.add(1e9), s.add(-5);
  Check(s.n == 1001 && s.at(1.0) <= 2560, "what does not fit");

  GpuClock c;
  Check(c.Set(5000, 1e9, 5000 + uint64_t(5e9 * 0.6144), 6e9) && Near(double(5000 + uint64_t(2e9 * 0.6144)) * c.scale - c.offset, 3e9, 5e3), "the GPU's count in its own steps");
  Check(c.Set(77, 1e9, 77 + uint64_t(5e9), 6e9) && c.scale == 1 && Near(c.offset, 77 - 1e9, 2), "the GPU's count in nanoseconds");
  Check(!c.Set(77, 1e9, 77 + uint64_t(4e9), 6e9) && c.scale == 0, "a clock that does not fit is refused");
  Check(!c.Set(77, 1e9, 90, 1e9 + 5), "two readings too close");
}

// A thread that works and sleeps; the kernel's count of it stands still while it works.
static void Threads() {
  Rng rng;
  double worst = 0, sum = 0;
  int asked = 0, unknown = 0;
  for (int round = 0; round < 200; round++) {
    std::vector<std::pair<double, double>> real;  // us
    double t = -double(rng.next() % 5000);
    while (t < 60000) {
      const double run = 200 + double(rng.next() % 6000), sleep = 200 + double(rng.next() % 6000);
      real.push_back({t, t + run}), t += run + sleep;
    }
    const auto Ran = [&](double now) {
      double all = 0;
      for (auto& r : real) if (r.second <= now) all += r.second - r.first;
#if BREAK == 2
      for (auto& r : real) if (r.first < now && r.second > now) all += now - r.first;  // (a kernel that counted along: then there would be no jumps to read)
#endif
      return uint64_t(all * 19.2);
    };
    Runs runs;
    runs.Start(Ran(0));
    std::vector<std::pair<double, double>> pieces;
    double now = 0;
    for (; now < 24000; now += 50 + double(rng.next() % 150)) {
      runs.Ask(now * 19.2, Ran(now));
      pieces.push_back({now + 1, now + 14}), now += 15;
    }
    for (int i = 0; i < 300 && !runs.Knows(pieces.back().second * 19.2); i++) now += 200, runs.Ask(now * 19.2, Ran(now));
    double got = 0, want = 0;
    for (auto& p : pieces) {
      if (!runs.Knows(p.second * 19.2)) { unknown++; continue; }
      asked++;
      got += runs.Share(p.first * 19.2, p.second * 19.2);
      for (auto& r : real) want += std::max(0.0, std::min(p.second, r.second) - std::max(p.first, r.first)) / 13;
    }
    worst = std::max(worst, std::fabs(got - want) / double(pieces.size()));
    sum += (got - want) / double(pieces.size());
  }
  std::printf("runs from jumps: the share of a slice is off by %.4f on the mean, %.3f at worst; %d pieces, %d not known\n", sum / 200, worst, asked, unknown);
  Check(worst < 0.06 && std::fabs(sum / 200) < 0.012 && unknown == 0, "when a thread ran");
}

// Frames of a GPU with four passes and a pause, each with its own price; main runs in the dear ones.
static void Passes() {
  Rng rng;
  static PassTable table;
  static Frame f;
  struct { double ms; uint16_t label; double ns; double main; } const kPass[] = {{2, 5, 600, 0.9}, {4, 6, 420, 0.3}, {3, 7, 500, 0.0}, {5, 6, 420, 0.3}, {2.7, kIdleLabel, 270, 0.1}};
  double t = 1e9;
  const double frame = 16.7e6;
  std::vector<Sample> late;
  std::vector<Frame> behind;  // the frames come two later than their samples
  uint64_t given = 0;
  for (uint64_t seq = 1; seq < 400; seq++) {
    const int half = seq / 40 & 1;
    f.seq = seq, f.half = uint8_t(half), f.marks = 0;
    double at = t;
    for (auto& p : kPass) {
      f.ns[f.marks] = at, f.label[f.marks++] = p.label;
      for (int i = 0; i < 6; i++) {
        const double when = at + p.ms * 1e6 * double(rng.next() % 1000) / 1000;
        Sample s{when - 6500, when + 6500, float(p.ns * (half ? 0.8 : 1) + double(rng.next() % 40) - 20), float(p.main), 0.2f, uint8_t(i & 1)};
        late.push_back(s);
      }
      at += p.ms * 1e6;
    }
    // (the last mark is where the pause begins: the pause itself lies between two frames)
    std::sort(late.begin(), late.end(), [](const Sample& a, const Sample& b) { return a.t0 < b.t0; });
#if BREAK == 3
    for (auto& s : late) s.t0 += 1.5e6, s.t1 += 1.5e6;  // the two clocks 1.5 ms apart
#endif
    if (seq % 50 == 17) { t += frame, late.clear(); continue; }  // a frame that never came
    for (auto& s : late) table.Add(s), given++;
    late.clear();
    behind.push_back(f);
    if (behind.size() > 2) table.Add(behind.front()), behind.erase(behind.begin());
    t += frame;
  }
  for (int half = 0; half < 2; half++) {
    for (auto& p : kPass) {
      const Pass& x = table.pass[half][p.label];
      Check(x.samples() > 100 && Near(x.ns(), p.ns * (half ? 0.8 : 1), 6), "a pass's price");
      Check(Near(x.main / x.samples(), p.main, 0.02), "a pass's share of main");
    }
    Check(Near(table.pass[half][6].time / 1e6 / double(table.frames[half]), 9, 0.01), "a pass's time");
    Check(Near(table.pass[half][kIdleLabel].time / 1e6 / double(table.frames[half]), 2.7 * 0.98, 0.06), "the time between frames");
  }
  Check(table.matched + table.lost <= given && table.matched + table.lost + 200 > given && table.lost < given / 20, "few samples without a frame");
  const PassTable::Overlap o = table.Of(0, false);
  // by hand: main runs 1.8 + 2.7 + 0.27 ms = 4.77 of 16.7; there a trip costs (1.8 x 600 + 2.7 x 420 + .27 x 270) / 4.77
  Check(Near(o.now, 479, 8) && Near(o.busy, 0.286, 0.01) && Near(o.even, (2 * 600 + 9 * 420 + 3 * 500 + 2.7 * 270) / 16.7, 8), "where main runs");
  Check(Near(o.best, (2.7 * 270 + 2.07 * 420) / 4.77, 12), "the cheapest places for main");
  Check(o.best <= o.even && o.even <= o.now, "best, even, now");
}

int main() {
  Places(), Lists(), Numbers(), Threads(), Passes();
  std::printf(failures ? "%d failures\n" : "all right\n", failures);
  return failures != 0;
}
