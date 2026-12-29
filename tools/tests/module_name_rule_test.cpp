// Port 547 (fnxf_xiii-2): rex/system/module_name_rule.h, when a module asked for is one already loaded.
//  - The file name after the last '\' or '/' (either), or the whole path.
//  - Equal names without ASCII case are the same module, wherever the folders differ; different names, or an empty
//    name, never are.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/module_name_rule_test.cpp -o mnr && ./mnr (exit 0: all pass)
#include "rex/system/module_name_rule.h"

#include <cstdio>

using rex::system::ModuleFileName;
using rex::system::SameModuleFile;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

}  // namespace

int main() {
  constexpr char kBack = 0x5C;  // the backslash, without one in this file's text
  const char game[] = {'G', 'A', 'M', 'E', ':', kBack, 'z', '0', '1', '6', '0', '.', 'x', 'e', 'x', 0};
  Check(ModuleFileName(game) == "z0160.xex", "a backslash path's file name");
  Check(ModuleFileName("game:/zone/z0160.xex") == "z0160.xex", "a slash path's file name");
  Check(ModuleFileName("z0160.xex") == "z0160.xex", "a bare name");
  Check(SameModuleFile(game, "game:/data/Z0160.XEX"), "another folder, another case: the same module");
  Check(!SameModuleFile(game, "game:/z0161.xex"), "another zone: not");
  Check(!SameModuleFile("game:/z0160.xex", "game:/z0160.xexp"), "another extension: not");
  Check(!SameModuleFile("game:/", "game:/"), "an empty name never matches");
  Check(!SameModuleFile("", ""), "empty paths never match");
  if (failures) {
    std::printf("module_name_rule: %d failed\n", failures);
    return 1;
  }
  std::printf("module_name_rule: all pass\n");
  return 0;
}
