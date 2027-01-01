// Port 2055: rex/graphics/readback_filter.h, the resolves that readback_resolve_filter lets the emulated GPU copy back.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/readback_filter_test.cpp -o rf && ./rf
#include "rex/graphics/readback_filter.h"

#include <cstdio>

using rex::graphics::ReadbackFilterAllows;

static int failures = 0;
static void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  failures += !ok;
}

int main() {
  Check(ReadbackFilterAllows("", "k_8", 64) && ReadbackFilterAllows(" , ", "k_8", 64) && ReadbackFilterAllows("", "", 0), "nothing listed: every resolve");
  const char* const shirts = "k_8_8_8_8:0x400000";
  Check(ReadbackFilterAllows(shirts, "k_8_8_8_8", 0x400000), "the listed format and length");
  Check(!ReadbackFilterAllows(shirts, "k_8_8_8_8", 0x3FFFFF) && !ReadbackFilterAllows(shirts, "k_8", 0x400000) && !ReadbackFilterAllows(shirts, "", 0x400000), "no other length, no other format");
  Check(ReadbackFilterAllows("k_8:64, k_16:*", "k_16", 7) && ReadbackFilterAllows("k_8:64,k_16", "k_16", 7) && ReadbackFilterAllows("k_8:64,k_16:", "k_16", 7), "any length: a star, or none given");
  Check(ReadbackFilterAllows(" * : 4096 ", "k_8", 4096) && !ReadbackFilterAllows("*:4096", "k_8", 4097), "any format of one length, with blanks");
  Check(!ReadbackFilterAllows("k_8:many", "k_8", 0) && !ReadbackFilterAllows("k_8:12x", "k_8", 12) && !ReadbackFilterAllows("k_8:99999999999", "k_8", 1), "a length that is no number matches none");
  std::printf("readback_filter_test: %s\n", failures ? "FAILED" : "all hold");
  return failures != 0;
}
