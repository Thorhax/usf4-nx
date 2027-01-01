// Port 810: rex/audio/xma/frame_guard.h (mua-nx's xma_frame_guard).
//  - an ordinary frame fits; one starting inside the 32-bit packet header, shorter than its 15-bit header, or running
//    past the two data halves does not;
//  - the unsigned wrap the guard stops: a read offset of 20 (inside the header) would make start_bits negative.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/xma_frame_guard_test.cpp -o xfg && ./xfg
#include "rex/audio/xma/frame_guard.h"

#include <cstdio>

using rex::audio::xma::FrameFitsCopy;

int main() {
  constexpr uint64_t kHeader = 32, kFrameHeader = 15, kBuffer = 2016ull * 2 * 8, kOut = 2 * 2016 + 64 + 1;
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  check(FrameFitsCopy(32, 800, kHeader, kFrameHeader, kBuffer, kOut), "a frame at the data start fits");
  check(FrameFitsCopy(32 + 8 * 100 + 5, 1200, kHeader, kFrameHeader, kBuffer, kOut), "an ordinary mid-packet frame fits");
  check(!FrameFitsCopy(20, 800, kHeader, kFrameHeader, kBuffer, kOut), "inside the packet header: refused");
  check(!FrameFitsCopy(100, 14, kHeader, kFrameHeader, kBuffer, kOut), "shorter than its header: refused");
  check(!FrameFitsCopy(100, 0, kHeader, kFrameHeader, kBuffer, kOut), "a zero-size frame: refused");
  check(!FrameFitsCopy(32 + 2016 * 8 * 2 - 100, 1000, kHeader, kFrameHeader, kBuffer, kOut), "past the two halves: refused");
  check(FrameFitsCopy(32, kBuffer, kHeader, kFrameHeader, kBuffer, kBuffer / 8 + 8), "exactly the two halves fits");
  check(!FrameFitsCopy(32, kBuffer, kHeader, kFrameHeader, kBuffer, 100), "a frame buffer too small for it: refused");
  if (failures == 0) std::printf("xma_frame_guard_test: ok\n");
  return failures ? 1 : 0;
}
