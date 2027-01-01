// Port 542 (wwe2k14-nx): rex/filesystem/dlc_index_rule.h, the DLC package's index decisions.
//  - A package uses the index only with the key on, marketplace content and mounted from a folder.
//  - The index file name is vfs_index_dlc_<name>.bin; characters outside [A-Za-z0-9._-] become '_', and a name that
//    was changed (or cut at 64, or empty) gets a hash suffix so that different names never share a file.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/dlc_index_rule_test.cpp -o dir && ./dir (exit 0: all pass)
#include "rex/filesystem/dlc_index_rule.h"

#include <cstdio>
#include <string>

using rex::filesystem::DlcIndexFileName;
using rex::filesystem::DlcPackageUsesIndex;

namespace {

int failures = 0;

void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

}  // namespace

int main() {
  Check(DlcPackageUsesIndex(true, true, false), "key on, DLC folder: indexed");
  Check(!DlcPackageUsesIndex(false, true, false), "key off: not indexed");
  Check(!DlcPackageUsesIndex(true, false, false), "a save or other content: not indexed");
  Check(!DlcPackageUsesIndex(true, true, true), "read in place from its package file: not indexed");

  Check(DlcIndexFileName("Pack01") == "vfs_index_dlc_Pack01.bin", "a plain name is kept");
  Check(DlcIndexFileName("a-b_c.1") == "vfs_index_dlc_a-b_c.1.bin", "dot, dash, underscore are kept");
  const std::string slash = DlcIndexFileName("a/b"), under = DlcIndexFileName("a_b");
  Check(slash.rfind("vfs_index_dlc_a_b_", 0) == 0 && slash != under, "a separator is replaced and told apart from a_b");
  Check(DlcIndexFileName("a\\b") != DlcIndexFileName("a/b"), "a/b and a\\b differ");
  const std::string evil = DlcIndexFileName("../../x");
  Check(evil.find('/') == std::string::npos && evil.find('\\') == std::string::npos && evil.find("..") != 0,
        "no separator survives");
  Check(DlcIndexFileName("..").find("vfs_index_dlc_.._") == 0, "'..' is hashed");
  Check(DlcIndexFileName("").size() > std::string("vfs_index_dlc_.bin").size(), "an empty name gets a hash");
  Check(DlcIndexFileName("") == DlcIndexFileName(""), "deterministic");
  const std::string long_a(100, 'a'), long_b = std::string(99, 'a') + "b";
  Check(DlcIndexFileName(long_a).size() < 14 + 64 + 9 + 4 + 1, "long names are cut");
  Check(DlcIndexFileName(long_a) != DlcIndexFileName(long_b), "long names differing past the cut stay apart");
  Check(DlcIndexFileName(std::string("a\0b", 3)).find('\0') == std::string::npos, "no NUL in the name");

  if (failures == 0) std::printf("all pass\n");
  return failures == 0 ? 0 : 1;
}
