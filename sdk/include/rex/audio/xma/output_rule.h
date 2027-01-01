// Port 1029 (nfsmw-nx, 2026-12-26; the second idea is NFSMW-Recompiled_ff's, frankyfife): an XMA context's output ring at the
// two ends of a sound. Pure rules: tools/tests/xma_output_rule_test.cpp.
#pragma once

#include <cstdint>
#include <cstring>

namespace rex::audio {

// A title that takes its contexts in turn starts a voice before the decoder's first block is there and plays what the ring
// still holds: about 55 ms of the previous sound. The part of the ring that holds nothing for the game (from the write place
// round to the read place; all of it when they are the same) is zeroed; what is not read yet stays. Offsets in bytes.
inline void ZeroFreePart(uint8_t* ring, uint32_t capacity, uint32_t read, uint32_t write) {
  if (!ring || read >= capacity || write >= capacity) return;
  if (write < read) {
    std::memset(ring + write, 0, read - write);
  } else {
    std::memset(ring + write, 0, capacity - write);
    std::memset(ring, 0, read);
  }
}

// Port 1737: what a pass wrote into the ring, from the write place before it to the one after (the same place: all of it, when it
// wrote at all), as one or two pieces: piece(offset, bytes).
template <typename Piece>
inline void WrittenParts(uint32_t capacity, uint32_t before, uint32_t after, bool wrote, Piece&& piece) {
  if (!wrote || before >= capacity || after > capacity) return;
  if (before < after) {
    piece(before, after - before);
  } else {
    piece(before, capacity - before);
    if (after) piece(0u, after);
  }
}

// A voice whose reader waits for output nobody can make: both inputs empty, the output valid, and neither place moved for
// `limit_ms` while the game keeps asking. One a context.
struct StalledVoice {
  uint32_t context = 0;
  uint32_t read = 0, write = 0;  // (port 1928: zeroes, not ~0: the table of 512 is .bss. Read only once `context` is the one asked about)
  int64_t since_ms = 0;

  bool Stuck(uint32_t asked, uint32_t now_read, uint32_t now_write, bool output_valid, bool any_input, int64_t now_ms,
             int64_t limit_ms) {
    if (asked != context || now_read != read || now_write != write || !output_valid || any_input) {
      *this = {asked, now_read, now_write, now_ms};
      return false;
    }
    if (limit_ms <= 0 || read == write || now_ms - since_ms < limit_ms) return false;
    since_ms = now_ms;
    return true;
  }
};

}  // namespace rex::audio
