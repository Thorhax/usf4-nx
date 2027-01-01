// Port 2048: sdk/src/core/log_runs.h, which numbered logs log_keep_runs may delete: this program's own, by their run, and no other file.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/log_runs_test.cpp -o lr && ./lr
#include "../../sdk/src/core/log_runs.h"

#include <cstdio>

using namespace rex::log_runs;

static int failures = 0;
static void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  failures += !ok;
}

int main() {
  Check(RunOf("renut_001.log", "renut") == 1 && RunOf("renut_1234.log", "renut") == 1234, "a run's log");
  Check(RunOf("renut_012.1.log", "renut") == 12 && RunOf("renut_012.19.log", "renut") == 12, "a part the rotation made of it");
  bool none = true;
  for (const char* name : {"renut.log", "renut_.log", "renut_12", "renut_12.log.gz", "renut_12.txt", "renut_12a.log", "renut_12.a.log", "renut_12..log", "renut_12.-1.log", "renut_-5.log", "renut_0.log",
                           "renut_crash.log", "renut_99999999999.log", "renut2_012.log", "other_012.log", "xrenut_012.log", "renut", "", "renut_", "renut_12.1.2.log"})
    if (RunOf(name, "renut")) none = false, std::printf("     taken: %s\n", name);
  Check(none, "nothing else");
  Check(!Old(1, 500, 0) && !Old(0, 500, 5), "0 runs kept means all are; a file without a run is never old");
  int left = 0;
  for (int run = 1; run <= 30; ++run) left += !Old(run, 31, 10);
  Check(left == 9 && !Old(22, 31, 10) && Old(21, 31, 10), "ten kept with the one that begins");
  Check(!Old(30, 31, 1000) && Old(30, 31, 1), "more than there are; only the one that begins");
  std::printf("log_runs_test: %s\n", failures ? "FAILED" : "all hold");
  return failures != 0;
}
