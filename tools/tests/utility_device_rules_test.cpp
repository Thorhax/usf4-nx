// Port 897: rex/filesystem/utility_device_rules.h (the names of the utility partition's device and host folder).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/utility_device_rules_test.cpp -o udr && ./udr
#include "rex/filesystem/utility_device_rules.h"

#include <cstdio>
#include <set>
#include <string>

using namespace rex::filesystem;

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
  Check(UtilityDeviceMountPath(0) == "\\Device\\cache0", "the first device");
  Check(UtilityDeviceMountPath(kMaxUtilityDevices - 1) == "\\Device\\cache7", "the last device");
  Check(UtilityDeviceMountPath(kMaxUtilityDevices).empty(), "past the cap: none");
  Check(UtilityDeviceMountPath(-1).empty(), "a negative index: none");
  const std::filesystem::path root = "data";
  Check(UtilityDeviceHostFolder(root, 1) == std::filesystem::path("data") / "cache" / "cache1", "the host folder");
  Check(UtilityDeviceHostFolder({}, 0).empty(), "no data root: none");
  Check(UtilityDeviceHostFolder(root, 99).empty(), "past the cap: none");
  // Port 1952: the leftovers of a partition that is off: its own folders alone.
  std::set<std::string> there = {"data/cache/cache0", "data/cache/cache7", "data/cache/cache8", "data/cache/shaders", "data/cache", "data/cache/cache"};
  const auto is_folder = [&](const std::filesystem::path &p) { return there.count(p.generic_string()) != 0; };
  int asked = 0;
  const auto remove = [&](const std::filesystem::path &p) { return ++asked, p.generic_string() != "data/cache/cache7" && there.erase(p.generic_string()); };
  Check(RemoveUtilityLeftovers(root, is_folder, remove) == 1 && asked == 2, "two there, one of them cannot be deleted");
  Check(there.size() == 5 && !there.count("data/cache/cache0"), "nothing else goes");
  Check(RemoveUtilityLeftovers({}, [](const auto &) { return true; }, [](const auto &) { return true; }) == 0, "no data root: nothing");
  std::printf("utility_device_rules_test: %s\n", failures ? "FAILED" : "ok");
  return failures ? 1 : 0;
}
