// Port 1185 (mf2_nx, MasaGratoR): rex/system/wait_trace.h and rex/system/critsec_sites.h, the two diagnostics' containers.
//
// clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/wait_trace_test.cpp
#include <rex/system/critsec_sites.h>
#include <rex/system/wait_trace.h>

#include <cstdio>
#include <mutex>
#include <random>
#include <thread>

using namespace rex::system;
using namespace rex::system::waitreg;

namespace {
int bad = 0;
void expect(bool ok, const char* what) {
  if (!ok && ++bad < 10) std::printf("FAIL: %s\n", what);
}
}  // namespace

int main() {
  {  // threads that add while the window opens and closes: whole events only, each once, in order, at most kMax
    static WaitTraceRing ring;
    std::atomic<bool> stop{false};
    std::atomic<uint64_t> clock{1};
    std::vector<std::thread> threads;
    for (uint32_t t = 0; t < 4; ++t)
      threads.emplace_back([&, t] {
        for (uint32_t n = 1; !stop.load(); ++n) {
          WaitTraceEvent e;
          e.start_ns = clock.fetch_add(1);
          e.end_ns = e.start_ns + n;
          e.cpu_ns = n;
          e.thread = t;
          e.handle = n;
          e.what = "wait";
          ring.Add(e);
        }
      });
    expect(ring.Take().empty(), "nothing before it is opened");
    ring.Open(clock.load());
    while (ring.added() < 9000) std::this_thread::yield();
    const auto early = ring.Take();
    expect(early.size() > 1000 && early.size() <= WaitTraceRing::kMax, "read while it is written");
    while (ring.added() < WaitTraceRing::kMax + 5000) std::this_thread::yield();
    ring.Close();
    stop = true;
    for (auto& t : threads) t.join();
    const uint32_t added = ring.added();
    ring.Add({1, 2, 3});
    expect(ring.added() == added, "nothing once it is closed");
    const auto events = ring.Take();
    expect(events.size() == WaitTraceRing::kMax, "full");
    uint32_t last[4] = {};
    for (size_t i = 0; i < events.size(); ++i) {
      const auto& e = events[i];
      expect(e.what && e.thread < 4 && e.end_ns == e.start_ns + e.handle && e.cpu_ns == e.handle, "a whole event");
      expect(!i || events[i - 1].start_ns < e.start_ns, "by their start, each once");
      expect(e.handle > last[e.thread], "a thread's in its order");
      last[e.thread] = e.handle;
    }
  }
  {  // sites against a plain model: random holds of a few threads and sites
    SectionSites sites;
    std::mt19937 rng(5);
    uint64_t now = 1000, taken = 0, held = 0, waited = 0, waits = 0, cpu = 0, reports = 0;
    uint64_t r_taken = 0, r_held = 0, r_waited = 0, r_waits = 0, r_cpu = 0;
    std::vector<SectionSite> report;
    const auto add = [&] {
      ++reports;
      for (size_t i = 0; i < report.size(); ++i) {
        const auto& s = report[i];
        r_taken += s.taken, r_held += s.held_ns, r_waited += s.wait_ns, r_waits += s.waits, r_cpu += s.held_cpu_ns;
        expect(s.held_max_ns <= s.held_ns && s.wait_max_ns <= s.wait_ns && s.held_cpu_ns <= s.held_ns, "a site's worst");
        expect(!i || report[i - 1].held_ns + report[i - 1].wait_ns >= s.held_ns + s.wait_ns, "the worst first");
        for (size_t j = 0; j < i; ++j) expect(report[j].thread != s.thread || report[j].lr != s.lr, "a site once");
      }
      report.clear();
    };
    for (int i = 0; i < 200000; ++i) {
      const uint64_t wait = rng() % 3 ? 0 : 1 + rng() % 400000, hold = rng() % 200000, ran = hold ? rng() % hold : 0;
      now += wait;
      sites.Entered(1 + rng() % 4, 0x82000000 + rng() % 6 * 4, wait, now, 5000);
      now += hold;
      ++taken, held += hold, waited += wait, waits += wait != 0, cpu += ran;
      if (sites.Left(now, 5000 + ran, report)) add();
      now += rng() % 1000;
    }
    now += SectionSites::kPeriodNs;
    expect(sites.Left(now, 0, report), "a leave without an enter ends a period too");
    add();
    expect(reports > 2 && r_taken == taken && r_held == held && r_waited == waited && r_waits == waits && r_cpu == cpu,
           "the reports hold every enter once");
    for (uint32_t i = 0; i < 300; ++i) {  // more sites than kept
      sites.Entered(1, i, 0, now, 0);
      sites.Left(now + 1, 0, report);
    }
    expect(sites.Left(now + SectionSites::kPeriodNs, 0, report) && report.size() == 256, "at most 256 sites");
  }
  std::printf("wait_trace_test: %s\n", bad ? "FAILED" : "OK");
  return bad ? 1 : 0;
}
