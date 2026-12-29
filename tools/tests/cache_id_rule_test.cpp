// Port 533 (wwe2k14-nx v1.0.1): rex/filesystem/cache_id_rule.h, the path a read-only file's cache id is keyed by.
//  - On: two devices' same name (two DLC packages' info/catalog.dlc) give two keys, the absolute paths.
//  - Off: the path within the device, as before (the two share one key).
//  - An entry without an absolute path keeps the relative one either way.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/cache_id_rule_test.cpp -o cir && ./cir (exit 0: all pass)
#include "rex/filesystem/cache_id_rule.h"

#include <cstdio>
#include <string>

using rex::filesystem::CacheIdKey;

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
  const std::string rel = "info/catalog.dlc";
  const std::string a = "content/0000000000000001/info/catalog.dlc";
  const std::string b = "content/0000000000000002/info/catalog.dlc";
  Check(CacheIdKey(true, rel, a) == a && CacheIdKey(true, rel, b) == b && CacheIdKey(true, rel, a) != CacheIdKey(true, rel, b),
        "on: two packages' same name are two keys");
  Check(CacheIdKey(false, rel, a) == rel && CacheIdKey(false, rel, b) == rel, "off: the name within the device");
  Check(CacheIdKey(true, rel, std::string()) == rel, "on, no absolute path: the relative one");
  Check(CacheIdKey(false, rel, std::string()) == rel, "off, no absolute path: the relative one");
  if (failures) {
    std::printf("cache_id_rule: %d failed\n", failures);
    return 1;
  }
  std::printf("cache_id_rule: all pass\n");
  return 0;
}
