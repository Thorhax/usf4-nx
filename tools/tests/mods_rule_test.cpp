// Port 1950: the real header sdk/include/rex/filesystem/mods_rule.h (the mods folder): the order mods are loaded in, what counts as a mod,
// and where in the game a mod's file belongs. tools/tests/mods_folder_test.py runs the whole way on real folders.
//   clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/mods_rule_test.cpp -o t && ./t
#include <cstdio>
#include <set>
#include <string>
#include <vector>

#include "rex/filesystem/mods_rule.h"

using namespace rex::filesystem::mods;

static int failures = 0;
static void Check(bool ok, const char* what) {
  if (!ok) std::printf("FAIL: %s\n", what), ++failures;
}

static const std::set<std::string> kFiles = {"default.xex", "readme.dat", "media\\cars\\a.bin", "media\\cars\\b.bin", "media\\tracks\\a.bin", "data\\media\\x.pak"};
static bool IsFile(const std::string& path) { return kFiles.count(Folded(path)) != 0; }
static bool IsFolder(const std::string& path) {
  const std::string start = Folded(path) + "\\";
  for (const std::string& f : kFiles)
    if (f.starts_with(start)) return true;
  return false;
}
static Place At(std::vector<std::string> parts) { return FindPlace(parts, IsFile, IsFolder); }
static bool Is(const Place& p, Fit fit, uint32_t dropped, const char* path) { return p.fit == fit && p.dropped == dropped && p.path == path; }

int main() {
  // The order: a total one, by number where both have one.
  const std::vector<std::string> order = {"02_c", "2_C", "2_c", "10_a", "A", "a", "a 9", "a 10", "aa", "B"};
  for (size_t i = 0; i < order.size(); ++i)
    for (size_t j = 0; j < order.size(); ++j) {
      const int c = CompareNames(order[i], order[j]);
      if (order[i] == "02_c" || order[j] == "02_c" || order[i] == "2_C" || order[j] == "2_C") {
        Check((c == 0) == (i == j) && (c < 0) == (CompareNames(order[j], order[i]) > 0), "two names are never the same place");
        continue;
      }
      Check((c < 0) == (i < j) && (c > 0) == (i > j), (order[i] + " / " + order[j]).c_str());
    }
  for (const auto& a : order)
    for (const auto& b : order)
      for (const auto& c : order)
        Check(!(CompareNames(a, b) < 0 && CompareNames(b, c) < 0) || CompareNames(a, c) < 0, "an order");
  Check(CompareNames("99999999999999999999998", "99999999999999999999999") < 0, "numbers of any length");
  Check(CompareNames("", "a") < 0 && CompareNames("a1", "a") > 0 && CompareNames("\xC3\xA9", "z") > 0, "ends and other letters");

  // What lies in the mods folder.
  Check(KindOf("My Mod", true, "") == Kind::kMod && KindOf("My Mod.off", true, "") == Kind::kOff && KindOf(".off", true, "") == Kind::kOther, "folders");
  Check(KindOf("My Mod", true, " other | my mod ") == Kind::kOff && KindOf("My Mod", true, "My Mod 2|My") == Kind::kMod, "mods_off");
  Check(KindOf("a", true, "||") == Kind::kMod && KindOf("a", true, "b||a") == Kind::kOff, "empty names in mods_off");
  Check(KindOf("x.ZIP", false, "") == Kind::kPacked && KindOf("x.zip", true, "") == Kind::kMod && KindOf("mods.log", false, "") == Kind::kOther, "files");
  for (const char* name : {"", ".DS_Store", "._a.bin", "Thumbs.db", "desktop.ini", "__MACOSX", "System Volume Information"}) Check(IsLitter(name), name);
  Check(!IsLitter("a.bin") && !IsLitter("thumbs"), "no litter");
  Check(IsProgram("Default.XEX") && IsProgram("default.xexp") && IsProgram("$systemupdate") && !IsProgram("xex") && !IsProgram("a.xex.bin"), "the program");

  // Where a file belongs.
  Check(Is(At({"media", "cars", "a.bin"}), Fit::kPath, 0, "media\\cars\\a.bin"), "the game's path");
  Check(Is(At({"MEDIA", "Cars", "A.BIN"}), Fit::kPath, 0, "MEDIA\\Cars\\A.BIN"), "in any case");
  Check(Is(At({"My Mod", "Files", "media", "cars", "a.bin"}), Fit::kPath, 2, "media\\cars\\a.bin"), "below folders of the mod's own");
  Check(Is(At({"data", "media", "x.pak"}), Fit::kPath, 0, "data\\media\\x.pak"), "the whole path before a part of it");
  Check(Is(At({"readme.dat"}), Fit::kPath, 0, "readme.dat"), "at the game's top");
  Check(Is(At({"extras", "readme.dat"}), Fit::kName, 1, "readme.dat"), "a loose file by its name, also at the game's top");
  Check(Is(At({"media", "cars", "c.bin"}), Fit::kNew, 0, "media\\cars\\c.bin"), "a new file");
  Check(Is(At({"media", "boats", "a.bin"}), Fit::kNew, 0, "media\\boats\\a.bin"), "a new folder: not the file of the same name elsewhere");
  Check(Is(At({"x", "media", "boats", "fast", "a.bin"}), Fit::kNew, 1, "media\\boats\\fast\\a.bin"), "a new folder below folders of the mod's own");
  Check(Is(At({"data", "media", "cars", "c.bin"}), Fit::kNew, 0, "data\\media\\cars\\c.bin"), "two starts of the same depth and deeper: the first");
  Check(Is(At({"data", "readme.dat"}), Fit::kNew, 0, "data\\readme.dat"), "a path of the game's says where, not the name");
  Check(Is(At({"x.pak"}), Fit::kName, 0, "x.pak") && Is(At({"a", "b", "x.pak"}), Fit::kName, 2, "x.pak"), "a loose file");
  Check(At({}).path.empty(), "nothing");

  // Two files of one mod for one place.
  Check(IsMeant(Fit::kPath, 1, Fit::kPath, 0) && !IsMeant(Fit::kPath, 0, Fit::kPath, 1) && !IsMeant(Fit::kPath, 1, Fit::kPath, 1), "the fuller path");
  Check(IsMeant(Fit::kName, 0, Fit::kPath, 3) && !IsMeant(Fit::kPath, 3, Fit::kName, 0), "a path before a loose file");
  std::printf("mods_rule_test: %s\n", failures ? "FAILED" : "ok");
  return failures != 0;
}
