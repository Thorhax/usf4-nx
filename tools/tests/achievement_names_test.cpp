// Port 553: rex/system/achievement_names_rule.h, the text of achievements/names.toml (PortZone's format).
//  - the exact file for a small case: title_id as eight hex digits, one [[achievements]] table each, the game's
//    languages only, in the order english, german, french, spanish, italian;
//  - TOML basic strings: " and \ escaped, control characters escaped, UTF-8 kept, invalid UTF-8 (a stray continuation
//    byte, a truncated sequence, an overlong form, a surrogate) replaced by U+FFFD.
// With a path argument it also writes a file of the hard cases, for a parser to read:
//   python -c "import tomllib,sys; d=tomllib.load(open(sys.argv[1],'rb')); print(len(d['achievements']))" hard.toml
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/achievement_names_test.cpp -o ant && ./ant hard.toml
#include "rex/system/achievement_names_rule.h"

#include <cstdio>
#include <string>

using rex::system::AchievementNameEntry;
using rex::system::AchievementNamesToml;
using rex::system::TomlBasicString;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

const std::string kHeader =
    "# The game's achievements from default.xex (its XDBF), written by the rexglue runtime at each start beside the\n"
    "# unlock file <TitleID>.toml, for launchers and stores (PortZone's names.toml). Not read by the game.\n\n";

}  // namespace

int main(int argc, char **argv) {
  // Escaping.
  Check(TomlBasicString("plain") == "\"plain\"", "plain text quoted");
  Check(TomlBasicString("say \"hi\" \\o/") == "\"say \\\"hi\\\" \\\\o/\"", "quote and backslash escaped");
  Check(TomlBasicString("a\nb\tc\rd") == "\"a\\nb\\tc\\rd\"", "newline, tab, carriage return escaped");
  Check(TomlBasicString(std::string("x\x01y\x7Fz", 5)) == "\"x\\u0001y\\u007Fz\"", "other control characters as \\u");
  Check(TomlBasicString(std::string("\0", 1)) == "\"\\u0000\"", "a NUL as \\u0000");
  Check(TomlBasicString("Fran\xC3\xA7" "ais \xE2\x84\xA2 \xF0\x9F\x8F\x81") == "\"Fran\xC3\xA7" "ais \xE2\x84\xA2 \xF0\x9F\x8F\x81\"",
        "valid UTF-8 (2, 3 and 4 bytes) kept");
  const std::string bad = TomlBasicString("a\x80" "b\xC3" "\xE0\x80\x80" "\xED\xA0\x80" "\xF5\x80\x80\x80");
  Check(bad.find('\x80') == std::string::npos || bad.find("\xEF\xBF\xBD") != std::string::npos,
        "invalid UTF-8 replaced");
  Check(TomlBasicString("a\x80" "b") == "\"a\xEF\xBF\xBD" "b\"", "a stray continuation byte: U+FFFD");
  Check(TomlBasicString("x\xC3") == "\"x\xEF\xBF\xBD\"", "a truncated sequence at the end: U+FFFD");
  Check(TomlBasicString("\xC0\xAF") == "\"\xEF\xBF\xBD\xEF\xBF\xBD\"", "an overlong form: U+FFFD for each byte");
  Check(TomlBasicString("\xED\xA0\x80") == "\"\xEF\xBF\xBD\xEF\xBF\xBD\xEF\xBF\xBD\"", "a surrogate: U+FFFD");

  // The file: two achievements, English and French only (the others absent).
  std::vector<AchievementNameEntry> entries(2);
  entries[0].id = 1;
  entries[0].gamerscore = 10;
  entries[0].flags = 0x40001;
  entries[0].text[0] = {true, "First", "Do it", "Locked"};
  entries[0].text[2] = {true, "Premier", "Fais-le", "Verrouill\xC3\xA9"};
  entries[1].id = 65535;
  entries[1].gamerscore = 100;
  entries[1].text[0] = {true, "Quote \"q\"", "", "?"};
  entries[1].text[2] = {true, "", "", ""};
  const std::string want = kHeader +
                           "title_id = \"4E4D07DC\"\n"
                           "\n[[achievements]]\nid = 1\ngamerscore = 10\nflags = 262145\n"
                           "label_english = \"First\"\ndescription_english = \"Do it\"\nlocked_english = \"Locked\"\n"
                           "label_french = \"Premier\"\ndescription_french = \"Fais-le\"\n"
                           "locked_french = \"Verrouill\xC3\xA9\"\n"
                           "\n[[achievements]]\nid = 65535\ngamerscore = 100\nflags = 0\n"
                           "label_english = \"Quote \\\"q\\\"\"\ndescription_english = \"\"\nlocked_english = \"?\"\n"
                           "label_french = \"\"\ndescription_french = \"\"\nlocked_french = \"\"\n";
  const std::string got = AchievementNamesToml(0x4E4D07DCu, entries);
  Check(got == want, "the file for two achievements in English and French");
  if (got != want)
    std::printf("got:\n%s\n", got.c_str());
  Check(AchievementNamesToml(0x0000ABCDu, {}) == kHeader + "title_id = \"0000ABCD\"\n", "no achievements: the title only");
  Check(AchievementNamesToml(0xFFFFFFFFu, {}).find("title_id = \"FFFFFFFF\"") != std::string::npos, "the full range");

  if (argc > 1) {  // the hard cases, for a parser
    std::vector<AchievementNameEntry> hard(3);
    for (size_t i = 0; i < hard.size(); ++i) {
      hard[i].id = uint16_t(i + 1);
      for (auto &t : hard[i].text)
        t.present = true;
    }
    hard[0].text[0] = {true, "a\"b\\c\nd\te", std::string("\x01\x02\x7F\0", 4), "\xC3\xA9\xE2\x84\xA2\xF0\x9F\x8F\x81"};
    hard[1].text[1] = {true, "bad \x80\xC3", "\xC0\xAF\xED\xA0\x80", "\xF5\x80\x80\x80"};
    hard[2].text[4] = {true, "[[achievements]]", "x = \"y\"", "# not a comment"};
    if (FILE *f = std::fopen(argv[1], "wb")) {
      const std::string t = AchievementNamesToml(0x12345678u, hard);
      std::fwrite(t.data(), 1, t.size(), f);
      std::fclose(f);
    } else {
      Check(false, "the hard-case file could not be written");
    }
  }

  std::printf("achievement_names_test: %s\n", failures ? "FAILED" : "all pass");
  return failures ? 1 : 0;
}
