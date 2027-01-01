/**
 * Port 1682 (host code round 2, 2026-12-27): a render client's requests for frames, as the client's own worker waits for them.
 *
 * The device releases a client's semaphore once for every frame it has played, 187 times a second, and the client's worker (port 472)
 * waited for that semaphore and its own wake event (pause, shutdown) together. A wait on two objects takes both objects' mutexes, puts
 * itself down in both, waits on a condition of its own and takes it all back; the release found it there, took the semaphore's mutex and
 * then the wait's. Here the count is one word that the worker takes from and the device adds to, with a bit that says the worker sleeps:
 * it then sleeps on its wake event alone, which a request sets as a pause or a shutdown does.
 *
 * The rules are the semaphore's: never more than its maximum (a release that would pass it is refused and changes nothing), a unit is
 * taken once, a release wakes the worker if it sleeps. Until the worker runs (Adopt), and for a client without one, everything goes to
 * the real semaphore, which worker 0 waits on with all the others.
 * Header only; tools/tests/client_requests_test.cpp.
 */
#pragma once

#include <atomic>
#include <cstdint>
#include <memory>
#include <utility>

#include <rex/thread.h>

namespace rex::audio {

class alignas(64) ClientRequests final : public rex::thread::Semaphore {
 public:
  ClientRequests(std::unique_ptr<rex::thread::Semaphore> shared, uint32_t most) : shared_(std::move(shared)), most_(most) {}

  // The device's side (and RegisterClient's: a whole queue at once).
  bool Release(int n, int* previous) override {
    if (!(word_.load(std::memory_order_relaxed) & kOwn)) [[unlikely]] return ReleaseShared(n, previous);  // (never unset)
    return Give(n, previous);
  }

  // The worker's side. Adopt: from here on the units are the worker's (its thread's first step).
  void Adopt(rex::thread::Event* wake) {
    wake_ = wake;
    word_.fetch_or(kOwn, std::memory_order_seq_cst);
    MoveShared();
  }
  // One unit; without one the worker is down as asleep, and waits for its wake event next.
  bool TakeOrSleep() {
    uint32_t w = word_.load(std::memory_order_relaxed);
    uint32_t next;
    do {
      next = (w & kCount) ? (w - 1) & ~kAsleep : w | kAsleep;
    } while (!word_.compare_exchange_weak(w, next, std::memory_order_seq_cst, std::memory_order_relaxed));
    return (w & kCount) != 0;
  }

  // The client is gone: its units with it.
  void Drain() {
    while (rex::thread::Wait(shared_.get(), false, std::chrono::milliseconds(0)) == rex::thread::WaitResult::kSuccess) {
    }
    word_.fetch_and(~kCount, std::memory_order_seq_cst);
  }

  // Worker 0's list and its kin see the real semaphore.
  rex::thread::Semaphore* shared() const { return shared_.get(); }
  void* native_handle() const override { return shared_->native_handle(); }
  void* posix_wait_handle() override { return shared_->posix_wait_handle(); }

 private:
  static constexpr uint32_t kOwn = 1u << 31, kAsleep = 1u << 30, kCount = kAsleep - 1;

  [[gnu::always_inline]] bool Give(int n, int* previous) {
    uint32_t w = word_.load(std::memory_order_relaxed);
    uint32_t next;
    do {
      if (n < 1 || uint32_t(n) > most_ - (w & kCount)) [[unlikely]] return false;
      next = (w + uint32_t(n)) & ~kAsleep;
    } while (!word_.compare_exchange_weak(w, next, std::memory_order_seq_cst, std::memory_order_relaxed));
    if (previous) *previous = int(w & kCount);
    if (w & kAsleep) wake_->Set();
    return true;
  }

  // (The bit is set before the units are moved, and looked at again after a unit was given: one of the two sees the other.)
  [[gnu::noinline, gnu::cold]] bool ReleaseShared(int n, int* previous) {
    const bool released = shared_->Release(n, previous);
    if (word_.load(std::memory_order_seq_cst) & kOwn) MoveShared();
    return released;
  }
  // (not gnu::cold: Adopt always calls it, and a caller that must call something cold counts as cold itself, here the worker's loop)
  [[gnu::noinline]] void MoveShared() {
    while (rex::thread::Wait(shared_.get(), false, std::chrono::milliseconds(0)) == rex::thread::WaitResult::kSuccess) Give(1, nullptr);
  }

  std::atomic<uint32_t> word_{0};
  const uint32_t most_;
  rex::thread::Event* wake_ = nullptr;  // written before kOwn is
  const std::unique_ptr<rex::thread::Semaphore> shared_;
};

}  // namespace rex::audio
