// Port 821: render/composite_rule.h, banjo_renut_composite_min_width (tekken6-nx).
//  - 0 (the default) or less: any target counts, as before;
//  - a minimum: only a target at least that wide counts; an unknown width (0) never passes a set minimum.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/composite_width_test.cpp -o cwt && ./cwt
#include "renut_engine/gpu/render/composite_rule.h"

#include <cstdio>

using banjo::renut_gpu::CompositeWidthOk;

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  check(CompositeWidthOk(0, 0) && CompositeWidthOk(1024, 0) && CompositeWidthOk(1280, -5), "no minimum: any target counts");
  check(!CompositeWidthOk(1024, 1280) && CompositeWidthOk(1280, 1280) && CompositeWidthOk(1920, 1280), "minimum 1280");
  check(!CompositeWidthOk(0, 1280), "an unknown width never passes a set minimum");
  if (failures == 0) std::printf("composite_width_test: ok\n");
  return failures ? 1 : 0;
}
