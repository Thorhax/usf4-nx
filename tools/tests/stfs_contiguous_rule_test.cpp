// Port 1014: rex/filesystem/stfs_contiguous_rule.h. A file marked contiguous whose run fits the volume and has as many
// blocks as its entry says is listed; anything else is walked (0).
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/stfs_contiguous_rule_test.cpp -o stfs && ./stfs
#include "rex/filesystem/stfs_contiguous_rule.h"

#include <cstdio>

using rex::filesystem::ContiguousBlocks;

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  check(ContiguousBlocks(true, 10, 0x1000, 1, 100) == 1, "one whole block");
  check(ContiguousBlocks(true, 10, 0x1001, 2, 100) == 2, "a byte into the second");
  check(ContiguousBlocks(true, 0, 1, 1, 1) == 1, "the volume's only block");
  check(ContiguousBlocks(false, 10, 0x1000, 1, 100) == 0, "not marked: walked");
  check(ContiguousBlocks(true, 10, 0, 0, 100) == 0, "an empty file: nothing to list");
  check(ContiguousBlocks(true, 98, 0x2000, 2, 100) == 2, "up to the volume's end");
  check(ContiguousBlocks(true, 99, 0x2000, 2, 100) == 0, "one past it: walked");
  check(ContiguousBlocks(true, 10, 0x2000, 3, 100) == 0, "another count than the entry's: walked");
  check(ContiguousBlocks(true, 0xFFFFFF, 0x1000, 1, 0xFFFFFFFF) == 0, "the end-of-chain number is no block");
  check(ContiguousBlocks(true, 0xFFFFFE, 0x1000, 1, 0xFFFFFFFF) == 1, "the block before it is");
  check(ContiguousBlocks(true, 0, 0xFFFFFFFF, 0x100000, 0x100000) == 0x100000, "a 4 GB length does not wrap");
  if (failures == 0) std::printf("stfs_contiguous_rule_test: ok\n");
  return failures ? 1 : 0;
}
