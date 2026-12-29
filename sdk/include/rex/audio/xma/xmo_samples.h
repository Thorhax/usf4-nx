// Port 1684 (host code round 2, 2026-12-27): the decoded samples of a sound that an installer re-encoded to Opus (NAME.xmo), between Opus
// and the game's frames.
//
// They were floats all the way: a packet of 20 ms in stereo is 7,680 bytes, written by the decoder, copied out of the sound's kept samples
// (XmoPcmStore), read again up to 20 ms later, when no cache holds it any more, and only then made the game's 16 bits. A sound whose frames
// take its samples as they are (48 or 24 kHz, no mixing down) needs nothing but the 16 bits: they are made right after the decoder, while the
// floats are in the first cache, and half the cache lines are written, kept and read back. And a context that plays a kept sound reads it
// where it is kept; nothing is copied.
//
// SampleRun: a context's samples [read(), read() + size()), interleaved: its own memory, with room behind for the next packet, or a stretch of
// a kept sound. SampleKeep: a kept sound's memory: it only ever grows at its end, and what a context has seen of it stays where it is.
// Test: tools/tests/xmo_samples_test.cpp.
#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <memory>
#include <vector>

namespace rex::audio::xma {

class SampleRun {
 public:
  // Empty, of samples of `unit` bytes (4: floats; 2: the game's).
  void Start(uint32_t unit) {
    shift_ = unit == 4 ? 2 : 1;
    base_ = reinterpret_cast<uint8_t*>(own_.get());
    begin_ = end_ = 0;
    kept_ = false;
  }
  // The same, of a kept sound from its start.
  void StartKept(uint32_t unit) {
    Start(unit);
    kept_ = true;
  }
  size_t size() const { return (end_ - begin_) >> shift_; }  // samples (of all channels)
  const uint8_t* read() const { return base_ + begin_; }
  uint32_t unit() const { return 1u << shift_; }

  void drop(size_t samples) {
    begin_ += samples << shift_;
    if (begin_ >= end_) begin_ = end_ = kept_ ? end_ : 0;
  }
  // Own memory: room for `bytes` at the end, aligned for floats. What little is held goes to the front first, so that one short piece of memory
  // is used over and over, or the memory grows.
  uint8_t* room(size_t bytes) {
    const size_t have = end_ - begin_;
    if (begin_ && (have <= 4096 || capacity_ - end_ < bytes) && have + bytes <= capacity_) {
      std::memmove(base_, base_ + begin_, have);
      begin_ = 0;
      end_ = have;
    }
    if (capacity_ - end_ < bytes) {
      const size_t more = std::max(std::max(capacity_ * 2, size_t(65536)), have + bytes + 16384);
      std::unique_ptr<float[]> grown(new float[more / sizeof(float)]);
      if (have) std::memcpy(grown.get(), base_ + begin_, have);
      own_ = std::move(grown);
      capacity_ = more / sizeof(float) * sizeof(float);
      base_ = reinterpret_cast<uint8_t*>(own_.get());
      begin_ = 0;
      end_ = have;
    }
    return base_ + end_;
  }
  void commit(size_t samples) { end_ += samples << shift_; }
  // A kept sound: its samples up to byte `end` of `base` are there now (the memory may be another one than before, with the same samples).
  void See(const uint8_t* base, size_t end) {
    base_ = const_cast<uint8_t*>(base);
    end_ = end;
  }

 private:
  std::unique_ptr<float[]> own_;
  uint8_t* base_ = nullptr;
  size_t capacity_ = 0, begin_ = 0, end_ = 0;  // bytes
  uint32_t shift_ = 2;
  bool kept_ = false;
};

class SampleKeep {
 public:
  explicit SampleKeep(size_t bytes) { Take(bytes); }
  const uint8_t* data() const { return blocks_.back().get(); }
  size_t size() const { return size_; }
  // Room for `bytes` more. The sound's length is known, so this grows only for packets longer than the installer makes; the memory before
  // stays until the sound goes: contexts read there.
  uint8_t* room(size_t bytes) {
    if (capacity_ - size_ < bytes) {
      const uint8_t* const before = data();
      Take(std::max(capacity_ * 2, size_ + bytes));
      std::memcpy(blocks_.back().get(), before, size_);
    }
    return blocks_.back().get() + size_;
  }
  void commit(size_t bytes) { size_ += bytes; }

 private:
  void Take(size_t bytes) {
    blocks_.emplace_back(new uint8_t[bytes ? bytes : 1]);
    capacity_ = bytes;
  }
  std::vector<std::unique_ptr<uint8_t[]>> blocks_;
  size_t capacity_ = 0, size_ = 0;
};

// The floats as the game's 16 bits, by `convert` (eight samples a step). `out` may be where `in` starts: a sample is read before its place is
// written.
template <class Convert>
inline void Narrow(const float* in, uint8_t* out, size_t samples, Convert&& convert) {
  const size_t eights = samples & ~size_t(7);
  float rest[8] = {};
  std::memcpy(rest, in + eights, (samples - eights) * sizeof(float));
  if (eights) convert(in, out, uint32_t(eights));
  if (samples != eights) {
    uint8_t last[16];
    convert(rest, last, 8);
    std::memcpy(out + eights * 2, last, (samples - eights) * 2);
  }
}

// Each 16-bit sample twice: one channel for a frame of two.
inline void Twice(const uint8_t* in, uint8_t* out, size_t samples) {
  for (size_t i = 0; i < samples; ++i) {
    uint16_t v;
    std::memcpy(&v, in + 2 * i, 2);
    const uint32_t both = uint32_t(v) << 16 | v;
    std::memcpy(out + 4 * i, &both, 4);
  }
}

}  // namespace rex::audio::xma
