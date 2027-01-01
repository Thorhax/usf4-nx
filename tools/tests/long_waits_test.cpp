// Port 1315 (PES18-NX, 2026-12-27): sdk/include/rex/system/long_waits.h: which waits a late frame gets, the names, the ring's end, and
// threads that add while another asks.
//   clang++ -std=c++20 -I sdk/include tools/tests/long_waits_test.cpp -o t && ./t
#include <atomic>
#include <cstdio>
#include <memory>
#include <thread>
#include <vector>

#include <rex/system/long_waits.h>

using namespace rex::system::waitreg;
static int failed = 0;
#define CHECK(x) \
  do { if (!(x)) { ++failed; std::printf("FAILED line %d: %s\n", __LINE__, #x); } } while (0)

constexpr uint64_t kMs = 1'000'000;
static LongWait Wait(const char* name, uint32_t thread, uint64_t start_ms, uint64_t end_ms, const char* what = "wait") {
  LongWait w;
  w.start_ns = start_ms * kMs, w.end_ns = end_ms * kMs, w.thread = thread, w.what = what;
  std::snprintf(w.name, sizeof(w.name), "%s", name);
  return w;
}

int main() {
  auto l = std::make_unique<LongWaits>();
  CHECK(l->Describe(0, 100 * kMs).empty());
  l->Add(Wait("early", 1, 10, 99));       // ended before the frame
  l->Add(Wait("across", 2, 10, 125));     // 25 of the frame's 60 ms
  l->Add(Wait("short", 3, 130, 145));     // 15 of 60
  LongWait w = Wait("main", 4, 118, 157);
  w.handle = 0xF8000010, w.setter = 2, w.set_lr = 0x82001234;
  w.guest[0] = 0x82005678, w.guest[1] = 0x82009ABC;
  l->Add(w);
  l->Add(Wait("", 5, 140, 160, "file read"));  // no name, ended with the frame
  l->Add(Wait("later", 6, 120, 161));
  const std::string s = l->Describe(100 * kMs, 160 * kMs);
  CHECK(s == " | across (t2): 115 ms to 35 ms before the end, wait"
             " | main (t4): 39 ms to 3 ms before the end, wait hF8000010 set by t2 (across) lr 82001234, from 82005678 <- 82009ABC <- "
             "00000000"
             " | ? (t5): 20 ms to 0 ms before the end, file read");
  if (failed) std::printf("%s\n", s.c_str());
  CHECK(l->Describe(160 * kMs, 160 * kMs).empty() && l->Describe(160 * kMs, 100 * kMs).empty());
  l->Add(Wait("backwards", 7, 150, 140));  // a clock that went back: no huge length counted as covering
  CHECK(l->Describe(100 * kMs, 160 * kMs) == s);

  // The ring keeps the last kMax.
  auto r = std::make_unique<LongWaits>();
  for (uint32_t i = 0; i < 1000; ++i) r->Add(Wait("w", i % 200 + 1, i * 10, i * 10 + 10));
  size_t n = 0;
  for (uint32_t i = 0; i < 1000; ++i) n += !r->Describe(uint64_t(i) * 10 * kMs, uint64_t(i + 1) * 10 * kMs).empty();
  CHECK(n == LongWaits::kMax);

  auto t = std::make_unique<LongWaits>();
  std::atomic<bool> stop{false};
  std::vector<std::thread> threads;
  for (uint32_t k = 1; k <= 4; ++k)
    threads.emplace_back([&, k] {
      for (uint64_t i = 1; !stop; ++i) t->Add(Wait("thread", k, i, i + 40));
    });
  for (int i = 0; i < 20000; ++i) (void)t->Describe(uint64_t(i) * kMs, uint64_t(i + 50) * kMs);
  stop = true;
  for (std::thread& th : threads) th.join();
  std::printf(failed ? "%d FAILED\n" : "all checks passed\n", failed);
  return failed != 0;
}
