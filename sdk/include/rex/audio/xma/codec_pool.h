/**
 * @file        rex/audio/xma/codec_pool.h
 * @brief       Port 1217 (fh1-nx, KazekiKitten, 2026-12-26): an open XMA codec no sound needs decodes the next one
 */
#pragma once

#include <cstddef>
#include <mutex>
#include <vector>

extern "C" {
#include "libavcodec/avcodec.h"
}

namespace rex::audio {

// Every new sound opened a codec of its own (XmaContext::OpenCodec): 460 KB freed, allocated and zeroed again, and the
// decoder's tables made. A codec of the same rate and channels, flushed (wmaprodec.c, xmaframes_flush: the state of a
// fresh one, tools/tests/xma_codec_reuse_test.cpp compares it byte for byte), is the same decoder for next to nothing.
// fh1-nx's XmaCodecPool, with the context's own codec looked at first, a limit from a key, codecs given back when the
// game releases a context, and a decoder without a flush refused.
class XmaCodecPool {
 public:
  XmaCodecPool() = default;
  XmaCodecPool(const XmaCodecPool&) = delete;
  XmaCodecPool& operator=(const XmaCodecPool&) = delete;
  ~XmaCodecPool() {
    for (AVCodecContext*& parked : parked_) avcodec_free_context(&parked);
  }

  // How many codecs are kept that no context holds (0: none, and nothing is reused).
  void SetLimit(size_t limit) {
    std::lock_guard<std::mutex> lock(mutex_);
    limit_ = limit;
    while (parked_.size() > limit_) FreeOldestLocked();
  }

  // 'codec' becomes one that decodes as one of 'kind' opened now for this format would: itself, or a parked one ('codec'
  // is then parked in its place). false: none is there, and 'codec' is null (what it was is parked).
  bool Reuse(AVCodecContext*& codec, const AVCodec* kind, int sample_rate, int channels) {
    if (Fits(codec, kind, sample_rate, channels) && Limit() != 0) {
      avcodec_flush_buffers(codec);
      return true;
    }
    AVCodecContext* found = nullptr;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      for (size_t i = parked_.size(); i-- > 0;)  // the last one parked: its memory is the likeliest in the CPU's cache
        if (Fits(parked_[i], kind, sample_rate, channels)) {
          found = parked_[i];
          parked_.erase(parked_.begin() + ptrdiff_t(i));
          break;
        }
    }
    Park(codec);
    if (!found) return false;
    avcodec_flush_buffers(found);
    codec = found;
    return true;
  }

  // Takes 'codec' (null after): kept for another context, or freed (not open, or no room).
  void Park(AVCodecContext*& codec) {
    if (!codec) return;
    AVCodecContext* out = codec;
    codec = nullptr;
    if (avcodec_is_open(out)) {
      std::lock_guard<std::mutex> lock(mutex_);
      if (limit_ != 0) {
        AVCodecContext* oldest = nullptr;
        if (parked_.size() >= limit_) {
          oldest = parked_.front();
          parked_.erase(parked_.begin());
        }
        parked_.push_back(out);
        out = oldest;
      }
    }
    avcodec_free_context(&out);  // (null: nothing)
  }

  size_t Parked() {
    std::lock_guard<std::mutex> lock(mutex_);
    return parked_.size();
  }

 private:
  static bool Fits(const AVCodecContext* codec, const AVCodec* kind, int sample_rate, int channels) {
    return codec && kind && kind->flush && codec->codec == kind && codec->sample_rate == sample_rate &&
           codec->channels == channels && avcodec_is_open(const_cast<AVCodecContext*>(codec));
  }
  size_t Limit() {
    std::lock_guard<std::mutex> lock(mutex_);
    return limit_;
  }
  void FreeOldestLocked() {
    avcodec_free_context(&parked_.front());
    parked_.erase(parked_.begin());
  }

  std::mutex mutex_;
  std::vector<AVCodecContext*> parked_;  // the one parked longest ago first
  size_t limit_ = 0;
};

}  // namespace rex::audio
