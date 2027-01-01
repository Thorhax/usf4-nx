"""Ports 1468 and 1297 (2026-12-27): WriteTextFileByTmp (sdk/src/system/achievement_manager.cpp), which writes the unlock file
and names.toml. The function's own text is taken out of the source and run: the folder made, a file replaced, nothing left of
the .tmp file, one warning of the old wording for each step that fails, and the old file untouched when it does.

Port 1297: on a card that is full after n bytes, for every n and several sizes of the C library's buffer (short in the write,
or only told by the close), on a file system that renames onto no file (Horizon) and one that does, with every rename in turn
failing: the new file is whole, or the old one is there as it was. And a save cut off between its two renames is put back by
LoadUnlockState.

  python tools/tests/achievement_files_test.py
"""
import pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "sdk/src/system/achievement_manager.cpp").read_text(encoding="utf-8")

MAIN = r"""
#include <algorithm>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>
#include <string_view>
#include <system_error>
#include <rex/filesystem/no_throw.h>
#include <rex/filesystem/rename_rule.h>
static std::string g_warning;
static int g_warnings = 0;
template <typename... A> void Warn(const char* format, A... a) {
  const std::string words[] = {std::string(a)...};
  g_warning.clear();
  size_t n = 0;
  for (const char* p = format; *p; ++p)
    if (p[0] == '{' && p[1] == '}') g_warning += words[n++], ++p; else g_warning += *p;
  ++g_warnings;
}
#define REXSYS_WARN(...) Warn(__VA_ARGS__)
namespace fs = std::filesystem;
namespace disk {  // a card with `room` bytes left behind a C library's buffer of `buffer` bytes
size_t room = ~size_t(0), buffer = 1024;
bool taken_name_refused = false;
int renames = 0, failing_rename = 0;  // the n-th rename fails (0: none), and with `for_good` all after it
bool for_good = false;
std::string waiting;
bool error = false;
bool Flush(FILE* f) {
  const size_t n = std::min(room, waiting.size());
  if (std::fwrite(waiting.data(), 1, n, f) != n) std::abort();
  if (room != ~size_t(0)) room -= n;
  const bool all = n == waiting.size();
  waiting.clear();
  return all || (error = true, false);
}
size_t fwrite(const void* p, size_t, size_t n, FILE* f) {
  const char* c = static_cast<const char*>(p);
  for (size_t i = 0; i < n; ++i) {
    waiting += c[i];
    if (waiting.size() >= buffer && !Flush(f)) return i;
  }
  return n;
}
int fclose(FILE* f) {
  const bool ok = Flush(f) && !error;
  error = false;
  return std::fclose(f) || !ok ? EOF : 0;
}
void rename(const fs::path& a, const fs::path& b, std::error_code& ec) {
  ++renames;
  if (failing_rename && (renames == failing_rename || (for_good && renames > failing_rename)))
    ec = std::make_error_code(std::errc::io_error);
  else if (taken_name_refused && fs::exists(b))
    ec = std::make_error_code(std::errc::file_exists);
  else
    fs::rename(a, b, ec);
}
}
namespace rex::filesystem { FILE* OpenFile(const fs::path& p, std::string_view mode) { return std::fopen(p.string().c_str(), std::string(mode).c_str()); } }
@FUNCTION@
void PutBack(fs::path save_path) {
@PUT_BACK@
}
static int bad = 0;
static void Check(bool ok, const char* what) { if (!ok && ++bad < 20) std::printf("FAILED: %s (%s)\n", what, g_warning.c_str()); }
static std::string Read(const fs::path& p) { std::ifstream in(p, std::ios::binary); return {std::istreambuf_iterator<char>(in), {}}; }
static void Write(const fs::path& p, const std::string& s) { std::ofstream(p, std::ios::binary) << s; }
int main(int, char** argv) {
  const fs::path root = argv[1];
  const fs::path file = root / "a" / "b" / "names.toml", tmp = file.string() + ".tmp", aside = file.string() + ".rexold";
  const std::string big(100000, 'x');
  for (const bool horizon : {false, true}) {
    disk::taken_name_refused = horizon;
    g_warnings = 0;
    fs::remove_all(root / "a"), fs::remove_all(root / "dir");
    Check(WriteTextFileByTmp(file, "one\n", "who") && Read(file) == "one\n", "the folders are made");
    Check(WriteTextFileByTmp(file, big, "who") && Read(file) == big, "a file is replaced");
    Check(WriteTextFileByTmp(file, "", "who") && fs::exists(file) && Read(file).empty(), "an empty text");
    Check(!fs::exists(tmp) && !fs::exists(aside) && g_warnings == 0, "no .tmp file stays, no warning");
    WriteTextFileByTmp(file, "old", "who");
    fs::create_directory(tmp);
    Check(!WriteTextFileByTmp(file, "new", "who") && g_warnings == 1 && Read(file) == "old" && fs::exists(tmp) &&
              g_warning.rfind("who: cannot write ", 0) == 0, "a .tmp that cannot be opened: the old file stays");
    fs::remove(tmp);
    Check(!WriteTextFileByTmp(file / "under" / "x", "new", "Achievement save") && g_warnings == 2 &&
              g_warning.rfind("Achievement save: cannot create ", 0) == 0, "a folder that cannot be made");
    fs::create_directories(root / "dir" / "full");
    Check(!WriteTextFileByTmp(root / "dir", "new", "who") && g_warnings == 3 && fs::exists(root / "dir" / "full") &&
              g_warning.rfind("who: rename failed: ", 0) == 0, "a name that is a folder with something in it");
    fs::remove(root / "dir.tmp");

    // A card with room for n bytes.
    int cases = 0;
    for (const size_t buffer : {1, 7, 64, 1024}) for (const size_t size : {1, 63, 64, 65, 130}) {
      std::string text;
      for (size_t i = 0; i < size; ++i) text += char('a' + i % 26);
      for (size_t n = 0; n <= size + 1; ++n, ++cases) {
        fs::remove(file), Write(file, "good");
        g_warnings = 0, disk::buffer = buffer, disk::room = n;
        const bool ok = WriteTextFileByTmp(file, text, "Achievement save");
        disk::room = ~size_t(0);
        Check(ok == (n >= size), "true just when every byte is on the card");
        Check(Read(file) == (ok ? text : "good"), "the whole text, or the old file as it was");
        Check(!fs::exists(tmp) && !fs::exists(aside), "nothing left beside it");
        Check(g_warnings == !ok && (ok || g_warning.rfind("Achievement save: cannot write ", 0) == 0), "one warning");
      }
      fs::remove(file), disk::room = 0;
      Check(!WriteTextFileByTmp(file, text, "who") && !fs::exists(file) && !fs::exists(tmp), "no old file: none is made of nothing");
      disk::room = ~size_t(0);
    }
    disk::buffer = 1024;

    // Every rename in turn fails, alone or with all that follow; then the next start.
    for (int n = 1; n <= 4; ++n) for (const bool for_good : {false, true}) {
      fs::remove(file), fs::remove(aside), Write(file, "good");
      g_warnings = 0, disk::renames = 0, disk::failing_rename = n, disk::for_good = for_good;
      const bool ok = WriteTextFileByTmp(file, "new text", "who");
      disk::failing_rename = 0;
      Check(g_warnings == !ok && (ok || g_warning.rfind("who: rename failed: ", 0) == 0), "one warning for a rename");
      Check(fs::exists(file) ? Read(file) == (ok ? "new text" : "good") : !ok && Read(aside) == "good", "a rename that fails loses nothing");
      Check(for_good || fs::exists(file), "the old file has its name again");
      PutBack(file);
      Check(Read(file) == (ok ? "new text" : "good"), "the next start finds the last whole file");
    }
    fs::remove(file), Write(aside, "stale"), Write(file, "good"), PutBack(file);
    Check(Read(file) == "good", "a file that is there is not touched by the next start");
    Check(WriteTextFileByTmp(file, "new text", "who") && Read(file) == "new text", "a stale one beside it is no hindrance");
    fs::remove(file), fs::remove(aside), PutBack(file);
    Check(!fs::exists(file), "nothing to put back");
    if (cases != 4 * (1 + 63 + 64 + 65 + 130 + 5 * 2)) Check(false, "the cases");
  }
  std::printf("achievement_files_test: %s\n", bad ? "FAILED" : "all pass");
  return bad != 0;
}
"""


def main():
    m = re.search(r"^bool WriteTextFileByTmp\(.*?^}\n", SOURCE, re.S | re.M)
    back = re.search(r"^  if \(!save_path\.empty\(\) && rex::filesystem::Missing\(save_path\)\) \{\n.*?^  \}\n", SOURCE, re.S | re.M)
    if not m or not back:
        print("FAILED: WriteTextFileByTmp or LoadUnlockState's put-back not found")
        return 1
    problems = []
    function = m.group(0)
    for real, model, times in (("std::fwrite(", "disk::fwrite(", 1), ("std::fclose(", "disk::fclose(", 1),
                               ("std::filesystem::rename(", "disk::rename(", 1)):
        if function.count(real) != times:
            problems.append(f"{real} stands {function.count(real)} times in the function, not {times}")
        function = function.replace(real, model)
    for path, call in (("sdk/src/system/achievement_manager.cpp", 'WriteTextFileByTmp(save_path, content, "Achievement save")'),
                       ("sdk/src/system/kernel_state.cpp", 'WriteTextFileByTmp(path, text, "[achievements] names.toml")')):
        if (ROOT / path).read_text(encoding="utf-8").count(call) != 1:
            problems.append(f"{path}: the call is not there once")
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        (t / "t.cpp").write_text(MAIN.replace("@FUNCTION@", function).replace("@PUT_BACK@", back.group(0)), encoding="utf-8")
        subprocess.run(["clang++", "-std=c++20", "-O1", "-static", "-I", str(ROOT / "sdk/include"), str(t / "t.cpp"), "-o",
                        str(t / "t.exe")], check=True)
        (t / "run").mkdir()
        if subprocess.run([str(t / "t.exe"), str(t / "run")]).returncode:
            problems.append("the function's cases")
    for p in problems:
        print("FAILED:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
