// Port 1269 (MPayne3-nx, 2026-12-26): plume_deko3d_region.h's zeroNewBlock: a block is zeroed whole, or, when the CPU fills
// it, in its first and last 64 KB alone (whole when it has no more than those); nothing past it is touched.
//
// Build: clang++ -std=c++20 -O2 -static tools/tests/cpu_filled_block_test.cpp -o cfb && ./cfb (exit 0: all pass)
#include "../../app/thirdparty/plume/plume_deko3d_region.h"

#include <cstdio>
#include <vector>

int main() {
  int failures = 0;
  constexpr size_t k = plume::kCpuFilledZeroed;
  for (const size_t size : {size_t(4096), k, 2 * k, 2 * k + 4096, 5 * k, size_t(16) << 20})
    for (const bool filled : {false, true}) {
      std::vector<uint8_t> memory(size + 64, 0xAB);
      plume::zeroNewBlock(memory.data(), size, filled);
      bool ok = true;
      for (size_t i = 0; i < size; ++i)
        ok &= memory[i] == (filled && i >= k && i < size - k ? 0xAB : 0);
      for (size_t i = size; i < memory.size(); ++i)
        ok &= memory[i] == 0xAB;
      if (!ok) {
        ++failures;
        std::printf("FAIL: %zu bytes, filled %d\n", size, filled);
      }
    }
  std::printf(failures ? "cpu_filled_block_test: %d FAILED\n" : "cpu_filled_block_test: all pass\n", failures);
  return failures != 0;
}
