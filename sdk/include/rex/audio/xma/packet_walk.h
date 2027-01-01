// Port 1475 (host code round, 2026-12-27): the frames of an XMA packet, walked without a bit stream object, and the bits an XMO tag is in
// (rex/filesystem/xmo.h), read as runs. Asked for every frame that is decoded.
//
// Before, the walk made three to six calls into rex/stream.h's BitStream a frame of the packet (and read up to 6 bytes past a packet for a
// header in its last bits); the tag's 72 bits were written down one by one as positions and then fetched one by one, about 1,000
// instructions a frame. The same results: tools/tests/xma_packet_walk_test.cpp holds both against the forms before.
#pragma once

#include <algorithm>
#include <cstdint>
#include <cstring>

#include <rex/audio/xma/helpers.h>
#include <rex/types.h>

namespace rex::audio {

struct kPacketInfo {
  uint8_t frame_count_ = 0;
  uint8_t current_frame_ = 0;
  uint32_t current_frame_size_ = 0;

  bool isLastFrameInPacket() const {
    return frame_count_ == 0 || current_frame_ == frame_count_ - 1;
  }
};

namespace xma {

inline constexpr uint32_t kWalkPacketBytes = 2048;
inline constexpr uint32_t kWalkPacketBits = kWalkPacketBytes * 8;
inline constexpr uint32_t kWalkFrameHeaderBits = 15;

// Bits [from, from + count) of a packet, the first the highest: 1 to 57 of them, all inside the packet. No byte outside it is read.
inline uint64_t PacketBits(const uint8_t* packet, uint32_t from, uint32_t count) {
  const uint32_t byte = std::min(from >> 3, kWalkPacketBytes - 8);
  uint64_t word;
  std::memcpy(&word, packet + byte, 8);
  return (rex::byte_swap(word) << (from - byte * 8)) >> (64 - count);
}

// XmaContext::GetPacketInfo's rule.
inline kPacketInfo WalkPacket(const uint8_t* packet, uint32_t frame_offset) {
  kPacketInfo info = {};
  const uint32_t first = GetPacketFrameOffset(packet);
  if (frame_offset < first) info.current_frame_size_ = first - frame_offset;

  bool terminated = false;
  for (uint32_t at = std::min(first, kWalkPacketBits);;) {
    const uint32_t remaining = kWalkPacketBits - at;
    if (remaining < kWalkFrameHeaderBits) {
      // A header that starts here may continue in the next packet. Counting it
      // avoids marking the previous frame as the last one and skipping this one.
      // Decode will join both fragments to get its full size.
      if (remaining && (!IsPacketXma2Type(packet) || info.frame_count_ < GetPacketFrameCount(packet))) {
        if (at == frame_offset) info.current_frame_ = info.frame_count_;
        info.frame_count_++;
      }
      break;
    }
    const uint32_t frame_size = uint32_t(PacketBits(packet, at, kWalkFrameHeaderBits));
    if (frame_size == 0 || frame_size == kMaxFrameLength) {
      terminated = true;
      break;
    }
    if (at == frame_offset) {
      info.current_frame_ = info.frame_count_;
      info.current_frame_size_ = frame_size;
    }
    info.frame_count_++;
    if (frame_size > remaining) break;
    at += frame_size;
    if (!((packet[(at - 1) >> 3] >> (7 - ((at - 1) & 7))) & 1)) {  // its last bit: no other frame follows
      terminated = true;
      break;
    }
  }

  if (!terminated && IsPacketXma2Type(packet)) {
    const uint8_t xma2_frame_count = GetPacketFrameCount(packet);
    if (xma2_frame_count > info.frame_count_) {
      if (info.current_frame_size_ == 0) info.current_frame_ = info.frame_count_;
      info.frame_count_ = xma2_frame_count;
    }
  }
  return info;
}

// The tag bits of a packet (rex/filesystem/xmo.h says which) as runs: f(first bit, how many), in order, until `max` bits are out; how many
// came out.
template <typename F>
inline uint32_t XmoTagRuns(const uint8_t* packet, uint32_t max, F&& f) {
  if (packet[3] == 0xFF) return 0;  // no frame starts in it
  const uint32_t first = GetPacketFrameOffset(packet);
  uint32_t n = 0;
  const auto run = [&](uint32_t from, uint32_t end) {
    if (from >= end) return;
    const uint32_t count = std::min(end - from, max - n);
    f(from, count);
    n += count;
  };
  // the frames that start here, as WalkPacket walks them
  for (uint32_t at = first; at < kWalkPacketBits && n < max;) {
    if (kWalkPacketBits - at < kWalkFrameHeaderBits) break;  // a header split across packets
    const uint32_t len = uint32_t(PacketBits(packet, at, kWalkFrameHeaderBits));
    if (len == 0 || len == kMaxFrameLength) break;
    run(at + kWalkFrameHeaderBits, std::min(at + len - 1, kWalkPacketBits));  // the last bit is not a tag bit
    at += len;
    if (at > kWalkPacketBits) break;  // it goes on in the next packet
    if (!((packet[(at - 1) >> 3] >> (7 - ((at - 1) & 7))) & 1)) break;
  }
  // then the end of a frame that began in an earlier packet
  if (n < max) run(32 + kWalkFrameHeaderBits, std::min(first, kWalkPacketBits) - 1);
  return n;
}

// The 72 bits of a packet's tag: the first 48 in *head, the other 24 in *tail; false when the packet has not that many.
inline bool XmoTag(const uint8_t* packet, uint64_t* head, uint32_t* tail) {
  uint64_t h = 0, t = 0;
  uint32_t have = 0;
  const uint32_t n = XmoTagRuns(packet, 72, [&](uint32_t from, uint32_t count) {
    if (have < 48) {
      const uint32_t take = std::min(count, 48 - have);
      h = h << take | PacketBits(packet, from, take);
      have += take;
      from += take;
      count -= take;
    }
    if (count) t = t << count | PacketBits(packet, from, count);  // (24 at most)
  });
  *head = h;
  *tail = uint32_t(t);
  return n == 72;
}

}  // namespace xma
}  // namespace rex::audio
