// Port 1012: rex/kernel/xboxkrnl/iosb_store.h. The count and the status land in both orders and a null block is left
// alone; and a thread that waits for the status then always reads the count that belongs to it.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/iosb_store_test.cpp -o iosb && ./iosb
#include "rex/kernel/xboxkrnl/iosb_store.h"

#include <atomic>
#include <cstdio>
#include <thread>

using rex::kernel::xboxkrnl::StoreIoStatus;

// X_IO_STATUS_BLOCK's two fields, as single stores the other thread may read.
struct Field {
  std::atomic<uint32_t> v{0};
  void operator=(uint32_t x) { v.store(x, std::memory_order_relaxed); }
};
struct Block {
  Field status, information;
};

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  StoreIoStatus<Block>(nullptr, 0, 5, true);
  StoreIoStatus<Block>(nullptr, 0, 5, false);
  for (bool last : {false, true}) {
    Block b;
    StoreIoStatus(&b, 0xC0000011u, 77, last);
    check(b.status.v == 0xC0000011u && b.information.v == 77, "both stored");
  }
  static Block shared;
  std::atomic<uint32_t> seen{0};
  uint32_t wrong = 0;
  constexpr uint32_t kRounds = 200000;
  std::thread reader([&] {
    for (uint32_t i = 1; i <= kRounds; ++i) {
      while (shared.status.v.load(std::memory_order_acquire) != i) {}
      wrong += shared.information.v.load(std::memory_order_relaxed) != i * 3;
      seen.store(i, std::memory_order_release);
    }
  });
  for (uint32_t i = 1; i <= kRounds; ++i) {
    StoreIoStatus(&shared, i, i * 3, true);
    while (seen.load(std::memory_order_acquire) != i) {}
  }
  reader.join();
  check(wrong == 0, "the count seen with its status");
  if (failures == 0) std::printf("iosb_store_test: ok\n");
  return failures ? 1 : 0;
}
