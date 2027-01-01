// Port 2071: folders walked and asked about without an exception (sdk/include/rex/filesystem/no_throw.h), and no walk of
// the running game that can throw (its sources).
//   clang++ -std=c++20 -O2 -I sdk/include tools/tests/fs_no_throw_test.cpp && ./a.exe
#include <cstdio>
#include <fstream>
#include <iterator>
#include <set>
#include <string>

#include <rex/filesystem/no_throw.h>

namespace fs = std::filesystem;
using namespace rex::filesystem;

static int failed = 0;
#define CHECK(x) \
  do { if (!(x)) { std::printf("FAILED line %d: %s\n", __LINE__, #x); ++failed; } } while (0)

// A folder whose entry number `bad` cannot be read.
struct Fake {
  int at = -1, bad = -1, count = 0;
  Fake() = default;
  Fake(int n, int b) : at(n ? 0 : -1), bad(b), count(n) {}
  int operator*() const { return at; }
  bool operator==(const Fake& o) const { return at == o.at; }
  Fake& increment(std::error_code& ec) {
    ++at;
    if (at == bad) { ec = std::make_error_code(std::errc::io_error); at = -1; }
    else if (at >= count) at = -1;
    return *this;
  }
};

int main() {
  std::error_code ec;
  int seen = 0;
  const auto count = [&](int) { ++seen; return true; };
  CHECK(WalkFrom(Fake(5, -1), ec, count) && seen == 5 && !ec);
  seen = 0;
  CHECK(!WalkFrom(Fake(5, 3), ec, count) && seen == 3 && ec == std::errc::io_error);
  seen = 0;
  CHECK(!WalkFrom(Fake(5, -1), ec, count) && seen == 0);  // an error from before (the iterator's own making): nothing asked
  ec.clear();
  CHECK(WalkFrom(Fake(0, -1), ec, count) && seen == 0);
  CHECK(WalkFrom(Fake(5, 3), ec, [&](int i) { ++seen; return i != 1; }) && seen == 2 && !ec);

  const fs::path root = fs::temp_directory_path() / "renut_fs_no_throw_test";
  fs::remove_all(root, ec);
  CHECK(MakeFolders(root / "a" / "b") && MakeFolders(root / "a" / "b"));
  for (const char* name : {"1.txt", "a/2.txt", "a/b/3.txt", "a/b/4.txt"}) std::ofstream(root / name) << "xyz";
  CHECK(Exists(root / "1.txt") && !Exists(root / "none") && IsFolder(root / "a") && !IsFolder(root / "1.txt"));
  CHECK(Missing(root / "none") && !Missing(root / "1.txt") && !Missing(root / "a"));
  CHECK(FileSize(root / "1.txt") == 3 && FileSize(root / "none") == 0 && FileSize(root / "a" / "none") == 0);
  CHECK(!MakeFolders(root / "1.txt"));               // a file has the name
  CHECK(!MakeFolders(root / "1.txt" / "under"));
  std::set<fs::path> mine, theirs;
  std::error_code first;
  CHECK(WalkTree(root, first, [&](const fs::directory_entry& e) { mine.insert(e.path()); }) == 0 && !first);
  for (const auto& e : fs::recursive_directory_iterator(root)) theirs.insert(e.path());
  CHECK(mine == theirs && mine.size() == 6);
  mine.clear();
  CHECK(WalkTree(root, first, [&](const fs::directory_entry& e) { mine.insert(e.path()); }, 1) == 0 && mine.size() == 2);
  CHECK(WalkTree(root / "none", first, [&](const fs::directory_entry&) { CHECK(false); }) == 1 && first);
  seen = 0;
  CHECK(!WalkFolder(root / "none", ec, [&](const fs::directory_entry&) { ++seen; return true; }) && ec && seen == 0);
  CHECK(WalkFolder(root, ec, [&](const fs::directory_entry&) { ++seen; return false; }) && !ec && seen == 1);
  fs::remove_all(root, ec);

  // No range-for over a directory iterator in what runs with the game (the code generator and its commands are PC tools).
  int walks = 0;
  for (const char* folder : {"sdk/src/core", "sdk/src/filesystem", "sdk/src/kernel", "sdk/src/system", "sdk/src/input",
                             "sdk/src/audio", "app/src/renut_engine", "app/src/cpu"}) {
    for (const auto& e : fs::recursive_directory_iterator(folder)) {
      const std::string ext = e.path().extension().string();
      if (ext != ".cpp" && ext != ".h" && ext != ".inl" && ext != ".inc") continue;
      std::ifstream f(e.path(), std::ios::binary);
      const std::string s(std::istreambuf_iterator<char>(f), {});
      for (size_t p = s.find("directory_iterator("); p != std::string::npos; p = s.find("directory_iterator(", p + 1)) {
        const size_t line = s.rfind('\n', p) + 1;
        if (s.substr(line, p - line).find("for (") != std::string::npos) {
          std::printf("a walk that can throw: %s: %s\n", e.path().string().c_str(), s.substr(line, 120).c_str());
          ++walks;
        }
      }
    }
  }
  CHECK(walks == 0);
  CHECK(fs::exists("sdk/src/core/logging.cpp"));  // (run from the base's root)

  if (!failed) std::printf("fs_no_throw_test: all passed\n");
  return failed != 0;
}
