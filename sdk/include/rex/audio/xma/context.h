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

#pragma once

#include <array>
#include <atomic>
#include <bit>
#include <chrono>
#include <cstdint>
#include <mutex>
#include <vector>

#include <rex/audio/xma/packet_walk.h>  // port 1475: kPacketInfo
#include <rex/kernel.h>
#include <rex/memory.h>
#include <rex/thread.h>

// XMA audio format:
// From research, XMA appears to be based on WMA Pro with
// a few (very slight) modifications.
// XMA2 is fully backwards-compatible with XMA1.

// Helpful resources:
// https://github.com/koolkdev/libertyv/blob/master/libav_wrapper/xma2dec.c
// https://hcs64.com/mboard/forum.php?showthread=14818
// https://github.com/hrydgard/minidx9/blob/master/Include/xma2defs.h

// Forward declarations
struct AVCodec;
struct AVCodecParserContext;
struct AVCodecContext;
struct AVFrame;
struct AVPacket;

namespace rex::audio {

// This is stored in guest space in big-endian order.
// We load and swap the whole thing to splat here so that we can
// use bitfields.
// This could be important:
// https://www.fmod.org/questions/question/forum-15859
// Appears to be dumped in order (for the most part)

struct XMA_CONTEXT_DATA {
  // DWORD 0
  uint32_t input_buffer_0_packet_count : 12;  // XMASetInputBuffer0, number of
                                              // 2KB packets. Max 4095 packets.
                                              // These packets form a block.
  uint32_t loop_count : 8;                    // +12bit, XMASetLoopData NumLoops
  uint32_t input_buffer_0_valid : 1;          // +20bit, XMAIsInputBuffer0Valid
  uint32_t input_buffer_1_valid : 1;          // +21bit, XMAIsInputBuffer1Valid
  uint32_t output_buffer_block_count : 5;     // +22bit SizeWrite 256byte blocks
  uint32_t output_buffer_write_offset : 5;    // +27bit
                                              // XMAGetOutputBufferWriteOffset
                                              // AKA OffsetWrite

  // DWORD 1
  uint32_t input_buffer_1_packet_count : 12;  // XMASetInputBuffer1, number of
                                              // 2KB packets. Max 4095 packets.
                                              // These packets form a block.
  uint32_t loop_subframe_end : 2;             // +12bit, XMAPlaybackSetLoop
                                              // dwLoopSubframeEnd: last loop frame
                                              // plays subframes 0..end
  uint32_t unk_dword_1_a : 3;                 // +14bit
  uint32_t loop_subframe_skip : 3;            // +17bit, XMAPlaybackSetLoop
                                              // dwLoopSubframeSkip: subframes to
                                              // discard at loop start; 4 = whole
                                              // warm-up frame (frame-aligned loops)
  uint32_t subframe_decode_count : 4;         // +20bit
  uint32_t output_buffer_padding : 3;         // +24bit, extra output buffer blocks
                                              // reserved per decoded frame
  uint32_t sample_rate : 2;                   // +27bit enum of sample rates
  uint32_t is_stereo : 1;                     // +29bit
  uint32_t unk_dword_1_c : 1;                 // +30bit
  uint32_t output_buffer_valid : 1;           // +31bit, XMAIsOutputBufferValid

  // DWORD 2
  uint32_t input_buffer_read_offset : 26;  // XMAGetInputBufferReadOffset
  uint32_t error_status : 5;               // ErrorStatus
  uint32_t error_set : 1;                  // ErrorSet

  // DWORD 3
  uint32_t loop_start : 26;          // XMASetLoopData LoopStartOffset
                                     // frame offset in bits
  uint32_t parser_error_status : 5;  // ParserErrorStatus
  uint32_t parser_error_set : 1;     // ParserErrorSet

  // DWORD 4
  uint32_t loop_end : 26;        // XMASetLoopData LoopEndOffset
                                 // frame offset in bits
  uint32_t packet_metadata : 5;  // XMAGetPacketMetadata
  uint32_t current_buffer : 1;   // ?

  // DWORD 5
  uint32_t input_buffer_0_ptr;  // physical address
  // DWORD 6
  uint32_t input_buffer_1_ptr;  // physical address
  // DWORD 7
  uint32_t output_buffer_ptr;  // physical address
  // DWORD 8
  uint32_t work_buffer_ptr;  // PtrOverlapAdd(?)

  // DWORD 9
  // +0bit, XMAGetOutputBufferReadOffset AKA WriteBufferOffsetRead
  uint32_t output_buffer_read_offset : 5;
  uint32_t : 25;
  uint32_t stop_when_done : 1;       // +30bit
  uint32_t interrupt_when_done : 1;  // +31bit

  // DWORD 10-15
  uint32_t unk_dwords_10_15[6];  // reserved?

  // The PPC thread polls the context while the XMA worker writes PCM.
  // On ARM64, a plain load of the index does not acquire the samples it
  // announces. Keep 32-bit words in BE and publish with release/acquire.
  static uint32_t LoadWord(const void* ptr, size_t index) {
    auto* words = const_cast<uint32_t*>(static_cast<const uint32_t*>(ptr));
    return rex::byte_swap(std::atomic_ref<uint32_t>(words[index]).load(std::memory_order_acquire));
  }

  explicit XMA_CONTEXT_DATA(const void* ptr) {
    auto* words = reinterpret_cast<uint32_t*>(this);
    for (size_t i = 0; i < sizeof(XMA_CONTEXT_DATA) / 4; ++i) {
      words[i] = LoadWord(ptr, i);
    }
  }

  void Store(void* ptr) {
    static_assert(std::atomic_ref<uint32_t>::is_always_lock_free);
    static_assert(std::atomic_ref<uint32_t>::required_alignment <= alignof(uint32_t));
    auto* dest = static_cast<uint32_t*>(ptr);
    const auto* words = reinterpret_cast<const uint32_t*>(this);
    // Publish addresses and offsets before the valid bits and the write index.
    // This is not an atomic snapshot of the 64 bytes: changing the configuration
    // still requires disabling/locking the context.
    for (size_t i = 2; i < sizeof(XMA_CONTEXT_DATA) / 4; ++i) {
      std::atomic_ref<uint32_t>(dest[i]).store(rex::byte_swap(words[i]), std::memory_order_relaxed);
    }
    std::atomic_ref<uint32_t>(dest[1]).store(rex::byte_swap(words[1]), std::memory_order_release);
    std::atomic_ref<uint32_t>(dest[0]).store(rex::byte_swap(words[0]), std::memory_order_release);
  }

  bool IsInputBufferValid(uint8_t buffer_index) const {
    return buffer_index == 0 ? input_buffer_0_valid : input_buffer_1_valid;
  }

  bool IsCurrentInputBufferValid() const { return IsInputBufferValid(current_buffer); }

  bool IsAnyInputBufferValid() const { return input_buffer_0_valid || input_buffer_1_valid; }

  uint32_t GetInputBufferAddress(uint8_t buffer_index) const {
    return buffer_index == 0 ? input_buffer_0_ptr : input_buffer_1_ptr;
  }

  uint32_t GetCurrentInputBufferAddress() const { return GetInputBufferAddress(current_buffer); }

  uint32_t GetInputBufferPacketCount(uint8_t buffer_index) const {
    return buffer_index == 0 ? input_buffer_0_packet_count : input_buffer_1_packet_count;
  }

  uint32_t GetCurrentInputBufferPacketCount() const {
    return GetInputBufferPacketCount(current_buffer);
  }

  bool IsConsumeOnlyContext() const {
    return (input_buffer_0_packet_count | input_buffer_1_packet_count) == 0;
  }
};
static_assert_size(XMA_CONTEXT_DATA, 64);

// Port 463 (2026-12-01, from rr6-nx; XMASetLoopData, kernel/xboxkrnl/xboxkrnl_audio_xma.cpp): a context's loop fields in
// guest memory (big-endian words) set to these values, each word with one atomic update, so what the decoder writes to
// the same words at that moment (buffer valid flags, read offsets) is kept. Only the loop fields' bits change. From
// Ridge Racer 6 Recomp's src/xma_loop_fix.cpp, by Sirhalo23 (BSD 3-Clause, THIRD_PARTY_NOTICES.md).
inline void SetContextLoopFields(void* context_be, uint32_t loop_start, uint32_t loop_end, uint32_t loop_count,
                                 uint32_t subframe_end, uint32_t subframe_skip) {
  constexpr int kWords = sizeof(XMA_CONTEXT_DATA) / 4;
  auto bits = [](auto fill) {
    uint8_t zero[sizeof(XMA_CONTEXT_DATA)] = {};
    XMA_CONTEXT_DATA data(zero);
    fill(data);
    return std::bit_cast<std::array<uint32_t, kWords>>(data);
  };
  static const auto mask = bits([](XMA_CONTEXT_DATA& d) {
    d.loop_count = 0xFF;
    d.loop_subframe_end = 0x3;
    d.loop_subframe_skip = 0x7;
    d.loop_start = 0x3FFFFFF;
    d.loop_end = 0x3FFFFFF;
  });
  const auto wanted = bits([&](XMA_CONTEXT_DATA& d) {
    d.loop_start = loop_start;  // the bitfields keep their low bits (26, 26, 8, 2, 3)
    d.loop_end = loop_end;
    d.loop_count = loop_count;
    d.loop_subframe_end = subframe_end;
    d.loop_subframe_skip = subframe_skip;
  });
  auto* words = static_cast<uint32_t*>(context_be);
  for (int i = 0; i < kWords; ++i) {
    if (!mask[i])
      continue;
    std::atomic_ref<uint32_t> word(words[i]);
    uint32_t old_be = word.load(std::memory_order_relaxed);
    uint32_t new_be;
    do {
      new_be = rex::byte_swap((rex::byte_swap(old_be) & ~mask[i]) | (wanted[i] & mask[i]));
    } while (!word.compare_exchange_weak(old_be, new_be, std::memory_order_acq_rel));
  }
}

// Port 775 (2026-12-14, from edge_of_time_nx 1.0.0, github.com/boraeskicioglu/edge_of_time_nx; its native/deko3d/xma_fields.h
// is BSD 3-Clause): the bits 'mask' of a context's word set to value's with one atomic update, so what another thread
// changes in the same word at that moment is kept. The game's calls and the decoder share a context's words: the decoder's
// write offset and buffer valid flags, the game's read offset. xma_context_word_updates (xma_context.cpp).
inline void UpdateContextWord(void* context_be, size_t index, uint32_t mask, uint32_t value) {
  if (!mask || index >= sizeof(XMA_CONTEXT_DATA) / 4)
    return;
  std::atomic_ref<uint32_t> word(static_cast<uint32_t*>(context_be)[index]);
  uint32_t old_be = word.load(std::memory_order_relaxed);
  uint32_t new_be;
  do {
    new_be = rex::byte_swap((rex::byte_swap(old_be) & ~mask) | (value & mask));
  } while (!word.compare_exchange_weak(old_be, new_be, std::memory_order_release, std::memory_order_relaxed));
}

// What a decode step changed, published: only the fields that differ from what it started with, each word at once, the
// samples' write offset (word 0) last. A field the decoder did not change is the game's: its own change made during the
// step stays. The output read offset is never written (the game's alone; port 57).
inline void PublishDecodeProgress(void* context_be, const XMA_CONTEXT_DATA& before, const XMA_CONTEXT_DATA& after) {
  uint32_t mask = 0;
  if (before.input_buffer_read_offset != after.input_buffer_read_offset)
    mask |= 0x03FFFFFFu;
  if (before.error_status != after.error_status)
    mask |= 0x1Fu << 26;
  UpdateContextWord(context_be, 2, mask, after.input_buffer_read_offset | (uint32_t(after.error_status) << 26));
  if (before.current_buffer != after.current_buffer)
    UpdateContextWord(context_be, 4, 1u << 31, uint32_t(after.current_buffer) << 31);
  if (before.output_buffer_valid && !after.output_buffer_valid)
    UpdateContextWord(context_be, 1, 1u << 31, 0);
  mask = 0;
  if (before.input_buffer_0_valid && !after.input_buffer_0_valid)
    mask |= 1u << 20;
  if (before.input_buffer_1_valid && !after.input_buffer_1_valid)
    mask |= 1u << 21;
  if (before.loop_count != after.loop_count)
    mask |= 0xFFu << 12;
  if (before.output_buffer_write_offset != after.output_buffer_write_offset)
    mask |= 0x1Fu << 27;
  UpdateContextWord(context_be, 0, mask,
                    (uint32_t(after.loop_count) << 12) | (uint32_t(after.output_buffer_write_offset) << 27));
}

// xma_context_word_updates (xma_context.cpp), read once.
bool ContextWordUpdates();

#pragma pack(push, 1)
// XMA2WAVEFORMATEX
struct Xma2ExtraData {
  uint8_t raw[34];
};
static_assert_size(Xma2ExtraData, 34);
#pragma pack(pop)

static constexpr int kIdToSampleRate[4] = {24000, 32000, 44100, 48000};

// blur-nx (2026-11-11, CPU batch 2): word w of the bitmap of enabled contexts (bit n: context 32w + n was last set
// enabled). Only XmaContext::set_is_enabled, Work and XmaEnabledBits (port 1683: a kick's contexts, after their Enable) write it.
uint32_t XmaEnabledWord(uint32_t word);
void XmaEnabledBits(uint32_t word, uint32_t contexts);

// blur-nx 1.0.2 (2026-11-26, GitHub issue #9; for every port with the frame cache): the XMA frame cache under memory
// pressure. LimitXmaFrameCache caps it at 'percent' of banjo_xma_frame_cache_mb (100: the cvar alone) and evicts its
// least answered nodes down to that at once; it returns the bytes freed. The memory governor (renut's
// sasrt_memory_governor) calls it at its marks. Port 2028: renut_xma_cache_floor_mb is left in any case.
size_t LimitXmaFrameCache(uint32_t percent);
size_t XmaFrameCacheBytes();

class XmaContext {
 public:
  static const uint32_t kBytesPerPacket = 2048;
  static const uint32_t kBitsPerPacket = kBytesPerPacket * 8;
  static const uint32_t kBitsPerPacketHeader = 32;
  static const uint32_t kBitsPerFrameHeader = 15;
  static const uint32_t kBytesPerPacketHeader = 4;
  static const uint32_t kBytesPerPacketData = kBytesPerPacket - kBytesPerPacketHeader;

  static const uint32_t kBytesPerSample = 2;
  static const uint32_t kSamplesPerFrame = 512;
  static const uint32_t kSamplesPerSubframe = 128;
  static const uint32_t kBytesPerFrameChannel = kSamplesPerFrame * kBytesPerSample;
  static const uint32_t kBytesPerSubframeChannel = kSamplesPerSubframe * kBytesPerSample;

  static const uint32_t kOutputBytesPerBlock = 256;
  static const uint32_t kOutputMaxSizeBytes = 31 * kOutputBytesPerBlock;
  static const uint32_t kMaxFrameSizeinBits = 0x4000 - kBitsPerPacketHeader;

  explicit XmaContext();
  ~XmaContext();

  int Setup(uint32_t id, memory::Memory* memory, uint32_t guest_ptr);
  bool Work();

  void Enable();
  bool Block(bool poll);
  void Clear();
  void Disable();
  void Release();

  memory::Memory* memory() const { return memory_; }

  uint32_t id() { return id_; }
  uint32_t guest_ptr() { return guest_ptr_; }
  bool is_allocated() { return is_allocated_.load(std::memory_order_acquire); }
  bool is_enabled() { return is_enabled_.load(std::memory_order_acquire); }

  void set_is_allocated(bool is_allocated) {
    is_allocated_.store(is_allocated, std::memory_order_release);
  }
  // blur-nx (2026-11-11, CPU batch 2): also kept in a bitmap of the enabled contexts (EnabledWord), so the XMA
  // worker's full sweep visits those only instead of loading 320 contexts' flags (xma_context.cpp).
  void set_is_enabled(bool is_enabled);
  // blur-nx (2026-11-12, CPU batch 4): the bitmap halves of set_is_enabled (Work takes the flag with an exchange).
  void SetEnabledBit();
  void ClearEnabledBit();

  // (Port 1683: the event that was set after each Work is gone, with its setter: nothing in the base waited for it.)

 private:
  static void SwapInputBuffer(XMA_CONTEXT_DATA* data);
  static int GetSampleRate(int id);
  static int16_t GetPacketNumber(size_t size, size_t bit_offset);
  static uint32_t GetCurrentInputBufferSize(XMA_CONTEXT_DATA* data);

  uint32_t GetAmountOfBitsToRead(uint32_t remaining_stream_bits, uint32_t frame_size);
  const uint8_t* GetNextPacket(XMA_CONTEXT_DATA* data, uint32_t next_packet_index,
                               uint32_t current_input_packet_count);
  uint32_t GetNextPacketReadOffset(uint8_t* buffer, uint32_t next_packet_index,
                                   uint32_t current_input_packet_count);
  uint8_t* GetCurrentInputBuffer(XMA_CONTEXT_DATA* data);
  void AdvanceInputPacket(XMA_CONTEXT_DATA* data, uint32_t next_packet_index);

  void Decode(XMA_CONTEXT_DATA* data);
  uint32_t Consume(memory::RingBuffer* output_rb, const XMA_CONTEXT_DATA* data);
  void UpdateLoopStatus(XMA_CONTEXT_DATA* data);
  void ClearLocked(XMA_CONTEXT_DATA* data);
  void ResetDecoderState();

  memory::RingBuffer PrepareOutputRingBuffer(XMA_CONTEXT_DATA* data);
  int PrepareDecoder(int sample_rate, bool is_two_channel);
  void PreparePacket(uint32_t frame_size, uint32_t frame_padding);
  // pgr3-nx (2026-12-02): the frame by reference: one found written by something else is replaced (DecodePacket).
  bool DecodePacket(AVCodecContext* av_context, const AVPacket* av_packet, AVFrame*& av_frame);
  // Port 1218 (fh1-nx): the packet in av_packet_ decoded into 'out' (xma_context.cpp).
  bool DecodeSamples(AVCodecContext* av_context, AVFrame*& av_frame, bool stereo, uint8_t* out);

  void StoreContextMerged(const XMA_CONTEXT_DATA& data, const XMA_CONTEXT_DATA& initial_data,
                          uint8_t* context_ptr);

  static void ConvertFrame(const uint8_t** samples, bool is_two_channel, uint8_t* output_buffer);

  memory::Memory* memory_ = nullptr;

  uint32_t id_ = 0;
  uint32_t guest_ptr_ = 0;
  std::mutex lock_;
  // Fork addition: silence watchdog, measurement only (see NoteProduction in xma_context.cpp).
  void NoteProduction(bool produced, uint8_t reason, const XMA_CONTEXT_DATA& data);
  std::chrono::steady_clock::time_point silence_from_{};
  bool in_silence_ = false;
  uint32_t passed_silence_ = 0;
  uint8_t silence_reason_ = 0;
  std::atomic<bool> is_allocated_ = false;
  std::atomic<bool> is_enabled_ = false;

  // ffmpeg structures
  AVPacket* av_packet_ = nullptr;
  AVCodec* av_codec_ = nullptr;
  AVCodecContext* av_context_ = nullptr;
  AVFrame* av_frame_ = nullptr;

  // First byte contains bit offset information
  // pgr3-nx (2026-12-02, the XMA worker's crash): the largest packet PreparePacket makes is the padding byte and 4097
  // data bytes (a 32,767-bit frame from bit 7 of its first byte; the array had 4096, so such a frame wrote one byte past
  // it), then FFmpeg's AV_INPUT_BUFFER_PADDING_SIZE bytes, which its bit reader may read and ProcessFrame zeroes.
  static constexpr size_t kXmaPacketMaxBytes = 1 + 4097;
  static constexpr size_t kXmaPacketPadding = 64;  // AV_INPUT_BUFFER_PADDING_SIZE (static_assert in xma_context.cpp)
  std::array<uint8_t, kXmaPacketMaxBytes + kXmaPacketPadding> xma_frame_;
  // Conversion buffer for up to 2-channel frame
  std::array<uint8_t, kBytesPerFrameChannel * 2> raw_frame_;

  // Output buffer tracking
  int32_t remaining_subframe_blocks_in_output_buffer_ = 0;
  uint8_t current_frame_remaining_subframes_ = 0;
  bool output_zeroed_ = false;  // port 1029: since the last reset (xma_zero_output_on_reuse)

  // Loop subframe precision state
  uint8_t loop_frame_output_limit_ = 0;
  bool loop_start_skip_pending_ = false;

  // katamari-nx (2026-10-31): a loop count with no loop end loops the whole buffer (xma_context.cpp).
  bool LoopWholeBuffer(XMA_CONTEXT_DATA* data, uint32_t next_packet_index, uint32_t current_input_packet_count);

  // katamari-nx (2026-10-31): audio_xma_loop_trace (xma_context.cpp), diagnostic only.
  uint32_t trace_lines_ = 0;
  uint32_t trace_last_offset_ = UINT32_MAX;
  uint32_t trace_same_offset_ = 0;
  // katamari-nx (2026-11-01): what the last pass left in the guest's context (input valid bits, output valid), so
  // the next pass can tell what the game changed in between (trace only).
  uint8_t trace_stored_inputs_ = 0;
  bool trace_stored_output_ = false;
  bool trace_stored_known_ = false;
  bool TraceOn();
  void NoteStored(const uint8_t* context_ptr);
  void NoteStoredNow(const uint8_t* context_ptr);  // port 1475

  // banjo-nx (2026-10-27, #4 of the CPU-gap table: banjo_xma_frame_cache, xma_context.cpp, DecodeFrame). blur-nx
  // (2026-11-13, M-02 and M-09 of docs/cpu-moonshots-50-1113.md: cache v2, keyed by (format, previous packet,
  // packet)): the context's previous frame since its codec was opened (kFresh: none; kUnknown: after an error, until
  // the codec is opened again, nothing keyed), a copy of its packet with FFmpeg's zero padding (the key's compare and
  // the catch-up's packet) and its hash, and whether the codec is behind by it (the cache answered it: M-01's
  // one-frame catch-up decodes it before the next frame the cache cannot answer).
  enum class CachePrev : uint8_t { kUnknown, kFresh, kKnown };
  CachePrev cache_prev_ = CachePrev::kUnknown;
  bool cache_behind_ = false;
  uint32_t cache_prev_size_ = 0;
  uint64_t cache_prev_hash_ = 0;
  std::array<uint8_t, kXmaPacketMaxBytes + kXmaPacketPadding> cache_prev_packet_;  // (a packet and FFmpeg's padding)
  void CacheKeepPrev(const uint8_t* data, uint32_t size, uint64_t hash);
  // blur-nx (2026-11-13, M-05 lazy open, xma_context.cpp PrepareDecoder): the format of the codec (0: none yet, or a
  // new sound: ResetDecoderState), whether it still has to be opened fresh for it (OpenCodec, which counts the opens
  // for the 10 s report), and an open that failed in DecodeFrame (ProcessFrame's error_status 4).
  int codec_rate_ = 0;
  int codec_channels_ = 0;
  bool codec_stale_ = false;
  bool codec_open_failed_ = false;
  bool OpenCodec();
  bool DecodeFrame(int prepared, int sample_rate, bool stereo);
  // blur-nx (2026-11-13, M-01's proof: banjo_xma_frame_cache_chain_verify): a second codec decoding every frame of
  // the context (the full chain), whose samples every frame the first one decodes or the cache answers is compared
  // with.
  AVCodecContext* chain_context_ = nullptr;
  AVFrame* chain_frame_ = nullptr;
  std::array<uint8_t, kBytesPerFrameChannel * 2> chain_raw_;

  // culdcept-nx (2026-11-20, the user: the game's audio in Opus): a frame of a NAME.xmo (rex/filesystem/xmo.h: its
  // packet has a tag) gets its 512 samples from the sound's Opus stream instead of FFmpeg (xma_context.cpp). `packet` is
  // the frame's packet and `frame_offset` its first bit in it. -1: not such a frame (decode it as XMA); 1: raw_frame_
  // holds its samples (silence when they could not be had).
  struct XmoState;
  XmoState* xmo_ = nullptr;
  int DecodeXmoFrame(const uint8_t* packet, uint32_t frame_offset, bool stereo);
  // Port 1475 (host code round): what is not every frame's of DecodeXmoFrame, DecodeFrame and Decode (xma_context.cpp).
  bool TakeXmoSound(uint32_t id);
  void MakeXmoDecoder(int channels, uint32_t rate);
  int SilentXmoFrame(uint32_t id, uint32_t packet_index, uint32_t frame_offset, bool found, bool stereo);
  void PutXmoDecoder(uint64_t a, uint32_t unit);
  void ChangeXmoForm(uint32_t unit);  // port 1684
  void NextXmoPacket();
  void VerifyXmoPacket(const uint8_t* samples, int n);
  void SlowXmoFrame(uint64_t n0, uint64_t a, bool stereo);
  bool DecodeForChainVerify(int prepared, bool stereo);
  void NextInputPacket(XMA_CONTEXT_DATA* data, uint32_t next_packet_index, uint32_t packets);
  static uint32_t JoinedFrameSize(const uint8_t* packet, const uint8_t* next_packet, uint32_t relative_offset);
  int DecodeXmaFrame(XMA_CONTEXT_DATA* data, const uint8_t* packet, const uint8_t* second_half, uint32_t relative_offset, uint32_t frame_size);
  void TraceChanges(const XMA_CONTEXT_DATA& data);
  void TraceEnd(int what, const XMA_CONTEXT_DATA& data);
  void TraceInputEnd(const XMA_CONTEXT_DATA& data, uint32_t packets, uint32_t start);
  void StoreWholeContext(const XMA_CONTEXT_DATA& data, const XMA_CONTEXT_DATA& initial_data, uint8_t* context_ptr);
  void TraceFrame(const XMA_CONTEXT_DATA& data, const kPacketInfo& info, int packet_index, uint32_t packets,
                  bool loop_end);
};

}  // namespace rex::audio
