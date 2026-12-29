// Port 1313 (PES18-NX, 2026-12-27): sdk/src/core/name_prefixes.h.
//   clang++ -std=c++20 -I sdk/src/core tools/tests/name_prefixes_test.cpp -o t && ./t
#include <cstdio>

#include "name_prefixes.h"

static int failed = 0;
#define CHECK(x) \
  do { if (!(x)) { ++failed; std::printf("FAILED line %d: %s\n", __LINE__, #x); } } while (0)

static std::vector<std::string> Parse(const char* list) {
  std::vector<std::string> out;
  rex::thread::ParsePrefixes(list, out);
  return out;
}

int main() {
  using V = std::vector<std::string>;
  CHECK(Parse("") == V{} && Parse(" , ,,") == V{});
  CHECK((Parse("Game Master,JQ Worker 0") == V{"Game Master", "JQ Worker 0"}));
  CHECK((Parse("  @83B10C28 , Main XThread ,") == V{"@83B10C28", "Main XThread"}));
  using rex::thread::NameMatches;
  CHECK(NameMatches("Game Master 1", "Game Master") && !NameMatches("The Game Master", "Game Master"));
  CHECK(NameMatches("XThread0A01@83B10C28", "@83B10C28") && !NameMatches("XThread0A01@83B10C2C", "@83B10C28"));
  CHECK(!NameMatches("a", "ab") && !NameMatches(nullptr, "a") && !NameMatches("a", ""));
  std::printf(failed ? "%d FAILED\n" : "all checks passed\n", failed);
  return failed != 0;
}
