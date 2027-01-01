// Port 592 (2026-12-08; Theft4-NX U45, ffaa3ac): sdk/src/system/wait_registry.cpp's object notes and its reading of a
// guest RTL_CRITICAL_SECTION around its event (big-endian words at +16 LockCount, +20 RecursionCount, +24 OwningThread).
//   clang++ -std=c++23 -O2 -static -I sdk/include -I sdk/thirdparty/fmt/include -I sdk/thirdparty/spdlog/include \
//     tools/tests/wait_registry_critsec_test.cpp sdk/src/system/wait_registry.cpp
//     -o wrc.exe && ./wrc.exe
#include <rex/system/wait_registry.h>
#include <rex/thread.h>

#include <cstdio>
#include <cstring>

namespace wr = rex::system::waitreg;
uint32_t rex::thread::current_thread_system_id() { return 7; }  // threading.cpp's: not under test here

// xobject.cpp's (port 167): not under test here.
void rex::system::waitreg::WaitGuestCallers(uint32_t out[5]) {
  for (int i = 0; i < 5; ++i)
    out[i] = 0;
}

static int g_failed = 0;
#define CHECK(c)                                                  \
  do {                                                            \
    if (!(c)) {                                                   \
      std::printf("FAIL line %d: %s\n", __LINE__, #c);            \
      ++g_failed;                                                 \
    }                                                             \
  } while (0)

static void put_be32(uint8_t *p, uint32_t v) {
  p[0] = uint8_t(v >> 24);
  p[1] = uint8_t(v >> 16);
  p[2] = uint8_t(v >> 8);
  p[3] = uint8_t(v);
}

int main() {
  alignas(16) uint8_t page[0x1000] = {};
  uint8_t *cs = page + 0x100;  // the event (dispatcher header) at the section's start
  put_be32(cs + 16, 1);            // LockCount: held, one waiter
  put_be32(cs + 20, 1);            // RecursionCount
  put_be32(cs + 24, 0x80123400u);  // OwningThread (a KTHREAD)

  wr::CritSecView v = wr::ReadCriticalSection(0x40001100u, cs);
  CHECK(v.read && v.fits && v.lock_count == 1 && v.recursion == 1 && v.owner == 0x80123400u);
  // free: -1, 0, 0
  put_be32(cs + 16, 0xFFFFFFFFu);
  put_be32(cs + 20, 0);
  put_be32(cs + 24, 0);
  v = wr::ReadCriticalSection(0x40001100u, cs);
  CHECK(v.read && !v.fits && v.lock_count == -1 && v.recursion == 0 && v.owner == 0);
  // not a section's layout (an event alone with other data after it)
  put_be32(cs + 16, 0xDEADBEEFu);
  put_be32(cs + 20, 0x7FFFFFFFu);
  put_be32(cs + 24, 5);
  v = wr::ReadCriticalSection(0x40001100u, cs);
  CHECK(v.read && !v.fits);
  // the words would cross into the next guest page: not read; no address: not read
  CHECK(!wr::ReadCriticalSection(0x40001FE8u, cs).read);
  CHECK(wr::ReadCriticalSection(0x40001FE4u, cs).read);  // the last start whose 28 bytes stay on the page
  CHECK(!wr::ReadCriticalSection(0, cs).read);
  CHECK(!wr::ReadCriticalSection(0x40001100u, nullptr).read);

  // the notes: off unless both switches are on; a wait's object is seen by CopyWaits, cleared by the next Begin
  CHECK(!wr::ObjectNotesOn());
  wr::g_on.store(true);
  CHECK(!wr::ObjectNotesOn());
  wr::g_objects_on.store(true);
  CHECK(wr::ObjectNotesOn());
  wr::Begin(0xF8000010u, 2, 1, wr::kWaitOne, -1);
  wr::NoteObjectSlow(0x40001100u, cs, 0x80123400u);
  wr::WaitView views[4];
  size_t n = wr::CopyWaits(views, 4);
  CHECK(n == 1 && views[0].handle == 0xF8000010u && views[0].object_guest == 0x40001100u &&
        views[0].object_host == cs);
  wr::End();
  CHECK(wr::CopyWaits(views, 4) == 0);
  wr::Begin(0xF8000014u, 2, 1, wr::kWaitOne, -1);
  n = wr::CopyWaits(views, 4);
  CHECK(n == 1 && views[0].object_guest == 0 && views[0].object_host == nullptr);
  wr::End();
  // this thread's KTHREAD is known now (its host handle is 0 off the Switch: 0 either way); an unknown one: 0
  CHECK(wr::HostThreadOfKthread(0x80999900u) == 0);
  CHECK(wr::HostThreadOfKthread(0) == 0);

  if (g_failed == 0)
    std::printf("wait_registry_critsec_test: PASS\n");
  return g_failed ? 1 : 0;
}
