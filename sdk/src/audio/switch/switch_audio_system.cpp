/**
 * @file        audio/switch/switch_audio_system.cpp
 * @brief       Audio output for Nintendo Switch through libnx audout
 *
 * @license     BSD 3-Clause License
 *              See LICENSE file in the project root for full license text.
 */

#include <rex/audio/switch/switch_audio_system.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <malloc.h>
#include <utility>

#include <rex/assert.h>
#include <rex/audio/conversion.h>
#include <rex/audio/flags.h>
#include <rex/audio/output_limit.h>  // port 933
#include <rex/audio/pcm_out.h>  // port 1473
#include <rex/audio/late_fill.h>  // port 1030
#include <rex/audio/repeat_mute.h>  // port 953
#include <rex/audio/stall_diag.h>   // port 1189
#include <rex/cvar.h>
#include <rex/logging.h>

#include <switch.h>

// banjo-nx (2026-10-27): the system core (core/threading_switch.h; declared here, that header clashes with switch.h).
extern "C" bool RexSwitchMoveCurrentThreadToSystemCore(int priority);
extern "C" void RexSwitchSampleCoreIdle(void);
extern "C" bool RexSwitchSetCurrentThreadCores(int preferred, unsigned mask);  // port 1189 (within the process's cores)

// Passive counters: the audio thread neither writes reports nor pauses the game.
extern "C" void RexSwitchPerfAdd(unsigned id, u64 value);
extern "C" void RexSwitchPerfMax(unsigned id, u64 value);
extern "C" bool RexSwitchPerfAddOn(void);  // port 542: switch_perf.cpp, whether the counters are read by a report

REXCVAR_DEFINE_BOOL(audio_mute, false, "Audio", "Mute audio output");
// Port 953 (hydro-thunder-nx 92606f50, 2026-12-16): see rex/audio/repeat_mute.h. Not exact (a sound that really repeats its 1024
// frames twice over, a synthesized tone of the right pitch, is muted too), so off.
REXCVAR_DEFINE_BOOL(audio_switch_mute_repeats, false, "Audio",
                    "Soft-mute exact repeats of 256-frame PCM blocks, two in a row, when the guest's mixer stalls and hands the "
                    "output its last 1024 frames again (level loads). A tone that repeats exactly every 1024 frames is muted "
                    "too. false: as before")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(audio_switch_buffer_log, false, "Audio",
                    "Log, once a second, the Switch output's queue depth, missed frames, repeated stereo blocks, saturated samples "
                    "and device stalls ([audio-buffers], warning level; no PCM is written)")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
// Port 933 (mua2-nx d16a208d, 2026-12-15, the user: "volume in this port is low ... it's just low across the board"): a gain on the
// whole mix, with a soft limit above audio_output_knee so peaks the gain lifts over full scale round off instead of
// clipping. 1 = as before (the limit then never acts: nothing above full scale was ever clipped quietly).
REXCVAR_DEFINE_DOUBLE(audio_output_gain, 1.0, "Audio",
                      "Gain on the whole output mix (1 = none; 2 = +6 dB), soft-limited near full scale; read once")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_DOUBLE(audio_output_knee, 0.75, "Audio",
                      "Where audio_output_gain's soft limit starts (0.5 to 1 of full scale); read once")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
// Port 542 (wwe2k14-nx v1.0.1, its 0906b13f; hardened).
REXCVAR_DEFINE_BOOL(audio_gap_counter, true, "Audio",
                    "Counts, for the profiler's audio line, the silent gaps (up to 256 ms) between sound in the game's "
                    "own mix: a voice that starves (a movie's audio not fed in time) shows there while 'requests "
                    "without data' stays 0. Counting only, the sound is not touched; it scans the mixed frames only "
                    "while the profiler writes its report (log_level not off, or stack sampling). false = not "
                    "counted; read when the audio is opened")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
// Port 1189 (mf2_nx, MasaGratoR, 2026-12-06; its own from FNXF XIII-2; taken 2026-12-26). The peer's default is 4.
REXCVAR_DEFINE_INT32(audio_output_thread_cores, 0, "Audio",
                     "Switch: the cores the audio output thread may run on, as a mask of cores 0 to 2 (4 = core 2, "
                     "6 = cores 1 and 2); it prefers the highest. 0 = where it is made: core 0, where it runs above the "
                     "game's main thread for a few tens of microseconds every 5 ms. Off: which core has the room is the "
                     "game's matter. Without effect when the thread is on the system core; read when the audio is opened")
    .range(0, 7)
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(audio_diag_stalls, false, "Audio",
                    "Diagnostic: log each gap of 30 ms or more between the frames the game's audio delivers, each time "
                    "the output was short of frames without one, and each stretch of 100 ms or more in which the game's "
                    "own frames were silent (300 lines a run); read when the audio is opened")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(audio_switch_pump, true, "Audio",
                    "Ask the game for one frame every 5.333 ms (187.5 Hz pump, like "
                    "MarathonRecomp-NX) instead of 4 in a row when each audout buffer is consumed, which "
                    "left the game's audio server voice without a packet (robotic audio); "
                    "read when the audio is opened");
// blur-nx (2026-11-13, M-43 of docs/cpu-moonshots-50-1113.md; the user's go-ahead: "M43 is good implement").
REXCVAR_DEFINE_BOOL(audio_switch_pump_pairs, false, "Audio",
                    "With audio_switch_pump: ask the game for two frames back to back every 10.667 ms instead of one "
                    "every 5.333 ms. The title's callback waits for its audio engine to render each frame, so the "
                    "engine renders the second right after the first, its voices' and effects' state still in the "
                    "caches. One more frame of latency (5.3 ms); the game's audio parameters take effect at 10.7 ms "
                    "steps; read when the audio is opened");
// blur-nx (2026-11-16, the 15 ms batch, #196): M-43 widened: 1-4 frames back to back per pump tick (0: as
// audio_switch_pump_pairs says). The engine renders the later frames of a tick with its voices' and effects' state still
// in the caches; each frame of a tick past the first adds 5.3 ms of latency, and the game's audio parameters take effect
// at the tick's steps. The same frames, rendered sooner or later: exact output.
REXCVAR_DEFINE_INT32(audio_switch_pump_frames, 0, "Audio",
                     "With audio_switch_pump: frames asked back to back per tick, 1-4 (0: audio_switch_pump_pairs "
                     "decides, 2 or 1); read when the audio is opened");
REXCVAR_DEFINE_INT32(audio_switch_frames_in_queue, 10, "Audio",
                     "With audio_switch_pump: game frames kept queued before audout "
                     "(cushion; 10 = 53 ms, 6 up to build 105). A longer queue lets the game wait without cutting the "
                     "output, at the cost of latency: masseffect_audio_wait_server_ms waits up to 30 ms; read "
                     "when the audio is opened");
// Port 1030 (Street12-NX): rex/audio/late_fill.h.
REXCVAR_DEFINE_INT32(audio_switch_late_fill_ms, 0, "Audio",
                     "With audio_switch_pump: a buffer the device gave back waits up to this many milliseconds for the game's "
                     "frames instead of going out with silence in it (the device still plays the other two, 42 ms; 32 is a "
                     "good value). 0 (the default): filled at once, as before; off because it adds that much latency after a "
                     "late mix and has not been heard on a console; read when the audio is opened")
    .range(0, 36);
// blur-nx (2026-11-23): a test of the refused appends' second tries (the boot crash of 17:32:19 had three in a row).
REXCVAR_DEFINE_INT32(blur_audout_fail_inject, 0, "Blur/Debug",
                     "Switch: every this many audout appends, one is refused here as audout did (0x1099) before it is "
                     "sent, so the buffer goes the way of a refused one (0: off; a test boot only)")
    .range(0, 100000)
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);

// Port 1680 (host code round 2, 2026-12-27).
REXCVAR_DEFINE_BOOL(audio_switch_short_output, true, "Audio",
                    "Switch: the output's short ways, the same samples at the same time: a single client's frame made the "
                    "buffer's samples in one step, its lines asked for before they are read, and the device's own event waited "
                    "for (audoutWaitPlayFinish asks the audio service for buffers before every wait: 187 requests a second that "
                    "bring nothing). false: as before; read when the audio is opened")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);

namespace rex::audio::nx {

namespace {

// Guest frames per audout buffer, and buffers kept queued in the device.
// 4 frames are 1024 samples (21.3 ms), the block size MarathonRecomp-NX found
// to be safe on the shared cores; three buffers cap the latency at ~64 ms.
constexpr uint32_t kFramesPerBuffer = 4;
constexpr uint32_t kBufferCount = 3;
constexpr uint32_t kBufferSamples = kFramesPerBuffer * SwitchAudioDriver::kChannelSamples;
constexpr uint32_t kBufferBytes = kBufferSamples * 2 * sizeof(s16);
// audout wants page-aligned sample memory.
constexpr uint32_t kBufferAllocBytes = (kBufferBytes + 0xFFF) & ~0xFFFu;

// Port 953 (hydro-thunder-nx): the guest's blocks, and the repeat mute's buffer, as the header's constants.
static_assert(rex::audio::RepeatMute::kBlockFrames == SwitchAudioDriver::kChannelSamples);
static_assert(rex::audio::RepeatMute::kBlocks == kFramesPerBuffer);
static_assert(rex::audio::RepeatMute::kBufferSamples == kBufferSamples * 2);

// audio_switch_buffer_log. Only the output thread touches this state. Compare at guest frame boundaries:
// a stale 1024-sample mix can start partway through an audout buffer.
struct BufferLog {
  std::array<s16, kBufferSamples * 2> previous{};
  uint32_t streak = 0;
  u64 last_fill = 0;
  u64 start = 0;
  struct Window {
    size_t min_queue = SIZE_MAX, max_queue = 0;
    uint32_t buffers = 0, missing = 0, clipped = 0, empty_wakes = 0;
    uint32_t matches = 0, repeats = 0;
    uint32_t late = 0;  // port 1030
    u64 max_gap = 0;
  } window;

  [[gnu::cold, gnu::noinline]] void Observe(const s16* pcm, u64 now, uint32_t missing, uint32_t clipped) {
    if (last_fill) window.max_gap = std::max(window.max_gap, now - last_fill);
    last_fill = now;
    ++window.buffers;
    window.missing += missing;
    window.clipped += clipped;
    constexpr size_t width = SwitchAudioDriver::kChannelSamples * 2;
    for (size_t i = 0; i < previous.size(); i += width) {
      if (std::memcmp(pcm + i, previous.data() + i, width * sizeof(s16)) == 0 &&
          std::any_of(pcm + i, pcm + i + width, [](s16 v) { return v != 0; })) {
        ++window.matches;
        if (++streak == kFramesPerBuffer) {
          ++window.repeats;
          streak = 0;
        }
      } else {
        streak = 0;
      }
    }
    std::memcpy(previous.data(), pcm, kBufferBytes);
  }
};

// Above guest threads (0x3B) so the device is never starved, like the audio
// pump of MarathonRecomp-NX (0x2B).
constexpr int kOutputThreadPriority = 0x2B;
constexpr size_t kOutputThreadStack = 0x10000;
// Bounded so the thread notices shutdown even if the device stops releasing.
constexpr u64 kWaitTimeoutNs = 100'000'000;
// audio_switch_pump: one frame (256 samples) every 5.333 ms with absolute deadlines. With this many
// frames queued or fewer, another one is requested on each tick, and below the minimum one more is
// requested to catch up (the system clock and the audio clock do not match exactly).
constexpr u64 kPumpIntervalNs = 1'000'000'000ull * SwitchAudioDriver::kChannelSamples / 48000;
constexpr size_t kTargetQueuedFrames = 6;
constexpr size_t kMinQueuedFrames = 2;
// mk9-nx (2026-10-21; port 56): pump ticks with the queue above its target before the oldest frame is dropped to make
// room (~0.34 s). Without it, an audout that stops releasing buffers (seen in Ryujinx) stops the game's audio engine
// altogether, and a game that waits for a voice to drain waits forever (mk9-nx's main-menu freeze).
constexpr uint32_t kStalledTicksBeforeDrop = 64;

// Port 1680: IAudioOut's RegisterBufferEvent (one more handle of the event libnx waits on) and GetReleasedAudioOutBuffers for all buffers
// in one request (libnx asks for one, and once more to hear that there is no other).
Result RegisterBufferEvent(Handle* event) {
  return serviceDispatch(audoutGetServiceSession_AudioOut(), 4, .out_handle_attrs = {SfOutHandleAttr_HipcCopy}, .out_handles = event);
}
Result GetReleased(const void* (&tags)[kBufferCount], u32* count) {
  static_assert(sizeof(void*) == sizeof(u64));
  const bool any_buffer = hosversionAtLeast(3, 0, 0);
  return serviceDispatchOut(audoutGetServiceSession_AudioOut(), any_buffer ? 8 : 5, *count,
                            .buffer_attrs = {u32(any_buffer ? SfBufferAttr_HipcAutoSelect : SfBufferAttr_HipcMapAlias) | SfBufferAttr_Out},
                            .buffers = {{tags, sizeof(tags)}});
}
// So many turns (a pump tick each, 5.3 ms) without the event, and the service is asked all the same: a buffer lasts 21.3 ms, so four at
// most are usual. A guard, should an event ever be lost.
constexpr uint32_t kQuietTurns = 8;

// Port 1189, audio_diag_stalls: when a client last delivered a frame (0: none, or the diagnostic is off).
std::atomic<bool> g_diag_stalls{false};
std::atomic<uint64_t> g_last_submit_tick{0};

// Port 1680: a sample of a folded frame that is not 0 (NoteGuestGap's question).
[[gnu::cold, gnu::noinline]] bool AnySample(const float* mix) {
  for (size_t i = 0; i < SwitchAudioDriver::kChannelSamples * 2; ++i) {
    if (mix[i] != 0.0f) return true;
  }
  return false;
}

}  // namespace

/* --- driver ------------------------------------------------------------------ */

SwitchAudioDriver::SwitchAudioDriver(memory::Memory* memory, rex::thread::Semaphore* semaphore)
    : AudioDriver(memory), semaphore_(semaphore) {}

SwitchAudioDriver::~SwitchAudioDriver() {
  std::lock_guard<std::mutex> guard(frames_mutex_);
  frames_.Clear([](Frame* frame) { std::free(frame->samples); });
  while (FrameBlock* const block = blocks_) {
    blocks_ = block->next;
    delete block;
  }
}

[[gnu::cold, gnu::noinline]] SwitchAudioDriver::Frame* SwitchAudioDriver::NewFrame() {
  if (!blocks_ || blocks_->used == FrameBlock::kFrames) {
    auto* const block = new FrameBlock;
    block->next = blocks_;
    blocks_ = block;
  }
  Frame* const frame = &blocks_->frames[blocks_->used];
  frame->samples = static_cast<float*>(memalign(64, kFrameSamples * sizeof(float)));
  if (!frame->samples) std::abort();  // (as operator new did here)
  ++blocks_->used;
  return frame;
}

void SwitchAudioDriver::SubmitFrame(uint32_t frame_ptr) {
  // Runs inside the guest callback while it holds the global critical region:
  // copy and return, never block on the device.
  const auto input_frame = memory_->TranslateVirtual<float*>(frame_ptr);
  Frame* const spare = frames_.spare();
  Frame* const frame = spare ? spare : NewFrame();
  static_assert(kChannelSamples == stereo_out::kSamples && kChannels == 6);
  // Port 1680: the channels that are silent are seen here, where the game has just written them.
  frame->scanned = StereoDirect() && !SoundOff(3);
  frame->parts = stereo_out::CopyFrame(frame->samples, input_frame, !frame->scanned);
  if (g_diag_stalls.load(std::memory_order_relaxed)) [[unlikely]]
    g_last_submit_tick.store(armGetSystemTick(), std::memory_order_relaxed);  // port 1189
  std::lock_guard<std::mutex> guard(frames_mutex_);
  frames_.Queue(frame);
}

// The next frame of this buffer (its samples stay until ReturnFrames), or null.
inline SwitchAudioDriver::Frame* SwitchAudioDriver::NextFrame(uint32_t left) {
  if (!frames_.any_taken()) {
    std::lock_guard<std::mutex> guard(frames_mutex_);
    frames_.Take(left);
    if (!frames_.any_taken()) {
      return nullptr;
    }
  }
  return frames_.NextTaken();
}

// (Port 1680: MixFrameInto's fold; the way for more than one client, a gain above the mix and frames with a word that is not finite.)
[[gnu::noinline]] void SwitchAudioDriver::FoldInto(float* stereo_out, Frame& frame, const StereoFold& fold, float gain, bool add) {
  g_output_ways.folded.Add();
  uint32_t non_finite = 0;
  bool rest_silent = frame.parts == FrameParts::kFront;  // blur-nx (2026-11-13, #62)
  const float frame_gain =
      gain * (frame.scanned ? StereoFrameGain(rest_silent) : StereoFrameGain(frame.samples, kChannelSamples, &rest_silent));
  if (rest_silent) {
    conversion::front_2_of_6_BE_to_interleaved_2_LE(stereo_out, frame.samples, kChannelSamples,
                                                    fold.scale * frame_gain, &non_finite, add);
  } else {
    if (frame.parts != FrameParts::kAll) {  // the silent pair that was not stored
      std::memset(frame.samples + 2 * kChannelSamples, 0, 2 * kChannelSamples * sizeof(float));
      frame.parts = FrameParts::kAll;
    }
    conversion::sequential_6_BE_to_interleaved_2_LE(stereo_out, frame.samples, kChannelSamples, fold,
                                                    frame_gain, &non_finite, add);
  }
  if (non_finite != 0) [[unlikely]] {
    RexSwitchPerfAdd(59, non_finite);
  }
}

bool SwitchAudioDriver::MixFrameToPcm(int16_t* pcm, const StereoFold& fold, float gain, bool release, uint32_t left, MixSeen& seen,
                                      float* mix, bool* sounded) {
  Frame* const frame = NextFrame(left);
  if (!frame) return false;
  stereo_out::Folded folded{~0u, false};
  if (frame->scanned) [[likely]] {
    const float scale = fold.scale * (gain * StereoFrameGain(frame->parts == FrameParts::kFront));
    const Frame* const next = frames_.next_taken();
    folded = stereo_out::FoldToPcm(frame->samples, next && !SoundOff(1) ? next->samples : frame->samples, frame->parts, fold, scale, pcm);
  }
  if (folded.top < 0x7F800000u) [[likely]] {
    // (what the clamped mix had: no sample above full scale, a peak of 1 at most)
    seen.peak = std::max(seen.peak, std::min(std::bit_cast<float>(folded.top), 1.0f));
    seen.sounding |= folded.sounding;
    *sounded = folded.top != 0;
    g_output_ways.direct[size_t(frame->parts)].Add();
  } else {
    FoldInto(mix, *frame, fold, gain, false);
    MixToPcm(mix, pcm, kChannelSamples * 2, seen);
    *sounded = AnySample(mix);
  }
  if (release) {
    auto released = semaphore_->Release(1, nullptr);
    assert_true(released);
  }
  return true;
}

void SwitchAudioDriver::AskAhead(bool all, bool lfe_heard) {
  if (!all) [[likely]] {
    std::lock_guard<std::mutex> guard(frames_mutex_);
    frames_.Look(1, [&](const Frame& frame) { stereo_out::AskFirst(frame.samples, frame.parts, lfe_heard); });
    return;
  }
  constexpr size_t kChannelBytes = kChannelSamples * sizeof(float);
  const auto ask = [](const Frame& frame, size_t from, size_t to) {
    const char* const p = reinterpret_cast<const char*>(frame.samples);
    for (size_t i = from; i < to; i += 64) __builtin_prefetch(p + i, 0, 2);  // into the L2
  };
  std::lock_guard<std::mutex> guard(frames_mutex_);
  frames_.Look(kFramesPerBuffer, [&](const Frame& frame) {
    ask(frame, 0, (frame.parts != FrameParts::kAll ? 2 : lfe_heard ? 6 : 3) * kChannelBytes);
    if (frame.parts == FrameParts::kRears || (frame.parts == FrameParts::kAll && !lfe_heard)) ask(frame, 4 * kChannelBytes, 6 * kChannelBytes);
  });
}

bool SwitchAudioDriver::MixFrameInto(float* stereo_out, const StereoFold& fold, float gain, bool release, bool add,
                                     uint32_t left) {
  Frame* const frame = NextFrame(left);
  if (!frame) return false;
  FoldInto(stereo_out, *frame, fold, gain, add);
  // Exactly one release per frame really consumed: that is what lets the guest
  // render the next one. With audio_switch_pump, PumpTick requests them at a fixed rate.
  if (release) {
    auto released = semaphore_->Release(1, nullptr);
    assert_true(released);
  }
  return true;
}

void SwitchAudioDriver::ReturnFrames() {
  if (!frames_.any_mixed()) return;
  std::lock_guard<std::mutex> guard(frames_mutex_);
  frames_.Return();
}

bool SwitchAudioDriver::DropOldestFrame() {
  std::lock_guard<std::mutex> guard(frames_mutex_);
  return frames_.Drop();
}

void SwitchAudioDriver::RequestFrame() {
  // The semaphore has a maximum: if the game does not serve the requests, the excess ones are lost.
  semaphore_->Release(1, nullptr);
}

/* --- system ------------------------------------------------------------------ */

struct SwitchAudioSystem::Output {
  // Port 933: read at start only. (Port 1473: here, not in FillAndAppend's statics.)
  const float output_gain = rex::audio::OutputGain(REXCVAR_GET(audio_output_gain));
  const float output_knee = rex::audio::OutputKnee(REXCVAR_GET(audio_output_knee));
  std::unique_ptr<BufferLog> buffer_log;  // port 953: audio_switch_buffer_log, null when off
  rex::audio::RepeatMute repeat_mute;     // port 953: audio_switch_mute_repeats
  bool mute_repeats = false;
  std::unique_ptr<rex::audio::AudioStallDiag> stall_diag;  // port 1189: audio_diag_stalls, null when off
  uint32_t frames_missing_total = 0;                       // port 1189: the output thread's own count
  Thread thread{};
  bool thread_created = false;
  std::atomic<bool> running{false};
  bool pump = false;  // audio_switch_pump, read when audio is opened
  uint32_t frames_per_tick = 1;  // blur-nx (2026-11-13, M-43): audio_switch_pump_pairs: 2
  uint32_t stalled_ticks = 0;   // port 56 (mk9-nx): PumpTick ticks with the queue above frames_in_queue
  uint64_t dropped_frames = 0;  // port 56 (mk9-nx): frames dropped because audout stopped consuming
  size_t frames_in_queue = kTargetQueuedFrames;  // audio_switch_frames_in_queue, read when audio is opened
  bool audout_initialized = false;
  bool audout_started = false;
  std::array<AudioOutBuffer, kBufferCount> buffers{};
  std::array<s16*, kBufferCount> samples{};
  // Port 542 (perf ids 33/34): guest-side dropouts, counting only. A run of frames the game did deliver but that are
  // exact digital silence, between frames with sound; audio_gap_counter, read when the audio is opened.
  bool gap_counter = true;
  bool last_frame_sounding = false;
  uint32_t gap_frames = 0;
  // blur-nx (2026-11-23, the boot crash of 17:32:19): audout refused three appends (0x1099) in a row, as nvservices
  // refused a GPU block. A buffer that failed to append was out of the rotation for good (only released buffers are
  // appended), so after three the output went silent for the rest of the session. The refused ones (bits by index) are
  // appended again, as filled, every few ms until audout takes them.
  uint32_t unappended = 0;
  uint64_t append_failures = 0, append_retried = 0;
  uint32_t fail_inject = 0;  // blur_audout_fail_inject, read when audio is opened
  uint64_t appends = 0;
  uint64_t unappended_since = 0;  // the tick of the first refusal still outstanding
  u64 last_played = 0;  // counter 57 (CountBuffer)
  // Port 1030: audio_switch_late_fill_ms in ticks (0: off), and the buffers waiting for their frames.
  u64 late_fill_ticks = 0;
  rex::audio::LateBuffers<kBufferCount> late;
  // Port 1680: audio_switch_short_output, read when the audio is opened; the device's buffer event (0: audoutWaitPlayFinish is used), the
  // turns in a row in which it brought nothing, and what the report says.
  bool short_output = true;
  Handle buffer_event = 0;
  uint32_t quiet_turns = 0;
  // One guest frame, folded and mixed, on its way to the buffer. (Port 1473: a whole buffer's four were kept, 8 KB, beside 2 KB on the
  // stack for each client's fold.)
  alignas(16) std::array<float, SwitchAudioDriver::kChannelSamples * 2> mix;
};

std::unique_ptr<AudioSystem> SwitchAudioSystem::Create(
    runtime::FunctionDispatcher* function_dispatcher) {
  return std::make_unique<SwitchAudioSystem>(function_dispatcher);
}

SwitchAudioSystem::SwitchAudioSystem(runtime::FunctionDispatcher* function_dispatcher)
    : AudioSystem(function_dispatcher) {}

SwitchAudioSystem::~SwitchAudioSystem() {
  StopOutput();
}

X_STATUS SwitchAudioSystem::CreateDriver([[maybe_unused]] size_t index,
                                         rex::thread::Semaphore* semaphore,
                                         AudioDriver** out_driver) {
  assert_not_null(out_driver);
  // The device opens with the first client and then stays open, playing
  // silence while nobody renders.
  if (!output_ && !StartOutput()) {
    return X_STATUS_UNSUCCESSFUL;
  }
  auto driver = new SwitchAudioDriver(memory_, semaphore);
  {
    std::lock_guard<std::mutex> guard(drivers_mutex_);
    drivers_.push_back(driver);
  }
  *out_driver = driver;
  return X_STATUS_SUCCESS;
}

void SwitchAudioSystem::DestroyDriver(AudioDriver* driver) {
  assert_not_null(driver);
  auto switch_driver = static_cast<SwitchAudioDriver*>(driver);
  {
    std::lock_guard<std::mutex> guard(drivers_mutex_);
    drivers_.erase(std::remove(drivers_.begin(), drivers_.end(), switch_driver), drivers_.end());
  }
  delete switch_driver;
}

bool SwitchAudioSystem::StartOutput() {
  auto output = std::make_unique<Output>();
  output->mute_repeats = REXCVAR_GET(audio_switch_mute_repeats);  // port 953
  if (REXCVAR_GET(audio_switch_buffer_log)) output->buffer_log = std::make_unique<BufferLog>();  // port 953
  rex::audio::NoteCallbackTimes(output->buffer_log != nullptr);  // port 1314
  output->pump = REXCVAR_GET(audio_switch_pump);
  output->gap_counter = REXCVAR_GET(audio_gap_counter);  // port 542
  if (REXCVAR_GET(audio_diag_stalls)) output->stall_diag = std::make_unique<rex::audio::AudioStallDiag>();  // port 1189
  g_last_submit_tick.store(0, std::memory_order_relaxed);
  g_diag_stalls.store(output->stall_diag != nullptr, std::memory_order_relaxed);
  output->fail_inject = static_cast<uint32_t>(std::max(REXCVAR_GET(blur_audout_fail_inject), 0));
  output->frames_per_tick = REXCVAR_GET(audio_switch_pump_pairs) ? 2 : 1;  // blur-nx (2026-11-13, M-43)
  if (const int32_t n = REXCVAR_GET(audio_switch_pump_frames); n >= 1) {  // blur-nx (2026-11-16, #196)
    output->frames_per_tick = uint32_t(n > 4 ? 4 : n);
  }
  output->frames_in_queue = static_cast<size_t>(std::clamp(REXCVAR_GET(audio_switch_frames_in_queue), 2, 32));
  if (output->pump) {  // port 1030: only with the pump, which asks for the frames meanwhile
    output->late_fill_ticks = armNsToTicks(u64(std::clamp(REXCVAR_GET(audio_switch_late_fill_ms), 0, 36)) * 1'000'000ull);
  }
  REXLOG_INFO("SwitchAudioSystem: 187.5 Hz pump {}{}, {} frames queued", output->pump ? "active" : "off",
              output->frames_per_tick == 2   ? " (two frames every 10.7 ms: audio_switch_pump_pairs)"
              : output->frames_per_tick > 2 ? " (frames back to back per tick: audio_switch_pump_frames)"
                                            : "",
              output->frames_in_queue);

  Result rc = audoutInitialize();
  if (R_FAILED(rc)) {
    REXLOG_ERROR("SwitchAudioSystem: audoutInitialize failed: 0x{:08X}", rc);
    return false;
  }
  output->audout_initialized = true;
  output->short_output = REXCVAR_GET(audio_switch_short_output);
  if (output->short_output && R_FAILED(RegisterBufferEvent(&output->buffer_event))) output->buffer_event = 0;  // port 1680
  REXLOG_INFO("SwitchAudioSystem: audout {} Hz, {} channels, PCM format {}",
              audoutGetSampleRate(), audoutGetChannelCount(), int(audoutGetPcmFormat()));
  if (audoutGetSampleRate() != 48000 || audoutGetChannelCount() != 2 ||
      audoutGetPcmFormat() != PcmFormat_Int16) {
    REXLOG_ERROR("SwitchAudioSystem: unexpected audout format");
    if (output->buffer_event) svcCloseHandle(output->buffer_event);
    audoutExit();
    return false;
  }

  for (size_t i = 0; i < kBufferCount; ++i) {
    output->samples[i] = static_cast<s16*>(memalign(0x1000, kBufferAllocBytes));
    if (!output->samples[i]) {
      REXLOG_ERROR("SwitchAudioSystem: out of memory for audio buffers");
      output_ = std::move(output);
      StopOutput();
      return false;
    }
    std::memset(output->samples[i], 0, kBufferAllocBytes);
    AudioOutBuffer& buffer = output->buffers[i];
    buffer.next = nullptr;
    buffer.buffer = output->samples[i];
    buffer.buffer_size = kBufferAllocBytes;
    buffer.data_size = kBufferBytes;
    buffer.data_offset = 0;
  }

  rc = audoutStartAudioOut();
  if (R_FAILED(rc)) {
    REXLOG_ERROR("SwitchAudioSystem: audoutStartAudioOut failed: 0x{:08X}", rc);
    output_ = std::move(output);
    StopOutput();
    return false;
  }
  output->audout_started = true;

  output_ = std::move(output);
  output_->running = true;
  rc = threadCreate(
      &output_->thread,
      [](void* arg) { static_cast<SwitchAudioSystem*>(arg)->OutputThreadMain(); }, this, nullptr,
      kOutputThreadStack, kOutputThreadPriority, -2);
  if (R_FAILED(rc)) {
    REXLOG_ERROR("SwitchAudioSystem: threadCreate failed: 0x{:08X}", rc);
    output_->running = false;
    StopOutput();
    return false;
  }
  output_->thread_created = true;
  rc = threadStart(&output_->thread);
  if (R_FAILED(rc)) {
    REXLOG_ERROR("SwitchAudioSystem: threadStart failed: 0x{:08X}", rc);
    output_->running = false;
    StopOutput();
    return false;
  }
  return true;
}

void SwitchAudioSystem::StopOutput() {
  if (!output_) {
    return;
  }
  output_->running = false;
  if (output_->thread_created) {
    threadWaitForExit(&output_->thread);
    threadClose(&output_->thread);
  }
  if (output_->audout_started) {
    audoutStopAudioOut();
  }
  if (output_->buffer_event) {
    svcCloseHandle(output_->buffer_event);
  }
  if (output_->audout_initialized) {
    audoutExit();
  }
  for (s16* samples : output_->samples) {
    std::free(samples);
  }
  output_.reset();
}

// Port 542 (wwe2k14-nx v1.0.1, its 0906b13f; hardened): a run of exact-silence frames between frames with sound,
// up to 48 frames (256 ms; longer is taken as intended silence), counted in perf ids 33 (frames) and 34 (gaps). A host
// underrun (already counted as a request without data) or no client at all is not a guest-side gap and ends the run.
// (Port 1680: `sounding`: a sample of the frame's mix is not 0.)
[[gnu::cold, gnu::noinline]] static void NoteGuestGap(bool& last_frame_sounding, uint32_t& gap_frames, bool sounding, bool not_the_guest) {
  if (not_the_guest) {
    last_frame_sounding = false;
    gap_frames = 0;
    return;
  }
  if (sounding) {
    if (gap_frames > 0 && gap_frames <= 48) {
      RexSwitchPerfAdd(33, gap_frames);
      RexSwitchPerfAdd(34, 1);
    }
    gap_frames = 0;
    last_frame_sounding = true;
  } else if (last_frame_sounding || gap_frames > 0) {
    last_frame_sounding = false;
    if (++gap_frames > 48) {
      gap_frames = 0;  // intended silence: stop tracking until sound returns
    }
  }
}

// Port 933: audio_output_gain is applied here, after the fold: the fold's conversion clamps each client's samples at
// full scale, so a gain passed into it would clip the loudest moments hard before the soft limit could round them off.
// (Port 1473: MixToPcm's loop with the gain in it, for a gain other than 1.)
[[gnu::cold, gnu::noinline]] static void GainedMixToPcm(const float* mix, s16* pcm, size_t count, float output_gain, float output_knee,
                                                        rex::audio::MixSeen& seen) {
  for (size_t i = 0; i < count; ++i) {
    float value = mix[i];
    if (!std::isfinite(value)) [[unlikely]] {
      ++seen.non_finite;
      value = 0.0f;
    }
    value *= output_gain;
    const float magnitude = std::fabs(value);
    seen.peak = std::max(seen.peak, magnitude);
    seen.saturated += magnitude > 1.0f ? 1 : 0;
    value = rex::audio::SoftLimit(value, output_gain, output_knee);  // (a gain of 1 or less: unchanged)
    pcm[i] = static_cast<s16>(std::lrint(std::clamp(value, -1.0f, 1.0f) * 32767.0f));
    seen.sounding |= pcm[i] != 0;
  }
}

// Port 1473 (host code round, 2026-12-27): a buffer's counters, only while a report reads them (RexSwitchPerfAdd leaves them alone
// otherwise): seven calls and a request to audout that brought nothing in every release.
[[gnu::cold, gnu::noinline]] static void CountBuffer(const rex::audio::MixSeen& seen, uint32_t frames_mixed, uint32_t frames_missing,
                                                     bool appended, bool ask_played, u64& last_played) {
  if (seen.non_finite != 0) RexSwitchPerfAdd(59, seen.non_finite);
  RexSwitchPerfAdd(21, seen.saturated);
  RexSwitchPerfAdd(22, seen.peak >= 0.98f ? 1 : 0);
  RexSwitchPerfAdd(24, frames_mixed);
  RexSwitchPerfAdd(25, frames_missing);
  if (appended) {
    RexSwitchPerfAdd(26, seen.sounding ? 1 : 0);
    RexSwitchPerfAdd(27, 1);
  }
  // blur-nx (2026-11-12, diagnostic): audout's own count of the samples it has played, beside the buffers appended
  // (counter 27). Blur's console races appended ~12 % more 1,024-sample buffers than 48 kHz plays (52.9 a second
  // against 46.9; the menus at 60 fps 47.1): either the device releases some buffers without playing them, or the
  // count is wrong. Counter 57: samples played in the interval (the output thread is the only caller).
  // renut-ultimate (2026-11-17, port 153): asked every 16th buffer (about 12 times a second), not at every one: an IPC
  // request to audout each time, in every game. The count is audout's running total, so the sum is the same.
  if (ask_played) {
    u64 played = 0;
    if (R_SUCCEEDED(audoutGetAudioOutPlayedSampleCount(&played))) {
      if (last_played && played >= last_played) RexSwitchPerfAdd(57, played - last_played);
      last_played = played;
    }
  }
}

// What a buffer's mix was.
struct SwitchAudioSystem::Mixed {
  rex::audio::MixSeen seen;  // how much the mix saturates before it is clipped (the crackling in handheld mode)
  uint32_t frames_mixed = 0;
  uint32_t frames_missing = 0;
};

// A buffer of any number of clients, any gain, or mute (with drivers_mutex_). Port 1680: apart from the usual way in FillAndAppend.
[[gnu::noinline]] void SwitchAudioSystem::MixClients(int16_t* samples, const StereoFold& fold, float gain, bool mute, bool track_gaps,
                                                     Mixed& mixed) {
  Output& output = *output_;
  // Port 1473: frame by frame to the end: folded and mixed, then made the buffer's samples.
  constexpr size_t kSamples = SwitchAudioDriver::kChannelSamples * 2;
  for (uint32_t frame = 0; frame < kFramesPerBuffer; ++frame) {
    float* const mix = output.mix.data();
    s16* const pcm = samples + frame * kSamples;
    bool filled = false;
    bool frame_missing = false;
    for (SwitchAudioDriver* driver : drivers_) {
      // A client with nothing queued contributes silence and gets no
      // release, exactly as the SDL driver does on underrun.
      if (driver->MixFrameInto(mix, fold, gain, !output.pump, filled, kFramesPerBuffer - frame)) {
        filled = true;
        ++mixed.frames_mixed;
        driver->missing_run = 0;
      } else {
        ++mixed.frames_missing;
        ++driver->missing_run;  // port 1030
        frame_missing = true;
      }
    }
    if (track_gaps) [[unlikely]]
      NoteGuestGap(output.last_frame_sounding, output.gap_frames, AnySample(mix), frame_missing || drivers_.empty());
    if (!filled || mute) [[unlikely]] {
      std::memset(pcm, 0, kSamples * sizeof(s16));
    } else if (output.output_gain != 1.0f) [[unlikely]] {
      GainedMixToPcm(mix, pcm, kSamples, output.output_gain, output.output_knee, mixed.seen);
    } else {
      rex::audio::MixToPcm(mix, pcm, kSamples, mixed.seen);
    }
  }
}

void SwitchAudioSystem::FillAndAppend(size_t buffer_index) {
  Output& output = *output_;
  auto* log = output.buffer_log.get();  // port 953
  const u64 fill_tick = log ? armGetSystemTick() : 0;
  // Snapshot once, so a change mid-buffer cannot split it across two mixes.
  float gain;
  const StereoFold fold = GetStereoFold(&gain);
  Mixed mixed;
  // Port 542: one relaxed load per buffer; nothing below is done when no report reads the counters.
  const bool counting = RexSwitchPerfAddOn();
  const bool track_gaps = output.gap_counter && counting;
  if (!track_gaps) {
    output.last_frame_sounding = false;
    output.gap_frames = 0;
  }
  s16* const samples = output.samples[buffer_index];
  const bool mute = REXCVAR_GET(audio_mute);
  {
    std::lock_guard<std::mutex> guard(drivers_mutex_);
    if (log) [[unlikely]] {  // port 953
      for (const SwitchAudioDriver* driver : drivers_) {
        const size_t depth = driver->QueuedFrames();
        log->window.min_queue = std::min(log->window.min_queue, depth);
        log->window.max_queue = std::max(log->window.max_queue, depth);
      }
    }
    constexpr size_t kSamples = SwitchAudioDriver::kChannelSamples * 2;
    // Port 1680: with one client and no gain above the mix, both in one.
    if (drivers_.size() == 1 && output.short_output && output.output_gain == 1.0f && !mute && !SoundOff(2)) [[likely]] {
      SwitchAudioDriver* const driver = drivers_[0];
      for (uint32_t frame = 0; frame < kFramesPerBuffer; ++frame) {
        s16* const pcm = samples + frame * kSamples;
        bool sounded = false;
        const bool there = driver->MixFrameToPcm(pcm, fold, gain, !output.pump, kFramesPerBuffer - frame, mixed.seen,
                                                 output.mix.data(), &sounded);
        if (there) [[likely]] {
          ++mixed.frames_mixed;
          driver->missing_run = 0;
        } else {
          ++mixed.frames_missing;
          ++driver->missing_run;
          std::memset(pcm, 0, kSamples * sizeof(s16));
        }
        if (track_gaps) [[unlikely]] NoteGuestGap(output.last_frame_sounding, output.gap_frames, sounded, !there);
      }
    } else {
      MixClients(samples, fold, gain, mute, track_gaps, mixed);
    }
    for (SwitchAudioDriver* driver : drivers_) driver->ReturnFrames();
  }
  output.frames_missing_total += mixed.frames_missing;
  if (output.stall_diag && !mute) [[unlikely]] {  // port 1189
    SilenceEnded(mixed.frames_mixed != 0, mixed.seen.sounding);
  }
  RexSwitchPerfMax(23, static_cast<u64>(std::min(mixed.seen.peak, 100.0f) * 10000.0f));
  output.buffers[buffer_index].data_size = kBufferBytes;
  output.buffers[buffer_index].data_offset = 0;
  if (log) [[unlikely]]
    log->Observe(samples, fill_tick, mixed.frames_missing, mixed.seen.saturated);  // port 953
  if (output.mute_repeats && !mute) [[unlikely]]
    MuteRepeats(samples);  // port 953
  ++output.appends;
  Result rc = (output.fail_inject && output.appends % output.fail_inject == 0)
                  ? MAKERESULT(153, 8)  // blur_audout_fail_inject: as audout's refusal (0x1099)
                  : audoutAppendAudioOutBuffer(&output.buffers[buffer_index]);
  if (counting) [[unlikely]] {
    CountBuffer(mixed.seen, mixed.frames_mixed, mixed.frames_missing, R_SUCCEEDED(rc), (output.appends & 15) == 0, output.last_played);
  } else {
    output.last_played = 0;  // counted from the next time it is asked
  }
  if (R_FAILED(rc)) [[unlikely]] {
    AppendRefused(buffer_index, rc);
  }
}

[[gnu::cold, gnu::noinline]] void SwitchAudioSystem::MuteRepeats(int16_t* samples) { output_->repeat_mute.Process(samples); }

[[gnu::cold, gnu::noinline]] void SwitchAudioSystem::SilenceEnded(bool mixed, bool sounding) {
  const auto line = output_->stall_diag->Filled(uint64_t(kBufferSamples) * 1'000'000'000ull / 48000, mixed, sounding);
  if (line.kind != rex::audio::AudioStallDiag::Kind::kNone)
    REXLOG_WARN("[audio] {:.0f} ms of silence in the game's own frames, ended now", double(line.ns) / 1e6);
}

[[gnu::cold, gnu::noinline]] void SwitchAudioSystem::AppendRefused(size_t buffer_index, uint32_t rc) {
  Output& output = *output_;
  // blur-nx (2026-11-23): kept for another try (OutputThreadMain); the first 8 and every 256th logged.
  if (!output.unappended) output.unappended_since = armGetSystemTick();
  output.unappended |= 1u << buffer_index;
  const uint64_t n = ++output.append_failures;
  if (n <= 8 || (n & 255) == 0) {
    REXLOG_ERROR("SwitchAudioSystem: audoutAppendAudioOutBuffer failed: 0x{:08X} (failure {}; buffers waiting to be "
                 "appended again: 0x{:X})",
                 rc, n, output.unappended);
  }
}

// blur-nx (2026-11-23): the buffers audout refused, appended again as they were filled.
[[gnu::cold, gnu::noinline]] void SwitchAudioSystem::RetryUnappended() {
  Output& output = *output_;
  for (size_t i = 0; i < kBufferCount && output.unappended; ++i) {
    if (!(output.unappended & (1u << i))) continue;
    if (R_FAILED(audoutAppendAudioOutBuffer(&output.buffers[i]))) {
      ++output.append_failures;
      return;  // still refused: the next wake tries again
    }
    output.unappended &= ~(1u << i);
    ++output.append_retried;
    if (!output.unappended) {
      REXLOG_WARN("SwitchAudioSystem: audout takes buffers again, {:.0f} ms after the first refusal ({} refusals, {} "
                  "buffers appended on a later try so far)",
                  double(armTicksToNs(armGetSystemTick() - output.unappended_since)) / 1e6, output.append_failures,
                  output.append_retried);
    }
  }
}

bool SwitchAudioSystem::FramesReady() {
  std::lock_guard<std::mutex> guard(drivers_mutex_);
  for (SwitchAudioDriver* driver : drivers_) {
    if (!rex::audio::ClientReady(driver->QueuedFrames(), driver->missing_run, kFramesPerBuffer)) return false;
  }
  return true;
}

void SwitchAudioSystem::PumpTick() {
  std::lock_guard<std::mutex> guard(drivers_mutex_);
  for (SwitchAudioDriver* driver : drivers_) {
    // blur-nx (2026-11-13, M-43): a tick asks for frames_per_tick frames (two every 10.7 ms with
    // audio_switch_pump_pairs), each with the one-frame rule below; those asked this tick are not queued yet.
    const size_t queued_at_tick = driver->QueuedFrames();
    for (uint32_t k = 0; k < output_->frames_per_tick; ++k) {
      const size_t queued = queued_at_tick + k;
      if (queued <= output_->frames_in_queue) {
        driver->RequestFrame();
        output_->stalled_ticks = 0;
      } else if (++output_->stalled_ticks >= kStalledTicksBeforeDrop) [[unlikely]] {
        DropOne(driver);
      }
    }
    if (queued_at_tick < kMinQueuedFrames) {
      driver->RequestFrame();  // the queue has emptied: one more to catch up
    }
  }
}

[[gnu::cold, gnu::noinline]] void SwitchAudioSystem::DropOne(SwitchAudioDriver* driver) {
  if (!driver->DropOldestFrame()) return;
  // port 56 (mk9-nx): audout is not consuming; keep the game's audio clock running (see kStalledTicksBeforeDrop).
  driver->RequestFrame();
  if (output_->dropped_frames++ == 0) {
    REXLOG_WARN("SwitchAudioSystem: audout stopped consuming frames; dropping the oldest to keep the game's "
                "audio running");
  }
}

// Port 1189 (audio_output_thread_cores).
[[gnu::cold, gnu::noinline]] static void ChooseOutputCores(uint32_t cores) {
  const int preferred = 31 - __builtin_clz(cores);
  const bool ok = RexSwitchSetCurrentThreadCores(preferred, cores);
  REXLOG_INFO("SwitchAudioSystem: output thread on cores {:#x}, preferring {}{} (audio_output_thread_cores)", cores,
              preferred, ok ? "" : ": NOT taken");
}

// Port 1030: the buffers that waited for their frames (looked at once a pump tick, 5.3 ms).
[[gnu::cold, gnu::noinline]] void SwitchAudioSystem::FillLate() {
  Output& output = *output_;
  for (size_t index; output.late.count() && output.late.Take(armGetSystemTick(), output.late_fill_ticks, FramesReady(), &index);) {
    FillAndAppend(index);
  }
}
[[gnu::cold, gnu::noinline]] bool SwitchAudioSystem::HoldLate(size_t index) {
  Output& output = *output_;
  if (!output.late.Hold(index, armGetSystemTick(), output.late_fill_ticks, FramesReady())) return false;
  if (output.buffer_log) ++output.buffer_log->window.late;
  return true;
}

// Port 1189, audio_diag_stalls.
[[gnu::cold, gnu::noinline]] void SwitchAudioSystem::StallTick() {
  Output& output = *output_;
  using Diag = rex::audio::AudioStallDiag;
  const u64 last = g_last_submit_tick.load(std::memory_order_relaxed);  // before the clock: a gap is never negative
  const Diag::Line line = output.stall_diag->Tick(armTicksToNs(armGetSystemTick()), armTicksToNs(last),
                                                  output.frames_missing_total);
  if (line.kind == Diag::Kind::kGap)
    REXLOG_WARN("[audio] the game delivered no frame for {:.1f} ms, ended now; the output was short of {} frames",
                double(line.ns) / 1e6, line.missing);
  else if (line.kind == Diag::Kind::kShort)
    REXLOG_WARN("[audio] the output was short of {} frames; the game's last one came {:.1f} ms ago", line.missing,
                double(line.ns) / 1e6);
}

// Port 953, audio_switch_buffer_log: once a second.
[[gnu::cold, gnu::noinline]] void SwitchAudioSystem::LogWindow(uint32_t released_in_wake) {
  Output& output = *output_;
  auto* log = output.buffer_log.get();
  auto& w = log->window;
  if (released_in_wake >= kBufferCount) ++w.empty_wakes;
  const u64 now = armGetSystemTick();
  const u64 elapsed = armTicksToNs(now - log->start);
  if (elapsed >= 1'000'000'000ull) {
    // Port 1314 (PES18-NX): what a gap was: the game's lock held elsewhere, or the game's own mixing that long.
    uint64_t lock_wait_ns = 0, callback_ns = 0;
    rex::audio::CallbackTimes(&lock_wait_ns, &callback_ns);
    REXLOG_WARN("[audio-buffers] {:.0f}ms buffers={} queue_min/max={}/{} missing256={} "
                "matches256={} repeats1024={} clipped={} empty_wakes={} late={} max_fill_gap_ms={:.2f} "
                "append_failures_total={} drops_total={} lock_wait_max_ms={:.1f} callback_max_ms={:.1f}",
                double(elapsed) / 1e6, w.buffers, w.min_queue == SIZE_MAX ? -1 : int(w.min_queue),
                w.max_queue, w.missing, w.matches, w.repeats, w.clipped, w.empty_wakes, w.late,
                double(armTicksToNs(w.max_gap)) / 1e6, output.append_failures, output.dropped_frames,
                double(lock_wait_ns) / 1e6, double(callback_ns) / 1e6);
    w = {};
    log->start = now;
  }
}

void SwitchAudioSystem::ServeBuffer(const void* tag) {
  Output& output = *output_;
  const ptrdiff_t index = static_cast<const AudioOutBuffer*>(tag) - output.buffers.data();
  if (index >= 0 && index < ptrdiff_t(kBufferCount)) {
    if (!output.late_fill_ticks || !HoldLate(size_t(index))) [[likely]] {  // port 1030
      FillAndAppend(size_t(index));
    }
  }
}

uint32_t SwitchAudioSystem::ServeReleased(uint64_t timeout_ns) {
  Output& output = *output_;
  if (!output.buffer_event || SoundOff(4)) [[unlikely]] return ServePlayFinish(timeout_ns);
  const Result rc = svcWaitSynchronizationSingle(output.buffer_event, timeout_ns);
  if (R_SUCCEEDED(rc)) {
    g_output_ways.events.Add();
    svcResetSignal(output.buffer_event);  // before the question: a buffer that comes back after it signals again
    if (output.short_output && !SoundOff(1)) {
      // Port 1680: the frames of the buffer that is about to be filled come from the memory while the service answers.
      const bool lfe_heard = GetStereoFold().lfe != 0.0f;
      std::lock_guard<std::mutex> guard(drivers_mutex_);
      for (SwitchAudioDriver* driver : drivers_) driver->AskAhead(drivers_.size() != 1, lfe_heard);
    }
  } else {
    if (R_VALUE(rc) != KERNELRESULT(TimedOut)) [[unlikely]] svcSleepThread(1'000'000);  // (port 1473: never round again at once)
    if (++output.quiet_turns < kQuietTurns) [[likely]] {
      g_output_ways.quiet.Add();
      return 0;
    }
  }
  output.quiet_turns = 0;
  const void* tags[kBufferCount] = {};
  u32 count = 0;
  if (R_FAILED(GetReleased(tags, &count))) [[unlikely]] return 0;
  count = std::min(count, kBufferCount);
  for (u32 i = 0; i < count; ++i) ServeBuffer(tags[i]);
  return count;
}

[[gnu::noinline]] uint32_t SwitchAudioSystem::ServePlayFinish(uint64_t timeout_ns) {
  AudioOutBuffer* released = nullptr;
  u32 released_count = 0;
  Result rc = audoutWaitPlayFinish(&released, &released_count, timeout_ns);
  // Port 1473: a wait that fails at once (any failure but its time being up) would turn this loop without a pause, above everything else on
  // the system's core.
  if (R_FAILED(rc) && R_VALUE(rc) != KERNELRESULT(TimedOut)) [[unlikely]] svcSleepThread(1'000'000);
  // libnx hands back one released buffer per call; drain the rest so none is
  // left out of the rotation.
  uint32_t released_in_wake = 0;  // blur-nx (2026-11-12, diagnostic): counter 58, in OutputThreadMain
  // (Port 1473: no more than there are. One that comes back again meanwhile was given back after the wait, so the next wait ends at once.)
  while (R_SUCCEEDED(rc) && released && released_count) {
    ++released_in_wake;
    ServeBuffer(released);
    if (released_in_wake == kBufferCount) break;
    released = nullptr;
    released_count = 0;
    rc = audoutGetReleasedAudioOutBuffer(&released, &released_count);
  }
  return released_in_wake;
}

void SwitchAudioSystem::OutputThreadMain() {
  Output& output = *output_;
  // banjo-nx (2026-10-27): on the system core when the process has it (threading_switch.h, banjo_system_core), above
  // the Audio Worker and the XMA Decoder there (0x2B; Horizon does not preempt between equal priorities). It also
  // samples that core's idle time for the report.
  const bool on_system_core = RexSwitchMoveCurrentThreadToSystemCore(kOutputThreadPriority - 1);
  if (const uint32_t cores = uint32_t(REXCVAR_GET(audio_output_thread_cores)) & 7u; cores && !on_system_core) {  // port 1189
    ChooseOutputCores(cores);
  }
  for (size_t i = 0; i < kBufferCount; ++i) {
    FillAndAppend(i);
  }
  const u64 interval = armNsToTicks(kPumpIntervalNs * output.frames_per_tick);  // blur-nx (2026-11-13, M-43)
  auto* log = output.buffer_log.get();  // port 953
  if (log) log->start = armGetSystemTick();
  u64 deadline = armGetSystemTick() + interval;
  while (output.running.load(std::memory_order_relaxed)) {
    if (on_system_core) RexSwitchSampleCoreIdle();  // banjo-nx (2026-10-27): at most every 100 ms
    if (output.unappended) RetryUnappended();      // blur-nx (2026-11-23)
    if (output.late_fill_ticks) [[unlikely]] FillLate();  // port 1030
    u64 timeout_ns = output.unappended ? 5'000'000ull : kWaitTimeoutNs;
    if (output.pump) {
      const u64 now = armGetSystemTick();
      if (now >= deadline) {
        PumpTick();
        deadline += interval;
        if (now >= deadline) {
          deadline = now + interval;  // more than one tick late: no catch-up burst
        }
        continue;
      }
      const u64 to_deadline = armTicksToNs(deadline - now);  // at most until the next deadline
      if (to_deadline < timeout_ns) timeout_ns = to_deadline;
    }
    const uint32_t released_in_wake = ServeReleased(timeout_ns);  // blur-nx (2026-11-12, diagnostic): counter 58, below
    // blur-nx (2026-11-12, diagnostic): a wake that found every buffer released: the device had nothing left to play.
    if (released_in_wake >= kBufferCount) RexSwitchPerfAdd(58, 1);
    if (output.stall_diag) [[unlikely]] {  // port 1189
      StallTick();
    }
    // Port 953: report after servicing every released buffer, outside all driver locks.
    if (log) [[unlikely]]
      LogWindow(released_in_wake);
  }
}

}  // namespace rex::audio::nx
