// Port 803: rex/thread_pulse_latch.h (tekken6-nx's thread_pulse_latch_names).
//  - off: a pulse with no waiter is not kept;
//  - on: it is kept, the next blocking wait takes it, a zero-timeout poll does not, and a wait takes each only once;
//  - the count is capped (a pulse in a loop with no waiter does not release the next hundred waits);
//  - the names list: blanks trimmed, empty names dropped, an empty event name never listed.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/pulse_latch_test.cpp -o plt && ./plt
#include "rex/thread_pulse_latch.h"

#include <cstdio>

using namespace rex::thread;

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
}  // namespace

int main() {
  PulseLatch off;
  Check(off.NotePulseWithoutWaiter() == 0 && off.pending == 0, "off: nothing kept");
  Check(off.TakeForWait(false) == 0, "off: a wait takes nothing");

  PulseLatch on;
  on.on = true;
  Check(on.NotePulseWithoutWaiter() == 1 && on.pending == 1, "on: the first pulse is kept");
  Check(on.TakeForWait(true) == 0 && on.pending == 1, "a zero-timeout poll does not take it");
  Check(on.TakeForWait(false) == 1 && on.pending == 0, "a blocking wait takes it");
  Check(on.TakeForWait(false) == 0, "and only once");
  for (int i = 0; i < 1000; ++i) on.NotePulseWithoutWaiter();
  Check(on.pending == kPulseLatchMax, "the count is capped");
  Check(on.total == 1001, "the total counts every pulse");

  const auto names = ParsePulseLatchNames(" RainCondvar ,, Other\t,");
  Check(names.size() == 2 && names[0] == "RainCondvar" && names[1] == "Other", "names parsed");
  Check(PulseLatchListed(names, "Other") && !PulseLatchListed(names, "Oth") && !PulseLatchListed(names, ""), "names matched exactly");
  Check(ParsePulseLatchNames("").empty() && ParsePulseLatchNames(" , ").empty(), "empty lists");
  if (failures == 0) std::printf("pulse_latch_test: ok\n");
  return failures ? 1 : 0;
}
