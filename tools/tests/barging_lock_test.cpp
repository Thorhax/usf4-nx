// Port 1170 (mf2_nx, MasaGratoR's kernel_critsec_barging, reworked): rex/system/barging_lock.h with real threads,
// Windows' WaitOnAddress standing in for svcWaitForAddress (as tools/test_address_event.cpp).
//  - Exclusion: N threads, holds of different lengths, TryEnter mixed in; a plain counter never loses a step.
//  - No starvation: one thread waits while others take and free the lock without a pause; it gets it every time, and
//    the wait stays within a bound that a hand-over at the next release explains.
//  - Every woken or timed-out thread leaves the words clean: at the end the lock is free and no ticket is open.
//  - The list: addresses, spaces, 0x, rubbish, more than 16, "*"; a section keeps one lock; a full table answers null.
//  - The convoy meter: silent below the bounds, tells once, forgets a window that ended, two sections in one place.
//  - Port 1913: a section's numbers by themselves (rex/thread/hand_over_numbers.h) say what the table says for one section.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/barging_lock_test.cpp -o blt -lsynchronization && ./blt
// (exit 0: all pass)
#include <windows.h>
#include <synchapi.h>

#include "rex/system/barging_lock.h"

#include <chrono>
#include <cstdio>
#include <random>
#include <set>
#include <string>
#include <thread>
#include <vector>

namespace {

int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

struct WinOs {
  static bool WaitIfEqual(std::atomic<uint32_t>* word, uint32_t value, int64_t ns) {
    uint32_t v = value;
    return WaitOnAddress(reinterpret_cast<volatile void*>(word), &v, sizeof(v), DWORD((ns + 999'999) / 1'000'000));
  }
  static void Wake(std::atomic<uint32_t>* word, int32_t count) {
    if (count == 1)
      WakeByAddressSingle(reinterpret_cast<void*>(word));
    else
      WakeByAddressAll(reinterpret_cast<void*>(word));
  }
  static int64_t NowNs() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch())
        .count();
  }
  static void Relax() { YieldProcessor(); }
};
using Lock = rex::system::BargingLock<WinOs>;
using Table = rex::system::BargingTable<WinOs>;
using rex::system::HandOverMeter;

void Burn(int n) {
  for (volatile int i = 0; i < n; i = i + 1) {
  }
}
void Enter(Lock& l) {
  if (!l.TryEnter()) l.EnterContended();
}

void Exclusion(int threads, int rounds, int hold) {
  Lock lock;
  uint64_t counter = 0;  // guarded
  int inside = 0;        // guarded
  std::atomic<int> broken{0};
  std::atomic<uint64_t> taken{0};
  std::vector<std::thread> ts;
  for (int t = 0; t < threads; ++t)
    ts.emplace_back([&, t] {
      for (int i = 0; i < rounds; ++i) {
        if ((i + t) % 7 == 0) {
          if (!lock.TryEnter()) continue;
        } else {
          Enter(lock);
        }
        if (inside++ != 0) ++broken;
        ++counter;
        Burn(hold + (i * 37 + t * 11) % (hold + 1));
        if (--inside != 0) ++broken;
        lock.Leave();
        ++taken;
        if (i % 13 == 0) Burn(hold * 3);
        if (i % 997 == 0) std::this_thread::sleep_for(std::chrono::microseconds(1500));  // others get old
      }
    });
  for (auto& t : ts) t.join();
  Check(broken == 0, "exclusion: two threads inside");
  Check(counter == taken, "exclusion: the counter lost a step");
  Check(!lock.Held(), "exclusion: the lock is free at the end");
  Check(lock.TryEnter(), "exclusion: a free lock is taken at once");
  lock.Leave();
  Check(!lock.Held(), "exclusion: and freed (no ticket left open)");
}

void NoStarvation() {
  Lock lock;
  std::atomic<bool> stop{false};
  std::vector<std::thread> hogs;
  for (int h = 0; h < 2; ++h)
    hogs.emplace_back([&] {
      while (!stop) {  // no pause between a release and the next acquire
        Enter(lock);
        Burn(20'000);
        lock.Leave();
      }
    });
  double worst = 0;
  std::vector<std::thread> waiters;
  std::atomic<int> served{0};
  std::atomic<int64_t> worst_ns{0};
  for (int w = 0; w < 3; ++w)
    waiters.emplace_back([&] {
      for (int i = 0; i < 60; ++i) {
        const int64_t t0 = WinOs::NowNs();
        Enter(lock);
        const int64_t dt = WinOs::NowNs() - t0;
        for (int64_t seen = worst_ns; dt > seen && !worst_ns.compare_exchange_weak(seen, dt);) {
        }
        lock.Leave();
        ++served;
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
      }
    });
  for (auto& w : waiters) w.join();
  stop = true;
  for (auto& h : hogs) h.join();
  worst = double(worst_ns.load()) / 1e6;
  std::printf("starvation: %d waits served against two threads that never pause, worst %.2f ms\n", served.load(), worst);
  Check(served == 180, "starvation: every wait served");
  Check(worst < 250.0, "starvation: within the bound (1 ms, the tickets before it, and this PC's scheduler)");
  Check(!lock.Held(), "starvation: the lock is free at the end");
}

void Lists() {
  {
    Table t;
    Check(t.Configure("") == 0 && !t.Any() && !t.Find(0x82001234), "list: empty names nothing");
  }
  {
    Table t;
    Check(t.Configure(" 891D95D4, 0x82005678 ,zz,,123456789,0") == 3, "list: three items not read");
    Check(t.Any() && t.Listed() == 2, "list: two sections");
    auto* a = t.Find(0x891D95D4);
    auto* b = t.Find(0x82005678);
    Check(a && b && a != b && t.Find(0x891D95D4) == a, "list: a section keeps its lock");
    Check(!t.Find(0x891D95D0) && !t.Find(0), "list: other addresses keep the kernel's hand-over");
  }
  {
    Table t;
    std::string many;
    for (int i = 0; i < 20; ++i) {
      char s[16];
      std::snprintf(s, sizeof(s), "%x,", 0x82000000 + i * 28);
      many += s;
    }
    Check(t.Configure(many) == 4 && t.Listed() == Table::kListed, "list: at most 16");
  }
  {
    Table t;
    Check(t.Configure("*") == 0 && t.All(), "list: * is every section");
    std::set<Table::Lock*> locks;
    uint32_t refused = 0;
    for (uint32_t i = 0; i < 6000; ++i) {
      const uint32_t va = 0x40000000u + i * 28;
      if (auto* l = t.Find(va))
        locks.insert(l);
      else
        ++refused;
    }
    Check(locks.size() + refused == 6000 && locks.size() <= Table::kAll && refused > 0, "all: one lock a section");
    bool same = true;
    uint32_t refused2 = 0;
    for (uint32_t i = 0; i < 6000; ++i) {
      auto* l = t.Find(0x40000000u + i * 28);
      refused2 += !l;
      same &= !l || locks.count(l) == 1;
    }
    Check(same && refused2 == refused, "all: a section never changes its kind of lock");
  }
  {
    Lock l;
    (void)l.TryEnter();
    l.Reset();
    Check(!l.Held() && l.TryEnter(), "reset: an initialised section is free");
    l.Leave();
    Check(!l.Held(), "reset: no ticket left open");
  }
}

void Meter() {
  constexpr int64_t ms = 1'000'000;
  HandOverMeter::Report r;
  {
    HandOverMeter m;
    int told = 0;
    int64_t now = 1'000 * ms;
    for (int i = 0; i < 2'000; ++i) {  // 0.05 ms lost each 5 ms: no convoy
      m.Handed(0x100, now);
      told += m.Taken(0x100, now + ms / 20, r);
      now += 5 * ms;
    }
    Check(told == 0, "meter: quick hand-overs are no convoy");
    for (int i = 0; i < 2'000; ++i) {  // 1.5 ms lost each 5 ms
      m.Handed(0x100, now);
      told += m.Taken(0x100, now + 3 * ms / 2, r);
      if (told == 1 && r.count >= 50 && i < 1'999) {
        Check(r.lost_ns >= HandOverMeter::kConvoyNs || i > 334, "meter: told once 0.5 s is lost");
      }
      now += 5 * ms;
    }
    Check(told == 1, "meter: a convoy is told once");
  }
  {
    HandOverMeter m;
    int told = 0;
    int64_t now = 1'000 * ms;
    for (int i = 0; i < 1'000; ++i) {  // 23 ms lost, but once in 1.5 s: 0.15 s of a window
      m.Handed(0x200, now);
      told += m.Taken(0x200, now + 23 * ms, r);
      now += 1'500 * ms;
    }
    Check(told == 0, "meter: a window that ended is forgotten");
    Check(!m.Taken(0x200, now, r), "meter: a take without a hand-over says nothing");
    m.Handed(0x200, now);
    Check(!m.Taken(0x204, now + 900 * ms, r), "meter: another section's take says nothing");
  }
}

// The meter as it was before port 1913, for one section.
struct Before {
  int64_t handed_at = 0, opened = 0, lost_ns = 0, worst_ns = 0;
  uint32_t count = 0;
  bool met = false, told = false;
  void Open(int64_t now) { opened = now, count = 0, lost_ns = worst_ns = 0; }
  void Handed(int64_t now) {
    if (!met) met = true, Open(now);
    handed_at = now;
  }
  bool Taken(int64_t now, HandOverMeter::Report& out) {
    const int64_t at = handed_at;
    if (!met || at == 0 || now < at) return false;
    handed_at = 0;
    if (now - opened > HandOverMeter::kWindowNs) Open(now);
    const int64_t lost = now - at;
    ++count, lost_ns += lost;
    if (lost > worst_ns) worst_ns = lost;
    if (count < HandOverMeter::kConvoyCount || lost_ns < HandOverMeter::kConvoyNs || told) return false;
    out = {count, lost_ns, worst_ns};
    return told = true;
  }
};
void Numbers() {
  std::mt19937_64 random(1913);
  int told = 0, windows = 0;
  bool same = true;
  for (int run = 0; run < 2'000; ++run) {
    HandOverMeter table;
    rex::thread::HandOverNumbers own;
    Before before;
    const int64_t gap = 1 + int64_t(random() % 400'000'000), lost = 1 + int64_t(random() % (random() % 3 ? 30'000'000 : 900'000'000));
    int64_t now = 1 + int64_t(random() % 1'000'000'000);
    const auto handed = [&] { table.Handed(0x300, now), own.Handed(now), before.Handed(now); };
    for (int i = 0; i < 400 && same; ++i) {
      const uint64_t kind = random() % 16;
      if (kind != 0) handed();  // (0: a take without a hand-over)
      if (kind == 1) now += gap, handed();  // (another one before anybody ran)
      const int64_t then = kind == 2 ? now - 5 : now + int64_t(random() % uint64_t(lost));  // (2: a clock behind)
      HandOverMeter::Report a, b, c;
      const bool x = table.Taken(0x300, then, a), y = own.Taken(then, b), z = before.Taken(then, c);
      const auto as = [&](const HandOverMeter::Report& r) { return r.count == c.count && r.lost_ns == c.lost_ns && r.worst_ns == c.worst_ns; };
      same = x == z && y == z && as(a) && as(b) && own.count.load() == before.count && own.lost_ns.load() == before.lost_ns &&
             own.worst_ns.load() == before.worst_ns;
      told += x;
      windows += i > 0 && before.count == 1;
      now = (then > now ? then : now) + int64_t(random() % uint64_t(gap));
    }
  }
  Check(same, "numbers: as the table had them for one section");
  Check(told > 100 && windows > 1'000, "numbers: convoys and new windows were among them");
}

}  // namespace

int main() {
  Exclusion(4, 20'000, 50);
  Exclusion(8, 10'000, 400);
  Exclusion(16, 4'000, 2'000);
  NoStarvation();
  Lists();
  Meter();
  Numbers();
  std::printf(failures ? "%d FAILED\n" : "all passed\n", failures);
  return failures != 0;
}
