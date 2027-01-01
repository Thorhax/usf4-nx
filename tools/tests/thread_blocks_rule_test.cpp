// Port 1261 (MPayne3-nx, 2026-12-26): a new thread waits for the kernel's memory blocks (rex/ui/thread_blocks_rule.h), with a
// pretend kernel. Build and run:
//   clang++ -std=c++20 -O2 -Wall -Isdk/include tools/tests/thread_blocks_rule_test.cpp -o t && ./t
#include <cstdio>

#include "rex/ui/thread_blocks_rule.h"

using namespace rex::ui;

static int bad = 0;
#define CHECK(c) ((c) ? (void)0 : (void)(++bad, std::printf("FAIL line %d: %s\n", __LINE__, #c)))

struct Kernel {
  int refusals;     // creations refused before one succeeds
  uint32_t answer;  // what a refused one gets
  int creates = 0;
  int64_t slept = 0;
};

static uint32_t Run(Kernel& k, bool wait, std::atomic<bool>& vain, uint32_t* waits) {
  return CreateThreadWaitingForBlocks(
      wait, vain, waits, [&]() -> uint32_t { return k.creates++ < k.refusals ? k.answer : 0; },
      [&](int64_t ns) { k.slept += ns; });
}

int main() {
  std::atomic<bool> vain{false};
  uint32_t waits = 99;
  {  // made at once: one creation, no wait
    Kernel k{0, 0xCE01};
    CHECK(Run(k, true, vain, &waits) == 0 && waits == 0 && k.creates == 1 && k.slept == 0 && !vain);
  }
  {  // the blocks come back after 1.2 s
    Kernel k{12, 0xCE01};
    CHECK(Run(k, true, vain, &waits) == 0 && waits == 12 && k.creates == 13 && k.slept == 1200000000 && !vain);
  }
  {  // another failure (out of memory, the thread limit) is not waited for
    Kernel k{12, 0xD001};
    CHECK(Run(k, true, vain, &waits) == 0xD001 && waits == 0 && k.creates == 1 && !vain);
  }
  {  // the key off: as before
    Kernel k{12, 0xCE01};
    CHECK(Run(k, false, vain, &waits) == 0xCE01 && waits == 0 && k.creates == 1 && !vain);
  }
  {  // never: 5 s, then the answer; the next try waits 200 ms; a success makes the waits long again
    Kernel k{1 << 30, 0xCE01};
    CHECK(Run(k, true, vain, &waits) == 0xCE01 && waits == 50 && k.slept == 5000000000 && vain);
    k.slept = 0;
    CHECK(Run(k, true, vain, &waits) == 0xCE01 && waits == 2 && k.slept == 200000000 && vain);
    Kernel back{1, 0xCE01};
    CHECK(Run(back, true, vain, &waits) == 0 && waits == 1 && !vain);
  }
  {  // a different failure ends the wait with that answer
    std::atomic<bool> v{false};
    int n = 0;
    CHECK(CreateThreadWaitingForBlocks(true, v, &waits, [&]() -> uint32_t { return ++n < 4 ? 0xCE01 : 0xD001; },
                                       [](int64_t) {}) == 0xD001 && waits == 3 && !v);
  }
  std::printf(bad ? "thread_blocks_rule_test: FAILED\n" : "thread_blocks_rule_test: OK\n");
  return bad != 0;
}
