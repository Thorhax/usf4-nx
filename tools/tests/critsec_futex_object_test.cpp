// Port 1001 (sleeping-dogs-nx, 2026-12-26): host test of a guest critical section's direct futex wait
// (kernel_critsec_direct_futex) when the section's header becomes a kernel object while threads sleep on its word. Enter,
// Leave and the word's rules below mirror xeEnterCriticalSection / WakeCriticalSectionWaiter in xboxkrnl_rtl.cpp, with
// WaitOnAddress for svcWaitForAddress and an auto-reset host event for the kernel object (made with the word's state, as
// XEvent::InitializeNative makes it).
//
//   C:\devkitPro\msys2\clang64\bin\clang++.exe -O2 -std=c++20 -static tools/tests/critsec_futex_object_test.cpp -o out/critsec_futex_object_test.exe -lsynchronization
//   critsec_futex_object_test [old]   ("old": the wait before the port: exit code 3 when a thread is stranded)
#include <windows.h>
#include <synchapi.h>

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <thread>
#include <vector>

namespace {
bool g_new = true;

struct Section {
  volatile uint32_t word = 0;        // header.signal_state
  std::atomic<uint32_t> object{0};   // header.wait_list_flink is the signature
  volatile LONG lock_count = -1;
  std::atomic<uint32_t> owner{0};
  HANDLE event = nullptr;
  std::mutex making;                 // the global critical region GetNativeObject runs in

  void MakeObject() {
    std::lock_guard<std::mutex> lock(making);
    if (object.load()) return;
    event = CreateEventA(nullptr, FALSE, __atomic_load_n(&word, __ATOMIC_ACQUIRE) != 0, nullptr);
    object.store(1, std::memory_order_release);
  }
  bool WaitObject(DWORD ms) { return WaitForSingleObject(event, ms) == WAIT_OBJECT_0; }
  static void WaitWord(volatile uint32_t* w, DWORD ms) {
    uint32_t zero = 0;
    WaitOnAddress(w, &zero, 4, ms);
  }
  void Enter(uint32_t me) {
    if (InterlockedIncrement(&lock_count) != 0) {
      if (!object.load(std::memory_order_acquire)) {
        for (;;) {
          if (g_new && object.load(std::memory_order_acquire)) {
            if (WaitObject(100)) {
              __atomic_store_n(&word, 0u, __ATOMIC_RELAXED);
              break;
            }
          }
          uint32_t seen = __atomic_load_n(&word, __ATOMIC_RELAXED);
          if (seen != 0u) {
            if (__atomic_compare_exchange_n(&word, &seen, 0u, false, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) break;
            continue;
          }
          if (!g_new)
            WaitWord(&word, INFINITE);
          else if (!object.load(std::memory_order_acquire))
            WaitWord(&word, 100);
        }
      } else {
        WaitObject(INFINITE);
      }
    }
    owner.store(me);
  }
  void Leave() {
    owner.store(0);
    if (InterlockedDecrement(&lock_count) != -1) {
      if (!object.load(std::memory_order_acquire)) {
        __atomic_store_n(&word, 1u, __ATOMIC_RELEASE);
        WakeByAddressSingle(const_cast<uint32_t*>(&word));
        return;
      }
      SetEvent(event);
      if (g_new) WakeByAddressAll(const_cast<uint32_t*>(&word));
    }
  }
  ~Section() {
    if (event) CloseHandle(event);
  }
};
}  // namespace

int main(int argc, char** argv) {
  g_new = !(argc > 1 && !std::strcmp(argv[1], "old"));
  constexpr int kThreads = 6, kEnters = 400;
  std::atomic<int> violations{0};
  const auto t0 = std::chrono::steady_clock::now();
  for (int round = 0; round < 150; ++round) {
    Section cs;
    std::atomic<int> inside{0}, finished{0};
    std::vector<std::thread> threads;
    for (int t = 0; t < kThreads; ++t)
      threads.emplace_back([&, t] {
        for (int i = 0; i < kEnters; ++i) {
          cs.Enter(uint32_t(t + 1));
          if (inside.fetch_add(1) != 0) violations.fetch_add(1);
          for (volatile int k = 0; k < 50; k = k + 1) {
          }
          inside.fetch_sub(1);
          cs.Leave();
          if (round % 3 == 0 && t == 0 && i == 40 + round) cs.MakeObject();
        }
        finished.fetch_add(1);
      });
    // One thread holds the section while the others sleep on the word, and the header changes then (rounds not a third).
    if (round % 3) {
      cs.Enter(99);
      const bool alone = inside.fetch_add(1) == 0;
      if (!alone) violations.fetch_add(1);
      std::this_thread::sleep_for(std::chrono::milliseconds(2));
      cs.MakeObject();
      inside.fetch_sub(1);
      cs.Leave();
    }
    for (int ms = 0; finished.load() < kThreads; ++ms) {
      if (ms > 4000) {
        std::printf("%s round %d: %d of %d threads stranded\n", g_new ? "FAIL" : "old ", round, kThreads - finished.load(),
                    kThreads);
        std::fflush(stdout);
        std::_Exit(g_new ? 1 : 3);
      }
      std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    for (auto& t : threads) t.join();
  }
  const auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t0).count();
  std::printf("%s 150 rounds in %lld ms, nobody stranded, %d times two threads inside\n", violations ? "FAIL" : "ok  ",
              static_cast<long long>(ms), violations.load());
  return violations ? 1 : 0;
}
