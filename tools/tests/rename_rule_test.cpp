// Port 1015: rex/filesystem/rename_rule.h.
//  - what a rename onto a taken name does, for each case;
//  - ReplaceByRename on real files, with a rename that refuses a taken name (Horizon's), one that replaces, and ones that
//    fail at each step: the old file is whole after every failure.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/rename_rule_test.cpp -o ren && ./ren
#include "rex/filesystem/rename_rule.h"

#include <cstdio>
#include <fstream>
#include <iterator>
#include <string>

namespace fs = std::filesystem;
using namespace rex::filesystem;

static void Write(const fs::path& p, const std::string& s) { std::ofstream(p, std::ios::binary) << s; }
static std::string Text(const fs::path& p) {
  std::ifstream f(p, std::ios::binary);
  return f ? std::string(std::istreambuf_iterator<char>(f), {}) : std::string("(none)");
}

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  check(DecideRename(false, false, false, false) == RenameRule::kRename, "a free name");
  check(DecideRename(false, false, false, true) == RenameRule::kRename, "a free name, replace asked");
  check(DecideRename(true, false, false, true) == RenameRule::kReplace, "taken, replace asked");
  check(DecideRename(true, false, false, false) == RenameRule::kCollision, "taken, replace not asked");
  check(DecideRename(true, true, false, true) == RenameRule::kDenied, "a folder is not replaced");
  check(DecideRename(true, true, false, false) == RenameRule::kCollision, "a folder, replace not asked");
  check(DecideRename(true, false, true, false) == RenameRule::kRename, "another case of its own name");

  const fs::path dir = fs::temp_directory_path() / "rex_rename_rule_test";
  fs::remove_all(dir);
  fs::create_directories(dir);
  const fs::path from = dir / "save.tmp", to = dir / "save.dat", aside = dir / "save.dat.rexold";
  int refuse_at = -1, calls = 0;
  auto horizon = [&](const fs::path& a, const fs::path& b) {  // refuses a taken name, and call number refuse_at
    if (calls++ == refuse_at || fs::exists(b)) return false;
    std::error_code ec;
    fs::rename(a, b, ec);
    return !ec;
  };
  auto remove = [](const fs::path& p) { std::error_code ec; fs::remove(p, ec); };
  auto reset = [&](int refuse) { remove(aside); Write(from, "new"); Write(to, "old"); refuse_at = refuse; calls = 0; };

  reset(-1);
  check(ReplaceByRename(from, to, horizon, remove), "replaced on Horizon");
  check(Text(to) == "new" && Text(from) == "(none)" && !fs::exists(aside), "the new file, nothing left over");
  reset(-1);
  Write(aside, "older");
  check(ReplaceByRename(from, to, horizon, remove) && Text(to) == "new" && !fs::exists(aside), "over an older leftover");
  reset(1);  // the old file cannot be moved (open)
  check(!ReplaceByRename(from, to, horizon, remove) && Text(to) == "old" && Text(from) == "new", "old file held: unchanged");
  reset(2);  // the new one cannot take the name
  check(!ReplaceByRename(from, to, horizon, remove) && Text(to) == "old" && Text(from) == "new" && !fs::exists(aside),
        "the old file put back");
  reset(-1);
  auto posix = [&](const fs::path& a, const fs::path& b) { ++calls; std::error_code ec; fs::rename(a, b, ec); return !ec; };
  check(ReplaceByRename(from, to, posix, remove) && calls == 1 && Text(to) == "new", "one step where the host replaces");
  fs::remove_all(dir);
  if (failures == 0) std::printf("rename_rule_test: ok\n");
  return failures ? 1 : 0;
}
