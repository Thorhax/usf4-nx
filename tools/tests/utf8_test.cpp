// tools/tests/utf8_test.py: sdk/src/core/utf8.cpp against plain forms of the same rules, on random texts of good and broken
// UTF-8. With -DOTHER="file" the functions of another copy of the file (in the namespace `other`) are compared as well.
#include <cstdint>
#include <cstdio>
#include <random>
#include <string>
#include <string_view>
#include <vector>

#include "../../sdk/src/core/utf8.cpp"
#ifdef OTHER
#include OTHER
#endif

namespace {

uint64_t g_done = 0, g_failed = 0;
void Same(bool same, const char* what) {
  ++g_done;
  if (!same && ++g_failed < 20) std::printf("  different: %s\n", what);
}

struct One { uint32_t cp; size_t bytes; };

// The rule, byte by byte: the shortest form only, no surrogates, at most 0x10FFFF; a byte that begins no such sequence stands
// alone as 0xDC00 | byte.
One Decode(std::string_view s) {
  const auto at = [&](size_t i) { return uint32_t(uint8_t(s[i])); };
  if (at(0) < 0x80) return {at(0), 1};
  for (size_t n = 2; n <= 4 && n <= s.size(); ++n) {
    const uint32_t lead = n == 2 ? 0xC0 : n == 3 ? 0xE0 : 0xF0, mask = n == 2 ? 0xE0 : n == 3 ? 0xF0 : 0xF8;
    if ((at(0) & mask) != lead) continue;
    uint32_t cp = at(0) & ~mask & 0xFF;
    bool good = true;
    for (size_t i = 1; i < n; ++i) good &= (at(i) & 0xC0) == 0x80, cp = cp << 6 | (at(i) & 0x3F);
    const uint32_t least = n == 2 ? 0x80 : n == 3 ? 0x800 : 0x10000;
    if (good && cp >= least && cp <= 0x10FFFF && !(cp >= 0xD800 && cp <= 0xDFFF)) return {cp, n};
  }
  return {0xDC00 | at(0), 1};
}

std::vector<One> All(std::string_view s) {
  std::vector<One> out;
  while (!s.empty()) out.push_back(Decode(s)), s.remove_prefix(out.back().bytes);
  return out;
}

std::string Text(std::mt19937_64& random, int kind) {
  static constexpr std::string_view kPieces[] = {"\\", "/", ".", "..", ":", "game", "D", "Media", "a.b", "\xC3\xA9", "\xC3\x89", "\xE2\x82\xAC",
                                                 "\xF0\x9F\x8E\xAE", "\xED\xA0\x80", "\xF4\x90\x80\x80", "\xC0\x80", "\xE0\x80\x80", "\xFF",
                                                 "\x80", "\xE2\x82", "\xF0\x9F\x8E", "Z", "z", " ", std::string_view("\0", 1)};
  std::string s;
  const size_t n = random() % 12;
  for (size_t i = 0; i < n; ++i) {
    if (kind == 0) s += kPieces[random() % 9];
    else if (kind == 1) s += kPieces[random() % std::size(kPieces)];
    else s += char(kind == 2 ? random() : 0x78 + random() % 0x88);
  }
  return s;
}

}  // namespace

int main() {
  using namespace rex::string;
  std::mt19937_64 random(1490);
  // Every code point: written, read, stepped over from both ends.
  for (uint32_t cp = 0; cp <= 0x110100; ++cp) {
    const std::string s = to_string(char32_t(cp));
    if (cp >= 0xDC80 && cp <= 0xDCFF) Same(s == std::string(1, char(cp)), "a kept byte");
    else if (cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF)) Same(s == "\xEF\xBF\xBD", "no code point");
    else {
      const One d = Decode(s);
      Same(d.cp == cp && d.bytes == s.size(), "a code point");
      Same(utf8_starts_with(s, char32_t(cp)), "the first code point");
      Same(utf8_ends_with("ab" + s, s) && !utf8_ends_with("a" + s, "b" + s), "the last code point");
    }
  }
  for (uint32_t round = 0; round < 400000; ++round) {
    const std::string a = Text(random, round % 4), b = random() % 3 ? Text(random, round % 4) : a;
    const std::vector<One> all = All(a);
    Same(utf8_count(a) == all.size(), "utf8_count");
    std::string lower;
    std::u16string wide;
    for (const One& c : all) {
      if (c.bytes == 1) lower += char(c.cp >= 'A' && c.cp <= 'Z' ? c.cp + 32 : c.cp);
      else lower += to_string(char32_t(c.cp));
      if (c.cp >= 0xDC80 && c.cp <= 0xDCFF) wide += u'\uFFFD';
      else if (c.cp > 0xFFFF) wide += char16_t(0xD7C0 + (c.cp >> 10)), wide += char16_t(0xDC00 + (c.cp & 0x3FF));
      else wide += char16_t(c.cp);
    }
    Same(utf8_lower_ascii(a) == lower, "utf8_lower_ascii");
    Same(to_utf16(a) == wide, "to_utf16");
    // From the end: the text cut at every sequence, the last name of a path.
    {
      std::string_view rest = a;
      std::string back;
      while (!rest.empty()) {
        size_t n = 1;
        for (size_t len = std::min<size_t>(4, rest.size()); len >= 2; --len)
          if (Decode(rest.substr(rest.size() - len)).bytes == len) { n = len; break; }
        auto [first, last] = make_citer(rest);
        --last;
        if (size_t(last.base() - first.base()) != rest.size() - n) { back = "x"; break; }
        rest.remove_suffix(n);
      }
      Same(back.empty(), "a step back");
    }
#ifdef OTHER
    namespace o = other::string;
    std::u16string w(random() % 9, u'\0');
    for (char16_t& c : w) c = char16_t(random() % 3 ? random() % 0x3000 : 0xD700 + random() % 0xA00);
    Same(to_utf8(w) == o::to_utf8(w), "to_utf8");
#define PORT1490_BOTH(call) Same(call == o::call, #call)
    PORT1490_BOTH(to_utf16(a)); PORT1490_BOTH(utf8_count(a)); PORT1490_BOTH(utf8_lower_ascii(a)); PORT1490_BOTH(utf8_upper_ascii(a));
    PORT1490_BOTH(utf8_hash_fnv1a(a)); PORT1490_BOTH(utf8_hash_fnv1a_case(a)); PORT1490_BOTH(utf8_split(a, b, round & 1));
    PORT1490_BOTH(utf8_equal_z(a, b)); PORT1490_BOTH(utf8_equal_case(a, b)); PORT1490_BOTH(utf8_equal_case_z(a, b));
    PORT1490_BOTH(utf8_find_any_of(a, b)); PORT1490_BOTH(utf8_find_any_of_case(a, b)); PORT1490_BOTH(utf8_find_first_of(a, b));
    PORT1490_BOTH(utf8_find_first_of_case(a, b)); PORT1490_BOTH(utf8_starts_with(a, U'\\')); PORT1490_BOTH(utf8_starts_with(a, b));
    PORT1490_BOTH(utf8_starts_with_case(a, b)); PORT1490_BOTH(utf8_ends_with(a, b)); PORT1490_BOTH(utf8_ends_with_case(a, b));
    PORT1490_BOTH(utf8_split_path(a)); PORT1490_BOTH(utf8_join_paths(a, b, U'\\')); PORT1490_BOTH(utf8_fix_path_separators(a, U'/'));
    PORT1490_BOTH(utf8_find_name_from_path(a, U'\\')); PORT1490_BOTH(utf8_find_base_name_from_path(a, U'\\'));
    PORT1490_BOTH(utf8_find_base_path(a, U'\\')); PORT1490_BOTH(utf8_canonicalize_path(a, U'\\'));
#endif
  }
  std::printf("utf8_test: %llu checks, %llu different: %s\n", (unsigned long long)g_done, (unsigned long long)g_failed, g_failed ? "FAILED" : "ok");
  return g_failed != 0;
}
