// Port 1002 (2026-12-26): host test of sdk/include/rex/system/guest_wait_priority.h: the host priority a guest thread takes
// from its guest priority and from the main thread's semaphore, and the choice of that semaphore.
//
//   C:\devkitPro\msys2\clang64\bin\clang++.exe -std=c++20 -O2 -static -I sdk/include tools/tests/guest_wait_priority_test.cpp -o out/guest_wait_priority_test.exe
#include <cstdio>

#include <rex/system/guest_wait_priority.h>

using namespace rex::system;

static int g_failures = 0;
static void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  if (!ok) ++g_failures;
}

int main() {
  const GuestWaitPriorityKeys off{0, 16, 0}, both{0x39, 16, 0x3A};
  bool same = true;
  for (int own = 0x1C; own <= 0x3B; ++own)
    for (int guest = -16; guest <= 64; ++guest)
      for (int chain = 0; chain < 2; ++chain) same &= GuestWaitHostPriority(off, own, guest, chain != 0) == own;
  Check(same, "keys off: every thread keeps its own");
  Check(GuestWaitHostPriority(both, 0x3B, 0, false) == 0x3B, "guest priority 0: its own");
  Check(GuestWaitHostPriority(both, 0x3B, 1, false) == 0x39 && GuestWaitHostPriority(both, 0x3B, 16, false) == 0x39,
        "guest priority 1-16: raised");
  Check(GuestWaitHostPriority(both, 0x3B, 17, false) == 0x3B && GuestWaitHostPriority(both, 0x3B, 59, false) == 0x3B,
        "above the limit: its own");
  Check(GuestWaitHostPriority(both, 0x3B, -2, false) == 0x3B, "below normal: its own");
  Check(GuestWaitHostPriority(both, 0x3B, 0, true) == 0x3A, "frame chain: raised");
  Check(GuestWaitHostPriority(both, 0x3B, 5, true) == 0x39, "both reasons: the higher of the two");
  bool never_lower = true;
  for (int own = 0x1C; own <= 0x3B; ++own)
    for (int guest = -16; guest <= 64; ++guest)
      for (int chain = 0; chain < 2; ++chain) never_lower &= GuestWaitHostPriority(both, own, guest, chain != 0) <= own;
  Check(never_lower, "no thread is ever lowered below its own");

  {
    MostWaitedObject m;
    uint64_t chosen = 0;
    int choices = 0;
    // One semaphore a frame (7), another now and then (9).
    for (uint32_t i = 0; i < 2 * MostWaitedObject::kEvery; ++i)
      if (const uint64_t c = m.Note(i % 5 == 4 ? 9 : 7)) chosen = c, ++choices;
    Check(chosen == 7 && choices == 2, "the object waited on most, once every 600 waits");
    for (uint32_t i = 0; i < MostWaitedObject::kEvery; ++i)
      if (const uint64_t c = m.Note(i % 5 == 4 ? 7 : 9)) chosen = c;
    Check(chosen == 9, "counted from nothing each time: the new one once it is waited on more");
  }
  {
    MostWaitedObject m;  // more objects than places: many waited on once, one often
    uint64_t chosen = 0;
    for (uint32_t i = 0; i < MostWaitedObject::kEvery; ++i)
      if (const uint64_t c = m.Note(i % 3 == 0 ? 5 : 1000 + i)) chosen = c;
    Check(chosen == 5, "more objects than places: the often waited one keeps its place");
  }
  std::printf("%s\n", g_failures ? "FAILED" : "ALL OK");
  return g_failures ? 1 : 0;
}
