// Ports 562 and 566: rex/filesystem/guest_path_rules.h.
//  - IsBareRelativeGuestPath: a path with no root and no drive is taken (FNV's "Fallout - Textures.bsa", a folder
//    path), anything with a drive ("game:\x", "cache:\x", "ShaderDumpxe:\x", "d:"), a root ("\Device\...") or no name
//    is not, so every path a device already took or that should find none stays as it was;
//  - IsDiscVolumeRoot: "d:" and "d:\" in either case, nothing below the root, no other drive.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/guest_path_rules_test.cpp -o gpr && ./gpr
#include "rex/filesystem/guest_path_rules.h"

#include <cstdio>

using rex::filesystem::IsBareRelativeGuestPath;
using rex::filesystem::IsDiscVolumeRoot;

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
  // Bare relative names: taken.
  Check(IsBareRelativeGuestPath("Fallout - Textures.bsa"), "a file name");
  Check(IsBareRelativeGuestPath("Data\\Fallout.esm"), "a folder path");
  Check(IsBareRelativeGuestPath("Data/Fallout.esm"), "a folder path with a forward slash");
  Check(IsBareRelativeGuestPath("a"), "one letter");
  Check(IsBareRelativeGuestPath("Data\\notes:1.txt"), "a ':' below the first component (not a drive)");
  Check(!IsBareRelativeGuestPath("save.dat:stream"), "a ':' anywhere in the first component reads as a drive");

  // Drives and roots: not taken.
  Check(!IsBareRelativeGuestPath("game:\\Fallout - Textures.bsa"), "game:");
  Check(!IsBareRelativeGuestPath("cache:\\x"), "cache: (left without a device on purpose)");
  Check(!IsBareRelativeGuestPath("ShaderDumpxe:\\CompareBackEnds"), "ShaderDumpxe:");
  Check(!IsBareRelativeGuestPath("d:"), "a bare drive");
  Check(!IsBareRelativeGuestPath("\\Device\\Harddisk0\\Partition1\\x"), "a rooted device path");
  Check(!IsBareRelativeGuestPath("/x"), "a forward-slash root");
  Check(!IsBareRelativeGuestPath(""), "empty");
  Check(!IsBareRelativeGuestPath("."), "a lone dot");
  Check(!IsBareRelativeGuestPath("..\\x"), "a parent step (canonical paths have none)");
  Check(!IsBareRelativeGuestPath("\\"), "the root alone");

  // The disc's root.
  Check(IsDiscVolumeRoot("d:\\"), "d:\\");
  Check(IsDiscVolumeRoot("D:\\"), "D:\\");
  Check(IsDiscVolumeRoot("d:"), "d:");
  Check(IsDiscVolumeRoot("d:/"), "d:/");
  Check(IsDiscVolumeRoot("d:\\\\"), "d:\\\\ (a run of separators)");
  Check(!IsDiscVolumeRoot("d:\\default.xex"), "a file on the disc");
  Check(!IsDiscVolumeRoot("d:\\Data"), "a folder on the disc");
  Check(!IsDiscVolumeRoot("game:\\"), "game:\\ (not the disc's volume)");
  Check(!IsDiscVolumeRoot("e:\\"), "another drive");
  Check(!IsDiscVolumeRoot("d"), "no colon");
  Check(!IsDiscVolumeRoot(""), "empty");
  Check(!IsDiscVolumeRoot("dd:\\"), "a longer name");

  std::printf("guest_path_rules_test: %s\n", failures ? "FAILED" : "all pass");
  return failures ? 1 : 0;
}
