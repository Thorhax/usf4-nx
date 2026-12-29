// Port 1019: rex/system/xam/profile_setting_rule.h, a profile setting cut to what its id reserves (sims3-nx, nfsmw-nx).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/profile_setting_rule_test.cpp -o psr && ./psr
#include "rex/system/xam/profile_setting_rule.h"

#include <cstdio>

using namespace rex::system::xam;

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
  constexpr uint32_t kTitle1 = 0x63E83FFF, kMotto = 0x402C0011, kVibration = 0x10040003;
  Check(ProfileSettingReserved(kTitle1) == 1000 && ProfileSettingType(kTitle1) == kProfileTypeBinary, "title setting 1: 1,000 bytes");
  Check(ProfileSettingReserved(kMotto) == 44, "the motto: 22 characters");
  Check(ProfileSettingReserved(kVibration) == 0, "a number reserves nothing outside its record");
  Check(CutToReserved(kTitle1, 1024) == 1000, "The Sims 3's 1,024 bytes");
  Check(CutToReserved(kTitle1, 1000) == 1000 && CutToReserved(kTitle1, 12) == 12 && CutToReserved(kTitle1, 0) == 0,
        "what fits stays as it is");
  Check(CutToReserved(kVibration, 500) == 500 && CutToReserved(0x60003FFF, 500) == 500, "an id without a size empties nothing");
  Check(CutForRead(kTitle1, 1024, 5000) == 1000 && CutForRead(kTitle1, 1000, 1000) == 1000, "a larger buffer takes no more");
  Check(CutForRead(kVibration, 500, 40) == 40 && CutForRead(kVibration, 500, 0) == 0, "never past the reader's buffer");
  // Three title settings in a buffer of the size asked for: each has exactly its own bytes left.
  const size_t header = 8 + 3 * 40, buffer = header + 3000;
  size_t offset = header, after = 3000;
  for (int i = 0; i < 3; ++i) {
    after -= ProfileSettingReserved(kTitle1 - i);
    const size_t kept = CutForRead(kTitle1 - i, 1024, buffer - offset - after);
    Check(kept == 1000, "three over-long settings read at once");
    offset += kept;
  }
  Check(offset == buffer, "the buffer is full, not overrun");
  Check(CutString(30, 44) == 21 && CutString(5, 44) == 5 && CutString(5, 2) == 0 && CutString(5, 1) == 0 && CutString(5, 0) == 0,
        "a string keeps its closing zero");
  Check(ProfileFileSizeOk(0) && ProfileFileSizeOk(1000) && ProfileFileSizeOk(65536), "sizes a setting can have");
  Check(!ProfileFileSizeOk(-1) && !ProfileFileSizeOk(65537), "a failed ftell and a file that is no setting");
  if (failures == 0) std::printf("profile_setting_rule_test: ok\n");
  return failures ? 1 : 0;
}
