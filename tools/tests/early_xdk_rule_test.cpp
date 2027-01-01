// Port 1107: an early XDK's numbers (gpu/d3d/early_xdk_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/early_xdk_rule_test.cpp && ./a.exe
#include <cstdio>
#include <initializer_list>

#include "renut_engine/gpu/d3d/early_xdk_rule.h"

using namespace renut::gpu::d3d::early;

static int failed = 0;
#define CHECK(x) \
  do { if (!(x)) { std::printf("FAILED line %d: %s\n", __LINE__, #x); ++failed; } } while (0)

int main() {
  // The base's constants: every value as it came.
  for (uint32_t v = 0; v < 4096; ++v)
    CHECK(IndexFormat(v, false) == v && TextureTypeIn(v, false) == v && TextureTypeOut(v, false) == v);

  // Common's bits 29-31 of an index buffer: 0x20000000 a 16-bit one swapped 8in16, 0xC0000000 a 32-bit one swapped 8in32.
  CHECK((IndexFormat(0, true) << 29) == 0x20000000u);
  CHECK((IndexFormat(1, true) << 29) == 0xC0000000u);
  CHECK((IndexFormat(1, false) << 29) == 0x20000000u);
  CHECK((IndexFormat(6, false) << 29) == 0xC0000000u);
  CHECK(IndexFormat(6, true) == 6);  // a header built in the later form stays

  CHECK(TextureTypeIn(3, true) == 3 && TextureTypeIn(4, true) == 0x11 && TextureTypeIn(5, true) == 0x12 &&
        TextureTypeIn(8, true) == 0x13);
  for (uint32_t type : {3u, 4u, 5u, 8u})
    CHECK(TextureTypeOut(TextureTypeIn(type, true), true) == type);

  CHECK(ConstantTagWordsOk(0, 1) && ConstantTagWordsOk(2, 3) && ConstantTagWordsOk(3, 2));
  CHECK(!ConstantTagWordsOk(1, 0) && !ConstantTagWordsOk(0, 3) && !ConstantTagWordsOk(2, 2) && !ConstantTagWordsOk(2, 5) &&
        !ConstantTagWordsOk(2, 1));

  if (!failed)
    std::printf("early_xdk_rule_test: all passed\n");
  return failed != 0;
}
