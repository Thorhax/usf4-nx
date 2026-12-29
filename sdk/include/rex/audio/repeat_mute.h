// Port 953 (hydro-thunder-nx 92606f50, 2026-12-16): audio_switch_mute_repeats. When the guest's own mixer stalls (Hydro Thunder's
// FMOD mixer, starved by a loading thread) it hands the output its whole 1024-frame ring again: four 256-frame blocks that equal the
// four before them, heard as a 21 ms buzz. This soft-mutes a block that equals the block 1024 frames earlier once the one before it
// did too (two repeats in a row), fading the first 128 frames out, and fades the first 96 frames of the next real block back in.
// Exact digital repeats only (a memcmp), and only of non-silent blocks. The state machine is here so a host test can run it
// (tools/tests/audio_repeat_mute_test.cpp: constexpr, so its cases are static_asserts); switch_audio_system.cpp owns the buffers and
// the key.
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace rex::audio {

class RepeatMute {
 public:
  static constexpr size_t kBlockFrames = 256;                  // one guest audio frame (SwitchAudioDriver::kChannelSamples)
  static constexpr size_t kBlocks = 4;                         // blocks in an audout buffer (kFramesPerBuffer)
  static constexpr size_t kBlockSamples = kBlockFrames * 2;    // int16 values of a stereo block
  static constexpr size_t kBufferSamples = kBlockSamples * kBlocks;
  static constexpr uint32_t kMuteAfter = 2;                    // repeats in a row before the first one is muted
  static constexpr size_t kFadeOutFrames = 128;                // about 2.7 ms at 48 kHz
  static constexpr size_t kFadeInFrames = 96;                  // about 2.0 ms
  static_assert(kFadeOutFrames <= kBlockFrames && kFadeInFrames <= kBlockFrames);

  // One output buffer (kBufferSamples int16 values, interleaved stereo), in place. Returns the blocks it changed. A null buffer is
  // ignored. The previous buffer is kept as it was before any change here, so a muted run is still compared against the raw mix.
  constexpr uint32_t Process(int16_t *buffer) {
    if (!buffer)
      return 0;
    uint32_t changed = 0;
    for (size_t b = 0; b < kBlocks; ++b) {
      int16_t *block = buffer + b * kBlockSamples;
      int16_t *prev = previous_.data() + b * kBlockSamples;
      bool nonzero = false, same = true;
      for (size_t i = 0; i < kBlockSamples; ++i) {
        nonzero = nonzero || block[i] != 0;
        same = same && block[i] == prev[i];
      }
      const bool repeat = nonzero && same;
      for (size_t i = 0; i < kBlockSamples; ++i)
        prev[i] = block[i];
      if (repeat) {
        if (streak_ < UINT32_MAX)
          ++streak_;
        if (streak_ >= kMuteAfter) {
          if (!muted_) {
            for (size_t f = 0; f < kFadeOutFrames; ++f)
              for (size_t c = 0; c < 2; ++c)
                block[f * 2 + c] = int16_t((int32_t(block[f * 2 + c]) * int32_t(kFadeOutFrames - f)) / int32_t(kFadeOutFrames));
            for (size_t i = kFadeOutFrames * 2; i < kBlockSamples; ++i)
              block[i] = 0;
            muted_ = true;
          } else {
            for (size_t i = 0; i < kBlockSamples; ++i)
              block[i] = 0;
          }
          ++changed;
        }
      } else {
        streak_ = 0;
        if (muted_) {
          for (size_t f = 0; f < kFadeInFrames; ++f)
            for (size_t c = 0; c < 2; ++c)
              block[f * 2 + c] = int16_t((int32_t(block[f * 2 + c]) * int32_t(f)) / int32_t(kFadeInFrames));
          muted_ = false;
          ++changed;
        }
      }
    }
    return changed;
  }

  constexpr bool Muted() const { return muted_; }

 private:
  std::array<int16_t, kBufferSamples> previous_{};
  uint32_t streak_ = 0;
  bool muted_ = false;
};

}  // namespace rex::audio
