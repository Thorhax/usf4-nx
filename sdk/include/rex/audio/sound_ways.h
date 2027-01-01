/**
 * Host code round 2 (2026-12-27, ports 1680 to 1689): how often the sound's short ways are taken, for the 10 s report ("[sound]", written
 * beside "[xma]" by xma_decoder.cpp). Plain counts with one writer each: a load and a store, no atomic addition. Header only.
 */
#pragma once

#include <atomic>
#include <cstdint>

namespace rex::audio {

class WayCount {
 public:
  void Add(uint32_t n = 1) { count_.store(count_.load(std::memory_order_relaxed) + n, std::memory_order_relaxed); }  // (its one writer)
  uint32_t SinceLast() {  // (the report's)
    const uint32_t now = count_.load(std::memory_order_relaxed), was = seen_;
    seen_ = now;
    return now - was;
  }

 private:
  std::atomic<uint32_t> count_{0};
  uint32_t seen_ = 0;
};

// The sound output thread's (port 1680).
struct alignas(64) OutputWays {
  WayCount direct[3];  // frames folded straight to 16-bit samples: the front pair alone, with the rears, whole
  WayCount folded;     // frames folded by conversion.h's loops: several clients, a gain, a sample that is not finite
  WayCount events;     // turns ended by the device's event
  WayCount quiet;      // turns without it: no request to the audio service
};
inline constinit OutputWays g_output_ways;

}  // namespace rex::audio
