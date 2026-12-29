/**
 * @file        audio/downmix.h
 * @brief       Output-stage mix parameters: 5.1 fold, 5.1 matrix and master gain
 *
 * @copyright   Copyright (c) 2026 Tom Clay <tomc@tctechstuff.com>
 *              All rights reserved.
 *
 * @license     BSD 3-Clause License
 *              See LICENSE file in the project root for full license text.
 */
#pragma once

#include <cstddef>  // blur-nx (2026-11-13): StereoFrameGain


namespace rex::audio {

/**
 * Weights applied when the guest's 5.1 render is folded to a stereo device.
 * Guest channel order is the XAudio default: fl fr fc lf bl br. The front
 * channels carry an implicit weight of 1.0, so `scale` alone sets the output
 * level.
 *
 * Defaults follow ITU-R BS.775 and Dolby Lo/Ro: center and surround at -3 dB,
 * LFE dropped. No published stereo downmix folds LFE, which is authored around
 * 10 dB hot by convention, so a title that wants it audible sets a weight that
 * undoes that offset rather than folding it at unity.
 */
struct StereoFold {
  float center = 0.70710678f;
  float surround = 0.70710678f;
  float lfe = 0.0f;
  float scale = 0.58578644f;  // 1/(1+0.707)
};

/**
 * Weights applied when the guest's 5.1 render reaches a device with more than
 * two channels, which the output stage passes through rather than folding.
 * Same channel order and the same implicit front weight of 1.0 as StereoFold,
 * so the two structs describe one mix in two destinations.
 *
 * Defaults are unity, a passthrough, because a title whose render really is
 * 5.1 wants its own mix reproduced. A title that packs something other than an
 * LFE into the LFE slot sets `lfe` to drop or attenuate it: that slot is
 * reproduced around 10 dB hot, so full-band content placed there arrives far
 * louder than it was authored, and a downstream downmix that folds it without
 * low-passing carries the whole band into the other channels.
 */
struct SurroundMix {
  float center = 1.0f;
  float surround = 1.0f;
  float lfe = 1.0f;
};

/// Safe to call from any thread. The output stage picks the new values up on
/// its next device callback.
void SetStereoFold(const StereoFold& fold);
StereoFold GetStereoFold();
/// Port 1473: the fold and GetOutputGain's gain at once (one lock).
StereoFold GetStereoFold(float* gain);

void SetSurroundMix(const SurroundMix& mix);
SurroundMix GetSurroundMix();

/// Linear master gain applied to the stereo fold and to 5.1 passthrough alike.
/// 1.0 is unity. Above unity can clip, and the output stage clamps.
void SetOutputGain(float linear);
float GetOutputGain();

/// blur-nx (2026-11-13): the stereo fold's extra gain for a frame (six channels of 'ch_samples' big-endian floats, channel
/// by channel) whose channels 2-5 are all silent: audio_stereo_frame_gain (1 = none, then nothing is scanned). For a
/// title whose own mixer was made stereo (Blur's audio_stereo_mix): its dynamics see the folded pair and leave it a few
/// dB quieter than the 5.1 mix the port folded; frames that still carry 5.1 (menus, movies) keep the plain fold.
float StereoFrameGain(const float* frame_be, size_t ch_samples, bool* rest_silent = nullptr);

/// Port 1680: the same gain for a frame whose silent channels were seen when it came in (stereo_out.h, CopyFrame).
float StereoFrameGain(bool rest_silent);
/// Port 1680: audio_stereo_direct, or audio_stereo_frame_gain not 1: is a frame's scan wanted, and may silent channels be left out?
bool StereoDirect();

/// Host code round 2 (2026-12-27): the part of the sound's new ways that an in-run A/B has switched off (banjo_renut_ab_target 1180 to
/// 1189: 1 to 10; 0: none), and whether part `n` is.
extern "C" int rex_sound_ab_off_;
inline bool SoundOff(int n) { return rex_sound_ab_off_ == n; }

}  // namespace rex::audio
