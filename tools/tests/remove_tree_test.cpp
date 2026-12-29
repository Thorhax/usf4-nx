// Port 1016: rex/filesystem/remove_tree.h on real files: a tree goes whole, a file that cannot be deleted stops nothing
// else, a listing that goes round in circles ends, and a root, a relative or an empty path is refused.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/remove_tree_test.cpp -o rmt && ./rmt
#include "rex/filesystem/remove_tree.h"

#include <cstdio>
#include <fstream>
#include <vector>

namespace fs = std::filesystem;
using rex::filesystem::RemovableTree;
using rex::filesystem::RemoveListedTree;

struct Item { fs::path name; bool is_directory; };

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  auto list = [](const fs::path& p) {
    std::vector<Item> out{{".", true}, {"..", true}};  // a listing that has these too: never followed
    std::error_code ec;
    for (const auto& e : fs::directory_iterator(p, ec)) out.push_back({e.path().filename(), e.is_directory()});
    return out;
  };
  auto remove = [](const fs::path& p) { std::error_code ec; return fs::remove(p, ec); };
  const fs::path dir = fs::temp_directory_path() / "rex_remove_tree_test", beside = fs::temp_directory_path() / "rex_remove_tree_beside";
  auto make = [&] {
    fs::remove_all(dir);
    fs::create_directories(dir / "a" / "b");
    fs::create_directories(dir / "empty");
    for (const auto& p : {dir / "1", dir / "2", dir / "a" / "3", dir / "a" / "b" / "4"}) std::ofstream(p) << "x";
    std::ofstream(beside) << "x";
  };
  make();
  check(RemoveListedTree(dir, list, remove) == 8 && !fs::exists(dir) && fs::exists(beside), "8 entries, nothing beside it");
  make();
  const fs::path held = dir / "a" / "3";
  auto refuse = [&](const fs::path& p) { return p != held && remove(p); };
  check(RemoveListedTree(dir, list, refuse) == 5 && fs::exists(held) && !fs::exists(dir / "2") && !fs::exists(dir / "a" / "b"),
        "a held file keeps its folders, the rest goes");
  int listed = 0;
  auto endless = [&](const fs::path&) { ++listed; return std::vector<Item>{{"loop", true}}; };
  RemoveListedTree("x/y", endless, [](const fs::path&) { return false; });
  check(listed == 32, "a listing without an end stops at the depth");
  check(!RemovableTree("") && !RemovableTree("/") && !RemovableTree("save") && !RemovableTree("/switch/../save") && !RemovableTree("/switch/save/"),
        "refused paths");
  check(RemovableTree("/switch/katamari/content/0/save") && RemovableTree("sdmc:/switch/x"), "a save's folder");
  fs::remove_all(dir);
  fs::remove(beside);
  if (failures == 0) std::printf("remove_tree_test: ok\n");
  return failures ? 1 : 0;
}
