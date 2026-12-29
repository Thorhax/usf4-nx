// Port 1072: dynamic resolution's spike watch (renut_engine/gpu/render/dynamic_spike_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/dynamic_spike_rule_test.cpp -o dynamic_spike_rule_test && ./dynamic_spike_rule_test
#include "renut_engine/gpu/render/dynamic_spike_rule.h"

#include <cstdio>

int main() {
  using renut::gpu::SpikeWatch;
  int bad = 0;
  const auto expect = [&](bool ok, const char *what) {
    if (!ok) {
      std::printf("FAIL: %s\n", what);
      ++bad;
    }
  };
  SpikeWatch w;
  expect(!w.Note(42.0, 60.0, 33.0, 0.0), "the first frame alone");
  expect(!w.Held(2.0, 0.0), "nothing held yet");
  expect(!w.Note(42.0, 30.0, 33.0, 0.1), "one hitch between two short frames");
  expect(!w.Note(42.0, 50.0, 33.0, 0.2), "the first of a pair");
  expect(w.Note(42.0, 45.0, 33.0, 0.3), "two in a row");
  expect(w.Held(2.0, 0.3) && w.Held(2.0, 2.2) && !w.Held(2.0, 2.31), "held for 2 s after it");
  expect(!w.Held(0.0, 0.3), "no hold");
  expect(w.Note(42.0, 43.0, 33.0, 1.0) && w.Held(2.0, 2.9), "a third long frame moves the hold on");
  expect(!w.Note(42.0, 43.0, 43.5, 1.1), "a frame the CPU side holds as long is no spike");
  w.Reset();
  expect(!w.seen && !w.Held(2.0, 1.2), "a reset forgets it");
  expect(!w.Note(42.0, 60.0, 33.0, 1.3), "and the frame before the reset does not count");
  // off: never a spike, nothing kept that a later switch-on would take
  SpikeWatch off;
  for (int i = 0; i < 10; ++i)
    expect(!off.Note(0.0, 500.0, 0.0, i * 0.1) && !off.Held(2.0, i * 0.1) && off.last_ms == 0.0, "off");
  expect(!off.Note(-1.0, 500.0, 0.0, 2.0), "a negative limit is off");
  std::printf(bad ? "dynamic_spike_rule_test: %d failed\n" : "dynamic_spike_rule_test: ALL OK\n", bad);
  return bad != 0;
}
