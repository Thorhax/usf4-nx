// Port 1473 (host code round, 2026-12-27): the frames of one render client of the Switch's sound output, linked instead of held in a
// std::queue and a std::stack. A frame is in exactly one of these at any time:
//   queued: delivered by the game, the oldest first           (the lock)
//   unused: free again, the last one given back first         (the lock)
//   spare:  the one the game's next frame goes into           (SubmitFrame's: one at a time, under the runtime's global lock)
//   taken:  this buffer's, not mixed yet, the oldest first    (the output thread's)
//   mixed:  this buffer's, mixed                              (the output thread's)
// Every frame that leaves a list has a null `next`. Port 1473 as first committed (4475b960a) left it standing: the fourth frame taken
// still pointed at the fifth, which stayed queued as well; the lists ran into each other and could close to a ring, and a walk to the end
// of `mixed` then never ended, on the system's core. That walk is gone too (`mixed_last`).
// Test: tools/tests/audio_frame_lists_test.cpp.
#pragma once

#include <atomic>
#include <cstdint>
#include <utility>

namespace rex::audio {

template <class Frame>
class FrameLists {
 public:
  // With the lock held.
  void Queue(Frame* frame) {
    frame->next = nullptr;
    (queued_first_ ? queued_last_->next : queued_first_) = frame;
    queued_last_ = frame;
    Count(1);
    spare_ = unused_;
    if (spare_) unused_ = std::exchange(spare_->next, nullptr);
  }
  void Take(uint32_t at_most) {  // only when none is taken
    for (Frame** end = &taken_; at_most != 0 && (*end = Pop()) != nullptr; end = &(*end)->next) --at_most;
  }
  void Return() {
    if (!mixed_) return;
    mixed_last_->next = unused_;
    unused_ = std::exchange(mixed_, nullptr);
  }
  bool Drop() {
    Frame* const frame = Pop();
    if (!frame) return false;
    frame->next = unused_;
    unused_ = frame;
    return true;
  }

  // Port 1680, with the lock held: the first `most` of the queued ones, the oldest first.
  template <class Each>
  void Look(uint32_t most, const Each& each) const {
    for (const Frame* frame = queued_first_; frame && most != 0; frame = frame->next, --most) each(*frame);
  }

  // SubmitFrame's, without the lock: null when a new frame has to be made.
  Frame* spare() const { return spare_; }

  // The output thread's, without the lock.
  bool any_taken() const { return taken_ != nullptr; }
  Frame* next_taken() const { return taken_; }  // port 1680: what NextTaken gives, or null
  bool any_mixed() const { return mixed_ != nullptr; }
  Frame* NextTaken() {  // (any_taken) it is one of the mixed ones from here on
    Frame* const frame = taken_;
    taken_ = frame->next;
    if (!mixed_) mixed_last_ = frame;
    frame->next = mixed_;
    mixed_ = frame;
    return frame;
  }

  // From any thread: a number to go by, nothing is read on its word.
  uint32_t queued() const { return queued_count_.load(std::memory_order_relaxed); }

  // Nobody uses them any more.
  template <class Delete>
  void Clear(const Delete& free) {
    for (Frame** list : {&queued_first_, &unused_, &spare_, &taken_, &mixed_}) {
      while (Frame* const frame = *list) {
        *list = frame->next;
        free(frame);
      }
    }
    queued_count_.store(0, std::memory_order_relaxed);
  }

 private:
  Frame* Pop() {
    Frame* const frame = queued_first_;
    if (frame) {
      queued_first_ = std::exchange(frame->next, nullptr);
      Count(-1);
    }
    return frame;
  }
  void Count(int by) {  // written under the lock only
    queued_count_.store(queued_count_.load(std::memory_order_relaxed) + uint32_t(by), std::memory_order_relaxed);
  }

  Frame* queued_first_ = nullptr;
  Frame* queued_last_ = nullptr;  // (of a queue that is not empty)
  std::atomic<uint32_t> queued_count_{0};
  Frame* unused_ = nullptr;
  Frame* spare_ = nullptr;
  Frame* taken_ = nullptr;
  Frame* mixed_ = nullptr;
  Frame* mixed_last_ = nullptr;  // (when there are mixed ones) the first one mixed
};

}  // namespace rex::audio
