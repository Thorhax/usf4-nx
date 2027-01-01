// Port 1500 (2026-12-27): a thread that ends gives its slot of the wait registry back (sdk/src/system/wait_registry.cpp):
// many more threads than there are slots, one after the other and side by side, each found while it waits, none after.
// (That the Switch's compiler keeps the destructor: thread_local_end_test.py.)
//   clang++ -std=c++23 -O2 -static -I sdk/include -I sdk/thirdparty/fmt/include -I sdk/thirdparty/spdlog/include \
//     tools/tests/wait_registry_slots_test.cpp sdk/src/system/wait_registry.cpp
//     -o wrs.exe && ./wrs.exe
#include <rex/system/wait_registry.h>
#include <rex/thread.h>

#include <atomic>
#include <cstdio>
#include <thread>
#include <vector>

namespace wr = rex::system::waitreg;
uint32_t rex::thread::current_thread_system_id() {  // (threading.cpp's, for this test: one a thread)
  static std::atomic<uint32_t> next{0};
  thread_local const uint32_t id = ++next;
  return id;
}
void rex::system::waitreg::WaitGuestCallers(uint32_t out[5]) {
  for (int i = 0; i < 5; ++i) out[i] = 0;
}

static int g_failed = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL line %d: %s\n", __LINE__, #c); ++g_failed; } } while (0)

int main() {
  wr::g_on = true, wr::g_objects_on = true;
  static wr::WaitView v[512];
  // One after the other, every one with the same KTHREAD address, as a game that makes and ends a loader thread.
  uint32_t found = 0, named = 0;
  for (uint32_t i = 1; i <= 1000; ++i) {
    std::thread([&] {
      wr::Begin(i, 2, 1, wr::kWaitOne, -1);
      wr::NoteObjectSlow(0, nullptr, 0x80123400u);
      found += wr::CopyWaits(v, 512) == 1 && v[0].handle == i;
      named += wr::HostThreadOfKthread(0x80123400u) == v[0].host_thread;
      wr::End();
      found += wr::CopyWaits(v, 512) == 0;
    }).join();
    if (i == 1 || i == 1000) CHECK(wr::HostThreadOfKthread(0x80123400u) == 0);  // it has ended
  }
  CHECK(found == 2000);
  CHECK(named == 1000);
  // Side by side: 200 at a time, five times over; a thread that ends inside a wait is not listed either.
  for (int round = 0; round < 5; ++round) {
    std::atomic<int> in{0};
    std::atomic<bool> go{false};
    std::vector<std::thread> t;
    for (int i = 0; i < 200; ++i)
      t.emplace_back([&, i] {
        wr::Begin(uint32_t(1000 + i), 2, 1, wr::kWaitOne, -1);
        ++in;
        while (!go) std::this_thread::yield();
        if (i & 1) wr::End();
      });
    while (in != 200) std::this_thread::yield();
    CHECK(wr::CopyWaits(v, 512) == 200);
    go = true;
    for (auto& x : t) x.join();
    CHECK(wr::CopyWaits(v, 512) == 0);
  }
  std::printf("%s\n", g_failed ? "FAILED" : "ok: 2000 threads over 256 slots, each listed while it waited, none after its end");
  return g_failed != 0;
}
