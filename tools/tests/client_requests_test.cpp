// Port 1682: rex/audio/client_requests.h against the semaphore it stands for: rule by rule beside a plain count, and with threads: every
// unit released is taken once, no wake-up is lost (a sleeping worker has no timeout here), also when the worker takes the client over
// while the device is releasing.
// Build: clang++ -std=c++23 -O2 -static -I sdk/include -I sdk/thirdparty/fmt/include -I sdk/thirdparty/spdlog/include -DFMT_HEADER_ONLY=1 tools/tests/client_requests_test.cpp -o client_requests_test.exe
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <random>
#include <thread>

#include <rex/audio/client_requests.h>

namespace {
// The real objects' stand-ins: a count and an auto-reset flag under a mutex.
struct Object {
  std::mutex mutex;
  std::condition_variable changed;
  uint32_t count = 0, most = 1;
  bool Give(uint32_t n) {
    std::lock_guard lock(mutex);
    if (n > most - count) return false;
    count += n;
    changed.notify_all();
    return true;
  }
  bool Take(std::chrono::milliseconds timeout) {
    std::unique_lock lock(mutex);
    if (!changed.wait_for(lock, timeout, [&] { return count > 0; })) return false;
    --count;
    return true;
  }
};
struct Sem final : rex::thread::Semaphore {
  Object o;
  Sem(uint32_t n, uint32_t most) { o.count = n, o.most = most; }
  bool Release(int n, int*) override { return o.Give(uint32_t(n)); }
  void* native_handle() const override { return nullptr; }
  void* posix_wait_handle() override { return &o; }
};
struct Ev final : rex::thread::Event {
  Object o;
  void Set() override { o.Give(1); }  // (refused when set already: the same)
  void Reset() override {}
  void Pulse() override {}
  void* native_handle() const override { return nullptr; }
  void* posix_wait_handle() override { return &o; }
};
void Check(bool ok, const char* what) {
  if (ok) return;
  std::printf("FAILED: %s\n", what);
  std::exit(1);
}
}  // namespace

rex::thread::WaitResult rex::thread::Wait(WaitHandle* handle, bool, std::chrono::milliseconds timeout) {
  return static_cast<Object*>(handle->posix_wait_handle())->Take(timeout) ? WaitResult::kSuccess : WaitResult::kTimeout;
}

int main() {
  using rex::audio::ClientRequests;
  using namespace std::chrono_literals;
  std::mt19937 rng(1682);

  // One thread: the count, the refusals, the worker's bit, the take-over with units in it, the end.
  for (int round = 0; round < 3000; ++round) {
    const uint32_t most = 1 + rng() % 12;
    ClientRequests r(std::make_unique<Sem>(0, most), most);
    Ev wake;
    uint32_t count = 0;
    bool own = false, asleep = false;
    for (int step = 0; step < 60; ++step) {
      switch (rng() % 8) {
        case 0:
          if (!own) r.Adopt(&wake), own = true;
          break;
        case 1:
          r.Drain(), count = 0;
          break;
        case 2:
        case 3:
        case 4: {
          const uint32_t n = 1 + rng() % 4;
          int previous = -1;
          const bool fits = count + n <= most;
          Check(r.Release(int(n), &previous) == fits, "a release is taken or refused as the semaphore does");
          if (fits) {
            if (own) Check(previous == int(count), "the count before");
            count += n;
            const bool woken = wake.o.Take(0ms);
            Check(woken == (own && asleep), "the worker is woken exactly when it sleeps");
            asleep = false;
          }
          break;
        }
        default:
          if (own) {
            const bool took = r.TakeOrSleep();
            Check(took == (count > 0), "a unit is taken when there is one");
            count -= took;
            asleep = !took;
          } else {
            const bool took = rex::thread::Wait(r.shared(), false, 0ms) == rex::thread::WaitResult::kSuccess;
            Check(took == (count > 0), "worker 0 takes from the real semaphore");
            count -= took;
          }
      }
    }
  }

  // Two threads: a device that gives 1 at a time (again when the queue is full), a worker that comes in while it does.
  for (int round = 0; round < 300; ++round) {
    const uint32_t most = 1 + rng() % 8, units = 3000;
    ClientRequests r(std::make_unique<Sem>(0, most), most);
    Ev wake;
    const unsigned delay = rng() % 2000;
    std::thread device([&] {
      for (uint32_t i = 0; i < units; ++i) {
        while (!r.Release(1, nullptr)) std::this_thread::yield();
      }
    });
    for (unsigned i = 0; i < delay; ++i) std::atomic_signal_fence(std::memory_order_seq_cst);
    r.Adopt(&wake);
    uint32_t taken = 0, sleeps = 0;
    while (taken < units) {
      if (r.TakeOrSleep()) {
        ++taken;
      } else {
        ++sleeps;
        Check(rex::thread::Wait(&wake, true, 5000ms) == rex::thread::WaitResult::kSuccess, "a wake-up was lost");
      }
    }
    device.join();
    Check(!r.TakeOrSleep(), "no unit is taken twice");
  }

  // A pause sets the same event: the worker comes back without a unit, and the next request still wakes it.
  ClientRequests r(std::make_unique<Sem>(0, 8), 8);
  Ev wake;
  r.Adopt(&wake);
  Check(!r.TakeOrSleep(), "nothing yet");
  wake.Set();
  Check(wake.o.Take(0ms) && !r.TakeOrSleep(), "woken for a pause");
  Check(r.Release(1, nullptr) && wake.o.Take(0ms) && r.TakeOrSleep(), "the request after the pause");
  std::puts("client_requests_test: ok");
  return 0;
}
