// Port 1479: sdk/src/filesystem/name_match.h against the SDK's utf8_equal_case and utf8_starts_with_case, on names with every kind of byte.
//   clang++ -std=c++23 -O2 -DSPDLOG_HEADER_ONLY -I sdk/include -I sdk/thirdparty/fmt/include -I sdk/thirdparty/spdlog/include tools/tests/name_match_test.cpp
#include "../../sdk/src/filesystem/name_match.h"

#include <cstdio>
#include <random>
#include <string>

#include "../../sdk/src/core/utf8.cpp"

namespace rex {  // (the log is not part of this test)
spdlog::logger* GetLoggerRaw(LogCategoryId) { return nullptr; }
LogCategoryId RegisterLogCategory(const char*) { return LogCategoryId(0); }
}  // namespace rex

int main() {
  std::mt19937 rng(1479);
  // Few different bytes, so that names are often equal: letters in both cases, their neighbours, UTF-8 leads and continuations.
  const std::string bytes("aAzZ@`[{\\:.09\x41\x61\xC3\xA9\x89\xE2\x82\xAC\xF0\x9F\x98\x80\xED\xA0\xFF\xC0\x20\x00", 32);
  unsigned long asked = 0, wrong = 0, equal = 0, starts = 0;
  const auto name = [&](size_t most) {
    std::string s(rng() % (most + 1), ' ');
    for (char& c : s) c = bytes[rng() % bytes.size()];
    return s;
  };
  for (int i = 0; i < 1500000; ++i) {
    std::string a = name(9), b = rng() % 3 ? a : name(9);
    if (rng() % 2 && !b.empty()) b[rng() % b.size()] ^= 0x20;
    if (rng() % 8 == 0 && !b.empty()) b[rng() % b.size()] = bytes[rng() % bytes.size()];
    const bool same = rex::string::utf8_equal_case(a, b);
    wrong += rex::filesystem::SameName(a, b) != same;
    equal += same;
    a += name(4);
    ++asked;
    if (b.empty() || uint8_t(b.back()) >= 0x80) continue;
    const bool begins = rex::string::utf8_starts_with_case(a, b);
    wrong += rex::filesystem::StartsWithName(a, b) != begins;
    starts += begins;
    ++asked;
  }
  std::printf("name_match_test: %lu asked, %lu equal, %lu begin with it, %lu wrong\n", asked, equal, starts, wrong);
  return wrong != 0 || equal < 100000 || starts < 100000;
}
