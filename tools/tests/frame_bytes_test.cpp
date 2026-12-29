//   clang++ -std=c++20 -O2 -Wall -Wextra -I sdk/include tools/tests/frame_bytes_test.cpp -o out/frame_bytes_test.exe
// Port 1687 (host code round 2, 2026-12-27): TakeFrame (rex/audio/xma/frame_bytes.h) against what XmaContext::DecodeXmaFrame did before: both packets'
// data copied behind one another (zeros for a second half that is not there), the frame's bits copied out by BitStream::Copy into zeroed bytes. The
// same bytes, the same first bit, and the bytes behind the padding left alone.
//   frame_bytes_test [ROUNDS]
#include <rex/audio/xma/frame_bytes.h>

#include <array>
#include <cstdio>
#include <cstdlib>
#include <random>

constexpr size_t kHalf = 2044, kPadding = 64, kFrame = 1 + 4097 + kPadding;

static uint32_t BitAt(const uint8_t* b, size_t i) { return b[i >> 3] >> (7 - (i & 7)) & 1; }

// (the old lines, BitStream's bits one by one)
static uint32_t Before(std::array<uint8_t, kFrame>& frame, const uint8_t* packet, const uint8_t* next, uint32_t start, uint32_t bits) {
  static uint8_t both[kHalf * 2];
  std::memcpy(both, packet, kHalf);
  if (next)
    std::memcpy(both + kHalf, next, kHalf);
  else
    std::memset(both + kHalf, 0, kHalf);
  const uint32_t frame_bits = (start & 7) + bits;
  const size_t data_bytes = (frame_bits + 7) / 8;
  std::memset(frame.data() + 1, 0, std::min<size_t>(data_bytes, 8));
  const size_t tail_begin = 1 + (data_bytes > 8 ? data_bytes - 8 : 0), tail_end = std::min<size_t>(frame.size(), 1 + data_bytes + kPadding);
  if (tail_end > tail_begin) std::memset(frame.data() + tail_begin, 0, tail_end - tail_begin);
  for (size_t i = 0; i < bits; ++i) {
    const size_t to = (start & 7) + i;
    uint8_t& byte = frame[1 + (to >> 3)];
    byte = uint8_t((byte & ~(0x80 >> (to & 7))) | BitAt(both, start + i) << (7 - (to & 7)));
  }
  return start & 7;
}

int main(int argc, char** argv) {
  const int rounds = argc > 1 ? std::atoi(argv[1]) : 60000;
  std::mt19937 rng(1687);
  std::array<uint8_t, kHalf> packet, next;
  std::array<uint8_t, kFrame> a, b;
  a.fill(0xAA);
  b = a;
  size_t across = 0, alone = 0, longest = 0;
  for (int r = 0; r < rounds; ++r) {
    if (r % 50 == 0) {
      for (uint8_t& v : packet) v = uint8_t(rng());
      for (uint8_t& v : next) v = uint8_t(rng());
    }
    // the frames the guard lets through: 15 bits to 32767, inside the two halves; half of them about the packet's end
    const uint32_t most = kHalf * 2 * 8;
    uint32_t start = rng() & 1 ? uint32_t(kHalf * 8 - rng() % 3000) : rng() % uint32_t(kHalf * 8 + 40);
    uint32_t bits = rng() % 8 == 0 ? 15 + rng() % 32753 : 15 + rng() % 4000;
    if (r % 7 == 0) start = uint32_t(kHalf * 8) - rng() % 24, bits = 15 + rng() % 20;
    if (r % 11 == 0) bits = most - start;
    if (start + bits > most) bits = most - start;
    if (bits > 32767) bits = 32767;
    const uint8_t* const second = rng() % 3 ? next.data() : nullptr;
    if (((start & 7) + bits + 7) / 8 + 1 > kFrame) continue;
    const uint32_t x = Before(a, packet.data(), second, start, bits);
    const uint32_t y = rex::audio::xma::TakeFrame(b.data() + 1, b.size() - 1, packet.data(), second, kHalf, start, bits, kPadding);
    across += start + bits > kHalf * 8 && second;
    alone += start + bits > kHalf * 8 && !second;
    longest = std::max<size_t>(longest, bits);
    if (x != y || a != b) {
      std::printf("start %u, %u bits, a next packet %d: other bytes\nFAIL\n", start, bits, second != nullptr);
      return 1;
    }
    // the header of a frame split across the packets (JoinedFrameSize)
    uint8_t head[3] = {};
    const uint32_t lead = rex::audio::xma::TakeFrame(head, sizeof(head), packet.data(), next.data(), kHalf, start, 15, sizeof(head));
    const uint32_t size = (uint32_t(head[0]) << 16 | uint32_t(head[1]) << 8 | head[2]) >> (24 - 15 - lead);
    uint32_t want = 0;
    for (uint32_t i = 0; i < 15; ++i) want = want << 1 | (start + i < kHalf * 8 ? BitAt(packet.data(), start + i) : BitAt(next.data(), start + i - kHalf * 8));
    if (size != want) {
      std::printf("start %u: the size %u, not %u\nFAIL\n", start, size, want);
      return 1;
    }
  }
  std::printf("%d frames, %zu that go on in the next packet, %zu that miss it, the longest %zu bits: the same bytes\nPASS\n", rounds, across, alone, longest);
  return 0;
}
