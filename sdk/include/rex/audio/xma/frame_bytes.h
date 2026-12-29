// Port 1687 (host code round 2, 2026-12-27): an XMA frame's bytes, out of the packet it starts in and the one it goes on in. Every frame, of some 300
// bytes, was taken out of a copy of both packets' data (2 KB read, 4 KB written, half of that zeros when it did not go on). Pure, so a test runs it
// against the old way (tools/tests/frame_bytes_test.cpp).
#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace rex::audio::xma {

// The bytes that hold the `bits` bits (at least 1) from bit `start` of `data`, or of `next` behind its `data_bytes`: into `out`, the bits outside the
// frame 0, and `padding` zeros behind them as far as `out_bytes` goes. `next` null, or not long enough (also `data_bytes`): zeros in its place.
// Returns the bits before the frame in its first byte.
inline uint32_t TakeFrame(uint8_t* out, size_t out_bytes, const uint8_t* data, const uint8_t* next, size_t data_bytes, uint32_t start, uint32_t bits,
                          size_t padding) {
  const uint32_t lead = start & 7;
  const size_t at = start >> 3, bytes = (lead + bits + 7) >> 3;
  const size_t here = at < data_bytes ? std::min(bytes, data_bytes - at) : 0;
  if (here) std::memcpy(out, data + at, here);
  if (here < bytes) {
    const size_t rest = bytes - here, from = at + here - data_bytes;
    if (next && from + rest <= data_bytes)
      std::memcpy(out + here, next + from, rest);
    else
      std::memset(out + here, 0, rest);
  }
  out[0] &= uint8_t(0xFF >> lead);
  out[bytes - 1] &= uint8_t(0xFF << ((0u - lead - bits) & 7));
  if (bytes < out_bytes) std::memset(out + bytes, 0, std::min(padding, out_bytes - bytes));
  return lead;
}

}  // namespace rex::audio::xma
