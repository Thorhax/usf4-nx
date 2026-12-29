"""Port 1574 (2026-12-27): the game menu's way of writing the player's toml (UpdateConfigFile, app/src/game_menu.cpp), its own text
taken out of the source and run: keys set, added, removed, in a table; every other line and the line ends kept; a file that is
there but cannot be read is left alone; a writer that fails leaves the file as it was; a replacement cut off between its two
renames is put back (PutBackReplaced), and never over a file that is there. The writer itself: achievement_files_test.py.

  python tools/tests/menu_settings_file_test.py
"""
import os, pathlib, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
s = (ROOT / "app/src/game_menu.cpp").read_text(encoding="utf-8")
body = s[s.index("struct FileEdit {"):s.index("// ---- The settings ---")]
start = body[body.index("bool UpdateConfigFile("):]
assert "WriteTextFileByTmp(path, out," in start and "std::ofstream" not in start and "filesystem::remove" not in start
app = (ROOT / "sdk/src/ui/rex_app.cpp").read_text(encoding="utf-8")
assert app.index("PutBackReplaced(config_path_)") < app.index("DefaultConfigFile();") < app.index("LoadConfig(config_path_)")
MAIN = r"""
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>
#include <string_view>
#include <system_error>
#include <vector>
#include <rex/filesystem/rename_rule.h>
namespace fs = std::filesystem;
static bool g_fail = false;
static int g_writes = 0;
namespace rex::system {
bool WriteTextFileByTmp(const fs::path& path, std::string_view text, const char*) {
  ++g_writes;
  if (g_fail) return false;
  std::ofstream(path, std::ios::binary | std::ios::trunc) << text;
  return true;
}
}
namespace {
@BODY@
}
static int wrong = 0;
static void Is(const char* what, const std::string& got, const std::string& want) {
  if (got != want) { ++wrong; std::printf("WRONG %s:\n--- got\n%s\n--- want\n%s\n", what, got.c_str(), want.c_str()); }
}
static std::string Read(const fs::path& p) {
  std::ifstream in(p, std::ios::binary);
  return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}
static void Write(const fs::path& p, const std::string& t) { std::ofstream(p, std::ios::binary | std::ios::trunc) << t; }
int main(int, char** v) {
  const fs::path dir = v[1], f = dir / "katamari.toml";
  const std::string first = "# mine\na = 1\nb = 2  # two\n\n[input_p1]\na = \"x\"\n";
  Write(f, first);
  Is("true", UpdateConfigFile(f, {{"a", false, "5"}, {"new", false, "true"}, {"b", true, ""}}) ? "yes" : "no", "yes");
  Is("set, added, removed", Read(f), "# mine\na = 5\nnew = true\n\n[input_p1]\na = \"x\"\n");
  Write(f, "a = 1\r\nc = 3\r\n");
  UpdateConfigFile(f, {{"c", false, "4"}});
  Is("line ends", Read(f), "a = 1\r\nc = 4\r\n");
  fs::remove(f);
  UpdateConfigFile(f, {{"a", false, "1"}});
  Is("no file yet", Read(f), "a = 1\n");
  Write(f, first);
  g_fail = true;
  Is("a writer that fails says so", UpdateConfigFile(f, {{"a", false, "9"}}) ? "yes" : "no", "no");
  Is("and the file stays", Read(f), first);
  g_fail = false;
  const fs::path folder = dir / "unreadable.toml";  // there, and no stream opens it
  fs::create_directory(folder);
  g_writes = 0;
  Is("not readable: refused", UpdateConfigFile(folder, {{"a", false, "9"}}) ? "yes" : "no", "no");
  Is("nothing written", std::to_string(g_writes), "0");
  fs::path aside = f;
  aside += rex::filesystem::kReplacedSuffix;
  Write(aside, "old");
  Is("a file that is there wins", rex::filesystem::PutBackReplaced(f) ? "yes" : "no", "no");
  Is("untouched", Read(f), first);
  fs::remove(f);
  Is("put back", rex::filesystem::PutBackReplaced(f) ? "yes" : "no", "yes");
  Is("whole", Read(f) + (fs::exists(aside) ? "!" : ""), "old");
  fs::remove(f);
  Is("nothing to put back", rex::filesystem::PutBackReplaced(f) || rex::filesystem::PutBackReplaced({}) ? "yes" : "no", "no");
  std::printf("menu_settings_file_test: %d wrong\n", wrong);
  return wrong != 0;
}
"""
cxx = shutil.which("clang++") or shutil.which("g++") or "C:/devkitPro/msys2/clang64/bin/clang++.exe"
if not os.path.exists(cxx) and not shutil.which(cxx): print("menu_settings_file_test: skipped (no compiler)"); sys.exit(0)
with tempfile.TemporaryDirectory() as d:
    src, exe = pathlib.Path(d, "t.cpp"), pathlib.Path(d, "t.exe")
    src.write_text(MAIN.replace("@BODY@", body), encoding="utf-8")
    r = subprocess.run([cxx, "-std=c++20", "-O1", "-static", "-w", "-I", str(ROOT / "sdk/include"), str(src), "-o", str(exe)])
    os.makedirs(os.path.join(d, "card"))
    sys.exit(r.returncode or subprocess.run([str(exe), os.path.join(d, "card")]).returncode)
