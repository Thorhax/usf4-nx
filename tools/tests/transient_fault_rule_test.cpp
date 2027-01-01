// Port 1260 (MPayne3-nx, 2026-12-26): faults on host memory that the kernel's list contradicts (sdk/src/core/
// transient_fault_rule.h), with a pretend thread and kernel. Build and run:
//   clang++ -std=c++20 -O2 -Wall -Isdk/src/core tools/tests/transient_fault_rule_test.cpp -o t && ./t
#include <cstdio>
#include <memory>

#include "transient_fault_rule.h"

using namespace rex::switch_fault;

static int bad = 0;
#define CHECK(c) ((c) ? (void)0 : (void)(++bad, std::printf("FAIL line %d: %s\n", __LINE__, #c)))

int main() {
  // The fault status codes one by one: levels 0 to 3 of translation, access flag and permission; nothing else, and never
  // without the address.
  for (uint32_t dfsc = 0; dfsc < 64; ++dfsc) {
    CHECK(TransientFaultStatus(0x92000040 | dfsc) == (dfsc >= 4 && dfsc < 16));
    CHECK(!TransientFaultStatus(0x92000440 | dfsc));
  }
  // The page: every combination against the rule in words.
  for (int m = 0; m < 16; ++m) {
    const bool mapped = m & 1, r = m & 2, w = m & 4, write = m & 8;
    bool may = false;
    if (mapped && r && !write) may = true;
    if (mapped && r && w && write) may = true;
    CHECK(TransientPageAllows(mapped, r, w, write) == may);
  }

  auto t = std::make_unique<TransientFaults>();
  const uint64_t kA = 0x7000001200, kB = 0x7000001400;
  CHECK(t->Find(kA, false) == nullptr);
  TransientFault* a = t->Find(kA, true);
  TransientFault* b = t->Find(kB, true);
  CHECK(a && b && a != b && t->Find(kA, false) == a && t->Find(kA, true) == a);

  // A fault that stays: exactly kTransientTries more tries, three drops of the translations, then fatal and it stays so.
  uint64_t now = 1000000;
  uint32_t tries = 0, drops = 0;
  while (uint32_t n = TransientFaults::Note(*a, 0x100, 0x2000, now)) {
    CHECK(n == ++tries);
    drops += TransientFlushAt(n);
    now += n > kTransientAtOnce ? kTransientSleepNs + 10000 : 2000;
    if (tries > 2 * kTransientTries) break;
  }
  CHECK(tries == kTransientTries && drops == 3);
  CHECK(now < 1000000000ull);  // well under a second in all
  CHECK(TransientFaults::Note(*a, 0x100, 0x2000, now) == 0);
  CHECK(a->tries == kTransientTries && a->pc == 0x100 && a->address == 0x2000);  // what the report reads

  // Two threads at once: neither puts the other's count back (the peer's one count for all never came to an end here).
  t = std::make_unique<TransientFaults>();
  a = t->Find(kA, true), b = t->Find(kB, true);
  uint32_t rounds = 0;
  for (now = 0; rounds < 3 * kTransientTries; ++rounds, now += 100000) {
    const uint32_t na = TransientFaults::Note(*a, 0x100, 0x2000, now);
    const uint32_t nb = TransientFaults::Note(*b, 0x200, 0x3000, now);
    if (!na || !nb) break;
  }
  CHECK(rounds == kTransientTries);

  // The same instruction and address faults again and again, 45 tries each time, a second apart: never fatal.
  t = std::make_unique<TransientFaults>();
  a = t->Find(kA, true);
  now = 0;
  for (int episode = 0; episode < 1000; ++episode, now += 1000000000ull)
    for (int k = 0; k < 45; ++k, now += 100000) CHECK(TransientFaults::Note(*a, 0x100, 0x2000, now) == uint32_t(k + 1));

  // A real change of access starts from 1.
  CHECK(TransientFaults::Note(*a, 0x104, 0x2000, now) == 1);
  CHECK(TransientFaults::Note(*a, 0x104, 0x2008, now) == 1);

  // More threads than entries: the rest get none (the fault is fatal as before), nobody shares one.
  t = std::make_unique<TransientFaults>();
  int got = 0;
  for (uint64_t i = 0; i < 100; ++i) got += t->Find(0x8000000000 + i * 0x200, true) != nullptr;
  CHECK(got == int(TransientFaults::kCount));
  for (uint64_t i = 0; i < 64; ++i)
    for (uint64_t j = 0; j < i; ++j)
      CHECK(t->Find(0x8000000000 + i * 0x200, false) != t->Find(0x8000000000 + j * 0x200, false));

  // Port 1292: a page's permission given afresh: twice in a fault that stays, never before 0.1 s, once more and early in a block that
  // needed it already; and only for a plain page of the heap.
  int far_block = 0, same_block = 0;
  for (uint32_t n = 1; n <= kTransientTries; ++n) {
    far_block += TransientRepairAt(n, false);
    same_block += TransientRepairAt(n, true);
    if (n < 1000) CHECK(!TransientRepairAt(n, false));
    CHECK(!(TransientRepairAt(n, true) && TransientFlushAt(n)));
  }
  CHECK(far_block == 2 && same_block == 3);
  constexpr uint32_t kHeap = 5;
  CHECK(TransientRepairAllowed(kHeap, kHeap, 0, 3, 0, 0));
  CHECK(!TransientRepairAllowed(kHeap + 1, kHeap, 0, 3, 0, 0));
  for (uint32_t attr = 1; attr < 32; ++attr) CHECK(!TransientRepairAllowed(kHeap, kHeap, attr, 3, 0, 0));
  for (uint32_t perm = 0; perm < 8; ++perm) CHECK(TransientRepairAllowed(kHeap, kHeap, 0, perm, 0, 0) == (perm == 3));
  CHECK(!TransientRepairAllowed(kHeap, kHeap, 0, 3, 1, 0) && !TransientRepairAllowed(kHeap, kHeap, 0, 3, 0, 1));

  std::printf(bad ? "transient_fault_rule_test: FAILED\n" : "transient_fault_rule_test: OK\n");
  return bad != 0;
}
