// Port 1030 (Street12-NX, JohnJames29, 2026-12-26): an output buffer the device gave back whose frames the game has not all
// made yet. It went out with silence in the hole although the device still played the other two (42 ms); it may wait a little
// for them. Also the rule for the thread that kicks XMA contexts. Pure: tools/tests/late_fill_test.cpp.
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace rex::audio {

// The waiting buffers, oldest first. kBuffers: how many the device has in all.
template <size_t kBuffers>
class LateBuffers {
 public:
  // A buffer came back. False: fill it now. It waits when its frames are not there, or when an older one waits already (the
  // sound must stay in order). limit 0: never.
  bool Hold(size_t index, uint64_t now, uint64_t limit, bool ready) {
    if (limit == 0 || (count_ == 0 && ready) || count_ == kBuffers) return false;
    late_[count_++] = {index, now};
    return true;
  }

  // The oldest one when it is to be filled now: its frames came, it waited long enough, or all of them wait (the device
  // plays nothing any more).
  bool Take(uint64_t now, uint64_t limit, bool ready, size_t* index) {
    if (count_ == 0 || !(ready || count_ == kBuffers || now - late_[0].since >= limit)) return false;
    *index = late_[0].index;
    --count_;
    for (size_t i = 0; i < count_; ++i) late_[i] = late_[i + 1];
    return true;
  }

  size_t count() const { return count_; }

 private:
  struct Late {
    size_t index = 0;
    uint64_t since = 0;
  };
  std::array<Late, kBuffers> late_{};
  size_t count_ = 0;
};

// A render client keeps a buffer waiting only while it plays: one that gave nothing for two buffers is idle.
constexpr bool ClientReady(size_t queued, uint32_t missing_run, uint32_t frames_per_buffer) {
  return queued >= frames_per_buffer || missing_run >= 2 * frames_per_buffer;
}

// The Horizon priority (a lower number runs first) a thread gets from audio_xma_kick_thread_priority: 0, its own stays. Never
// lowered, and never raised on the system core (the console's own services run there).
constexpr int KickThreadPriority(int wanted, int current, unsigned core_mask) {
  if (wanted < 0x1C || wanted > 0x3B || current < 0 || current <= wanted || (core_mask & 8u)) return 0;
  return wanted;
}

}  // namespace rex::audio
