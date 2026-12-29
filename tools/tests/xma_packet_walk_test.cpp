// Port 1475 (host code round, 2026-12-27): sdk/include/rex/audio/xma/packet_walk.h against the forms before it: XmaContext::GetPacketInfo's walk
// with its bit stream, and xmo.cpp's XmoTagBits and ReadXmoPacketTag with their list of positions. Packets of random frames (short, long, at
// and past the packet's end, zero and largest lengths, headers in the last bits), of noise, and with a tag written in.
//
//   clang++ -std=c++23 -O2 -I sdk/include tools/tests/xma_packet_walk_test.cpp -o out/xma_packet_walk_test.exe
#include <rex/audio/xma/packet_walk.h>

#include <cstdio>
#include <cstring>
#include <memory>
#include <random>
#include <utility>
#include <vector>

namespace {
using rex::audio::kPacketInfo;
namespace xma = rex::audio::xma;
constexpr uint32_t kBits = 16384, kHeader = 15;

uint32_t Bit(const uint8_t* p, uint32_t b) { return (p[b >> 3] >> (7 - (b & 7))) & 1; }
void Set(uint8_t* p, uint32_t b, uint32_t v) { p[b >> 3] = uint8_t((p[b >> 3] & ~(0x80 >> (b & 7))) | (v ? 0x80 >> (b & 7) : 0)); }

// ---- before
struct Stream {  // rex/stream.h's BitStream, bit by bit
  const uint8_t* p;
  size_t size, at = 0;
  void SetOffset(size_t o) { at = o < size ? o : size; }
  size_t Remaining() const { return size - at; }
  uint64_t Peek(size_t n) const {
    uint64_t v = 0;
    for (size_t k = 0; k < n; ++k) v = v << 1 | Bit(p, uint32_t(at + k));
    return v;
  }
  uint64_t Read(size_t n) {
    const uint64_t v = Peek(n);
    SetOffset(at + n);
    return v;
  }
};
kPacketInfo OldWalk(const uint8_t* packet, uint32_t frame_offset) {
  kPacketInfo info = {};
  const uint32_t first = xma::GetPacketFrameOffset(packet);
  Stream stream{packet, kBits};
  stream.SetOffset(first);
  if (frame_offset < first) {
    info.current_frame_ = 0;
    info.current_frame_size_ = first - frame_offset;
  }
  bool terminated = false;
  while (true) {
    if (stream.Remaining() < kHeader) {
      if (stream.Remaining() && (!xma::IsPacketXma2Type(packet) || info.frame_count_ < xma::GetPacketFrameCount(packet))) {
        if (stream.at == frame_offset) info.current_frame_ = info.frame_count_;
        info.frame_count_++;
      }
      break;
    }
    const uint64_t size = stream.Peek(kHeader);
    if (size == 0 || size == xma::kMaxFrameLength) {
      terminated = true;
      break;
    }
    if (stream.at == frame_offset) {
      info.current_frame_ = info.frame_count_;
      info.current_frame_size_ = uint32_t(size);
    }
    info.frame_count_++;
    if (size > stream.Remaining()) break;
    stream.SetOffset(stream.at + size - 1);
    if (stream.Read(1) == 0) {
      terminated = true;
      break;
    }
  }
  if (!terminated && xma::IsPacketXma2Type(packet)) {
    const uint8_t count = xma::GetPacketFrameCount(packet);
    if (count > info.frame_count_) {
      if (info.current_frame_size_ == 0) info.current_frame_ = info.frame_count_;
      info.frame_count_ = count;
    }
  }
  return info;
}
uint32_t OldTagBits(const uint8_t* packet, uint16_t* bits, uint32_t max) {
  if (packet[3] == 0xFF) return 0;
  const uint32_t first = ((uint32_t(packet[0] & 3) << 13) | (uint32_t(packet[1]) << 5) | (uint32_t(packet[2]) >> 3)) + 32;
  uint32_t n = 0;
  for (uint32_t off = first; off < kBits && n < max;) {
    if (kBits - off < kHeader) break;
    uint32_t len = 0;
    for (uint32_t k = 0; k < kHeader; ++k) len = (len << 1) | Bit(packet, off + k);
    if (len == 0 || len == 0x7FFF) break;
    const uint32_t end = std::min(off + len - 1, kBits);
    for (uint32_t b = off + kHeader; b < end && n < max; ++b) bits[n++] = uint16_t(b);
    if (off + len > kBits) break;
    const uint32_t last = Bit(packet, off + len - 1);
    off += len;
    if (!last) break;
  }
  for (uint32_t b = 32 + kHeader; b + 1 < std::min(first, kBits) && n < max; ++b) bits[n++] = uint16_t(b);
  return n;
}
}  // namespace

int main() {
  std::mt19937 rng(1475);
  const auto pick = [&](uint32_t n) { return uint32_t(rng() % n); };
  int bad = 0;
  uint32_t whole = 0, ran = 0;
  for (int round = 0; round < 300000 && bad < 10; ++round) {
    // exactly 2048 bytes on the heap: a read past them is one a checker sees
    auto store = std::make_unique<uint8_t[]>(2048);
    uint8_t* const p = store.get();
    if (round % 4 == 0)
      std::memset(p, pick(2) ? 0 : 0xFF, 2048);
    else
      for (int i = 0; i < 2048; i += 4) {
        const uint32_t v = rng();
        std::memcpy(p + i, &v, 4);
      }
    const uint32_t first = pick(3) ? pick(3000) : pick(5) ? 16384 - 32 - pick(80) : pick(0x8000);
    const uint32_t meta = pick(3) ? 1 : pick(8);
    p[0] = uint8_t(pick(64) << 2 | first >> 13);
    p[1] = uint8_t(first >> 5);
    p[2] = uint8_t((first & 31) << 3 | meta);
    p[3] = pick(20) ? uint8_t(pick(4)) : 0xFF;
    const uint32_t kind = pick(4);
    std::vector<uint32_t> starts;
    for (uint32_t at = first + 32; at < kBits;) {
      starts.push_back(at);
      uint32_t len = kind == 0 ? 1 + pick(120) : kind == 1 ? 16 + pick(6000) : 400 + pick(1500);
      if (!pick(30)) len = pick(2) ? 0 : 0x7FFF;
      if (!pick(20) && kBits - at < 0x7FFF) len = kBits - at;  // ends with the packet
      for (uint32_t k = 0; k < kHeader && at + k < kBits; ++k) Set(p, at + k, len >> (14 - k) & 1);
      if (!len || len == 0x7FFF) break;
      const bool more = pick(12) != 0;
      if (at + len - 1 < kBits) Set(p, at + len - 1, more);
      at += len;
      if (!more) break;
    }
    // the walk, asked at each frame, beside them and before the first
    starts.push_back(pick(kBits));
    starts.push_back(32);
    for (const uint32_t at : starts) {
      const kPacketInfo a = OldWalk(p, at), b = xma::WalkPacket(p, at);
      if (a.frame_count_ != b.frame_count_ || a.current_frame_ != b.current_frame_ || a.current_frame_size_ != b.current_frame_size_) {
        std::printf("walk differs: round %d, asked at %u: %u/%u/%u, %u/%u/%u\n", round, at, a.frame_count_, a.current_frame_,
                    a.current_frame_size_, b.frame_count_, b.current_frame_, b.current_frame_size_);
        ++bad;
        break;
      }
    }
    // the tag's positions, and the 72 bits
    for (const uint32_t max : {72u, 1u + pick(200)}) {
      uint16_t a[300] = {}, b[300] = {};
      const uint32_t na = OldTagBits(p, a, max);
      uint32_t at = 0;
      const uint32_t nb = xma::XmoTagRuns(p, max, [&](uint32_t from, uint32_t count) {
        for (uint32_t k = 0; k < count; ++k) b[at++] = uint16_t(from + k);
      });
      if (na != nb || at != nb || std::memcmp(a, b, sizeof(a)) != 0) {
        std::printf("tag positions differ: round %d, %u and %u of %u\n", round, na, nb, max);
        ++bad;
      }
      if (max != 72) continue;
      uint64_t head = 0, want_head = 0;
      uint32_t tail = 0, want_tail = 0;
      const bool has = xma::XmoTag(p, &head, &tail);
      if (has != (na == 72)) {
        std::printf("tag: round %d: %d, %u bits\n", round, has, na);
        ++bad;
      }
      if (!has) continue;
      ++whole;
      for (uint32_t k = 0; k < 48; ++k) want_head = want_head << 1 | Bit(p, a[k]);
      for (uint32_t k = 48; k < 72; ++k) want_tail = want_tail << 1 | Bit(p, a[k]);
      if (head != want_head || tail != want_tail) {
        std::printf("tag bits differ: round %d\n", round);
        ++bad;
      }
    }
    ++ran;
  }
  std::printf("%s: %u packets, %u with room for a tag\n", bad ? "FAIL" : "ok", ran, whole);
  return bad ? 1 : 0;
}
