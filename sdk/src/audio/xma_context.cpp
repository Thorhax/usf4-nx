/**
******************************************************************************
* Xenia : Xbox 360 Emulator Research Project                                 *
******************************************************************************
* Copyright 2021 Ben Vanik. All rights reserved.                             *
* Released under the BSD license - see LICENSE in the root for more details. *
******************************************************************************
*
* @modified    Tom Clay, 2026 - Adapted for ReXGlue runtime
*/

#include <algorithm>
#include <atomic>  // port 810
#include <chrono>
#include <condition_variable>
#include <cstring>
#include <deque>
#include <fstream>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <new>  // port 421: std::nothrow, std::bad_alloc
#include <set>
#include <system_error>
#include <thread>
#include <vector>

#include <rex/audio/xma/cache_limit.h>  // port 2028
#include <rex/audio/xma/codec_pool.h>  // port 1217
#include <rex/audio/xma/context.h>
#include <rex/audio/xma/decoder.h>
#include <rex/audio/xma/helpers.h>
#include <rex/audio/xma/output_rule.h>  // port 1029
#include <rex/dbg.h>
#include <rex/logging.h>
#include <rex/memory/ring_buffer.h>
#include <rex/platform.h>
#include <rex/stream.h>
#include <rex/cvar.h>
#include <rex/sys_counters.h>  // port 1684: ReportIsWritten
#include <rex/latched_switch.h>  // port 1178
#include <rex/system/xmemory.h>  // port 1737: MarkExportWritePhysical
#include <rex/filesystem.h>
#include <cmath>

#include <rex/audio/xma/frame_bytes.h>  // port 1687
#include <rex/audio/xma/frame_guard.h>  // port 810
#include <rex/audio/xma/frame_pcm.h>  // port 1475
#include <rex/audio/xma/opus_44k.h>  // port 1475
#include <rex/audio/xma/xmo_samples.h>  // port 1684
#include <rex/filesystem/xmo.h>  // culdcept-nx (2026-11-20)

#include "xmo_opus.h"

#if defined(__aarch64__) && !REX_ARCH_AMD64
#include <arm_neon.h>
#include <arm_acle.h>
#endif

extern "C" {
#if REX_COMPILER_MSVC
#pragma warning(push)
#pragma warning(disable : 4101 4244 5033)
#endif
#include "libavcodec/avcodec.h"
#include "libavcodec/xmaframes.h"
#include "libavutil/error.h"
#if REX_COMPILER_MSVC
#pragma warning(pop)
#endif
}  // extern "C"

// Credits for most of this code goes to:
// https://github.com/koolkdev/libertyv/blob/master/libav_wrapper/xma2dec.c

REXCVAR_DEFINE_BOOL(mua_xma_stop_at_buffer_change, false, "Audio",
                    "mua-nx (port 811): a decode pass ends when the read moves into the other input buffer; the new "
                    "buffer is decoded from the next kick, after the game's threads have run (Marvel: Ultimate Alliance "
                    "marks a music buffer valid long before it fills it and copies the data in as the decoder reaches "
                    "it; decoding on in the same pass read stale packets). NOT exact for a game that fills its buffers "
                    "first and kicks once: its second buffer waits for the next kick. false (the default): decode on in "
                    "the same pass, as before");
REXCVAR_DEFINE_BOOL(xma_frame_guard, true, "Audio",
                    "mua-nx (port 810): a frame BitStream::Copy cannot copy inside its buffers (a read offset inside the "
                    "packet header, or a frame shorter than its own header: the copy's unsigned count and source wrap) "
                    "is skipped like 'no bits to copy', never copied: valid audio is unchanged, a corrupt stream no "
                    "longer crashes in memcpy. false: copied as before");
REXCVAR_DEFINE_INT32(audio_dump_xma_s, 0, "Audio",
                     "Diagnostic: seconds of each XMA context that are saved to "
                     "xma_<context>_frames/output_<hz>.wav next to the executable; 0 = none");
REXCVAR_DEFINE_INT32(audio_dump_xma_from_s, 0, "Audio",
                     "Diagnostic: seconds after the first XMA audio before starting to dump");
REXCVAR_DEFINE_INT32(audio_dump_xma_contexts, 12, "Audio",
                     "Diagnostic: maximum number of XMA contexts that are dumped");
REXCVAR_DEFINE_INT32(audio_dump_xma_mb, 32, "Audio",
                     "Diagnostic: maximum MB of accumulated XMA audio not yet written");
REXCVAR_DEFINE_INT32(audio_dump_xma_min_s, 2, "Audio",
                     "Diagnostic: minimum seconds of an XMA sound that are saved when it ends");
// banjo-nx (2026-10-27, #4): the decoded-frame cache (XmaContext::DecodeFrame).
// blur-nx (2026-11-13, M-02 and M-09 of docs/cpu-moonshots-50-1113.md): v2, keyed by (format, previous packet, packet).
REXCVAR_DEFINE_BOOL(banjo_xma_frame_cache, true, "Banjo/Audio",
                    "XMA: a frame met before right after the same previous frame (or as the first after the codec "
                    "opened), in the same format, takes the samples decoded then instead of FFmpeg's decode (exact: "
                    "a frame's samples depend on those alone)");
REXCVAR_DEFINE_BOOL(banjo_xma_frame_cache_verify, false, "Banjo/Debug",
                    "XMA frame cache: decode every frame anyway and compare the cached samples with FFmpeg's; the log "
                    "counts the answers and the differences every 10 s");
// blur-nx (2026-11-13, M-05 of docs/cpu-moonshots-50-1113.md): PrepareDecoder / OpenCodec.
REXCVAR_DEFINE_BOOL(banjo_xma_codec_lazy_open, true, "Banjo/Audio",
                    "XMA, with the frame cache on: a new sound's codec is opened before its first decode, not at its "
                    "first frame (a sound the cache answers whole never opens one; exact: the codec is opened fresh "
                    "before it decodes anything of the sound)");
// Port 1216 (fh1-nx, KazekiKitten, 2026-12-26: its xma_lazy_decoder_state): Setup made FFmpeg's decoder state (468,704
// bytes, zeroed) for each of the 320 contexts at the start, 143 MB, and nothing ever used one: the first sound of a
// context frees it and opens its own (OpenCodec). Now a context has none until then, and one the game releases gives
// its own back. Beside it Setup took a 128 KB buffer a context (40 MB) whose bytes nothing reads: it is there so that
// FFmpeg takes the packet by reference, for which any size does.
REXCVAR_DEFINE_BOOL(renut_xma_state_on_demand, true, "Renut",
                    "XMA: a context's decoder (0.46 MB) is made at its first decode and given back when the game releases "
                    "the context. false: one for each of the 320 contexts from the start, with a 128 KB packet buffer "
                    "each, 183 MB in all, as before")
    .lifecycle(rex::cvar::Lifecycle::kRequiresRestart);
// Port 1217 (fh1-nx, KazekiKitten, 2026-12-26): codec_pool.h.
REXCVAR_DEFINE_INT32(renut_xma_codec_pool, 8, "Renut",
                     "XMA: a new sound takes an open decoder of its rate and channels, flushed (the state of a new one, "
                     "byte for byte), the context's own or one of at most this many kept from released contexts and "
                     "other formats (0.46 MB each). 0: every sound opens a new one, as before")
    .range(0, 64)
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
// Port 1218 (fh1-nx, KazekiKitten, 2026-12-26: its xma_direct_decode).
REXCVAR_DEFINE_BOOL(renut_xma_direct_decode, true, "Renut",
                    "XMA: a frame goes to FFmpeg's frame decoder itself, into memory of ours, not through FFmpeg's packet "
                    "queue, its frame buffers and their side data (the same samples). false: "
                    "avcodec_send_packet / avcodec_receive_frame, as before")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
// blur-nx (2026-11-13, M-01 of docs/cpu-moonshots-50-1113.md): the proof of the one-frame catch-up.
REXCVAR_DEFINE_BOOL(banjo_xma_frame_cache_chain_verify, false, "Banjo/Debug",
                    "Diagnostic (M-01): a second FFmpeg codec per context decodes every frame, the ones the frame cache "
                    "answered too (the full chain, as before 2026-11-13), and every frame the context's own codec decodes "
                    "after its one-frame catch-up, and (blur-nx 2026-11-13, cache v2) every frame the cache answers, is "
                    "compared with it, byte for byte (the 10 s line's 'chain verify')");
// katamari-nx (2026-10-31): the console's constant tone (an XMA context repeating one 128-sample subframe).
REXCVAR_DEFINE_INT32(audio_xma_loop_trace, 0, "Audio",
                     "Diagnostic: log the loop fields of a context each time it jumps back to its loop start "
                     "or decodes the same frame several times in a row (at most this many lines a context; "
                     "0 = off). Also: a sound's input ending, the game re-submitting input or re-validating the "
                     "output, a drained output marked done, a clear");
// katamari-nx (2026-11-01): rc5's whole-buffer loop made the one-shot effects loop forever (the user's console run).
// The trace of runs menu6_end and game6_end: every sound with loop count 255 and no loop end that reached the end of
// its input was released by the game 60-70 ms later (3 on the menus, 16 in the practice room); the game's own loops
// re-submit their buffer. So they are one-shots that play to their end (off is the default since rc6).
REXCVAR_DEFINE_BOOL(audio_xma_whole_buffer_loop, false, "Audio",
                    "XMA: a context with a loop count and no loop end (loop end below bit 32) goes back to its first "
                    "frame past the buffer's last one (rc5: Beautiful Katamari's one-shot effects then loop forever). "
                    "false = it plays to the end of its input, as Xenia's decoder does (no frame starts at such an "
                    "end) and as the game expects");
REXCVAR_DEFINE_BOOL(audio_xma_output_done_when_drained, false, "Audio",
                    "XMA: a pass that finds no input left, nothing pending and the output ring empty (the game took "
                    "every sample) clears output_buffer_valid, as Xenia clears it whenever the ring is empty after a "
                    "pass: the sound is done. false = only a pass that wrote PCM and filled the ring clears it "
                    "(banjo-nx's rule)");
// Port 613 (f3-nx v1.0.2, YottaImoto/F3NX 5c276b60, its xma_context.cpp of 2026-12-07, the title music that kept playing
// over the intro): a decode stores its snapshot's loop count back only when the decode changed it (a pass of a counted
// loop). The guest's own change made during the decode (XMASetLoopData, or a loop's exit: the count set to 0) was undone
// by storing the snapshot's count back, and the loop went on (as port 57 found for output_buffer_read_offset). A decode
// and the guest that both change it in one pass: the decode's count, as before.
// Port 775 (2026-12-14, from edge_of_time_nx 1.0.0): context.h, UpdateContextWord and PublishDecodeProgress.
REXCVAR_DEFINE_BOOL(xma_context_word_updates, true, "Audio",
                    "XMA: the game's calls and the decoder change only their own fields of a sound's context, each word "
                    "at once. false: all 64 bytes read, changed and written back, as before (a change the other side "
                    "made in between undone: a played buffer offered again, a read offset lost)")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
// Port 1029 (nfsmw-nx): rex/audio/xma/output_rule.h.
REXCVAR_DEFINE_BOOL(xma_zero_output_on_reuse, true, "Audio",
                    "XMA: the free part of a context's output is zeroed at its first use after a reset, so a new sound does "
                    "not start with a piece of the one that had the context before. false: left as it is, as before")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(xma_loop_count_guest_kept, true, "Audio",
                    "XMA: a decode stores its loop count back only when it changed it, so the game's own change made "
                    "during the decode (a loop's exit) stays (f3-nx). false: the decode's snapshot always stored back "
                    "(the game's change undone)")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
// Port 767 (2026-12-14, upstream ReXGlue SDK v0.15.0, its 7e3ecfa5 of 2026-12-07, with dwreckgg; BSD 3-Clause).
REXCVAR_DEFINE_BOOL(xma_offset_past_end_swaps, true, "Audio",
                    "XMA: a read offset at or past the end of the input buffer ends that buffer and goes on in the other "
                    "one (upstream ReXGlue v0.15.0). false: the context stops with an error, as before")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
// blur-nx (2026-11-12, CPU batch 3; port 111): 24 filled in Blur's first race minute and answered 26 % of the frames; 256
// answered 65 % (the XMA Decoder 15.2 -> 10.9 ms a frame, 23.84 -> 24.77 fps on the console, 0 differences in the sampled
// verify). It is heap: the heap's room at the race's end was 834 MB with 24 and about 600 MB with 256 (Blur's texture
// reserve is 384 MB). The default stays 24: a game with many short repeated sounds sets more in its toml, carefully
// when it is near its texture limit.
// blur-nx (2026-11-13, #12 of Blur's docs/cpu-near-exact-50-1113.md, the user's choice of near-exact ideas): a node
// matches on its 64-bit key (two CRC32C streams of the packet with the previous packet's mixed in), the format and the
// sizes, without comparing the two packets' bytes. NOT exact: a key collision (about 2^-64 a lookup for compressed
// audio) would answer another frame's samples. The cache's report counts the collisions the byte compare finds.
REXCVAR_DEFINE_BOOL(banjo_xma_frame_cache_hash_only, false, "Banjo/Audio",
                    "XMA frame cache: match nodes on the 64-bit key, format and sizes without comparing the packets' "
                    "bytes (near-exact #12; a key collision would answer another frame's samples)");

REXCVAR_DEFINE_INT32(banjo_xma_frame_cache_mb, 24, "Banjo/Audio",
                     "XMA frame cache: memory for the decoded frames (about 2 KB each); full, the frames least "
                     "answered make room (a clock). A game with many short repeated sounds may want more (Blur's "
                     "first cache: 256, 26 -> 65 % of the frames answered)")
    .range(1, 512);  // blur-nx (2026-11-12; port 120): up to 512, was 256 (Blur filled 256 MB in about 90 s of racing)
// Port 2028 (juiced2-nx, 2026-12-28): rex/audio/xma/cache_limit.h.
REXCVAR_DEFINE_INT32(renut_xma_cache_floor_mb, 24, "Renut",
                     "XMA frame cache: the memory governor (blur_xma_cache_governor) leaves it at least this many MB, or all of "
                     "banjo_xma_frame_cache_mb where that is less. A cache cut to a few MB answers little, and the decoder's time "
                     "comes back while memory is short. 0: a quarter of the cache at worst, whatever is left of it, as before")
    .range(0, 512);

// pgr4-nx (2026-12-10, core 3's host threads; the user: the stage, the audio workers and the XMA decoder down by a
// third). An XMO sound's Opus is decoded once, in order from its first packet, into a store of the sound's PCM (one
// decoder a sound, its own); a context that plays the sound from its start (its decoder put at packet 0: the first frame
// or a loop back near the start) reads the store instead of decoding again. Opus decodes the same packets from the same
// state to the same samples, so the frames are the ones the context's own decoder made. On PGR4's start line the XMA
// Decoder thread was 13.5 % of core 3, most of it libopus decoding the cars' engine loops (1-3.6 s mono sounds, ten and
// more contexts) again at every loop. A context that seeks into a sound (its decoder put past packet 0) decodes as before.
REXCVAR_DEFINE_BOOL(renut_xmo_pcm_store, true, "Renut",
                    "XMO sounds' Opus decoded once a sound, from its start, and kept: a context playing a sound from "
                    "its start reads the kept samples (the same as its own decoder made). Off: every context decodes")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_INT32(renut_xmo_pcm_store_mb, 48, "Renut",
                     "renut_xmo_pcm_store: the most the kept samples take (MB); a sound that does not fit decodes as "
                     "before")
    .range(1, 512)
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(renut_xmo_pcm_store_verify, false, "Renut",
                    "renut_xmo_pcm_store: the context's own decoder decodes as well, and each packet's samples are "
                    "compared with the kept ones (a 10 s line counts the packets that differ)")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);

namespace {

// Robotic audio diagnostic: 16-bit big-endian PCM of an XMA context, kept in memory until the
// requested seconds are collected, then written as a little-endian WAV in one go.
struct XmaDump {
  uint32_t frequency = 0;
  uint32_t channels = 0;
  std::vector<int16_t> samples;
  bool written = false;
  uint32_t sequence = 0;  // segment number in the file name
};

std::mutex dump_xma_mutex;
std::map<std::pair<uint32_t, int>, XmaDump> dumped_xma;  // (context, 0 frames / 1 output)
uint32_t dumped_files_xma = 0;
uint32_t dumped_sequence_xma = 0;
uint32_t recorded_xma = 0;
size_t accumulated_samples_xma = 0;  // total of the dumps not yet written
// Contexts currently accumulating (at most audio_dump_xma_contexts): with all of them at once
// the memory cap filled up and none got written.
std::set<uint32_t> dumped_contexts_xma;
bool dump_xma_with_clock = false;
std::chrono::steady_clock::time_point dump_xma_start;

// Written on a separate thread: on the Switch SD the file can take a while, and the caller holds
// the context lock on the game's audio thread.
[[gnu::cold]] void WriteDumpXmaInThread(uint32_t context, int type, const XmaDump& v) {
  const std::string number = std::to_string(context);
  const auto path = rex::filesystem::GetExecutableFolder() /
                    ("xma_" + std::string(number.size() < 3 ? 3 - number.size() : 0, '0') + number + "_" +
                     std::to_string(v.sequence) + (type ? "_output_" : "_frames_") +
                     std::to_string(v.frequency) + ".wav");
  std::ofstream file(path, std::ios::binary | std::ios::trunc);
  if (!file) {
    return;
  }
  const uint32_t bytes = uint32_t(v.samples.size() * 2);
  const auto u32 = [&](uint32_t x) { file.write(reinterpret_cast<const char*>(&x), 4); };
  const auto u16 = [&](uint16_t x) { file.write(reinterpret_cast<const char*>(&x), 2); };
  file.write("RIFF", 4);
  u32(36 + bytes);
  file.write("WAVEfmt ", 8);
  u32(16);
  u16(1);  // PCM
  u16(uint16_t(v.channels));
  u32(v.frequency);
  u32(v.frequency * v.channels * 2);
  u16(uint16_t(v.channels * 2));
  u16(16);
  file.write("data", 4);
  u32(bytes);
  file.write(reinterpret_cast<const char*>(v.samples.data()), bytes);
  REXAPU_INFO("XMA: dump {} of context {}: {} samples at {} Hz, {} channels",
              type ? "of output" : "of frames", context, v.samples.size() / v.channels,
              v.frequency, v.channels);
}

// Dumps are written on a single thread that lives until the process ends: on the Switch SD a file
// can take seconds and the game's audio thread must not wait for that. There is no thread per file:
// on the Switch, std::thread::detach() threw std::system_error (the writer thread had already
// finished) and the game closed. If the thread cannot be created, the file is written immediately.
class DumpedWriter {
 public:
  static void Enqueue(std::function<void()> work) {
    static DumpedWriter* const writer = Create();  // never destroyed
    if (!writer) {
      work();
      return;
    }
    {
      std::lock_guard<std::mutex> latch(writer->mutex_);
      writer->queue_.push_back(std::move(work));
    }
    writer->warning_.notify_one();
  }

 private:
  DumpedWriter() : thread_([this]() { Loop(); }) {}

  static DumpedWriter* Create() {
    try {
      return new DumpedWriter();
    } catch (const std::system_error&) {
      return nullptr;
    }
  }

  void Loop() {
    for (;;) {
      std::function<void()> work;
      {
        std::unique_lock<std::mutex> latch(mutex_);
        warning_.wait(latch, [this]() { return !queue_.empty(); });
        work = std::move(queue_.front());
        queue_.pop_front();
      }
      work();
    }
  }

  std::mutex mutex_;
  std::condition_variable warning_;
  std::deque<std::function<void()>> queue_;
  std::thread thread_;  // last: it starts with the other members already constructed
};

[[gnu::cold, gnu::noinline]] void WriteDumpXma(uint32_t context, int type, XmaDump& v) {
  XmaDump copy;
  copy.frequency = v.frequency;
  copy.channels = v.channels;
  copy.sequence = v.sequence;
  copy.samples = std::move(v.samples);
  DumpedWriter::Enqueue([context, type, copy = std::move(copy)]() {
    WriteDumpXmaInThread(context, type, copy);
  });
}

// Port 1475 (host code round, 2026-12-27): asked twice a frame and off for everybody: the look at the key is where they are called, the
// rest is out of the way.
[[gnu::cold, gnu::noinline]] void DumpXmaNow(uint32_t context, int type, uint32_t frequency, uint32_t channels,
                                             const uint8_t* be, size_t bytes) {
  const int32_t seconds = REXCVAR_GET(audio_dump_xma_s);
  if (!frequency || !channels) {
    return;
  }
  std::lock_guard<std::mutex> latch(dump_xma_mutex);
  if (!dump_xma_with_clock) {
    dump_xma_with_clock = true;
    dump_xma_start = std::chrono::steady_clock::now();
  }
  if (std::chrono::steady_clock::now() - dump_xma_start <
      std::chrono::seconds(std::max(REXCVAR_GET(audio_dump_xma_from_s), 0))) {
    return;
  }
  if (dumped_files_xma >= 2 * uint32_t(std::max(REXCVAR_GET(audio_dump_xma_contexts), 0))) {
    return;
  }
  if (const auto written = dumped_xma.find({context, type});
      written != dumped_xma.end() && written->second.written) {
    return;
  }
  if (!dumped_contexts_xma.count(context)) {
    if (dumped_contexts_xma.size() >=
        size_t(std::max(REXCVAR_GET(audio_dump_xma_contexts), 0))) {
      return;
    }
    dumped_contexts_xma.insert(context);
  }
  XmaDump& v = dumped_xma[{context, type}];
  if (!v.samples.empty() && (v.frequency != frequency || v.channels != channels)) {
    // A different format in the same context: start over.
    accumulated_samples_xma -= v.samples.size();
    v.samples = std::vector<int16_t>();
  }
  if (v.samples.empty() && type == 0 && recorded_xma < 64) {
    ++recorded_xma;
    REXAPU_INFO("XMA: context {} with audio at {} Hz, {} channels", context, frequency, channels);
  }
  if (v.samples.empty()) {
    v.sequence = ++dumped_sequence_xma;
  }
  v.frequency = frequency;
  v.channels = channels;
  const size_t cap = size_t(std::max(REXCVAR_GET(audio_dump_xma_mb), 1)) * (1024 * 1024 / 2);
  if (accumulated_samples_xma + bytes / 2 > cap) {
    // It does not fit: this context starts over so the dump has no gap.
    accumulated_samples_xma -= v.samples.size();
    v.samples = std::vector<int16_t>();
    return;
  }
  accumulated_samples_xma += bytes / 2;
  for (size_t i = 0; i + 1 < bytes; i += 2) {
    v.samples.push_back(int16_t(uint16_t((uint16_t(be[i]) << 8) | be[i + 1])));
  }
  if (v.samples.size() >= size_t(seconds) * frequency * channels) {
    ++dumped_files_xma;
    v.written = true;
    accumulated_samples_xma -= v.samples.size();
    WriteDumpXma(context, type, v);  // takes the samples
    v.samples = std::vector<int16_t>();
    const auto other = dumped_xma.find({context, 1 - type});
    if (other == dumped_xma.end() || other->second.written) {
      dumped_contexts_xma.erase(context);  // it has written its part: frees its slot
    }
  }
}

// Another sound in the context: what was accumulated is no longer continuous with what follows.
[[gnu::cold, gnu::noinline]] void ResetDumpXmaNow(uint32_t context) {
  std::lock_guard<std::mutex> latch(dump_xma_mutex);
  for (int type = 0; type < 2; ++type) {
    const auto it = dumped_xma.find({context, type});
    if (it != dumped_xma.end() && !it->second.written) {
      XmaDump& v = it->second;
      accumulated_samples_xma -= v.samples.size();
      // The sound has ended: if it is long enough it is saved as a segment.
      const size_t min = size_t(std::max(REXCVAR_GET(audio_dump_xma_min_s), 1)) *
                            std::max<uint32_t>(v.frequency, 1) * std::max<uint32_t>(v.channels, 1);
      if (v.frequency && v.samples.size() >= min &&
          dumped_files_xma < 2 * uint32_t(std::max(REXCVAR_GET(audio_dump_xma_contexts), 0))) {
        ++dumped_files_xma;
        WriteDumpXma(context, type, v);
      }
      dumped_xma.erase(it);
    }
  }
  dumped_contexts_xma.erase(context);  // the sound has ended: frees its slot
}

[[gnu::always_inline]] inline bool DumpsXma() { return REXCVAR_GET(audio_dump_xma_s) > 0; }

}  // namespace

namespace rex::audio {

bool ContextWordUpdates() {  // port 775 (context.h)
  static std::atomic<int8_t> on_slot{0};  // port 1178
  const bool on = ::rex::LatchedFlag(on_slot, [] { return bool(REXCVAR_GET(xma_context_word_updates)); });
  return on;
}


const uint32_t XmaContext::kBitsPerPacketHeader;
const uint32_t XmaContext::kOutputMaxSizeBytes;

// Port 1475 (host code round, 2026-12-27): what is written seldom or never stands in functions of its own, so a decoded frame does not
// run over it; the lines are the same. audio_xma_loop_trace: one look at the key, then as before.
namespace {
[[gnu::always_inline]] inline bool TraceAsked() { return REXCVAR_GET(audio_xma_loop_trace) > 0; }

[[gnu::cold, gnu::noinline]] void SayError(uint32_t context, const char* what) {
  REXAPU_ERROR("XmaContext {}: {}", context, what);
}
[[gnu::cold, gnu::noinline]] void SayCodecError(uint32_t context, const char* what, int error) {
  char errbuf[AV_ERROR_MAX_STRING_SIZE];
  av_strerror(error, errbuf, sizeof(errbuf));
  REXAPU_ERROR("XmaContext {}: Error {} decoding: {} ({})", context, what, errbuf, error);
}

// Samples of one channel, or of two that lie in turn: `count` of them, a multiple of 8. As XmaContext::ConvertFrame.
void ConvertOne(const float* in, uint8_t* output_buffer, uint32_t count);
// `count` samples of each of two channels.
void ConvertPairs(const float* in_channel_0, const float* in_channel_1, uint8_t* output_buffer, uint32_t count);
}  // namespace

[[gnu::always_inline]] inline void XmaContext::NoteStored(const uint8_t* context_ptr) {
  if (TraceAsked()) [[unlikely]] NoteStoredNow(context_ptr);
}

/*
 * culdcept-nx (2026-11-20, the user: re-encode the game's audio to Opus, music at 128 kbit/s): NAME.xmo frames
 * (rex/filesystem/xmo.h). The game and this emulation walk the XMA packets and frames as before (loops, subframes and
 * the output are theirs); the frame's packet has a tag naming the sound and the packet, the frame's position in the
 * sound gives its index k, and its samples are [512 k, 512 k + 512) of the sound's Opus stream after its pre-skip.
 * Each context keeps one Opus decoder, which goes on from where the last frame left it; any other frame (a loop back,
 * a jump) puts it 320 ms of packets before the frame and decodes up to it. Measured on the game's music and effects (52
 * seeks): the first frame after a seek against the frames decoded in order, 80 ms (RFC 7845's pre-roll) 20-25 dB, 160
 * ms 45-49 dB, 320 ms 92 dB or better (a loop's seam as clean as the rest; Ryujinx xmo4, bgm_01_01's loop at frame
 * 745, had 24.6 dB at 80 ms).
 *
 * sasrt-nx (2026-11-21, the user: "please compress all the videos and audio"; NAME.xmop, SASRT's Wwise packages): the
 * Opus decoder at the sound's Opus rate (24 kHz sounds: 24 kHz Opus, 480-sample packets), and a 44.1 kHz sound's
 * frames resampled from its 48 kHz Opus (Opus has no 44.1 kHz).
 */
namespace {
constexpr uint32_t kXmoPreroll = 16;         // packets: 320 ms
constexpr uint32_t kXmoDecodeThrough = 25;   // a jump ahead of up to this many packets is decoded through
constexpr int kXmoMaxPacketSamples = 5760;   // 120 ms at 48 kHz, Opus's longest packet
std::atomic<uint32_t> g_xmo_warnings{0};
std::atomic<uint32_t> g_xmo_started{0};  // the first sounds played from Opus are logged

// pgr4-nx (2026-12-10, renut_xmo_pcm_store; see its key): a sound's Opus decoded in order from its first packet by a
// decoder of its own, and each packet's samples kept. Under g_xmo_store_mutex (the decoder threads' contexts).
struct XmoPcmStore {
  rex::audio::xmo_opus::Decoder* decoder = nullptr;
  explicit XmoPcmStore(size_t size) : pcm(size) {}
  rex::audio::xma::SampleKeep pcm;  // the packets' samples in order, interleaved: 16 bits or floats (port 1684, the key's unit)
  std::vector<uint32_t> ends;   // the chain's packet j (the sound's first + j) ends at ends[j] (bytes)
  uint32_t first = 0;           // the packet the chain's decoder was put at
  uint32_t done = 0;            // the next packet to decode (the sound's)
  size_t bytes = 0;             // what it was admitted with
  uint32_t users = 0;           // the contexts reading it
  uint64_t last = 0;            // its last read (g_xmo_store_clock)
};
std::mutex g_xmo_store_mutex;
size_t g_xmo_store_bytes = 0;  // what the chains were admitted with
std::atomic<uint64_t> g_xmo_store_packets{0}, g_xmo_store_decoded{0}, g_xmo_own_decoded{0}, g_xmo_store_checked{0},
    g_xmo_store_differ{0}, g_xmo_store_refused{0}, g_xmo_frames{0};
bool XmoStoreOn() {
  static std::atomic<int8_t> on_slot{0};  // port 1178
  const bool on = ::rex::LatchedFlag(on_slot, [] { return bool(REXCVAR_GET(renut_xmo_pcm_store)); });
  return on;
}
bool XmoStoreVerify() {
  static std::atomic<int8_t> on_slot{0};  // port 1178
  const bool on = ::rex::LatchedFlag(on_slot, [] { return bool(REXCVAR_GET(renut_xmo_pcm_store_verify)); });
  return on;
}
// pgr4-nx (2026-12-10, the store's second form, after e151's run: a first form keyed by the sound alone served only the
// contexts put at packet 0, 30 % of the packets; most loops go back to a loop start inside the sound, where a context's
// decoder is put kXmoPreroll packets before it). A chain is the sound decoded in order from a fresh decoder put at
// packet 'first': a context put at that packet makes those very samples, whatever 'first' is. So a loop's chain is
// decoded once and read at every pass. Chains no context reads make room for new ones, the least recently read first.
struct XmoStoreKey {
  uint32_t id, rate, first;
  int channels;
  uint32_t unit;  // port 1684: 2, the game's samples; 4, floats (a 44.1 kHz sound's)
  bool operator<(const XmoStoreKey& o) const {
    return id != o.id ? id < o.id : rate != o.rate ? rate < o.rate : first != o.first ? first < o.first : channels != o.channels ? channels < o.channels : unit < o.unit;
  }
};
std::map<XmoStoreKey, std::unique_ptr<XmoPcmStore>> g_xmo_chains;
uint64_t g_xmo_store_clock = 0;  // under the mutex: the reads' order (a chain's last read, for the evictions)
std::atomic<uint64_t> g_xmo_store_evicted{0}, g_xmo_store_from_zero{0}, g_xmo_store_from_later{0};
constexpr size_t kXmoChainMostBytes = size_t(4) << 20;  // a longer chain (music) decodes as before
// A chain for a context put at packet 'first' of the sound (its reader counted), or null: the context decodes itself.
XmoPcmStore* XmoStoreAcquire(const rex::filesystem::XmoSound& s, int channels, uint32_t first, uint32_t unit) {
  const XmoStoreKey key{s.id, s.opus_rate, first, channels, unit};
  std::lock_guard lock(g_xmo_store_mutex);
  auto it = g_xmo_chains.find(key);
  if (it != g_xmo_chains.end()) {
    ++it->second->users;
    it->second->last = ++g_xmo_store_clock;
    return it->second.get();
  }
  const size_t packets = s.opus_offset.size() - 1;
  if (first >= packets)
    return nullptr;
  const size_t samples = (packets - first) * size_t(s.opus_rate / 50) * size_t(channels), bytes = samples * unit;
  const size_t limit = size_t(REXCVAR_GET(renut_xmo_pcm_store_mb)) << 20;  // (port 1475: an init-only key, no static)
  if (samples * sizeof(float) > kXmoChainMostBytes) {  // (as floats, whatever the unit: the same sounds as ever are kept)
    g_xmo_store_refused.fetch_add(1, std::memory_order_relaxed);
    return nullptr;
  }
  while (g_xmo_store_bytes + bytes > limit) {  // room: the chains nobody reads, the least recently read first
    auto oldest = g_xmo_chains.end();
    for (auto c = g_xmo_chains.begin(); c != g_xmo_chains.end(); ++c)
      if (c->second->users == 0 && (oldest == g_xmo_chains.end() || c->second->last < oldest->second->last))
        oldest = c;
    if (oldest == g_xmo_chains.end()) {
      g_xmo_store_refused.fetch_add(1, std::memory_order_relaxed);
      return nullptr;
    }
    rex::audio::xmo_opus::Destroy(oldest->second->decoder);
    g_xmo_store_bytes -= oldest->second->bytes;
    g_xmo_chains.erase(oldest);
    g_xmo_store_evicted.fetch_add(1, std::memory_order_relaxed);
  }
  auto store = std::make_unique<XmoPcmStore>(bytes);
  store->decoder = rex::audio::xmo_opus::Create(channels, int(s.opus_rate));
  if (!store->decoder)
    return nullptr;
  rex::audio::xmo_opus::Reset(store->decoder);  // as a context's (Create, then Reset at its positioning)
  store->first = first;
  store->done = first;
  store->bytes = bytes;
  store->users = 1;
  store->last = ++g_xmo_store_clock;
  store->ends.reserve(packets - first);
  g_xmo_store_bytes += bytes;
  (first ? g_xmo_store_from_later : g_xmo_store_from_zero).fetch_add(1, std::memory_order_relaxed);
  return g_xmo_chains.emplace(key, std::move(store)).first->second.get();
}
void XmoStoreRelease(XmoPcmStore* chain) {
  if (!chain)
    return;
  std::lock_guard lock(g_xmo_store_mutex);
  --chain->users;
}
// Port 1475: a packet Opus refuses: logged, and silence of a packet's length in its place.
[[gnu::cold, gnu::noinline]] int RefusedXmoPacket(uint32_t context_id, const rex::filesystem::XmoSound& s, int channels, uint32_t packet,
                                                  int error, float* out) {
  if (g_xmo_warnings.fetch_add(1, std::memory_order_relaxed) < 20)
    REXAPU_WARN("[xmo] context {}: sound {:08X} packet {}: Opus error {}: silent", context_id, s.id, packet, error);
  const int n = int(s.opus_rate / 50);
  std::fill_n(out, size_t(n) * channels, 0.0f);
  return n;
}
// The chain's packets up to k decoded into it. Under g_xmo_store_mutex. (Port 1684: into one piece of memory for all chains first. They were
// decoded at the chain's end with room for Opus's longest packet, 46 KB: the last six packets of every sound made its vector grow to twice its
// size, all its samples copied.)
[[gnu::noinline]] void DecodeIntoChain(XmoPcmStore& st, const rex::filesystem::XmoSound& s, int channels, uint32_t unit, uint32_t k,
                                       uint32_t context_id) {
  alignas(64) static float packet[size_t(kXmoMaxPacketSamples) * 2];  // (under the mutex)
  while (st.done <= k) {
    const uint32_t at = s.opus_offset[st.done], size = s.opus_offset[st.done + 1] - at;
    int n = rex::audio::xmo_opus::Decode(st.decoder, s.opus.data() + at, int(size), packet, kXmoMaxPacketSamples);
    if (n < 0) [[unlikely]] n = RefusedXmoPacket(context_id, s, channels, st.done, n, packet);
    const size_t samples = size_t(n) * channels, bytes = samples * unit;
    uint8_t* const to = st.pcm.room(bytes);
    if (unit == 2) {
      rex::audio::xma::Narrow(packet, to, samples, ConvertOne);
    } else {
      std::memcpy(to, packet, bytes);
    }
    st.pcm.commit(bytes);
    st.ends.push_back(uint32_t(st.pcm.size()));
    ++st.done;
    g_xmo_store_decoded.fetch_add(1, std::memory_order_relaxed);
  }
}
// Packet k (from the chain's first on) behind the ones `run` holds: it sees the chain's memory up to that packet's end (port 1684: the
// samples were copied into the context's), decoded into the chain first if not yet (in order, from where its decoder is). A packet Opus
// refuses is a packet of silence, as the context's own decoding makes it. Returns its samples a channel.
int XmoStorePacket(XmoPcmStore& st, const rex::filesystem::XmoSound& s, int channels, uint32_t k, rex::audio::xma::SampleRun& run,
                   uint32_t context_id) {
  std::lock_guard lock(g_xmo_store_mutex);
  st.last = ++g_xmo_store_clock;
  if (st.done <= k) DecodeIntoChain(st, s, channels, run.unit(), k, context_id);  // (port 1475: apart, most packets are there)
  const uint32_t j = k - st.first;  // the chain's packet j
  const uint32_t from = j ? st.ends[j - 1] : 0u, to = st.ends[j];
  run.See(st.pcm.data(), to);
  g_xmo_store_packets.fetch_add(1, std::memory_order_relaxed);
  return int((to - from) / (run.unit() * uint32_t(channels)));
}

// sasrt-nx (2026-11-21): a 44.1 kHz sound's Opus is 48 kHz: rex/audio/xma/opus_44k.h (port 1475).
using rex::audio::xma::kResampleDown;
using rex::audio::xma::kResampleTaps;
using rex::audio::xma::kResampleUp;
using rex::audio::xma::ResampleTable;
[[gnu::noinline]] const ResampleTable& GetResampleTable() {
  static const ResampleTable table;
  return table;
}
}  // namespace

struct XmaContext::XmoState {
  std::shared_ptr<const rex::filesystem::XmoSound> sound;
  rex::audio::xmo_opus::Decoder* decoder = nullptr;
  int decoder_channels = 0;
  uint32_t decoder_rate = 0;
  bool positioned = false;   // the decoder goes on from next_packet, and pcm holds [pcm_start, pcm_start + pcm samples)
  uint32_t next_packet = 0;
  uint64_t pcm_start = 0;    // a sample of the stream (the pre-skip counted), at the Opus rate
  rex::audio::xma::SampleRun pcm;  // interleaved, the sound's channels (port 1684: 16 bits, or floats where a frame is made of more than them)
  uint32_t put_packet = 0;   // port 1684: the packet the decoder was put at
  // pgr4-nx (2026-12-10, renut_xmo_pcm_store): the chain (an XmoPcmStore) the context reads its packets from, the one
  // put at the packet its own decoder was put at; null: it decodes itself. Taken at each positioning, given back at the
  // next and at the context's end.
  void* chain = nullptr;
  std::vector<float> verify_pcm;  // renut_xmo_pcm_store_verify: the own decoder's packet
  uint32_t missing_id = 0;   // the sound last found unreadable (logged once)
  uint32_t next_index = 0;   // port 1475: the frame after the last one
};

// Port 1475 (host code round, 2026-12-27): DecodeXmoFrame's work that is not every frame's, in functions of its own (each was in the
// middle of it, with its log lines), and four things less a frame: the registry is not asked (its lock, its map) for a sound the
// context holds; the frame after the last one is looked at before the table is searched; the samples go from the decoder's to the
// game's form at once, not through two arrays of floats; a 44.1 kHz sound's loop is opus_44k.h's. The same samples.

// The tag names a sound this context does not hold: false when no .xmo has this id. (An id once known stays known.)
[[gnu::cold, gnu::noinline]] bool XmaContext::TakeXmoSound(uint32_t id) {
  if (!rex::filesystem::XmoSoundKnown(id)) return false;
  if (!xmo_) xmo_ = new XmoState();
  XmoState& x = *xmo_;
  x.sound = rex::filesystem::FindXmoSound(id);
  x.positioned = false;
  if (x.sound && g_xmo_started.fetch_add(1, std::memory_order_relaxed) < 40)
    REXAPU_INFO("[xmo] context {}: sound {:08X} from Opus ({} ch, {} Hz from {} Hz Opus, {} frames, {} Opus packets)",
                id_, id, x.sound->channels, x.sound->sample_rate, x.sound->opus_rate, x.sound->frame_pos.size(),
                x.sound->opus_offset.size() - 1);
  return true;
}

[[gnu::cold, gnu::noinline]] void XmaContext::MakeXmoDecoder(int channels, uint32_t rate) {
  XmoState& x = *xmo_;
  rex::audio::xmo_opus::Destroy(x.decoder);
  x.decoder = rex::audio::xmo_opus::Create(channels, int(rate));
  x.decoder_channels = x.decoder ? channels : 0;
  x.decoder_rate = x.decoder ? rate : 0;
  x.positioned = false;
}

// A frame of silence: the sound could not be read or has no such frame, or there is no decoder.
[[gnu::cold, gnu::noinline]] int XmaContext::SilentXmoFrame(uint32_t id, uint32_t packet_index, uint32_t frame_offset, bool found,
                                                            bool stereo) {
  if (!found && g_xmo_warnings.fetch_add(1, std::memory_order_relaxed) < 20)
    REXAPU_WARN("[xmo] context {}: sound {:08X} has no frame at packet {} bit {}: silent", id_, id, packet_index,
                frame_offset);
  if (xmo_->missing_id != id && g_xmo_warnings.fetch_add(1, std::memory_order_relaxed) < 20)
    REXAPU_WARN("[xmo] context {}: sound {:08X} has no Opus to play: silent", id_, id);
  xmo_->missing_id = id;
  std::memset(raw_frame_.data(), 0, size_t(kBytesPerFrameChannel) << uint32_t(stereo));
  return 1;
}

// The decoder put some packets before stream sample `a` (a new sound, a loop, a jump). `unit`: the samples' form (port 1684).
[[gnu::noinline]] void XmaContext::PutXmoDecoder(uint64_t a, uint32_t unit) {
  XmoState& x = *xmo_;
  const rex::filesystem::XmoSound& s = *x.sound;
  const uint32_t packet_samples = s.opus_rate / 50;  // 20 ms (the installer's packets)
  const uint32_t packets = uint32_t(s.opus_offset.size() - 1);
  rex::audio::xmo_opus::Reset(x.decoder);
  const uint32_t p = uint32_t(std::min<uint64_t>(a / packet_samples, packets));
  x.next_packet = p > kXmoPreroll ? p - kXmoPreroll : 0;
  x.put_packet = x.next_packet;
  x.pcm_start = uint64_t(x.next_packet) * packet_samples;
  x.positioned = true;
  // pgr4-nx (2026-12-10, renut_xmo_pcm_store): the chain put at this packet has the very samples this decoder would
  // make from here (both from a fresh decoder, in order).
  XmoStoreRelease(static_cast<XmoPcmStore*>(x.chain));
  x.chain = XmoStoreOn() ? XmoStoreAcquire(s, s.channels, x.next_packet, unit) : nullptr;
  if (x.chain) {
    x.pcm.StartKept(unit);
  } else {
    x.pcm.Start(unit);
  }
}

// Port 1684: the game made a mono context of a stereo sound's in the middle of it, or the other way round: the samples are wanted in the
// other form. They are decoded again from the packet the decoder was put at, by the context's own decoder, up to where it was: the same ones.
[[gnu::cold, gnu::noinline]] void XmaContext::ChangeXmoForm(uint32_t unit) {
  XmoState& x = *xmo_;
  const rex::filesystem::XmoSound& s = *x.sound;
  const uint32_t until = x.next_packet;
  const uint64_t start = x.pcm_start;
  XmoStoreRelease(static_cast<XmoPcmStore*>(x.chain));
  x.chain = nullptr;
  rex::audio::xmo_opus::Reset(x.decoder);
  x.pcm.Start(unit);
  x.next_packet = x.put_packet;
  x.pcm_start = uint64_t(x.put_packet) * (s.opus_rate / 50);
  while (x.next_packet < until) {
    NextXmoPacket();
    const size_t drop = size_t(std::min<uint64_t>(start - x.pcm_start, x.pcm.size() / s.channels));
    x.pcm.drop(drop * s.channels);
    x.pcm_start += drop;
  }
}

// renut_xmo_pcm_store_verify: the own decoder as well, compared
[[gnu::cold, gnu::noinline]] void XmaContext::VerifyXmoPacket(const uint8_t* samples, int n) {
  XmoState& x = *xmo_;
  const rex::filesystem::XmoSound& s = *x.sound;
  const int channels = s.channels;
  const uint32_t at = s.opus_offset[x.next_packet], size = s.opus_offset[x.next_packet + 1] - at;
  x.verify_pcm.resize(size_t(kXmoMaxPacketSamples) * channels);
  int m = rex::audio::xmo_opus::Decode(x.decoder, s.opus.data() + at, int(size), x.verify_pcm.data(),
                                      kXmoMaxPacketSamples);
  if (m < 0) {
    m = int(s.opus_rate / 50);
    std::fill_n(x.verify_pcm.begin(), size_t(m) * channels, 0.0f);
  }
  g_xmo_store_checked.fetch_add(1, std::memory_order_relaxed);
  if (x.pcm.unit() == 2)
    rex::audio::xma::Narrow(x.verify_pcm.data(), reinterpret_cast<uint8_t*>(x.verify_pcm.data()), size_t(m) * channels, ConvertOne);
  if (m != n || std::memcmp(x.verify_pcm.data(), samples, size_t(n) * channels * x.pcm.unit()) != 0)
    g_xmo_store_differ.fetch_add(1, std::memory_order_relaxed);
}

// The next Opus packet's samples behind the ones held.
[[gnu::noinline]] void XmaContext::NextXmoPacket() {
  XmoState& x = *xmo_;
  const rex::filesystem::XmoSound& s = *x.sound;
  const int channels = s.channels;
  if (x.chain) {
    const int n = XmoStorePacket(*static_cast<XmoPcmStore*>(x.chain), s, channels, x.next_packet, x.pcm, id_);
    if (XmoStoreVerify()) [[unlikely]] VerifyXmoPacket(x.pcm.read() + (x.pcm.size() - size_t(n) * channels) * x.pcm.unit(), n);
  } else {
    // pgr4-nx: decoded in place; port 1684: and made the game's samples there, from the front on
    uint8_t* const room = x.pcm.room(size_t(kXmoMaxPacketSamples) * channels * sizeof(float));
    float* const packet = reinterpret_cast<float*>(room);
    const uint32_t at = s.opus_offset[x.next_packet], size = s.opus_offset[x.next_packet + 1] - at;
    int n = rex::audio::xmo_opus::Decode(x.decoder, s.opus.data() + at, int(size), packet, kXmoMaxPacketSamples);
    if (n < 0) [[unlikely]] n = RefusedXmoPacket(id_, s, channels, x.next_packet, n, packet);
    if (x.pcm.unit() == 2) rex::audio::xma::Narrow(packet, room, size_t(n) * channels, ConvertOne);
    x.pcm.commit(size_t(n) * channels);
    g_xmo_own_decoded.fetch_add(1, std::memory_order_relaxed);
  }
  ++x.next_packet;
}

// pgr4-nx (2026-12-10, renut_xmo_pcm_store): a 10 s-ish line of the store's counts (every 16,384 frames).
[[gnu::cold, gnu::noinline]] static void ReportXmoStore() {
  if (!XmoStoreOn()) return;
  REXAPU_INFO("[xmo] pcm store (renut_xmo_pcm_store), since the start: {} packets read from the chains, {} decoded "
              "into them, {} decoded by contexts; chains made {} from packet 0 and {} from later packets, {} "
              "evicted, {} refused (longer than 4 MB, or no room under renut_xmo_pcm_store_mb); {} MB held{}",
              g_xmo_store_packets.load(std::memory_order_relaxed),
              g_xmo_store_decoded.load(std::memory_order_relaxed),
              g_xmo_own_decoded.load(std::memory_order_relaxed),
              g_xmo_store_from_zero.load(std::memory_order_relaxed),
              g_xmo_store_from_later.load(std::memory_order_relaxed),
              g_xmo_store_evicted.load(std::memory_order_relaxed),
              g_xmo_store_refused.load(std::memory_order_relaxed), g_xmo_store_bytes >> 20,
              XmoStoreVerify() ? fmt::format("; verify: {} packets checked, {} differ",
                                             g_xmo_store_checked.load(std::memory_order_relaxed),
                                             g_xmo_store_differ.load(std::memory_order_relaxed))
                               : std::string());
}

// The frames that cannot be taken as they lie: a 44.1 kHz sound's, one the stream ends in, two channels for a context of one. `n0`: the
// frame's first sample at the XMA's rate, `a`: its first stream sample.
[[gnu::noinline]] void XmaContext::SlowXmoFrame(uint64_t n0, uint64_t a, bool stereo) {
  XmoState& x = *xmo_;
  const rex::filesystem::XmoSound& s = *x.sound;
  const int channels = s.channels;
  const uint64_t have_end = x.pcm_start + x.pcm.size() / channels;  // short at the stream's end
  if (x.pcm.unit() == 2) {  // port 1684: the game's samples already
    const size_t have = size_t(std::min<uint64_t>(kSamplesPerFrame, have_end > a ? have_end - a : 0)), frame = size_t(kBytesPerFrameChannel) << uint32_t(stereo);
    const uint8_t* const from = x.pcm.read() + (have ? size_t(a - x.pcm_start) * channels * 2 : 0);
    if (stereo && channels == 1) {
      rex::audio::xma::Twice(from, raw_frame_.data(), have);
    } else if (have) {
      std::memcpy(raw_frame_.data(), from, have * channels * 2);
    }
    const size_t bytes = have * 2 << uint32_t(stereo);
    std::memset(raw_frame_.data() + bytes, 0, frame - bytes);  // (a silent sample is 0 in both forms)
    return;
  }
  alignas(16) float planes[2][kSamplesPerFrame];
  const float* in = reinterpret_cast<const float*>(x.pcm.read());
  if (s.sample_rate != s.opus_rate) {
    rex::audio::xma::Resample44k(GetResampleTable(), in, int64_t(x.pcm_start), int64_t(have_end), n0, s.pre_skip, channels, kSamplesPerFrame,
                                 planes[0], planes[1]);
  } else {
    const size_t have = size_t(std::min<uint64_t>(kSamplesPerFrame, have_end > a ? have_end - a : 0));
    const float* f = in + size_t(a - x.pcm_start) * channels;
    for (size_t i = 0; i < have; ++i) {
      planes[0][i] = f[i * channels];
      planes[1][i] = f[i * channels + channels - 1];
    }
    for (size_t i = have; i < kSamplesPerFrame; ++i)  // pgr4-nx: a short frame's tail (was the whole zeroing)
      planes[0][i] = planes[1][i] = 0.0f;
  }
  if (!stereo) {
    if (channels == 2)
      for (size_t i = 0; i < kSamplesPerFrame; ++i) planes[0][i] = 0.5f * (planes[0][i] + planes[1][i]);
    ConvertOne(planes[0], raw_frame_.data(), kSamplesPerFrame);
  } else {
    ConvertPairs(planes[0], planes[channels - 1], raw_frame_.data(), kSamplesPerFrame);
  }
}

int XmaContext::DecodeXmoFrame(const uint8_t* packet, uint32_t frame_offset, bool stereo) {
  if (!rex::filesystem::AnyXmoSound()) return -1;  // base port 259: no .xmo / .xmop opened
  uint32_t id = 0, packet_index = 0;
  if (!rex::filesystem::ReadXmoPacketTag(packet, &id, &packet_index)) return -1;
  if ((!xmo_ || !xmo_->sound || xmo_->sound->id != id) && !TakeXmoSound(id)) return -1;
  // The frame cache keys a frame by the one before it: the next XMA frame of this context has none it knows.
  cache_prev_ = CachePrev::kUnknown;
  cache_behind_ = false;

  XmoState& x = *xmo_;
  const rex::filesystem::XmoSound* const s = x.sound.get();
  if (!s) [[unlikely]] return SilentXmoFrame(id, packet_index, frame_offset, true, stereo);
  const uint64_t bit = uint64_t(packet_index) * kBitsPerPacket + frame_offset;
  uint32_t index = x.next_index;  // the frame after the last one, mostly
  if (index >= s->frame_pos.size() || s->frame_pos[index] != bit) {
    const int64_t found = rex::filesystem::FindXmoFrame(*s, bit);
    if (found < 0) [[unlikely]] return SilentXmoFrame(id, packet_index, frame_offset, false, stereo);
    index = uint32_t(found);
  }
  x.next_index = index + 1;
  const int channels = s->channels;  // 1 or 2 (xmo.cpp refuses others)
  const int shift = channels - 1;
  if (!x.decoder || x.decoder_channels != channels || x.decoder_rate != s->opus_rate) [[unlikely]] {
    MakeXmoDecoder(channels, s->opus_rate);
    if (!x.decoder) return SilentXmoFrame(id, packet_index, frame_offset, true, stereo);
  }

  // The stream samples (at the Opus rate, the pre-skip counted) this frame needs: [a, b).
  const bool resample = s->sample_rate != s->opus_rate;  // 44.1 kHz from 48 kHz
  const uint64_t n0 = uint64_t(index) * kSamplesPerFrame;  // the frame's first sample at the XMA's rate
  uint64_t a = n0 + s->pre_skip, b = a + kSamplesPerFrame;
  if (resample) {
    const uint64_t first = n0 * kResampleUp / kResampleDown, last = (n0 + kSamplesPerFrame - 1) * kResampleUp / kResampleDown;
    a = first + s->pre_skip >= uint64_t(kResampleTaps - 1) ? first + s->pre_skip - (kResampleTaps - 1) : 0;
    b = last + s->pre_skip + kResampleTaps + 1;
  }
  // Port 1684: a frame that takes the samples as they are needs them in the game's form only (rex/audio/xma/xmo_samples.h).
  const uint32_t unit = resample || (channels == 2 && !stereo) ? 4 : 2;
  if (!x.positioned || a < x.pcm_start ||
      a > x.pcm_start + (x.pcm.size() >> shift) + uint64_t(kXmoDecodeThrough) * (s->opus_rate / 50)) {
    PutXmoDecoder(a, unit);
  } else if (x.pcm.unit() != unit) [[unlikely]] {
    ChangeXmoForm(unit);
  }
  while (x.pcm_start + (x.pcm.size() >> shift) < b && x.next_packet < uint32_t(s->opus_offset.size() - 1)) NextXmoPacket();
  // (port 1684: counted for the line's sake only while a log is written)
  if (rex::syscount::ReportIsWritten() && (g_xmo_frames.fetch_add(1, std::memory_order_relaxed) & 16383u) == 16383u) [[unlikely]] ReportXmoStore();

  // Keep from this frame's first input on (it may be asked for again: a loop of one frame).
  if (a > x.pcm_start) {
    const size_t drop = size_t(std::min<uint64_t>(a - x.pcm_start, x.pcm.size() >> shift));
    x.pcm.drop(drop << shift);  // pgr4-nx (2026-12-10): the read position moves on (nothing is moved)
    x.pcm_start += drop;
  }
  if (unit != 2 || a != x.pcm_start || (x.pcm.size() >> shift) < kSamplesPerFrame) {
    SlowXmoFrame(n0, a, stereo);
  } else if (channels == 1 && stereo) {
    rex::audio::xma::Twice(x.pcm.read(), raw_frame_.data(), kSamplesPerFrame);
  } else {
    std::memcpy(raw_frame_.data(), x.pcm.read(), size_t(kBytesPerFrameChannel) << shift);
  }
  return 1;
}

XmaContext::XmaContext() = default;

XmaContext::~XmaContext() {
  if (xmo_) {  // culdcept-nx (2026-11-20)
    XmoStoreRelease(static_cast<XmoPcmStore*>(xmo_->chain));  // pgr4-nx (2026-12-10)
    rex::audio::xmo_opus::Destroy(xmo_->decoder);
    delete xmo_;
  }
  if (av_packet_) {
    av_packet_free(&av_packet_);  // port 767 (upstream ReXGlue v0.15.0): with its 128 KB buffer
  }
  if (av_context_) {
    avcodec_free_context(&av_context_);
  }
  if (av_frame_) {
    av_frame_free(&av_frame_);
  }
  if (chain_context_) {
    avcodec_free_context(&chain_context_);  // blur-nx (2026-11-13): banjo_xma_frame_cache_chain_verify's codec
  }
  if (chain_frame_) {
    av_frame_free(&chain_frame_);
  }
}


// ---------------------------------------------------------------------------
// banjo-nx (2026-10-27, the user's request: #4 of the CPU-gap table, a cache of decoded XMA frames).
// The codec's output for a frame depends on that frame and on what the codec decoded before it since it was opened
// (WMA Pro's overlap-add tail, the previous block's length, the scale factors it may reuse), nothing else: the codec
// is opened per format (rate, channels) and reopened for every new sound (ResetDecoderState). The first cache kept the
// frames given to a codec since it was opened as chains (a tree of nodes from the format), so a sound played again from
// its start was answered without FFmpeg. The codec does not see the frames the cache answered; before the first frame
// the cache cannot answer it decodes the last one, output discarded, so its state is the one the frames give.
// blur-nx (2026-11-13, M-01 of docs/cpu-moonshots-50-1113.md and its audit): one frame of catch-up, not the run. The
// codec's state after a frame depends on that frame's bits alone (FFmpeg's wmaprodec.c: decode_frame resets reuse_sf
// for every channel; the carry is out[spf .. 1.5 spf) of that frame's own IMDCT, which its subframes tile, while
// wmapro_window mixes only a frame's first subframe with the carry, inside [0, spf); xmaframes_decode_packet starts a
// fresh bit buffer every frame (save_bits(.., 0)); untouched channels are zeroed; a channel's first subframe reads
// every scale factor band fresh). So the samples of frame k depend on (the format, frame k-1, frame k), and decoding
// the last answered frame puts the codec where decoding the whole run would. banjo_xma_frame_cache_chain_verify checks
// it: a second codec decodes the full chain (0 differences in ~41,000 frames of a race, cycle 1).
// blur-nx (2026-11-13, M-02 and M-09, cache v2): so the key is (the format, the previous packet, this packet), the
// previous packet none after an open (the fresh codec), instead of the chain. A frame met through another history (a
// sound started at another point, a loop, a context the full chain cache had dropped for the rest of its sound) is
// answered too: cycle 1's census found 92-97.5 % of the chain cache's misses known as such a pair, and 99.7 % of them
// of contexts it had dropped; a race met ~50,000 pairs, where the chains filled 256 MB (119,266 nodes). A node holds
// both packets' bytes (compared in full, with the format and the sizes) and the samples. Each context keeps its own
// copy of its previous packet (the key, and the catch-up's packet), so nothing depends on a node staying: full, the
// cache evicts (a clock over the nodes; an answer marks its node) instead of stopping, and nothing restarts.
// Exact: an answer is the samples FFmpeg gave for the same packet after the same previous packet in the same format,
// and the codec it skips is put where its frames leave it (M-01). banjo_xma_frame_cache_verify checks the answers
// against the decode; banjo_xma_frame_cache_chain_verify checks the answers and the decodes against the full chain.
// ---------------------------------------------------------------------------
namespace {

struct FrameNode {
  uint64_t key = 0;        // its slot's key in the table (EraseKey)
  uint64_t format = 0;     // FormatKey
  uint32_t prev_size = 0;  // the previous packet's bytes (0: none, a fresh codec)
  uint32_t packet_size = 0;
  uint32_t pcm_bytes = 0;
  uint32_t cost = 0;       // its share of FrameCache::bytes; 0: a free node
  uint8_t referenced = 0;  // the clock's mark: answered since the hand last passed it
  std::unique_ptr<uint8_t[]> data;  // the previous packet, the packet, the samples
  const uint8_t* prev() const { return data.get(); }
  const uint8_t* packet() const { return data.get() + prev_size; }
  const uint8_t* pcm() const { return data.get() + prev_size + packet_size; }
};

struct FrameCache {
  std::mutex mutex;
  std::deque<FrameNode> nodes;  // (a deque: no 100,000-node moves when it grows)
  std::vector<uint32_t> free_nodes;
  size_t hand = 0;  // the clock's (EvictOne)
  // blur-nx (2026-11-13, M-04 of docs/cpu-moonshots-50-1113.md, the audit's rework): the key table as open addressing
  // (a power-of-two array of (key, node index + 1) slots, linear probing, at most half full), where an unordered_map of
  // vectors took a divide for the bucket and three dependent loads before the node. FindNode compares the format, the
  // sizes and both packets' bytes: the key only finds the candidates.
  struct KeySlot {
    uint64_t key = 0;
    uint32_t index_plus1 = 0;  // 0: empty
  };
  std::vector<KeySlot> table = std::vector<KeySlot>(size_t(1) << 16);
  size_t table_used = 0;
  size_t bytes = 0;
  size_t live = 0;  // nodes
  // The 10 s counts (the XMA decoder's report).
  uint64_t answered = 0, decoded = 0, caught_up = 0, unkeyed = 0, verified = 0, differ = 0, evicted = 0;
  // blur-nx (2026-11-13, M-05 lazy open): new sounds (under the lock), and codecs really opened (OpenCodec, which runs
  // outside it)
  uint64_t fresh = 0;
  std::atomic<uint64_t> opens{0};
  std::atomic<uint64_t> reused{0};  // port 1217: codecs flushed for a new sound instead
  uint64_t chain_verified = 0, chain_differ = 0;  // blur-nx (2026-11-13): banjo_xma_frame_cache_chain_verify
  uint64_t collisions = 0;  // blur-nx (2026-11-13, #12's census): key, format and sizes equal, bytes not
};
FrameCache& Cache() {
  static FrameCache c;
  return c;
}

uint64_t FormatKey(int sample_rate, bool stereo) { return uint64_t(uint32_t(sample_rate)) << 1 | uint64_t(stereo); }

// A packet's hash, from a seed (the format): for the key only (FindNode compares the bytes).
// banjo-nx (2026-10-27, ARM pass): the A57's CRC32C instructions, 8 bytes each in two independent streams (the
// instruction's latency is 3 cycles; two chains keep it busy), where a multiply-xor a word was a 5-cycle chain: a
// 1-2 KB packet hashed at about a third of the cost. Other targets: the multiply-xor form.
uint64_t PacketKey(uint64_t seed, const uint8_t* data, size_t size) {
#if defined(__ARM_FEATURE_CRC32)
  uint32_t a = uint32_t(seed) ^ uint32_t(size), b = uint32_t(seed >> 32);
  size_t i = 0;
  for (; i + 16 <= size; i += 16) {
    uint64_t v0, v1;
    std::memcpy(&v0, data + i, 8);
    std::memcpy(&v1, data + i + 8, 8);
    a = __crc32cd(a, v0);
    b = __crc32cd(b, v1);
  }
  for (; i < size; ++i) a = __crc32cb(a, data[i]);
  return (uint64_t(b) << 32 | a) ^ seed * 0x9E3779B97F4A7C15ull;
#else
  uint64_t h = seed * 0x9E3779B97F4A7C15ull ^ size;
  size_t i = 0;
  for (; i + 8 <= size; i += 8) {
    uint64_t v;
    std::memcpy(&v, data + i, 8);
    h = (h ^ v) * 0xFF51AFD7ED558CCDull;
    h ^= h >> 29;
  }
  for (; i < size; ++i) h = (h ^ data[i]) * 0x100000001B3ull;
  return h ^ (h >> 32);
#endif
}

// The key of (previous packet, packet): the packet's hash with the previous one's mixed in (0: none, a fresh codec).
uint64_t PairKey(uint64_t prev_hash, uint64_t hash) {
  return hash ^ (prev_hash * 0xC2B2AE3D27D4EB4Full + 0x165667B19E3779F9ull);
}

// The key table's first slot for a key (the keys are CRC / multiply-xor mixes: their low bits are spread).
size_t SlotOf(const FrameCache& c, uint64_t key) { return size_t(key ^ (key >> 32)) & (c.table.size() - 1); }

// True when one more key would pass half the key table (InsertKey doubles it first).
bool KeysFull(const FrameCache& c) { return (c.table_used + 1) * 2 > c.table.size(); }

// The key table doubled. Port 421: std::bad_alloc from the new array leaves the table as it was (it is made before the
// swap); AddNode makes this room before it takes a node. Under the cache's lock.
void GrowKeys(FrameCache& c) {
  std::vector<FrameCache::KeySlot> old(c.table.size() * 2);
  old.swap(c.table);
  for (const FrameCache::KeySlot& s : old) {
    if (!s.index_plus1) continue;
    size_t i = SlotOf(c, s.key);
    while (c.table[i].index_plus1) i = (i + 1) & (c.table.size() - 1);
    c.table[i] = s;
  }
}

// One more (key, node) in the key table, doubled when it would pass half full. Under the cache's lock.
void InsertKey(FrameCache& c, uint64_t key, uint32_t index) {
  if (KeysFull(c)) GrowKeys(c);  // (from AddNode never: it has made the room already, port 421)
  size_t i = SlotOf(c, key);
  while (c.table[i].index_plus1) i = (i + 1) & (c.table.size() - 1);
  c.table[i].key = key;
  c.table[i].index_plus1 = index + 1;
  ++c.table_used;
}

// Node 'index' out of the key table (its key's slot run). Backward-shift deletion: each later slot of the run that
// may move back (its first slot is not cyclically in (hole, slot]) fills the hole, so every key stays reachable from
// its first slot without tombstones. Under the cache's lock.
void EraseKey(FrameCache& c, uint64_t key, uint32_t index) {
  const size_t mask = c.table.size() - 1;
  size_t i = SlotOf(c, key);
  for (;; i = (i + 1) & mask) {
    if (!c.table[i].index_plus1) return;  // (not in the table: cannot happen)
    if (c.table[i].index_plus1 == index + 1) break;
  }
  for (size_t j = i;;) {
    j = (j + 1) & mask;
    if (!c.table[j].index_plus1) break;
    const size_t home = SlotOf(c, c.table[j].key);
    const bool stays = i <= j ? (i < home && home <= j) : (i < home || home <= j);
    if (stays) continue;
    c.table[i] = c.table[j];
    i = j;
  }
  c.table[i] = FrameCache::KeySlot{};
  --c.table_used;
}

// The node of this (format, previous packet, packet), or null. Under the cache's lock.
FrameNode* FindNode(FrameCache& c, uint64_t key, uint64_t format, const uint8_t* prev, uint32_t prev_size,
                    const uint8_t* data, uint32_t size, uint32_t pcm_bytes) {
  for (size_t i = SlotOf(c, key); c.table[i].index_plus1; i = (i + 1) & (c.table.size() - 1)) {
    if (c.table[i].key != key) continue;
    FrameNode& n = c.nodes[c.table[i].index_plus1 - 1];
    if (n.format != format || n.prev_size != prev_size || n.packet_size != size || n.pcm_bytes != pcm_bytes) continue;
    if (REXCVAR_GET(banjo_xma_frame_cache_hash_only)) return &n;  // blur-nx (2026-11-13, #12)
    if (std::memcmp(n.packet(), data, size) == 0 && std::memcmp(n.prev(), prev, prev_size) == 0) return &n;
    ++c.collisions;  // (#12's census)
  }
  return nullptr;
}

// blur-nx (2026-11-13, M-09): room for a node when the cache is full. The clock: from the hand, the first node not
// answered since the hand last passed it leaves (those passed lose their mark), so one turn at most clears every mark.
// A freed node is reused next, just behind the hand: a new node has a whole turn to be answered. False: no node left.
// Under the cache's lock.
bool EvictOne(FrameCache& c) {
  if (!c.live) return false;
  for (;;) {
    if (c.hand >= c.nodes.size()) c.hand = 0;
    const uint32_t index = uint32_t(c.hand++);
    FrameNode& n = c.nodes[index];
    if (!n.cost) continue;
    if (n.referenced) {
      n.referenced = 0;
      continue;
    }
    EraseKey(c, n.key, index);
    c.bytes -= n.cost;
    n.cost = 0;
    n.data.reset();
    c.free_nodes.push_back(index);  // (within the capacity AddNode reserved: no allocation, port 421)
    --c.live;
    ++c.evicted;
    return true;
  }
}

// blur-nx 1.0.2 (issue #9): the memory governor's cap below the cvar's (0: none); see SetXmaFrameCacheCeiling.
std::atomic<size_t> g_frame_cache_ceiling{0};

// Port 421: a refused allocation's line, at most 8 of them.
void NodeRefused(const FrameCache& c, size_t need, const char* what) {
  static std::atomic<uint32_t> refused{0};
  if (refused.fetch_add(1, std::memory_order_relaxed) < 8)
    REXAPU_WARN("XMA frame cache: the allocator refused {} ({} bytes of frame; {} nodes, {:.1f} MB cached): the frame "
                "is not cached",
                what, need, c.live, double(c.bytes) / double(1 << 20));
}

// A new node (room made first: EvictOne). Under the cache's lock.
// Port 421 (2026-11-30; Theft4-NX's XMA frame cache fail-soft, its U30 commit 37bf5bcc): the cache is optional, so an
// allocation refused here leaves the frame uncached (it was decoded; only its node is missing) instead of ending the
// game: Theft4's console run ended on std::bad_alloc from the node's new[] on the XMA worker. Everything a new node
// allocates is allocated before the cache changes: the node's bytes (new (std::nothrow)), a node at the end of the
// deque, room in free_nodes for every node (so EvictOne's push_back never allocates), the key table's doubling (so
// InsertKey's never does); a refusal takes the deque's new node back and returns with the cache as it was (the
// nodes evicted for the room stay evicted). No key: only the out-of-memory path changes, the rest is as before.
void AddNode(FrameCache& c, uint64_t key, uint64_t format, const uint8_t* prev, uint32_t prev_size, const uint8_t* data,
             uint32_t size, const uint8_t* pcm, uint32_t pcm_bytes) {
  const size_t need = size_t(prev_size) + size + pcm_bytes;
  const size_t cost = sizeof(FrameNode) + need;
  size_t limit = size_t(REXCVAR_GET(banjo_xma_frame_cache_mb)) << 20;
  // blur-nx 1.0.2 (2026-11-26, GitHub issue #9): Blur's 384 MB cache, filled over a session of races, took that much of
  // the heap the GPU region and the game also grow into (a player's career ran out of heap after a few events). Under
  // memory pressure the governor caps it lower.
  if (const size_t ceiling = g_frame_cache_ceiling.load(std::memory_order_relaxed); ceiling && ceiling < limit)
    limit = ceiling;
  if (cost > limit) return;
  while (c.bytes + cost > limit && EvictOne(c)) {
  }
  std::unique_ptr<uint8_t[]> bytes(new (std::nothrow) uint8_t[need]);  // port 421
  if (!bytes) [[unlikely]] {
    NodeRefused(c, need, "the node's bytes");
    return;
  }
  const bool append = c.free_nodes.empty();
  int step = 0;  // what is being allocated: 0 the deque's node, 1 room in free_nodes, 2 the key table's doubling
  try {
    if (append) {
      c.nodes.emplace_back();
      step = 1;
      if (c.free_nodes.capacity() < c.nodes.size())
        c.free_nodes.reserve(std::max(c.nodes.size(), c.free_nodes.capacity() * 2));
    }
    step = 2;
    if (KeysFull(c)) GrowKeys(c);
  } catch (const std::bad_alloc&) {
    if (append && step > 0) c.nodes.pop_back();  // (a default node, in no table and not in free_nodes)
    static constexpr const char* kWhat[] = {"a new node", "room in the free list", "the key table's doubling"};
    NodeRefused(c, need, kWhat[step]);
    return;
  }
  uint32_t index;
  if (!append) {
    index = c.free_nodes.back();
    c.free_nodes.pop_back();
  } else {
    index = uint32_t(c.nodes.size() - 1);
  }
  FrameNode& n = c.nodes[index];
  n.key = key;
  n.format = format;
  n.prev_size = prev_size;
  n.packet_size = size;
  n.pcm_bytes = pcm_bytes;
  n.cost = uint32_t(cost);
  n.referenced = 0;
  n.data = std::move(bytes);
  std::memcpy(n.data.get(), prev, prev_size);
  std::memcpy(n.data.get() + prev_size, data, size);
  std::memcpy(n.data.get() + prev_size + size, pcm, pcm_bytes);
  InsertKey(c, key, index);
  c.bytes += cost;
  ++c.live;
}

}  // namespace

// blur-nx 1.0.2 (2026-11-26, GitHub issue #9): see context.h.
size_t LimitXmaFrameCache(uint32_t percent) {
  const size_t full = size_t(REXCVAR_GET(banjo_xma_frame_cache_mb)) << 20;
  const size_t keep = xma::FrameCacheCap(full, percent, size_t(REXCVAR_GET(renut_xma_cache_floor_mb)) << 20);  // port 2028
  g_frame_cache_ceiling.store(keep, std::memory_order_relaxed);
  if (!keep) return 0;
  FrameCache& c = Cache();
  std::lock_guard<std::mutex> lock(c.mutex);
  const size_t before = c.bytes;
  while (c.bytes > keep && EvictOne(c)) {
  }
  return before - c.bytes;
}

size_t XmaFrameCacheBytes() {
  FrameCache& c = Cache();
  std::lock_guard<std::mutex> lock(c.mutex);
  return c.bytes;
}

// Port 1217: never destroyed (a worker may still decode while the process ends).
static XmaCodecPool& CodecPool() {
  static XmaCodecPool& pool = []() -> XmaCodecPool& {
    auto* p = new XmaCodecPool;
    p->SetLimit(size_t(std::max(int32_t(REXCVAR_GET(renut_xma_codec_pool)), 0)));
    return *p;
  }();
  return pool;
}

static std::string XmaFrameCacheReport() {
  FrameCache& c = Cache();
  std::lock_guard<std::mutex> lock(c.mutex);
  if (!c.answered && !c.decoded) return {};
  std::string out = fmt::format(
      "XMA frame cache (banjo_xma_frame_cache): {} frames answered, {} decoded ({:.1f} % answered), {} decoded again "
      "to catch the codec up (one a run), {} decoded unkeyed (after an error); verify {} checked, {} differ; chain "
      "verify {} checked, {} differ; {} nodes, {:.1f} MB, {} evicted; {} new sounds, {} codecs opened, {} flushed for a "
      "new sound, {} kept free; key collisions {} (cumulative{})",
      c.answered, c.decoded, 100.0 * double(c.answered) / double(c.answered + c.decoded), c.caught_up, c.unkeyed,
      c.verified, c.differ, c.chain_verified, c.chain_differ, c.live, double(c.bytes) / 1048576.0, c.evicted,
      c.fresh, c.opens.exchange(0, std::memory_order_relaxed), c.reused.exchange(0, std::memory_order_relaxed),
      CodecPool().Parked(), c.collisions,
      REXCVAR_GET(banjo_xma_frame_cache_hash_only) ? "; hash only: not compared" : "");
  c.answered = c.decoded = c.caught_up = c.unkeyed = c.verified = c.differ = c.chain_verified = c.chain_differ = 0;
  c.evicted = c.fresh = 0;
  return out;
}

// blur-nx (2026-11-13, cache v2): this frame as the context's previous one (the next frame's key; the catch-up's
// packet): its bytes and FFmpeg's zero padding past them, as the decoder was given them (ProcessFrame's xma_frame_).
void XmaContext::CacheKeepPrev(const uint8_t* data, uint32_t size, uint64_t hash) {
  static_assert(kXmaPacketPadding == AV_INPUT_BUFFER_PADDING_SIZE);
  static_assert(sizeof(cache_prev_packet_) >= kXmaPacketMaxBytes + AV_INPUT_BUFFER_PADDING_SIZE);
  std::memcpy(cache_prev_packet_.data(), data, size);
  std::memset(cache_prev_packet_.data() + size, 0, AV_INPUT_BUFFER_PADDING_SIZE);
  cache_prev_size_ = size;
  cache_prev_hash_ = hash;
  cache_prev_ = CachePrev::kKnown;
}

// The packet in av_packet_ decoded by 'av_context'; its samples into 'out' as ConvertFrame makes them (null: discarded,
// the catch-up's). 'av_frame': the FFmpeg frame of the way through its queue.
// Port 1218: FFmpeg's queue takes a reference to the packet, runs it through a bitstream filter that changes nothing,
// takes a buffer from a pool, and gives the frame side data (AV_CODEC_FLAG2_SKIP_MANUAL), all heap work a frame. The
// frame decoder itself is called instead, with a frame whose samples lie here on the stack (wmaprodec.c,
// xmaframes_callers_buffer): one packet, at most one frame, the same samples, and nothing of FFmpeg's left alive between
// two decodes (what pgr3-nx's crash, below, was about).
// Port 1687 (host code round 2, 2026-12-27): no samples on the stack either: the decoder calls ConvertFrame with its own (xmaframes.h).
bool XmaContext::DecodeSamples(AVCodecContext* av_context, AVFrame*& av_frame, bool stereo, uint8_t* out) {
  static const bool direct = REXCVAR_GET(renut_xma_direct_decode);
  if (!direct || !av_context->codec || !av_context->codec->decode || av_context->channels != (stereo ? 2 : 1)) {
    if (!DecodePacket(av_context, av_packet_, av_frame)) return false;
    if (out) ConvertFrame(reinterpret_cast<const uint8_t**>(&av_frame->data), stereo, out);
    // pgr3-nx (2026-12-02): released as soon as its samples are copied (DecodePacket says why).
    av_frame_unref(av_frame);
    return true;
  }
  struct Taker : XmaFrameTaker {
    bool stereo;
    uint8_t* out;
  } taker;
  taker.take = [](XmaFrameTaker* t, const uint8_t* const* samples) {
    const Taker& mine = *static_cast<Taker*>(t);
    if (mine.out) ConvertFrame(const_cast<const uint8_t**>(samples), mine.stereo, mine.out);
  };
  taker.stereo = stereo;
  taker.out = out;
  AVFrame frame{};
  frame.opaque = static_cast<XmaFrameTaker*>(&taker);
  frame.extended_data = frame.data;
  frame.format = AV_SAMPLE_FMT_FLTP;
  frame.channels = av_context->channels;
  frame.nb_samples = int(kBytesPerFrameChannel / sizeof(int16_t));
  int got_frame = 0;
  const int ret = av_context->codec->decode(av_context, &frame, &got_frame, av_packet_);
  if (ret < 0) [[unlikely]] SayCodecError(id(), "during", ret);
  const bool ok = ret >= 0 && got_frame != 0;
  if (frame.buf[0]) [[unlikely]] {  // (a decoder that the frame did not fit: a buffer of FFmpeg's)
    if (ok && out) ConvertFrame(const_cast<const uint8_t**>(frame.data), stereo, out);
    av_frame_unref(&frame);
  }
  return ok;
}

// Port 1475: what DecodeFrame does seldom or for a test.
// banjo_xma_frame_cache_chain_verify: the second codec, opened when the first one is (the same fresh chain), decodes
// every frame, answered or not.
[[gnu::cold, gnu::noinline]] bool XmaContext::DecodeForChainVerify(int prepared, bool stereo) {
  if (prepared == 1 || !chain_context_) {
    if (chain_context_) avcodec_free_context(&chain_context_);
    if (!chain_frame_) chain_frame_ = av_frame_alloc();
    chain_context_ = avcodec_alloc_context3(av_codec_);
    chain_context_->sample_rate = codec_rate_;
    chain_context_->channels = codec_channels_;
    chain_context_->flags2 |= AV_CODEC_FLAG2_SKIP_MANUAL;
    if (avcodec_open2(chain_context_, av_codec_, NULL) < 0) avcodec_free_context(&chain_context_);
  }
  return chain_context_ && chain_frame_ && DecodeSamples(chain_context_, chain_frame_, stereo, chain_raw_.data());
}

// Two forms of a frame's samples: whether they differ; at most 16 lines each of the three keeps.
[[gnu::cold, gnu::noinline]] static bool SamplesDiffer(const uint8_t* a, const uint8_t* b, uint32_t bytes, uint32_t context,
                                                       std::atomic<uint32_t>& logged, const char* key, const char* what) {
  if (std::memcmp(a, b, bytes) == 0) return false;
  if (logged.fetch_add(1, std::memory_order_relaxed) < 16) REXAPU_ERROR("{}: context {}: {}", key, context, what);
  return true;
}

// The 10 s report.
[[gnu::noinline]] static void ReportXmaFrameCache() {
  static std::atomic<int64_t> last_ns{0};
  const int64_t now_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
                             std::chrono::steady_clock::now().time_since_epoch())
                             .count();
  int64_t prev_ns = last_ns.load(std::memory_order_relaxed);
  if (prev_ns == 0) {
    last_ns.compare_exchange_strong(prev_ns, now_ns, std::memory_order_relaxed);
  } else if (now_ns - prev_ns >= 10'000'000'000LL &&
             last_ns.compare_exchange_strong(prev_ns, now_ns, std::memory_order_relaxed)) {
    if (const std::string r = XmaFrameCacheReport(); !r.empty()) REXAPU_INFO("{}", r);
  }
}

// The frame in av_packet_ (PreparePacket) decoded into raw_frame_, from the cache when it can answer. 'prepared' is
// PrepareDecoder's result (1: the codec was opened again, fresh).
bool XmaContext::DecodeFrame(int prepared, int sample_rate, bool stereo) {
  static std::atomic<int8_t> on_slot{0};  // port 1178
  const bool on = ::rex::LatchedFlag(on_slot, [] { return bool(REXCVAR_GET(banjo_xma_frame_cache)); });
  static std::atomic<int8_t> verify_slot{0};  // port 1178
  const bool verify = ::rex::LatchedFlag(verify_slot, [] { return bool(REXCVAR_GET(banjo_xma_frame_cache_verify)); });
  static std::atomic<int8_t> chain_verify_slot{0};  // port 1178
  const bool chain_verify =
      ::rex::LatchedFlag(chain_verify_slot, [on] { return on && REXCVAR_GET(banjo_xma_frame_cache_chain_verify); });
  if (prepared == 1) {
    // A fresh codec: this frame's samples depend on the format and its own packet; a frame it was not given no
    // longer matters.
    cache_prev_ = CachePrev::kFresh;
    cache_behind_ = false;
  }
  auto decode = [&]() {
    if (!OpenCodec()) {
      codec_open_failed_ = true;  // (ProcessFrame: error_status 4, as PrepareDecoder's failure was)
      return false;
    }
    return DecodeSamples(av_context_, av_frame_, stereo, raw_frame_.data());
  };
  if (!on) return decode();
  bool chain_ok = false;
  if (chain_verify) [[unlikely]] chain_ok = DecodeForChainVerify(prepared, stereo);
  // blur-nx (2026-11-13, M-37): the report's clock read every 64 frames, atomic across worker/fallback callers.
  if (static std::atomic<uint32_t> frames{0}; (frames.fetch_add(1, std::memory_order_relaxed) & 63) == 0) [[unlikely]]
    ReportXmaFrameCache();
  const uint32_t pcm_bytes = kBytesPerFrameChannel << uint32_t(stereo);
  const uint64_t format = FormatKey(sample_rate, stereo);
  uint8_t* const data = av_packet_->data;
  const int size = av_packet_->size;
  // The key, outside the lock: this packet's hash with the previous one's. Unkeyed after an error (kUnknown).
  const bool keyed = cache_prev_ != CachePrev::kUnknown;
  const uint32_t prev_size = cache_prev_ == CachePrev::kKnown ? cache_prev_size_ : 0;
  const uint64_t hash = keyed ? PacketKey(format, data, size_t(size)) : 0;
  const uint64_t key = PairKey(prev_size ? cache_prev_hash_ : 0, hash);
  FrameCache& c = Cache();
  bool verify_hit = false;
  std::array<uint8_t, kBytesPerFrameChannel * 2> verify_pcm;  // (verify mode: the node's samples)
  if (keyed) {
    std::lock_guard<std::mutex> lock(c.mutex);
    if (FrameNode* hit = FindNode(c, key, format, cache_prev_packet_.data(), prev_size, data, uint32_t(size),
                                  pcm_bytes)) {
      if (verify) {
        std::memcpy(verify_pcm.data(), hit->pcm(), pcm_bytes);
        verify_hit = true;
      } else {
        std::memcpy(raw_frame_.data(), hit->pcm(), pcm_bytes);
        hit->referenced = 1;
        ++c.answered;
        if (prepared == 1) ++c.fresh;
        if (chain_ok) [[unlikely]] {
          ++c.chain_verified;
          static std::atomic<uint32_t> logged{0};
          c.chain_differ += SamplesDiffer(raw_frame_.data(), chain_raw_.data(), pcm_bytes, id_, logged,
                                          "banjo_xma_frame_cache_chain_verify",
                                          "a frame the cache answered differs from the full chain's");
        }
        // The codec does not decode it: it is behind by this frame (decoded before the next one the cache cannot
        // answer).
        CacheKeepPrev(data, uint32_t(size), hash);
        cache_behind_ = true;
        return true;
      }
    }
  }
  bool caught_up = false;
  if (cache_behind_) {
    // The codec catches up with the last frame the cache answered (its samples are already out; the state after it
    // depends on it alone, above): the context's copy of its packet, output discarded.
    av_packet_->data = cache_prev_packet_.data();
    av_packet_->size = int(cache_prev_size_);
    const bool ok = OpenCodec() && DecodeSamples(av_context_, av_frame_, stereo, nullptr);
    av_packet_->data = data;
    av_packet_->size = size;
    cache_behind_ = false;
    caught_up = true;
    if (!ok) cache_prev_ = CachePrev::kUnknown;  // (it was decoded before: then this frame is not added)
  }
  const bool ok = decode();
  if (!ok) cache_prev_ = CachePrev::kUnknown;  // an error: the codec's state from here is not one a key describes
  const bool add = ok && keyed && cache_prev_ != CachePrev::kUnknown && !verify_hit;
  {
    std::lock_guard<std::mutex> lock(c.mutex);
    if (caught_up) ++c.caught_up;
    if (prepared == 1) ++c.fresh;
    if (!ok) return false;
    ++c.decoded;
    if (!keyed) ++c.unkeyed;
    if (chain_ok) [[unlikely]] {
      ++c.chain_verified;
      static std::atomic<uint32_t> logged{0};
      c.chain_differ += SamplesDiffer(raw_frame_.data(), chain_raw_.data(), pcm_bytes, id_, logged,
                                      "banjo_xma_frame_cache_chain_verify",
                                      "a frame after the one-frame catch-up differs from the full chain's");
    }
    if (verify_hit) [[unlikely]] {
      // verify mode: the decoded samples against the node's
      ++c.verified;
      static std::atomic<uint32_t> logged{0};
      c.differ += SamplesDiffer(raw_frame_.data(), verify_pcm.data(), pcm_bytes, id_, logged, "banjo_xma_frame_cache_verify",
                                "a cached frame differs from FFmpeg's decode");
    }
    if (add) AddNode(c, key, format, cache_prev_packet_.data(), prev_size, data, uint32_t(size), raw_frame_.data(),
                     pcm_bytes);
  }
  if (cache_prev_ != CachePrev::kUnknown) CacheKeepPrev(data, uint32_t(size), hash);
  return true;
}

int XmaContext::Setup(uint32_t id, memory::Memory* memory, uint32_t guest_ptr) {
  id_ = id;
  memory_ = memory;
  guest_ptr_ = guest_ptr;

  // Allocate ffmpeg stuff:
  av_packet_ = av_packet_alloc();
  assert_not_null(av_packet_);
  const bool on_demand = REXCVAR_GET(renut_xma_state_on_demand);  // port 1216
  av_packet_->buf = av_buffer_alloc(on_demand ? AV_INPUT_BUFFER_PADDING_SIZE : 128 * 1024);

  // find the XMA2 audio decoder
  av_codec_ = avcodec_find_decoder(AV_CODEC_ID_XMAFRAMES);
  if (!av_codec_) {
    REXAPU_ERROR("XmaContext {}: Codec not found", id);
    return 1;
  }

  if (!on_demand) {
  av_context_ = avcodec_alloc_context3(av_codec_);
  if (!av_context_) {
    REXAPU_ERROR("XmaContext {}: Couldn't allocate context", id);
    return 1;
  }

  // Initialize these to 0. They'll actually be set later.
  av_context_->channels = 0;
  av_context_->sample_rate = 0;
  }

  av_frame_ = av_frame_alloc();
  if (!av_frame_) {
    REXAPU_ERROR("XmaContext {}: Couldn't allocate frame", id);
    return 1;
  }

  // FYI: We're purposely not opening the codec here. That is done later.
  return 0;
}

/*
 * Fork addition: silence watchdog, measurement only.
 *
 * In one recording, after braking in a corner, the engine acceleration sound takes ~2.5 s to come
 * back, coinciding with a zone load. If the voice that goes quiet is XMA, it shows here: every time
 * the game enables the context with an output buffer pending and the pass produces no PCM, a silence
 * starts (or continues); when it produces again, if the silence lasted 50 ms or more, a log line
 * gives the context, how long it lasted, how many empty passes there were and why (1 only flush
 * without subframes, 2 no input, 3 no progress, 4 error). Contexts that never sound again (end of a
 * sound) write nothing. It does not change anything that is decoded. At most 200 lines per run.
 */
// Port 1475: its line.
[[gnu::cold, gnu::noinline]] static void SaySilence(uint32_t context, double ms, uint32_t passes, uint8_t reason,
                                                    const XMA_CONTEXT_DATA& data) {
  static std::atomic<uint32_t> lines{0};
  if (lines.fetch_add(1, std::memory_order_relaxed) >= 200) return;
  REXLOG_INFO("[xma] silence: context {} spent {:.0f} ms without producing and plays again ({} empty passes, "
              "last reason {}: 1 flush only, 2 no input, 3 no progress, 4 error, 5 buffer change; inputs {}{}, current buffer {}, "
              "loops {})",
              context, ms, passes, reason, uint32_t(data.input_buffer_0_valid),
              uint32_t(data.input_buffer_1_valid), uint32_t(data.current_buffer), uint32_t(data.loop_count));
}

void XmaContext::NoteProduction(bool produced, uint8_t reason, const XMA_CONTEXT_DATA& data) {
  // blur-nx (2026-11-13, M-37): the clock only where a silence starts or ends (it was read every pass).
  if (!produced) {
    if (!in_silence_) {
      in_silence_ = true;
      silence_from_ = std::chrono::steady_clock::now();
      passed_silence_ = 0;
    }
    ++passed_silence_;
    silence_reason_ = reason;
    return;
  }
  if (!in_silence_) {
    return;
  }
  in_silence_ = false;
  const auto now = std::chrono::steady_clock::now();
  const double ms = std::chrono::duration<double, std::milli>(now - silence_from_).count();
  if (ms >= 50.0) [[unlikely]] SaySilence(id_, ms, passed_silence_, silence_reason_, data);
}

// blur-nx (2026-11-11, CPU batch 2): the bitmap of the enabled contexts (context.h). The flag is stored first; the bit
// after (both seq_cst since batch 4, below): a sweep that sees the bit sees the flag. A sweep that does not see a bit
// set during it misses that context this time, as the walk of the flags did when the flag was set behind it; the
// kick that enabled it signals the worker, which looks again. Work() still checks both flags itself.
namespace {
constexpr uint32_t kEnabledWords = 10;  // 320 contexts
std::atomic<uint32_t> g_enabled_bits[kEnabledWords];
}  // namespace

uint32_t XmaEnabledWord(uint32_t word) {
  return word < kEnabledWords ? g_enabled_bits[word].load(std::memory_order_acquire) : 0u;
}

// blur-nx (2026-11-12, CPU batch 4): Enable() no longer takes the context's lock (it waited for a whole decode), so a
// kick can now meet a clear: the flag and its bit are written with seq_cst, and a clear looks at the flag again after
// clearing the bit, setting the bit back when a kick set the flag in between (in seq_cst's single order: the kick's
// bit either comes after the clear's, or before it, and then the clear's second look sees the kick's flag). The flag's
// final value is the last write's, as before; a bit set for a flag that is false costs one early return in Work.
void XmaContext::set_is_enabled(bool is_enabled) {
  is_enabled_.store(is_enabled, std::memory_order_seq_cst);
  if (!is_enabled) ClearEnabledBit();
}

// Port 1683 (host code round 2, 2026-12-27): a kick's contexts all are one word of the bitmap: their bits are set together, after all their
// flags (XmaDecoder::Kick, the only one that enables contexts). Between a flag and its bit there was always a moment; it is a little longer for
// the first of several now, and nobody can tell: the kick's own mark and signal, which bring the worker, come after both.
void XmaEnabledBits(uint32_t word, uint32_t contexts) {
  if (word < kEnabledWords) g_enabled_bits[word].fetch_or(contexts, std::memory_order_seq_cst);
}

void XmaContext::SetEnabledBit() {
  if (id_ < kEnabledWords * 32) g_enabled_bits[id_ >> 5].fetch_or(1u << (id_ & 31), std::memory_order_seq_cst);
}

void XmaContext::ClearEnabledBit() {
  if (id_ >= kEnabledWords * 32) return;
  g_enabled_bits[id_ >> 5].fetch_and(~(1u << (id_ & 31)), std::memory_order_seq_cst);
  if (is_enabled_.load(std::memory_order_seq_cst)) SetEnabledBit();  // a kick in between (see above)
}

// katamari-nx (2026-11-01): audio_xma_loop_trace, what the game changed since the last pass (trace only).
[[gnu::cold, gnu::noinline]] void XmaContext::TraceChanges(const XMA_CONTEXT_DATA& data) {
  const uint8_t inputs = uint8_t(data.input_buffer_0_valid | (data.input_buffer_1_valid << 1));
  if ((inputs & ~trace_stored_inputs_) && TraceOn()) {
    REXAPU_INFO("XMA trace: context {} input re-submitted: valid {}{} (left {}{}), buffer {}, read bit {}, packets "
                "{}/{}, loop start {} end {} count {}, output valid {}",
                id(), uint32_t(data.input_buffer_0_valid), uint32_t(data.input_buffer_1_valid),
                trace_stored_inputs_ & 1, trace_stored_inputs_ >> 1, uint32_t(data.current_buffer),
                uint32_t(data.input_buffer_read_offset), uint32_t(data.input_buffer_0_packet_count),
                uint32_t(data.input_buffer_1_packet_count), uint32_t(data.loop_start), uint32_t(data.loop_end),
                uint32_t(data.loop_count), uint32_t(data.output_buffer_valid));
  }
  if (data.output_buffer_valid && !trace_stored_output_ && TraceOn()) {
    REXAPU_INFO("XMA trace: context {} output re-validated (read {} write {} of {} blocks), inputs {}{}", id(),
                uint32_t(data.output_buffer_read_offset), uint32_t(data.output_buffer_write_offset),
                uint32_t(data.output_buffer_block_count), uint32_t(data.input_buffer_0_valid),
                uint32_t(data.input_buffer_1_valid));
  }
}

bool XmaContext::Work() {
  if (!is_allocated() || !is_enabled()) {
    return false;
  }

  std::lock_guard<std::mutex> lock(lock_);
  // The immediate work and the XMA thread may have seen the same notification.
  // Only one must consume it; Disable/Release also use this lock.
  // blur-nx (2026-11-12, CPU batch 4): the kick is taken with one exchange, not a load and a store. Enable() sets the
  // flag without this lock now: a kick between a load and a store would be cleared unseen, and this decode, which reads
  // the context below, would not be ordered after the game's writes before that kick. The exchange reads the latest
  // flag: a kick before it is synchronised with (its writes are seen here), a kick after it stays set for the next
  // pass, as a kick that waited for the lock did.
  if (!is_allocated()) {
    return false;
  }
  if (!is_enabled_.exchange(false, std::memory_order_seq_cst)) {
    return false;
  }
  ClearEnabledBit();

  auto context_ptr = memory()->TranslateVirtual(guest_ptr());
  XMA_CONTEXT_DATA data(context_ptr);
  const XMA_CONTEXT_DATA initial_data = data;

  if (trace_stored_known_ && TraceAsked()) [[unlikely]] TraceChanges(data);

  if (!data.output_buffer_valid) {
    NoteStored(context_ptr);
    return true;
  }

  // Avoid modulo by zero and accesses outside the guest buffer.
  if (!data.output_buffer_block_count ||
      data.output_buffer_read_offset >= data.output_buffer_block_count ||
      data.output_buffer_write_offset >= data.output_buffer_block_count) {
    data.error_status = 4;
    data.output_buffer_valid = 0;
    StoreContextMerged(data, initial_data, context_ptr);
    NoteStored(context_ptr);
    return true;
  }

  // Port 1029 (nfsmw-nx): the first use since the reset. The offsets were checked above; at most 31 blocks (5 bits).
  if (!output_zeroed_) {
    output_zeroed_ = true;
    static const bool zero = REXCVAR_GET(xma_zero_output_on_reuse);
    if (zero && data.output_buffer_ptr) {
      ZeroFreePart(memory()->TranslatePhysical(data.output_buffer_ptr), data.output_buffer_block_count * kOutputBytesPerBlock,
                   data.output_buffer_read_offset * kOutputBytesPerBlock,
                   data.output_buffer_write_offset * kOutputBytesPerBlock);
      rex::memory::MarkExportWritePhysical(data.output_buffer_ptr, data.output_buffer_block_count * kOutputBytesPerBlock);  // port 1737
    }
  }

  memory::RingBuffer output_rb = PrepareOutputRingBuffer(&data);
  uint32_t output_bytes_written = 0;
  // Port 1737: the store cards of the blocks a pass wrote, once a pass, before the context says they are there.
  const auto mark_written = [&, before = uint32_t(output_rb.write_offset())] {
    WrittenParts(uint32_t(output_rb.capacity()), before, uint32_t(output_rb.write_offset()), output_bytes_written != 0,
                 [&](uint32_t at, uint32_t bytes) { rex::memory::MarkExportWritePhysical(data.output_buffer_ptr + at, bytes); });
  };

  // Consume-only context: no input, just drain remaining subframes.
  if (data.IsConsumeOnlyContext()) {
    if (current_frame_remaining_subframes_ == 0) {
      return true;
    }
    // Flush all the PCM that fits, even if the packet size was set to zero.
    // Consume returns zero when it has to wait for free space.
    while (current_frame_remaining_subframes_) {
      const uint32_t written = Consume(&output_rb, &data);
      if (!written) {
        break;
      }
      output_bytes_written += written;
    }
    mark_written();
    data.output_buffer_write_offset = output_rb.write_offset() / kOutputBytesPerBlock;
    if (output_bytes_written && output_rb.empty()) {
      data.output_buffer_valid = 0;
    }
    StoreContextMerged(data, initial_data, context_ptr);
    NoteStored(context_ptr);
    NoteProduction(output_bytes_written != 0, 1, data);  // Measurement only
    return true;
  }

  // Minimum free blocks needed before attempting a decode.
  // Use subframe_decode_count (clamped to 1) instead of full frame size.
  const uint32_t effective_sdc = std::max(static_cast<uint32_t>(1), data.subframe_decode_count);
  const int32_t minimum_subframe_decode_count =
      static_cast<int32_t>(effective_sdc) + data.output_buffer_padding;

  if (minimum_subframe_decode_count > remaining_subframe_blocks_in_output_buffer_) {
    StoreContextMerged(data, initial_data, context_ptr);
    NoteStored(context_ptr);
    NoteProduction(true, 0, data);  // output full, not silence
    return true;
  }

  uint8_t silence_reason = 0;  // Measurement only
  // port 811
  static std::atomic<int8_t> stop_at_buffer_change_slot{0};  // port 1178
  const bool stop_at_buffer_change =
      ::rex::LatchedFlag(stop_at_buffer_change_slot, [] { return bool(REXCVAR_GET(mua_xma_stop_at_buffer_change)); });
  uint32_t zero_output_iters = 0;
  while (remaining_subframe_blocks_in_output_buffer_ >= minimum_subframe_decode_count) {
    const uint32_t previous_offset = data.input_buffer_read_offset;
    const uint32_t previous_buffer = data.current_buffer;
    const auto previous_valid = data.input_buffer_0_valid | (data.input_buffer_1_valid << 1);
    const uint32_t previous_loop_count = data.loop_count;
    const uint8_t previous_subframes = current_frame_remaining_subframes_;
    Decode(&data);
    const uint32_t written = Consume(&output_rb, &data);
    output_bytes_written += written;
    if (written != 0) {
      zero_output_iters = 0;
    } else if (++zero_output_iters >= 256) {
      // Guard against pathological loops (e.g. loop_count=255 over undecodable frames) holding lock_.
      data.error_status = 4;
      silence_reason = 4;
      break;
    }

    // The last packet can leave several decoded subframes. If this returns with
    // PCM pending, the consumer may wait for a full block without advancing the
    // read position or re-enabling this context.
    if ((!data.IsAnyInputBufferValid() && !current_frame_remaining_subframes_) ||
        data.error_status == 4) {
      silence_reason = data.error_status == 4 ? 4 : 2;
      break;
    }
    // A frame's continuation may be missing while the producer refills the other
    // buffer. Keep the state and release the lock until the next Enable, without
    // spinning here or turning an input wait into an error.
    if (!written && previous_offset == data.input_buffer_read_offset &&
        previous_buffer == data.current_buffer &&
        previous_valid == (data.input_buffer_0_valid | (data.input_buffer_1_valid << 1)) &&
        previous_loop_count == data.loop_count &&
        previous_subframes == current_frame_remaining_subframes_) {
      silence_reason = 3;
      break;
    }
    // Port 811 (mua-nx, mua_xma_stop_at_buffer_change, 2026-12-04): the pass ends where the read moves into the other input
    // buffer, and the new buffer is decoded from the next kick. The hardware reads a new buffer's packets only as playback
    // needs them, never in the instant of the change.
    if (data.current_buffer != previous_buffer && stop_at_buffer_change) {
      silence_reason = 5;  // Measurement only
      break;
    }
  }

  mark_written();
  data.output_buffer_write_offset = output_rb.write_offset() / kOutputBytesPerBlock;

  // Equal pointers mean full only if PCM was written this time.
  if (output_bytes_written && output_rb.empty()) {
    data.output_buffer_valid = 0;
  } else if (REXCVAR_GET(audio_xma_output_done_when_drained) && !output_bytes_written && output_rb.empty() &&
             !data.IsAnyInputBufferValid() && !current_frame_remaining_subframes_) {
    // katamari-nx (2026-11-01): no input, nothing pending, every sample taken: the sound is done.
    data.output_buffer_valid = 0;
    if (TraceAsked()) [[unlikely]] TraceEnd(3, data);
  }

  StoreContextMerged(data, initial_data, context_ptr);
  NoteStored(context_ptr);
  NoteProduction(output_bytes_written != 0, silence_reason, data);  // Measurement only
  return true;
}

// Port 1475: audio_xma_loop_trace's lines about a sound's end.
[[gnu::cold, gnu::noinline]] void XmaContext::TraceEnd(int what, const XMA_CONTEXT_DATA& data) {
  if (!TraceOn()) return;
  if (what == 3) {
    REXAPU_INFO("XMA trace: context {} output drained with no input left: output marked done (loop count {})",
                id(), uint32_t(data.loop_count));
    return;
  }
  REXAPU_INFO("XMA trace: context {} {} by the game (inputs {}{}, output valid {}, loop count {})", id(),
              what == 1 ? "cleared" : "released", uint32_t(data.input_buffer_0_valid), uint32_t(data.input_buffer_1_valid),
              uint32_t(data.output_buffer_valid), uint32_t(data.loop_count));
}

bool XmaContext::TraceOn() {
  const int32_t trace = REXCVAR_GET(audio_xma_loop_trace);
  if (trace <= 0 || trace_lines_ >= uint32_t(trace)) {
    return false;
  }
  ++trace_lines_;
  return true;
}

[[gnu::cold, gnu::noinline]] void XmaContext::NoteStoredNow(const uint8_t* context_ptr) {
  const XMA_CONTEXT_DATA stored(context_ptr);
  trace_stored_inputs_ = uint8_t(stored.input_buffer_0_valid | (stored.input_buffer_1_valid << 1));
  trace_stored_output_ = stored.output_buffer_valid;
  trace_stored_known_ = true;
}

// blur-nx (2026-11-12, CPU batch 4): without the context's lock. Work holds that lock for a whole decode, so a kick from
// the game's audio server (XmaDecoder::WriteRegister: JQ Workers 3 and 4 in Blur's console race) for a context being
// decoded waited for the decode to end, and the decoder's unlock then had a waiter (a kernel call each time: 0.6 ms a
// frame of mutexUnlock on the XMA thread). The flag is an atomic; Work takes it with an exchange (see there), so a kick
// during a decode is seen by the next pass, which decodes again as it would after waiting: the same frames in the same
// order, sooner for the game. Disable, Clear and Release keep the lock (Disable's caller then waits in Block).
// blur-nx (2026-11-12 evening; the user: "Try turning off the lock free XMA kick ... compare perf"): a switch,
// audio_xma_kick_without_lock, OFF by default (the kick takes the lock, as before batch 4). The first batch-4 races
// showed ~7 % more audio-engine CPU a second than batch 3's; whether this is why is measured with one NRO, both ways.
// Work's exchange is right either way (under the lock, as the load and store it replaced).
REXCVAR_DEFINE_BOOL(audio_xma_kick_without_lock, false, "Audio",
                    "XMA: a kick (XMAEnableContext) sets the context's flag without its lock, so the game's audio thread "
                    "does not wait for a decode in progress (blur-nx batch 4). Read at the first kick");
void XmaContext::Enable() {
  static std::atomic<int8_t> without_lock_slot{0};  // port 1178
  const bool without_lock =
      ::rex::LatchedFlag(without_lock_slot, [] { return bool(REXCVAR_GET(audio_xma_kick_without_lock)); });
  if (without_lock) {
    set_is_enabled(true);
    return;
  }
  std::lock_guard<std::mutex> lock(lock_);
  set_is_enabled(true);
}

bool XmaContext::Block(bool poll) {
  if (!lock_.try_lock()) {
    if (poll) {
      return false;
    }
    lock_.lock();
  }
  lock_.unlock();
  return true;
}

void XmaContext::Clear() {
  std::lock_guard<std::mutex> lock(lock_);
  REXAPU_NOISY_DEBUG("XmaContext: reset context {}", id());

  auto context_ptr = memory()->TranslateVirtual(guest_ptr());
  XMA_CONTEXT_DATA data(context_ptr);
  if (TraceAsked()) [[unlikely]] TraceEnd(1, data);
  ClearLocked(&data);
  data.Store(context_ptr);
  NoteStored(context_ptr);
}

void XmaContext::ClearLocked(XMA_CONTEXT_DATA* data) {
  data->input_buffer_0_valid = 0;
  data->input_buffer_1_valid = 0;
  data->output_buffer_valid = 0;

  data->input_buffer_read_offset = kBitsPerPacketHeader;
  data->output_buffer_read_offset = 0;
  data->output_buffer_write_offset = 0;

  ResetDecoderState();
}

void XmaContext::ResetDecoderState() {
  if (DumpsXma()) [[unlikely]] ResetDumpXmaNow(id());  // diagnostic audio_dump_xma_s
  // A freed or re-initialized context is a new logical stream, so the previous
  // wave's MDCT overlap-add tail must not survive into frame 0 of the next one.
  // avcodec_flush_buffers() cannot drop it: ff_xmaframes_decoder declares no
  // flush callback, so the call never reaches the code clearing channel[].out.
  // Invalidating the cached format makes PrepareDecoder reopen the codec on the
  // next decode, which does discard the history.
  // blur-nx (2026-11-13, M-05 lazy open): the format PrepareDecoder compares is codec_rate_ / codec_channels_.
  codec_rate_ = 0;
  codec_channels_ = 0;
  raw_frame_.fill(0);
  in_silence_ = false;  // a new sound does not inherit the previous one's silence
  output_zeroed_ = false;  // port 1029
  current_frame_remaining_subframes_ = 0;
  loop_frame_output_limit_ = 0;
  loop_start_skip_pending_ = false;
  if (xmo_) xmo_->positioned = false;  // culdcept-nx (2026-11-20): a new sound (its decoder is kept)
}

void XmaContext::Disable() {
  std::lock_guard<std::mutex> lock(lock_);
  set_is_enabled(false);
}

void XmaContext::Release() {
  std::lock_guard<std::mutex> lock(lock_);
  assert_true(is_allocated());

  set_is_allocated(false);
  ResetDecoderState();
  if (static const bool on_demand = REXCVAR_GET(renut_xma_state_on_demand); on_demand) {  // port 1216
    CodecPool().Park(av_context_);
    codec_stale_ = true;
  }
  auto context_ptr = memory()->TranslateVirtual(guest_ptr());
  if (TraceAsked()) [[unlikely]] TraceEnd(2, XMA_CONTEXT_DATA(context_ptr));
  std::memset(context_ptr, 0, sizeof(XMA_CONTEXT_DATA));
  NoteStored(context_ptr);
}

void XmaContext::SwapInputBuffer(XMA_CONTEXT_DATA* data) {
  if (data->current_buffer == 0) {
    data->input_buffer_0_valid = 0;
  } else {
    data->input_buffer_1_valid = 0;
  }
  data->current_buffer ^= 1;
  data->input_buffer_read_offset = kBitsPerPacketHeader;
}

void XmaContext::UpdateLoopStatus(XMA_CONTEXT_DATA* data) {
  // katamari-nx (2026-10-31): a loop end below the first frame is no loop (Decode).
  if (data->loop_count == 0 || data->loop_end < kBitsPerPacketHeader) {
    return;
  }

  const uint32_t loop_start = std::max(kBitsPerPacketHeader, data->loop_start);

  if (data->input_buffer_read_offset != data->loop_end) {
    return;
  }

  data->input_buffer_read_offset = loop_start;
  loop_start_skip_pending_ = true;

  if (data->loop_count < 255) {
    data->loop_count--;
  }
}

int XmaContext::GetSampleRate(int id) {
  return kIdToSampleRate[std::min(id, 3)];
}

int16_t XmaContext::GetPacketNumber(size_t size, size_t bit_offset) {
  if (bit_offset < kBitsPerPacketHeader) {
    assert_always();
    return -1;
  }
  if (bit_offset >= (size << 3)) {
    assert_always();
    return -1;
  }
  size_t byte_offset = bit_offset >> 3;
  size_t packet_number = byte_offset / kBytesPerPacket;
  return static_cast<int16_t>(packet_number);
}

uint32_t XmaContext::GetCurrentInputBufferSize(XMA_CONTEXT_DATA* data) {
  return data->GetCurrentInputBufferPacketCount() * kBytesPerPacket;
}

uint8_t* XmaContext::GetCurrentInputBuffer(XMA_CONTEXT_DATA* data) {
  return memory()->TranslatePhysical(data->GetCurrentInputBufferAddress());
}

uint32_t XmaContext::GetAmountOfBitsToRead(uint32_t remaining_stream_bits, uint32_t frame_size) {
  return std::min(remaining_stream_bits, frame_size);
}

const uint8_t* XmaContext::GetNextPacket(XMA_CONTEXT_DATA* data, uint32_t next_packet_index,
                                         uint32_t current_input_packet_count) {
  uint8_t buffer_index = data->current_buffer;
  if (next_packet_index >= current_input_packet_count) {
    buffer_index ^= 1;
    next_packet_index -= current_input_packet_count;
  }

  if (!data->IsInputBufferValid(buffer_index) ||
      next_packet_index >= data->GetInputBufferPacketCount(buffer_index)) {
    return nullptr;
  }

  const uint32_t next_buffer_address = data->GetInputBufferAddress(buffer_index);
  if (!next_buffer_address) {
    SayError(id(), "Buffer marked valid but has null pointer!");
    return nullptr;
  }

  // The skip between packets may continue inside the second buffer.
  // Always reading its start mixes the continuation with another audio stream.
  return memory()->TranslatePhysical(next_buffer_address) + next_packet_index * kBytesPerPacket;
}

uint32_t XmaContext::GetNextPacketReadOffset(uint8_t* buffer, uint32_t next_packet_index,
                                             uint32_t current_input_packet_count) {
  while (next_packet_index < current_input_packet_count) {
    uint8_t* next_packet = buffer + (next_packet_index * kBytesPerPacket);
    const uint32_t packet_frame_offset = xma::GetPacketFrameOffset(next_packet);

    // The helper already includes the 32-bit header. Compare with the packet size,
    // not with its payload: a frame can start in the last bits and continue in the
    // next packet (Decode handles that split header).
    if (packet_frame_offset < kBitsPerPacket) {
      return (next_packet_index * kBitsPerPacket) + packet_frame_offset;
    }
    next_packet_index++;
  }

  // 32 is a valid offset: the first frame of the first packet.
  return UINT32_MAX;
}

void XmaContext::AdvanceInputPacket(XMA_CONTEXT_DATA* data, uint32_t next_packet_index) {
  // At most the two available buffers are consumed. Keep pending skips when
  // crossing them and search after packets with no new frames.
  for (unsigned buffer = 0; buffer < 2; ++buffer) {
    if (!data->IsCurrentInputBufferValid()) {
      return;
    }
    const uint32_t count = data->GetCurrentInputBufferPacketCount();
    if (!data->GetCurrentInputBufferAddress()) {
      data->error_status = 4;
      return;
    }
    if (next_packet_index < count) {
      const uint32_t offset = GetNextPacketReadOffset(
          GetCurrentInputBuffer(data), next_packet_index, count);
      if (offset != UINT32_MAX) {
        data->input_buffer_read_offset = offset;
        return;
      }
      next_packet_index = 0;
    } else {
      next_packet_index -= count;
    }
    SwapInputBuffer(data);
  }
}

memory::RingBuffer XmaContext::PrepareOutputRingBuffer(XMA_CONTEXT_DATA* data) {
  const uint32_t output_capacity = data->output_buffer_block_count * kOutputBytesPerBlock;
  const uint32_t output_read_offset = data->output_buffer_read_offset * kOutputBytesPerBlock;
  const uint32_t output_write_offset = data->output_buffer_write_offset * kOutputBytesPerBlock;

  if (output_capacity > kOutputMaxSizeBytes) {
    REXAPU_WARN(
        "XmaContext {}: Output buffer exceeds expected size! "
        "(Actual: {} Max: {})",
        id(), output_capacity, kOutputMaxSizeBytes);
  }

  uint8_t* output_buffer = memory()->TranslatePhysical(data->output_buffer_ptr);

  memory::RingBuffer output_rb(output_buffer, output_capacity);
  output_rb.set_read_offset(output_read_offset);
  output_rb.set_write_offset(output_write_offset);
  remaining_subframe_blocks_in_output_buffer_ =
      static_cast<int32_t>(output_rb.write_count()) / kOutputBytesPerBlock;

  return output_rb;
}

void XmaContext::StoreContextMerged(const XMA_CONTEXT_DATA& data,
                                    const XMA_CONTEXT_DATA& initial_data, uint8_t* context_ptr) {
  if (ContextWordUpdates()) [[likely]] {  // port 775
    PublishDecodeProgress(context_ptr, initial_data, data);
    return;
  }
  StoreWholeContext(data, initial_data, context_ptr);
}

// xma_context_word_updates false.
[[gnu::cold, gnu::noinline]] void XmaContext::StoreWholeContext(const XMA_CONTEXT_DATA& data,
                                                                const XMA_CONTEXT_DATA& initial_data, uint8_t* context_ptr) {
  XMA_CONTEXT_DATA fresh(context_ptr);

  // port 613
  static std::atomic<int8_t> loop_count_guest_kept_slot{0};  // port 1178
  const bool loop_count_guest_kept =
      ::rex::LatchedFlag(loop_count_guest_kept_slot, [] { return bool(REXCVAR_GET(xma_loop_count_guest_kept)); });
  if (!loop_count_guest_kept || data.loop_count != initial_data.loop_count)
    fresh.loop_count = data.loop_count;
  fresh.output_buffer_write_offset = data.output_buffer_write_offset;
  if (initial_data.input_buffer_0_valid && !data.input_buffer_0_valid) {
    fresh.input_buffer_0_valid = 0;
  }
  if (initial_data.input_buffer_1_valid && !data.input_buffer_1_valid) {
    fresh.input_buffer_1_valid = 0;
  }

  if (initial_data.output_buffer_valid && !data.output_buffer_valid) {
    fresh.output_buffer_valid = 0;
  }

  fresh.input_buffer_read_offset = data.input_buffer_read_offset;
  fresh.error_status = data.error_status;
  fresh.current_buffer = data.current_buffer;
  // ds3-nx (2026-10-24, sdk-patches/0007; port 57): not output_buffer_read_offset. The guest owns it
  // (XMASetOutputBufferReadOffset), and storing this snapshot's value back undid the guest's update made during the
  // decode and replayed output it had already consumed (Hell's Gate, Dante's Inferno's PC port, found it first).

  fresh.Store(context_ptr);
}

uint32_t XmaContext::Consume(memory::RingBuffer* output_rb, const XMA_CONTEXT_DATA* data) {
  if (!current_frame_remaining_subframes_) {
    return 0;
  }

  if (loop_frame_output_limit_ > 0) {
    const uint8_t total_subframes = (kBytesPerFrameChannel / kOutputBytesPerBlock)
                                    << data->is_stereo;
    const uint8_t consumed = total_subframes - current_frame_remaining_subframes_;
    if (consumed >= loop_frame_output_limit_) {
      remaining_subframe_blocks_in_output_buffer_ -= data->output_buffer_padding;
      current_frame_remaining_subframes_ = 0;
      loop_frame_output_limit_ = 0;
      return 0;
    }
  }

  const uint8_t effective_sdc = std::max(static_cast<uint32_t>(1), data->subframe_decode_count);
  int8_t subframes_to_write = std::min(static_cast<int8_t>(current_frame_remaining_subframes_),
                                       static_cast<int8_t>(effective_sdc));

  if (loop_frame_output_limit_ > 0) {
    const uint8_t total_subframes = (kBytesPerFrameChannel / kOutputBytesPerBlock)
                                    << data->is_stereo;
    const uint8_t consumed = total_subframes - current_frame_remaining_subframes_;
    const int8_t remaining_until_limit = static_cast<int8_t>(loop_frame_output_limit_ - consumed);
    if (subframes_to_write > remaining_until_limit) {
      subframes_to_write = remaining_until_limit;
    }
  }

  // The no-input path also goes through here. Do not drop samples that do not
  // fit: keep them until the consumer frees space.
  if (remaining_subframe_blocks_in_output_buffer_ < subframes_to_write ||
      output_rb->write_count() < uint32_t(subframes_to_write) * kOutputBytesPerBlock) {
    return 0;
  }

  const int8_t raw_frame_read_offset =
      ((kBytesPerFrameChannel / kOutputBytesPerBlock) << data->is_stereo) -
      current_frame_remaining_subframes_;

  const uint32_t written = static_cast<uint32_t>(output_rb->Write(
      raw_frame_.data() + (kOutputBytesPerBlock * raw_frame_read_offset),
      subframes_to_write * kOutputBytesPerBlock));
  // Diagnostic (audio_dump_xma_s): the blocks as they reach the game's buffer.
  if (DumpsXma()) [[unlikely]]
    DumpXmaNow(id(), 1, GetSampleRate(data->sample_rate), data->is_stereo ? 2 : 1,
               raw_frame_.data() + (kOutputBytesPerBlock * raw_frame_read_offset), written);

  const int8_t headroom = (current_frame_remaining_subframes_ - subframes_to_write == 0)
                              ? data->output_buffer_padding
                              : 0;

  remaining_subframe_blocks_in_output_buffer_ -= subframes_to_write + headroom;
  current_frame_remaining_subframes_ -= subframes_to_write;
  return written;
}

// blur-nx (2026-11-13, M-05 of docs/cpu-moonshots-50-1113.md, as a lazy open): a new format (or a new sound:
// ResetDecoderState) makes a fresh codec, 1, as before; with the frame cache on, it is opened by OpenCodec before its
// first decode instead of here. The frame cache v2 answers most frames of a sound it has met (the first frame's key is
// the format and its own packet), and a sound whose frames are all answered never needs the codec: per new sound, an
// avcodec_alloc_context3 (a zeroed ~140 KB WMA Pro context) and decode_init's set-up no longer run (the moonshot's
// 0.2-0.4 ms a frame of the audio thread). Exact: the codec is opened fresh before it decodes anything of the sound,
// and a codec behind by answered frames is caught up by M-01's one-frame decode, whose state does not depend on what
// the codec held before (DecodeFrame). With the cache off (or its key off): opened here, as before.
int XmaContext::PrepareDecoder(int sample_rate, bool is_two_channel) {
  sample_rate = GetSampleRate(sample_rate);

  const int channels = is_two_channel ? 2 : 1;
  if (codec_rate_ != sample_rate || codec_channels_ != channels) {
    REXAPU_NOISY_DEBUG("XmaContext {}: Codec reinit: rate {} -> {}, channels {} -> {}", id(), codec_rate_,
                       sample_rate, codec_channels_, channels);
    codec_rate_ = sample_rate;
    codec_channels_ = channels;
    codec_stale_ = true;
    static std::atomic<int8_t> lazy_slot{0};  // port 1178
    const bool lazy = ::rex::LatchedFlag(lazy_slot, [] {
      return REXCVAR_GET(banjo_xma_frame_cache) && REXCVAR_GET(banjo_xma_codec_lazy_open);
    });
    if (!lazy && !OpenCodec()) return -1;
    return 1;
  }
  return 0;
}

// The codec opened fresh for codec_rate_ / codec_channels_ when PrepareDecoder made a new one (codec_stale_).
bool XmaContext::OpenCodec() {
  if (!codec_stale_ && av_context_) return true;
  // Port 1217: an open one of this format, flushed (null after false).
  if (CodecPool().Reuse(av_context_, av_codec_, codec_rate_, codec_channels_)) {
    codec_stale_ = false;
    Cache().reused.fetch_add(1, std::memory_order_relaxed);
    return true;
  }
  av_context_ = avcodec_alloc_context3(av_codec_);
  if (!av_context_) {
    REXAPU_ERROR("XmaContext {}: Couldn't allocate context", id());
    codec_rate_ = codec_channels_ = 0;  // (the next frame tries again)
    return false;
  }
  av_context_->sample_rate = codec_rate_;
  av_context_->channels = codec_channels_;
  av_context_->flags2 |= AV_CODEC_FLAG2_SKIP_MANUAL;
  if (avcodec_open2(av_context_, av_codec_, NULL) < 0) {
    REXAPU_ERROR("XmaContext: Failed to reopen FFmpeg context");
    codec_rate_ = codec_channels_ = 0;
    return false;
  }
  codec_stale_ = false;
  Cache().opens.fetch_add(1, std::memory_order_relaxed);  // (the 10 s report)
  return true;
}

void XmaContext::PreparePacket(uint32_t frame_size, uint32_t frame_padding) {
  av_packet_->data = xma_frame_.data();
  av_packet_->size = static_cast<int>(1 + ((frame_padding + frame_size) / 8) +
                                      (((frame_padding + frame_size) % 8) ? 1 : 0));

  auto padding_end = av_packet_->size * 8 - (8 + frame_padding + frame_size);
  assert_true(padding_end < 8);
  xma_frame_[0] = ((frame_padding & 7) << 5) | ((padding_end & 7) << 2);
}

// pgr3-nx (2026-12-02, the XMA worker's crash: twice in about 55 console runs, at the race's first XMA sounds, a fault
// in av_frame_unref inside avcodec_receive_frame, freeing the frame's side data). With AV_CODEC_FLAG2_SKIP_MANUAL
// FFmpeg gives every decoded frame a SKIP_SAMPLES side data (decode.c), and the frame kept it, its buffer references and
// its decode data until the context's next decode: small heap blocks alive for minutes in PGR3 (a few XMA frames a
// minute), the race's load in between. Something wrote over them, and the next decode freed what it found. The callers
// now release the frame right after its samples are copied, so no FFmpeg frame block outlives a decode, and here the
// frame must be empty. One that is not was written by something else: it is logged (what was in it says what wrote it)
// and left alone (not freed: its pointers are not FFmpeg's), and a fresh frame decodes. The decoded samples are the
// same.
bool XmaContext::DecodePacket(AVCodecContext* av_context, const AVPacket* av_packet,
                              AVFrame*& av_frame) {
  if (av_frame->buf[0] || av_frame->nb_side_data || av_frame->side_data || av_frame->extended_buf ||
      av_frame->nb_extended_buf || av_frame->private_ref || av_frame->extended_data != av_frame->data) [[unlikely]] {
    static std::atomic<uint32_t> logged{0};
    if (logged.fetch_add(1, std::memory_order_relaxed) < 8) {
      const uint32_t* w = reinterpret_cast<const uint32_t*>(av_frame);
      std::string words;
      for (size_t i = 0; i < sizeof(AVFrame) / 4 && i < 128; ++i) words += fmt::format("{:08X} ", w[i]);
      REXAPU_ERROR("XmaContext {}: its FFmpeg frame was written by something else between decodes (buf[0] {}, "
                   "side data {} x{}, extended buf {} x{}, private ref {}, extended data {} for {}); a fresh frame "
                   "decodes. Its words: {}",
                   id(), fmt::ptr(av_frame->buf[0]), fmt::ptr(av_frame->side_data), av_frame->nb_side_data,
                   fmt::ptr(av_frame->extended_buf), av_frame->nb_extended_buf, fmt::ptr(av_frame->private_ref),
                   fmt::ptr(av_frame->extended_data), fmt::ptr(av_frame->data), words);
    }
    AVFrame* fresh = av_frame_alloc();
    if (!fresh) return false;
    av_frame = fresh;  // (the old one is left as it is)
  }
  auto ret = avcodec_send_packet(av_context, av_packet);
  if (ret < 0) {
    SayCodecError(id(), "sending packet for", ret);
    return false;
  }
  ret = avcodec_receive_frame(av_context, av_frame);

  if (ret == AVERROR(EAGAIN)) {
    return false;
  }
  if (ret < 0) {
    SayCodecError(id(), "during", ret);
    return false;
  }
  return true;
}

// Port 1475: Decode's lines.
[[gnu::cold, gnu::noinline]] static void SayPastEnd(uint32_t context, uint32_t offset, uint32_t buffer, uint32_t bytes) {
  static std::atomic<uint32_t> logged{0};
  if (logged.fetch_add(1, std::memory_order_relaxed) < 16) {
    REXAPU_WARN("XmaContext {}: read offset {} at or past the end of input buffer {} ({} bytes): on to the other one", context,
                offset, buffer, bytes);
  }
}
[[gnu::cold, gnu::noinline]] static void SayPacketIndex(uint32_t context, uint32_t offset) {
  REXAPU_ERROR("XmaContext {}: Invalid packet index. Input read offset: {}", context, offset);
}
[[gnu::cold, gnu::noinline]] static void SayFrameSkipped(uint32_t context, uint32_t offset, int packet, uint32_t relative_offset,
                                                         uint32_t bits) {
  static std::atomic<uint32_t> reported{0};
  if (reported.fetch_add(1, std::memory_order_relaxed) < 16)
    REXAPU_WARN("XmaContext {}: frame skipped, it does not fit the copy buffers (read offset {}, packet {}, "
                "relative offset {}, frame size {} bits) [xma_frame_guard]",
                context, offset, packet, relative_offset, bits);
}

// katamari-nx (2026-10-31): audio_xma_loop_trace, diagnostic only (the console's constant tone).
[[gnu::cold, gnu::noinline]] void XmaContext::TraceFrame(const XMA_CONTEXT_DATA& data, const kPacketInfo& info,
                                                         int packet_index, uint32_t packets, bool loop_end) {
  if (trace_lines_ >= uint32_t(REXCVAR_GET(audio_xma_loop_trace))) return;
  const uint32_t offset = data.input_buffer_read_offset;
  trace_same_offset_ = offset == trace_last_offset_ ? trace_same_offset_ + 1 : 0;
  trace_last_offset_ = offset;
  if (loop_end || trace_same_offset_ == 4) {
    ++trace_lines_;
    REXAPU_INFO(
        "XMA trace: context {} {} at bit {} (packet {} of {}, buffer {}, valid {}{}): loop start {} end {} count {} "
        "subframe end {} skip {}; frame {} bits, last in packet {}; {} Hz {}; output blocks {} read {} write {}",
        id(), loop_end ? "loop end" : "same frame 5 times", offset, packet_index,
        packets, uint32_t(data.current_buffer), uint32_t(data.input_buffer_0_valid),
        uint32_t(data.input_buffer_1_valid), uint32_t(data.loop_start), uint32_t(data.loop_end),
        uint32_t(data.loop_count), uint32_t(data.loop_subframe_end), uint32_t(data.loop_subframe_skip),
        info.current_frame_size_, info.isLastFrameInPacket(), GetSampleRate(data.sample_rate),
        data.is_stereo ? "stereo" : "mono", uint32_t(data.output_buffer_block_count),
        uint32_t(data.output_buffer_read_offset), uint32_t(data.output_buffer_write_offset));
  }
}

// Port 1475: past the packet: a loop back, or the packets after it (Decode has five such ends).
[[gnu::noinline]] void XmaContext::NextInputPacket(XMA_CONTEXT_DATA* data, uint32_t next_packet_index, uint32_t packets) {
  if (!LoopWholeBuffer(data, next_packet_index, packets)) AdvanceInputPacket(data, next_packet_index);
}

// The size of a frame whose header is split across two packets.
[[gnu::cold, gnu::noinline]] uint32_t XmaContext::JoinedFrameSize(const uint8_t* packet, const uint8_t* next_packet,
                                                                  uint32_t relative_offset) {
  uint8_t head[3] = {};
  const uint32_t lead = xma::TakeFrame(head, sizeof(head), packet + kBytesPerPacketHeader, next_packet + kBytesPerPacketHeader, kBytesPerPacketData,
                                       relative_offset - kBitsPerPacketHeader, kBitsPerFrameHeader, sizeof(head));
  return (uint32_t(head[0]) << 16 | uint32_t(head[1]) << 8 | head[2]) >> (24 - kBitsPerFrameHeader - lead);
}

// A frame for FFmpeg (or its cache): put together in xma_frame_, then decoded into raw_frame_. `second_half`: the next packet's data when the frame
// goes on in it. 1: decoded; 0: not; -1: no codec.
[[gnu::noinline]] int XmaContext::DecodeXmaFrame(XMA_CONTEXT_DATA* data, const uint8_t* packet, const uint8_t* second_half,
                                                 uint32_t relative_offset, uint32_t frame_size) {
  // Port 1687 (frame_bytes.h): only the frame's own bytes, from where the game has them. The bits of its first and last byte outside the frame
  // are 0 (they are part of the packet's bytes: the cache's key and compare), and FFmpeg may read AV_INPUT_BUFFER_PADDING_SIZE zeros past it.
  const uint32_t padding_start =
      xma::TakeFrame(xma_frame_.data() + 1, xma_frame_.size() - 1, packet + kBytesPerPacketHeader, second_half, kBytesPerPacketData,
                     relative_offset - kBitsPerPacketHeader, frame_size, AV_INPUT_BUFFER_PADDING_SIZE);

  // blur-nx (2026-11-13, M-03): no raw_frame_.fill(0): DecodeFrame writes every byte that is read (ConvertFrame the
  // whole 512 samples of each channel, an answer the node's same bytes), and a frame that fails is not output.

  const int prepared = PrepareDecoder(data->sample_rate, bool(data->is_stereo));
  if (prepared < 0) return -1;
  PreparePacket(frame_size, padding_start);
  // banjo-nx (2026-10-27, #4): decoded, or answered by the frame cache (DecodeFrame converts it into raw_frame_).
  const bool decoded = DecodeFrame(prepared, GetSampleRate(data->sample_rate), bool(data->is_stereo));
  if (codec_open_failed_) {
    // blur-nx (2026-11-13, M-05 lazy open): the codec failed to open (PrepareDecoder's -1 before).
    codec_open_failed_ = false;
    return -1;
  }
  return decoded;
}

void XmaContext::Decode(XMA_CONTEXT_DATA* data) {
  SCOPE_profile_cpu_f("apu");

  if (!data->IsAnyInputBufferValid()) {
    return;
  }

  if (current_frame_remaining_subframes_ > 0) {
    return;
  }

  if (!data->IsCurrentInputBufferValid()) {
    SwapInputBuffer(data);
    if (!data->IsCurrentInputBufferValid()) {
      return;
    }
  }

  uint8_t* current_input_buffer = GetCurrentInputBuffer(data);

  const uint8_t* second_half = nullptr;  // the next packet's data, when the frame goes on in it

  // Loop-end frame: decode it here (output limited to loop_subframe_end),
  // jump to loop_start afterwards in the next-offset step.
  // katamari-nx (2026-10-31): a loop end below the first frame (bit 32) is no loop. Beautiful Katamari plays its
  // one-shot 44.1 kHz sounds with loop count 255 and loop start = end = 0; clamping the end up to 32 made the first
  // frame a loop end, so each of them replayed one 128-sample subframe until the voice was reset (a constant
  // 344.5 Hz tone on the menus, and those sounds never played). No frame starts below bit 32, so the hardware never
  // meets such an end and the sound plays to its end.
  bool is_loop_end_frame = false;
  if (data->loop_count > 0 && data->loop_end >= kBitsPerPacketHeader) {
    is_loop_end_frame = (data->input_buffer_read_offset == data->loop_end);
  }

  if (!data->output_buffer_block_count) {
    SayError(id(), "Error - Received 0 for output_buffer_block_count!");
    return;
  }

  if (data->input_buffer_read_offset < kBitsPerPacketHeader) {
    data->input_buffer_read_offset = kBitsPerPacketHeader;
  }

  const uint32_t current_input_size = GetCurrentInputBufferSize(data);
  const uint32_t current_input_packet_count = current_input_size / kBytesPerPacket;

  // Port 767: the buffer is used up. The swap moves the offset to the first frame of the other buffer, so this cannot repeat.
  static std::atomic<int8_t> past_end_swaps_slot{0};  // port 1178
  const bool past_end_swaps =
      ::rex::LatchedFlag(past_end_swaps_slot, [] { return bool(REXCVAR_GET(xma_offset_past_end_swaps)); });
  if (past_end_swaps && data->input_buffer_read_offset >= size_t{current_input_size} * 8) {
    SayPastEnd(id(), data->input_buffer_read_offset, data->current_buffer, current_input_size);
    SwapInputBuffer(data);
    return;
  }

  const int16_t packet_index = GetPacketNumber(current_input_size, data->input_buffer_read_offset);

  if (packet_index == -1) {
    SayPacketIndex(id(), data->input_buffer_read_offset);
    // Work must publish the error and release the lock. Without this state, it
    // repeated Decode forever with the same offset outside the input.
    data->error_status = 4;
    return;
  }

  uint8_t* packet = current_input_buffer + (packet_index * kBytesPerPacket);
  const uint32_t packet_first_frame_offset = xma::GetPacketFrameOffset(packet);
  uint32_t relative_offset = data->input_buffer_read_offset % kBitsPerPacket;

  if (relative_offset < packet_first_frame_offset) {
    data->input_buffer_read_offset = (packet_index * kBitsPerPacket) + packet_first_frame_offset;
    relative_offset = packet_first_frame_offset;
  }

  const uint8_t skip_count = xma::GetPacketSkipCount(packet);

  // Full packet skip (0xFF) -- no new frames begin in this packet.
  if (skip_count == 0xFF) {
    NextInputPacket(data, packet_index + 1, current_input_packet_count);
    return;
  }

  kPacketInfo packet_info = xma::WalkPacket(packet, relative_offset);  // port 1475 (was GetPacketInfo)
  const uint32_t packet_to_skip = skip_count + 1;
  const uint32_t next_packet_index = packet_index + packet_to_skip;

  // Frame header split across packet boundary.
  if (packet_info.current_frame_size_ == 0) {
    const uint8_t* next_packet = GetNextPacket(data, next_packet_index, current_input_packet_count);
    if (!next_packet) {
      // A split header still belongs to the current buffer. Do not release it
      // before the producer publishes its continuation in the other buffer.
      if (kBitsPerPacket - relative_offset < kBitsPerFrameHeader &&
          next_packet_index >= current_input_packet_count &&
          !data->IsInputBufferValid(data->current_buffer ^ 1)) {
        return;
      }
      SwapInputBuffer(data);
      return;
    }
    const uint32_t frame_size = JoinedFrameSize(packet, next_packet, relative_offset);
    second_half = next_packet + kBytesPerPacketHeader;
    if (frame_size == 0 || frame_size == xma::kMaxFrameLength) {
      if (frame_size == xma::kMaxFrameLength &&
          kBitsPerPacket - relative_offset >= kBitsPerFrameHeader) {
        data->error_status = 4;
        return;
      }
      NextInputPacket(data, next_packet_index, current_input_packet_count);
      return;
    }
    packet_info.current_frame_size_ = frame_size;
  }

  const uint32_t packet_end = (static_cast<uint32_t>(packet_index) + 1) * kBitsPerPacket;
  const uint32_t bits_remaining = packet_end - std::min<uint32_t>(data->input_buffer_read_offset, packet_end);
  const uint32_t bits_to_copy = GetAmountOfBitsToRead(bits_remaining, packet_info.current_frame_size_);

  if (bits_to_copy == 0) {
    SayError(id(), "There are no bits to copy!");
    NextInputPacket(data, next_packet_index, current_input_packet_count);
    return;
  }

  if (packet_info.isLastFrameInPacket()) {
    if (bits_remaining < packet_info.current_frame_size_) {
      const uint8_t* next_packet =
          GetNextPacket(data, next_packet_index, current_input_packet_count);
      if (!next_packet) {
        if (next_packet_index >= current_input_packet_count &&
            !data->IsInputBufferValid(data->current_buffer ^ 1)) {
          return;
        }
        data->error_status = 4;
        return;
      }
      second_half = next_packet + kBytesPerPacketHeader;
    }
  }

  // Port 810 (mua-nx, xma_frame_guard): see rex/audio/xma/frame_guard.h. The line's count is capped.
  if (REXCVAR_GET(xma_frame_guard) &&
      !xma::FrameFitsCopy(relative_offset, packet_info.current_frame_size_, kBitsPerPacketHeader, kBitsPerFrameHeader,
                          uint64_t(kBytesPerPacketData) * 2 * 8, xma_frame_.size())) {
    SayFrameSkipped(id(), data->input_buffer_read_offset, packet_index, relative_offset, packet_info.current_frame_size_);
    NextInputPacket(data, next_packet_index, current_input_packet_count);
    return;
  }

  // culdcept-nx (2026-11-20): a frame of a NAME.xmo takes its samples from Opus (DecodeXmoFrame); FFmpeg is not asked.
  // Port 1475 (host code round, 2026-12-27): asked before the frame is put together for FFmpeg in xma_frame_. Nobody reads that after this
  // function, and the next frame fills it again before it reads it.
  bool decoded = DecodeXmoFrame(packet, relative_offset, bool(data->is_stereo)) > 0;
  if (!decoded) {
    const int ffmpeg = DecodeXmaFrame(data, packet, second_half, relative_offset, packet_info.current_frame_size_);
    if (ffmpeg < 0) {
      data->error_status = 4;
      return;
    }
    decoded = ffmpeg > 0;
  }
  if (decoded) {
    // Diagnostic (audio_dump_xma_s): the whole frame as it comes out of FFmpeg.
    if (DumpsXma()) [[unlikely]]
      DumpXmaNow(id(), 0, GetSampleRate(data->sample_rate), data->is_stereo ? 2 : 1, raw_frame_.data(),
                 size_t(kBytesPerFrameChannel) << data->is_stereo);

    // The game discards 384 samples at the start of each sound.
    // Deliver the decoder's whole block: shifting it by 192 samples and holding
    // its tail until the next frame also dropped a final block of 512. The
    // consumer ran out of input and waited forever.
    current_frame_remaining_subframes_ = 4 << data->is_stereo;
    loop_frame_output_limit_ =
        is_loop_end_frame ? static_cast<uint8_t>((data->loop_subframe_end + 1) << data->is_stereo)
                          : 0;
    const uint8_t decoded_start_skip =
        loop_start_skip_pending_ ? static_cast<uint8_t>(data->loop_subframe_skip << data->is_stereo)
                                 : 0;
    loop_start_skip_pending_ = false;
    current_frame_remaining_subframes_ -=
        std::min(decoded_start_skip, current_frame_remaining_subframes_);
  }

  if (TraceAsked()) [[unlikely]]
    TraceFrame(*data, packet_info, packet_index, current_input_packet_count, is_loop_end_frame);

  // Compute where to go next.
  if (is_loop_end_frame) {
    UpdateLoopStatus(data);
    return;
  }

  const uint32_t next_bit =
      data->input_buffer_read_offset + static_cast<uint32_t>(bits_to_copy);
  if (!packet_info.isLastFrameInPacket() && next_bit < packet_end) {
    data->input_buffer_read_offset = next_bit;
    return;
  }

  NextInputPacket(data, next_packet_index, current_input_packet_count);
}

// Port 1475: LoopWholeBuffer's lines (audio_xma_loop_trace); `start`: where it goes back to, or UINT32_MAX.
[[gnu::cold, gnu::noinline]] void XmaContext::TraceInputEnd(const XMA_CONTEXT_DATA& data, uint32_t packets, uint32_t start) {
  if (!TraceOn()) return;
  if (start == UINT32_MAX) {
    REXAPU_INFO("XMA trace: context {} input ends ({} packets, buffer {}; loop start {} end {} count {}): released",
                id(), packets, uint32_t(data.current_buffer), uint32_t(data.loop_start),
                uint32_t(data.loop_end), uint32_t(data.loop_count));
  } else {
    REXAPU_INFO("XMA trace: context {} loops its whole buffer ({} packets): back to bit {}, count {}", id(),
                packets, start, uint32_t(data.loop_count));
  }
}

// katamari-nx (2026-10-31): a loop count with no loop end (loop_end below the first frame, as Beautiful Katamari's
// sounds come: start 0, end 0, count 255) loops the whole buffer when audio_xma_whole_buffer_loop is on: past the
// buffer's last frame, with nothing valid in the other buffer, the read position goes back to the loop start (the
// buffer's first frame for a start of 0) instead of releasing the buffer. rc5 shipped it on, read from a Ryujinx run
// whose menu went quiet when these sounds ended; they are one-shots (2026-11-01: the game releases each of them as
// it ends) and it is off by default since rc6. With it off this only traces the end of a sound's input.
bool XmaContext::LoopWholeBuffer(XMA_CONTEXT_DATA* data, uint32_t next_packet_index,
                                 uint32_t current_input_packet_count) {
  if (next_packet_index < current_input_packet_count || data->IsInputBufferValid(data->current_buffer ^ 1)) {
    return false;  // more input follows
  }
  // 2026-11-01: audio_xma_whole_buffer_loop = false plays such a sound to its end, like any other.
  if (data->loop_count == 0 || data->loop_end >= kBitsPerPacketHeader ||
      !REXCVAR_GET(audio_xma_whole_buffer_loop)) {
    if (TraceAsked()) [[unlikely]] TraceInputEnd(*data, current_input_packet_count, UINT32_MAX);
    return false;
  }
  uint32_t start = GetNextPacketReadOffset(GetCurrentInputBuffer(data), 0, current_input_packet_count);
  if (start == UINT32_MAX) {
    return false;
  }
  if (data->loop_start >= start && data->loop_start < current_input_packet_count * kBitsPerPacket) {
    start = data->loop_start;
  }
  data->input_buffer_read_offset = start;
  loop_start_skip_pending_ = true;
  if (data->loop_count < 255) {
    data->loop_count--;
  }
  if (TraceAsked()) [[unlikely]] TraceInputEnd(*data, current_input_packet_count, start);
  return true;
}

void XmaContext::ConvertFrame(const uint8_t** samples, bool is_two_channel,
                              uint8_t* output_buffer) {
  // Loop through every sample, convert and drop it into the output array.
  // If more than one channel, we need to interleave the samples from each
  // channel next to each other. Always saturate because FFmpeg output is
  // not limited to [-1, 1] (for example 1.095 as seen in 5454082B).
  if (is_two_channel)
    ConvertPairs(reinterpret_cast<const float*>(samples[0]), reinterpret_cast<const float*>(samples[1]), output_buffer,
                 kSamplesPerFrame);
  else
    ConvertOne(reinterpret_cast<const float*>(samples[0]), output_buffer, kSamplesPerFrame);
}

// Port 1475: the two loops of ConvertFrame as functions, for DecodeXmoFrame as well; NEON: rex/audio/xma/frame_pcm.h.
// For testing of vectorized versions, stereo audio is common in 4D5307E6,
// since the first menu frame; the intro cutscene also has more than 2
// channels.
namespace {
#if REX_ARCH_AMD64
void ConvertPairs(const float* in_channel_0, const float* in_channel_1, uint8_t* output_buffer, uint32_t count) {
  auto out = reinterpret_cast<int16_t*>(output_buffer);
  const __m128 scale_mm = _mm_set1_ps(float((1 << 15) - 1));
  const __m128i shufmask = _mm_set_epi8(14, 15, 6, 7, 12, 13, 4, 5, 10, 11, 2, 3, 8, 9, 0, 1);
  for (uint32_t i = 0; i < count; i += 4) {
    // Load 8 samples, 4 for each channel.
    __m128 in_mm0 = _mm_loadu_ps(&in_channel_0[i]);
    __m128 in_mm1 = _mm_loadu_ps(&in_channel_1[i]);
    // Rescale.
    in_mm0 = _mm_mul_ps(in_mm0, scale_mm);
    in_mm1 = _mm_mul_ps(in_mm1, scale_mm);
    // Cast to int32.
    __m128i out_mm0 = _mm_cvtps_epi32(in_mm0);
    __m128i out_mm1 = _mm_cvtps_epi32(in_mm1);
    // Saturated cast and pack to int16.
    __m128i out_mm = _mm_packs_epi32(out_mm0, out_mm1);
    // Interleave channels and byte swap.
    out_mm = _mm_shuffle_epi8(out_mm, shufmask);
    // Store, as [out + i * 4] movdqu.
    _mm_storeu_si128(reinterpret_cast<__m128i*>(&out[i * 2]), out_mm);
  }
}
void ConvertOne(const float* in, uint8_t* output_buffer, uint32_t count) {
  auto out = reinterpret_cast<int16_t*>(output_buffer);
  const __m128 scale_mm = _mm_set1_ps(float((1 << 15) - 1));
  const __m128i shufmask = _mm_set_epi8(14, 15, 12, 13, 10, 11, 8, 9, 6, 7, 4, 5, 2, 3, 0, 1);
  for (uint32_t i = 0; i < count; i += 8) {
    // Load 8 samples, as [in + i * 4] and [in + i * 4 + 16] movups.
    __m128 in_mm0 = _mm_loadu_ps(&in[i]);
    __m128 in_mm1 = _mm_loadu_ps(&in[i + 4]);
    // Rescale.
    in_mm0 = _mm_mul_ps(in_mm0, scale_mm);
    in_mm1 = _mm_mul_ps(in_mm1, scale_mm);
    // Cast to int32.
    __m128i out_mm0 = _mm_cvtps_epi32(in_mm0);
    __m128i out_mm1 = _mm_cvtps_epi32(in_mm1);
    // Saturated cast and pack to int16.
    __m128i out_mm = _mm_packs_epi32(out_mm0, out_mm1);
    // Byte swap.
    out_mm = _mm_shuffle_epi8(out_mm, shufmask);
    // Store, as [out + i * 2] movdqu.
    _mm_storeu_si128(reinterpret_cast<__m128i*>(&out[i]), out_mm);
  }
}
#elif defined(__aarch64__)
[[gnu::noinline]] void ConvertPairs(const float* in_channel_0, const float* in_channel_1, uint8_t* output_buffer, uint32_t count) {
  xma::FramePcmPairs(in_channel_0, in_channel_1, output_buffer, count);
}
[[gnu::noinline]] void ConvertOne(const float* in, uint8_t* output_buffer, uint32_t count) {
  xma::FramePcm(in, output_buffer, count);
}
#else
// Raw samples sometimes aren't within [-1, 1]. Converted and output in big endian.
void ConvertPairs(const float* in_channel_0, const float* in_channel_1, uint8_t* output_buffer, uint32_t count) {
  auto out = reinterpret_cast<int16_t*>(output_buffer);
  for (uint32_t i = 0; i < count; i++) {
    out[2 * i] = rex::byte_swap(xma::FrameSampleRule(in_channel_0[i]));
    out[2 * i + 1] = rex::byte_swap(xma::FrameSampleRule(in_channel_1[i]));
  }
}
void ConvertOne(const float* in, uint8_t* output_buffer, uint32_t count) {
  auto out = reinterpret_cast<int16_t*>(output_buffer);
  for (uint32_t i = 0; i < count; i++) out[i] = rex::byte_swap(xma::FrameSampleRule(in[i]));
}
#endif
}  // namespace

}  // namespace rex::audio
