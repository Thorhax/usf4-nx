// tools/tests/cvar_args_test.py: sdk/src/core/cvar_args.h against CLI11 used as cvar::Init uses it, over random command lines.
#include <cstdio>
#include <random>
#include <string>
#include <unordered_set>
#include <vector>

#include <CLI/CLI.hpp>

#include "../../sdk/src/core/cvar_args.h"

struct Entry {
  const char* name;
  bool flag;
};
static const Entry kEntries[] = {{"res_scale", false}, {"vsync", true},        {"a", true},     {"log_level", false},
                                 {"b", false},         {"force_msaa", true},   {"x.y", false},  {"helpful", true},
                                 {"menu_opacity", false}, {"no_more", true},   {"lang", false}};
constexpr size_t kCount = sizeof(kEntries) / sizeof(kEntries[0]);

struct Out {
  std::vector<std::string> set, remaining;
  std::string error;
  bool operator==(const Out&) const = default;
};

static Out Theirs(const std::vector<std::string>& arguments) {
  Out out;
  CLI::App app{"", ""};
  app.allow_extras();
  app.allow_windows_style_options(false);  // CLI11's default off Windows, so the Switch's
  std::unordered_set<std::string_view> named;
  for (std::string_view arg : arguments) {
    if (!arg.starts_with("--")) continue;
    arg.remove_prefix(2);
    arg = arg.substr(0, arg.find('='));
    named.insert(arg);
    if (arg.starts_with("no-")) named.insert(arg.substr(3));
  }
  for (const Entry& e : kEntries) {
    if (!named.contains(e.name)) continue;
    const std::string name = e.name;
    if (e.flag)
      app.add_flag_function("--" + name + ",!--no-" + name, [&out, name](int64_t n) { out.set.push_back(name + "=" + (n > 0 ? "true" : "false")); }, "d");
    else
      app.add_option_function<std::string>("--" + name, [&out, name](const std::string& v) { out.set.push_back(name + "=" + v); }, "d");
  }
  std::vector<char*> argv{const_cast<char*>("program")};
  for (const std::string& a : arguments) argv.push_back(const_cast<char*>(a.c_str()));
  try {
    app.parse(int(argv.size()), argv.data());
  } catch (const CLI::ParseError& e) {
    out.error = e.what();
  }
  out.remaining = app.remaining();
  return out;
}

static Out Ours(const std::vector<std::string>& arguments) {
  Out out;
  auto parsed = rex::cvar::args::Parse(arguments, [](std::string_view name, bool& flag, size_t& index) {
    for (size_t i = 0; i < kCount; ++i)
      if (kEntries[i].name == name) return flag = kEntries[i].flag, index = i, true;
    return false;
  });
  if (parsed.error.empty())
    parsed.error = rex::cvar::args::Apply(
        parsed, [](size_t i) { return std::string_view(kEntries[i].name); },
        [&out](size_t i, const std::string& v) { out.set.push_back(std::string(kEntries[i].name) + "=" + v); });
  out.error = parsed.error;
  out.remaining = parsed.remaining;
  return out;
}

int main() {
  std::mt19937_64 random(20261227);
  auto pick = [&](size_t n) { return size_t(random() % n); };
  static const char* const kValues[] = {"", "1", "0", "-1", "true", "false", "TRUE", "on", "Off", "yes", "no", "enable", "disable", "t", "f", "y", "n", "+", "-", "2", "-3",
                                        "0.5", "1e3", "1e20", "-1e20", "nan", "inf", "0x10", "0o17", "0b11", "0b", "1_000", "1'000", "1,5", "0_5", "0_5x", "12abc", "abc", " 5", "5 ",
                                        " ", "{}", "[]", "[[aabb]]", "[[ab]]", "[[]]", "[a,b]", "[[a]]", "99999999999999999999", "99999999999999999999x", "-9223372036854775807", "a=b", "=", "\"q\"",
                                        "--a", "-h", "--", "D:/some path/x", "\xc3\xa9", "%%", "0", "00", "08", "1.", ".5", "0x", "x"};
  static const char* const kOdd[] = {"--", "-", "", "-h", "-hx", "-hh", "-h-a", "-h-b", "--help", "--help=0", "-5", "-.5", "-v", "-vh", "--unknown", "--unknown=3", "--no-unknown", "--no-res_scale",
                                     "--no-", "---a", "-- a", "--!a", "--=3", "game.xex", "/a", "/b:3", "a", "++", "--no-no-a", "--a.b", "--x", "--x.y=2", "-a", "-b", "-b=2", "--\xc3\xa9"};
  uint64_t n = 0, with_error = 0, with_set = 0;
  for (; n < 400000; ++n) {
    std::vector<std::string> arguments;
    for (size_t k = pick(6); k; --k) {
      const size_t what = pick(10);
      const Entry& e = kEntries[pick(kCount)];
      const char* v = kValues[pick(sizeof(kValues) / sizeof(kValues[0]))];
      if (what < 4) arguments.push_back(std::string("--") + e.name + "=" + v);
      else if (what < 6) arguments.push_back(std::string("--") + e.name);
      else if (what < 7) arguments.push_back(std::string("--no-") + e.name + (pick(2) ? std::string("=") + v : std::string()));
      else if (what < 8) arguments.push_back(v);
      else arguments.push_back(kOdd[pick(sizeof(kOdd) / sizeof(kOdd[0]))]);
    }
    const Out a = Theirs(arguments), b = Ours(arguments);
    with_error += !a.error.empty();
    with_set += !a.set.empty();
    if (a == b) continue;
    std::printf("DIFFERENT for:");
    for (const auto& s : arguments) std::printf(" <%s>", s.c_str());
    for (const Out* o : {&a, &b}) {
      std::printf("\n  %s error \"%s\" set", o == &a ? "CLI11" : "ours ", o->error.c_str());
      for (const auto& s : o->set) std::printf(" <%s>", s.c_str());
      std::printf(" remaining");
      for (const auto& s : o->remaining) std::printf(" <%s>", s.c_str());
    }
    std::printf("\n");
    return 1;
  }
  std::printf("cvar_args_test: %llu command lines the same (%llu set something, %llu errors): ok\n", (unsigned long long)n, (unsigned long long)with_set, (unsigned long long)with_error);
  return 0;
}
