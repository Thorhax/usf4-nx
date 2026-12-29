// Port 1028: sdk/src/filesystem/opus_packet_table.h, an .opcm stream's packet table (nfsmw-nx).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/opus_packet_table_test.cpp -o opt && ./opt
#include "../../sdk/src/filesystem/opus_packet_table.h"

#include <cstdio>

using namespace rex::filesystem::opus_table;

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
  std::vector<uint64_t> out;
  const std::vector<uint8_t> sizes = {10, 0, 0, 1, 0xFF, 0xFF};  // 10, 256, 65535
  Check(Offsets(sizes, 1000, 1000 + 10 + 256 + 65535, &out) && out == (std::vector<uint64_t>{1000, 1010, 1266, 66801}),
        "each packet's place, and the end");
  Check(!Offsets(sizes, 1000, 1000 + 10 + 256 + 65534, &out) && out.empty(), "one byte past the file: refused");
  Check(!Offsets(sizes, 5000, 4000, &out) && out.empty(), "a start past the file: refused");
  Check(!Offsets(sizes, ~uint64_t(0) - 5, 4000, &out) && out.empty(), "an offset near 2^64 does not wrap past the test");
  Check(Offsets({}, 4000, 4000, &out) && out.size() == 1, "no packets: a table all the same (not read again)");
  Check(TablesAtOpen(true, 1) && TablesAtOpen(true, 16) && !TablesAtOpen(true, 17), "a few streams at the open, as before");
  Check(TablesAtOpen(false, 4096), "the key off: all of them");
  if (failures == 0) std::printf("opus_packet_table_test: ok\n");
  return failures ? 1 : 0;
}
