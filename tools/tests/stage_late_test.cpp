// Port 1310 (PES18-NX, 2026-12-27): app/src/renut_engine/gpu/stage_late.h: what is counted, and that nothing is lost or counted
// twice between the thread that notes and the one that takes.
//   clang++ -std=c++20 -I app/src/renut_engine/gpu tools/tests/stage_late_test.cpp -o t && ./t
#include <cstdio>
#include <thread>

#include "stage_late.h"

static int failed = 0;
#define CHECK(x) \
  do { if (!(x)) { ++failed; std::printf("FAILED line %d: %s\n", __LINE__, #x); } } while (0)

int main() {
  using banjo::renut_gpu::StageLate;
  {
    StageLate l;
    for (const int64_t took : {200, 199, 260, 2199, 2200, 16199, 16200, 100200, 780200, 0}) l.Note(200, took);
    const StageLate::Counts c = l.Take();
    CHECK(c.sleeps == 10 && c.over_2ms == 5 && c.over_16ms == 3 && c.over_100ms == 2 && c.worst_us == 780000);
    CHECK(c.late_us == 2000 + 15999 + 16000 + 100000 + 780000);
    const StageLate::Counts none = l.Take();
    CHECK(none.sleeps == 0 && none.over_2ms == 0 && none.late_us == 0 && none.worst_us == 0);
  }
  StageLate l;
  std::atomic<bool> stop{false};
  uint64_t sleeps = 0, late = 0, over = 0, worst = 0;
  std::thread writer([&] {
    for (int i = 0; i < 400000; ++i) l.Note(200, 200 + (i % 4 == 0 ? 3000 + i % 1000 : 0));
    stop = true;
  });
  const auto take = [&] {
    const StageLate::Counts c = l.Take();
    sleeps += c.sleeps, late += c.late_us, over += c.over_2ms;
    worst = c.worst_us > worst ? c.worst_us : worst;
  };
  while (!stop) take();
  writer.join();
  take();
  uint64_t want = 0;
  for (int i = 0; i < 400000; i += 4) want += uint64_t(3000 + i % 1000);
  CHECK(sleeps == 400000 && over == 100000 && late == want && worst == 3996);
  std::printf(failed ? "%d FAILED\n" : "all checks passed\n", failed);
  return failed != 0;
}
