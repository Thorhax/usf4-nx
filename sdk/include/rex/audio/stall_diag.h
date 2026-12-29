/**
 * @file        rex/audio/stall_diag.h
 * @brief       Port 1189 (mf2_nx, MasaGratoR, 2026-12-16; taken 2026-12-26): audio_diag_stalls, which of the three things a
 *              listener calls "the sound stopped" it was: the game delivered no frame for a while, the output found the queue
 *              empty although frames kept coming, or the game's own frames were silent. The rules alone, for the tests.
 */
#pragma once

#include <cstdint>

namespace rex::audio {

struct AudioStallDiag {
  static constexpr uint64_t kGapNs = 30'000'000;       // the game's frames come every 5.3 ms
  static constexpr uint64_t kSilenceNs = 100'000'000;  // a pause between two sounds is shorter
  static constexpr uint32_t kMaxLines = 300;           // a run

  enum class Kind : uint8_t { kNone, kGap, kShort, kSilence };
  struct Line {
    Kind kind = Kind::kNone;
    uint64_t ns = 0;       // kGap: how long; kShort: since the game's last frame; kSilence: how long
    uint32_t missing = 0;  // frames the output was short of since the last line
  };

  /* Every wake of the output thread. last: when the game delivered its last frame (0: none yet); missing: the running total of
   * frames the output was short of. */
  Line Tick(uint64_t now, uint64_t last, uint32_t missing) {
    if (last == 0) {
      missing_seen_ = missing;  // the queue is empty before the game's first frame
      return {};
    }
    if (gap_from_) {
      if (last == gap_from_) return {};  // the gap goes on
      const Line line{Kind::kGap, last - gap_from_, missing - missing_seen_};
      gap_from_ = 0;
      missing_seen_ = missing;
      return Take(line);
    }
    if (now > last && now - last >= kGapNs) {
      gap_from_ = last;
      return {};
    }
    if (missing != missing_seen_) {
      const Line line{Kind::kShort, now > last ? now - last : 0, missing - missing_seen_};
      missing_seen_ = missing;
      return Take(line);
    }
    return {};
  }

  /* Every buffer filled: ns is its length, delivered whether a frame of the game is in it, sounding whether a sample is not 0. */
  Line Filled(uint64_t ns, bool delivered, bool sounding) {
    if (!sounding) {
      if (delivered && heard_) silent_ns_ += ns;
      return {};
    }
    heard_ = true;  // the silence before the first sound is no news
    const uint64_t silent = silent_ns_;
    silent_ns_ = 0;
    return silent >= kSilenceNs ? Take({Kind::kSilence, silent, 0}) : Line{};
  }

 private:
  Line Take(const Line& line) {
    if (lines_ >= kMaxLines) return {};
    ++lines_;
    return line;
  }
  uint64_t gap_from_ = 0, silent_ns_ = 0;
  uint32_t missing_seen_ = 0, lines_ = 0;
  bool heard_ = false;
};

}  // namespace rex::audio
