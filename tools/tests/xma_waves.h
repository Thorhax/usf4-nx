// Port 1685 (host code round 2, 2026-12-27): XMA frames for the decoder's tests (xma_coeffs_test.cpp, xma_a64_test.cpp): those of XMA1 waves (a
// game's own files), and random ones.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <utility>
#include <vector>

using Bytes = std::vector<uint8_t>;
constexpr size_t kAfterFrame = 64;  // (AV_INPUT_BUFFER_PADDING_SIZE)

// a frame of `bits` bits as XmaContext::PreparePacket hands it over
inline Bytes Packet(const Bytes& frame, uint32_t bits) {
  Bytes p(1 + (bits + 7) / 8 + kAfterFrame, 0);
  std::memcpy(p.data() + 1, frame.data(), (bits + 7) / 8);
  p[0] = uint8_t(((8 - bits % 8) & 7) << 2);
  return p;
}
struct Sound {
  int rate, channels;
  std::vector<Bytes> frames;  // (each with its length in bits at its own start)
};
inline uint32_t Bits(const Bytes& b, size_t at, int n) {
  uint32_t v = 0;
  for (int i = 0; i < n; ++i) v = v << 1 | (at + i < b.size() * 8 ? b[(at + i) >> 3] >> (7 - ((at + i) & 7)) & 1 : 0);
  return v;
}
inline bool Read(const char* name, Sound& s) {
  FILE* const f = std::fopen(name, "rb");
  if (!f) return false;
  Bytes b(1 << 24);
  b.resize(std::fread(b.data(), 1, b.size(), f));
  std::fclose(f);
  if (b.size() < 64 || std::memcmp(b.data(), "RIFF", 4) || b[20] != 0x65 || b[21] != 1 || b[28] != 1) return false;  // XMA1, one stream
  std::memcpy(&s.rate, &b[36], 4);
  s.channels = b[49];
  size_t at = 12;
  uint32_t size = 0;
  while (at + 8 < b.size() && std::memcmp(&b[at], "data", 4)) std::memcpy(&size, &b[at + 4], 4), at += 8 + size;
  at += 8;
  Bytes stream;  // the packets' insides, one after the other
  std::vector<std::pair<size_t, int>> starts;
  for (; at + 2048 <= b.size(); at += 2048) {
    const uint32_t h = uint32_t(b[at]) << 24 | uint32_t(b[at + 1]) << 16 | uint32_t(b[at + 2]) << 8 | b[at + 3];
    starts.push_back({stream.size() * 8 + (h >> 11 & 0x7FFF), int(h >> 26)});
    stream.insert(stream.end(), b.begin() + long(at) + 4, b.begin() + long(at) + 2048);
  }
  for (auto [pos, count] : starts) {
    for (int k = 0; k < count; ++k) {
      const uint32_t bits = Bits(stream, pos, 15);
      if (bits < 16 || bits == 0x7FFF || pos + bits > stream.size() * 8) break;
      Bytes frame((bits + 7) / 8);
      for (uint32_t i = 0; i < bits; ++i) frame[i >> 3] |= uint8_t(Bits(stream, pos + i, 1) << (7 - (i & 7)));
      s.frames.push_back(frame);
      pos += bits;
    }
  }
  return !s.frames.empty() && (s.channels == 1 || s.channels == 2);
}

// 400 frames of random bits, half of them mostly zeros behind their start: more of what decodes.
inline Sound RandomSound(std::mt19937& rng) {
  static const int kRates[] = {24000, 32000, 44100, 48000};
  Sound s{kRates[rng() % 4], 1 + int(rng() % 2), {}};
  for (int n = 0; n < 400; ++n) {
    const uint32_t bits = 40 + rng() % (rng() % 2 ? 400 : 9000);
    Bytes f((bits + 7) / 8);
    for (uint8_t& v : f) v = uint8_t(rng());
    if (rng() & 1)
      for (size_t i = 6 + rng() % 8; i < f.size(); ++i) f[i] = (rng() & 3) ? 0 : f[i];  // (more of what decodes)
    f[0] = uint8_t(bits >> 7);
    f[1] = uint8_t(bits << 1 | (f[1] & 1));
    s.frames.push_back(f);
  }
  return s;
}
