/**
 * @file        rex/audio/switch/switch_audio_system.h
 * @brief       Audio output for Nintendo Switch through libnx audout
 *
 * @license     BSD 3-Clause License
 *              See LICENSE file in the project root for full license text.
 */

#pragma once

#include <memory>
#include <mutex>
#include <vector>

#include <rex/audio/audio_driver.h>
#include <rex/audio/frame_lists.h>  // port 1473
#include <rex/audio/audio_system.h>
#include <rex/audio/downmix.h>
#include <rex/audio/pcm_out.h>
#include <rex/audio/sound_ways.h>  // port 1680
#include <rex/audio/stereo_out.h>  // port 1680
#include <rex/thread.h>

namespace rex::audio::nx {

// One guest render client. SubmitFrame copies the guest frame and returns;
// the output thread of SwitchAudioSystem consumes it.
class SwitchAudioDriver final : public AudioDriver {
 public:
  static constexpr uint32_t kChannels = 6;
  static constexpr uint32_t kChannelSamples = 256;
  static constexpr uint32_t kFrameSamples = kChannels * kChannelSamples;

  SwitchAudioDriver(memory::Memory* memory, rex::thread::Semaphore* semaphore);
  ~SwitchAudioDriver() override;

  void SubmitFrame(uint32_t frame_ptr) override;

  // Output thread only. Folds the oldest queued frame to stereo and puts it in stereo_out (kChannelSamples interleaved
  // pairs), or adds it to what is there (add), then releases the guest semaphore for it if release is set (without
  // audio_switch_pump). Returns false, touching nothing, if no frame is queued. `left`: how many frames this buffer still
  // takes of this client, this one included: port 1473 takes them out of the queue together, under one lock.
  bool MixFrameInto(float* stereo_out, const StereoFold& fold, float gain, bool release, bool add, uint32_t left);
  // Port 1680: MixFrameInto and MixToPcm in one, for a buffer with this client alone and no gain above the mix: kChannelSamples pairs
  // of 16-bit samples. `mix`: room for a frame that has to go the old way (a word that is not finite). `sounded`: a sample of the
  // mix was not 0.
  bool MixFrameToPcm(int16_t* pcm, const StereoFold& fold, float gain, bool release, uint32_t left, MixSeen& seen, float* mix,
                     bool* sounded);
  // Port 1680, output thread: the first lines of the frame that is folded next asked for ahead (`all`: the whole of the first four).
  void AskAhead(bool all, bool lfe_heard);
  // Output thread, after a buffer's last MixFrameInto: its frames may be filled again.
  void ReturnFrames();

  // Output thread, with audio_switch_pump: frames delivered by the game, not yet mixed, and one more
  // frame request (a semaphore release).
  size_t QueuedFrames() const { return frames_.queued(); }
  void RequestFrame();
  // mk9-nx (2026-10-21; port 56): drops the oldest queued frame (audout stopped taking them); false when none is queued.
  bool DropOldestFrame();
  // Port 1030: frames in a row this client had none of (the output thread's).
  uint32_t missing_run = 0;

 private:
  // Port 1473 (host code round, 2026-12-27): the frames are linked (rex/audio/frame_lists.h), not held in a std::queue and a std::stack (two
  // deques, whose growing and shrinking was in every function here).
  // Port 1680: a frame's samples lie apart, on lines of their own, and the frames beside each other: the walk over four queued ones
  // touches two lines and not four that are nowhere near.
  struct Frame {
    Frame* next = nullptr;
    float* samples = nullptr;
    FrameParts parts = FrameParts::kAll;  // the channels that are stored
    bool scanned = false;                 // `parts` says which ones are silent (or: every channel is stored, nobody looked)
  };
  struct alignas(64) FrameBlock {
    static constexpr uint32_t kFrames = 16;
    Frame frames[kFrames];
    FrameBlock* next = nullptr;
    uint32_t used = 0;
  };
  Frame* NewFrame();
  Frame* NextFrame(uint32_t left);
  void FoldInto(float* stereo_out, Frame& frame, const StereoFold& fold, float gain, bool add);
  rex::thread::Semaphore* semaphore_;
  FrameBlock* blocks_ = nullptr;  // SubmitFrame's (one at a time, under the runtime's global lock)
  std::mutex frames_mutex_;
  FrameLists<Frame> frames_;
};

// audout accepts a single 48 kHz stereo s16 stream per process, while the
// guest may register several render clients. The system therefore owns the
// device and one output thread that mixes every client.
class SwitchAudioSystem final : public AudioSystem {
 public:
  explicit SwitchAudioSystem(runtime::FunctionDispatcher* function_dispatcher);
  ~SwitchAudioSystem() override;

  static bool IsAvailable() { return true; }
  static std::unique_ptr<AudioSystem> Create(runtime::FunctionDispatcher* function_dispatcher);

  X_STATUS CreateDriver(size_t index, rex::thread::Semaphore* semaphore,
                        AudioDriver** out_driver) override;
  void DestroyDriver(AudioDriver* driver) override;

 private:
  // Holds libnx types, which stay out of this header: switch.h declares global
  // Thread, Mutex and Event types.
  struct Output;

  bool StartOutput();
  void StopOutput();
  void OutputThreadMain();
  void FillAndAppend(size_t buffer_index);
  uint32_t ServeReleased(uint64_t timeout_ns);    // port 1680: waits for the device's buffers and fills them; how many there were
  uint32_t ServePlayFinish(uint64_t timeout_ns);  // the same through audoutWaitPlayFinish
  void ServeBuffer(const void* tag);
  struct Mixed;
  void MixClients(int16_t* samples, const StereoFold& fold, float gain, bool mute, bool track_gaps, Mixed& mixed);
  void RetryUnappended();  // blur-nx (2026-11-23): buffers audout refused, appended again
  void PumpTick();
  bool FramesReady();  // port 1030: every client that plays has a whole buffer's frames
  // Port 1473: what the output thread seldom or never does, out of the functions above.
  void FillLate();
  bool HoldLate(size_t index);
  void MuteRepeats(int16_t* samples);
  void SilenceEnded(bool mixed, bool sounding);
  void AppendRefused(size_t buffer_index, uint32_t rc);
  void DropOne(SwitchAudioDriver* driver);
  void StallTick();
  void LogWindow(uint32_t released_in_wake);

  std::unique_ptr<Output> output_;
  // Guards drivers_. Held while mixing, so DestroyDriver never races a mix.
  std::mutex drivers_mutex_;
  std::vector<SwitchAudioDriver*> drivers_;
};

}  // namespace rex::audio::nx
