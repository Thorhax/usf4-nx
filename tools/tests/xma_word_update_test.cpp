// Port 775 (2026-12-14): rex::audio::UpdateContextWord and PublishDecodeProgress (sdk/include/rex/audio/xma/context.h),
// the game's and the decoder's updates of an XMA context's words in guest memory (big-endian).
//   1. each of the game's calls' word and mask changes that field alone, over random contexts (against the bitfields);
//   2. a decode step's publication gives what the whole-context way gave when nobody else writes, over random contexts
//      and changes;
//   3. with a "game" thread that sets its read offset, its read position and the buffers' valid flags while a "decoder"
//      thread publishes its write offset and clears a valid flag: no update of either is lost. The old way (all 64 bytes
//      read, changed and stored) is run the same way for comparison: it loses some.
//   clang++ -std=c++23 -O2 -static -march=x86-64-v2 -I sdk/include -I sdk/thirdparty/fmt/include -I sdk/thirdparty/spdlog/include \
//     -I sdk/thirdparty/simde tools/tests/xma_word_update_test.cpp -o t && ./t
// Or with the MSVC library: the second command of tools/tests/xma_loop_data_test.cpp.
#include <rex/audio/xma/context.h>

#include <atomic>
#include <cstdio>
#include <cstring>
#include <random>
#include <thread>

using rex::audio::PublishDecodeProgress;
using rex::audio::UpdateContextWord;
using rex::audio::XMA_CONTEXT_DATA;

int failures = 0;

template <typename Fill>
void Field(const char* name, std::mt19937& rng, int word, uint32_t mask, int shift, Fill fill) {
  for (int n = 0; n < 20000; ++n) {
    alignas(64) uint32_t a[16], b[16];
    for (int i = 0; i < 16; ++i)
      a[i] = b[i] = uint32_t(rng());
    const uint32_t value = uint32_t(rng());
    UpdateContextWord(a, word, mask, value << shift);
    XMA_CONTEXT_DATA c(b);
    fill(c, value);
    c.Store(b);
    if (std::memcmp(a, b, sizeof(a)) != 0) {
      std::printf("FAIL: %s\n", name);
      ++failures;
      return;
    }
  }
}

// xma_context.cpp's StoreContextMerged before port 775 (with xma_loop_count_guest_kept)
void OldMerge(void* ptr, const XMA_CONTEXT_DATA& before, const XMA_CONTEXT_DATA& after) {
  XMA_CONTEXT_DATA fresh(ptr);
  if (after.loop_count != before.loop_count)
    fresh.loop_count = after.loop_count;
  fresh.output_buffer_write_offset = after.output_buffer_write_offset;
  if (before.input_buffer_0_valid && !after.input_buffer_0_valid)
    fresh.input_buffer_0_valid = 0;
  if (before.input_buffer_1_valid && !after.input_buffer_1_valid)
    fresh.input_buffer_1_valid = 0;
  if (before.output_buffer_valid && !after.output_buffer_valid)
    fresh.output_buffer_valid = 0;
  fresh.input_buffer_read_offset = after.input_buffer_read_offset;
  fresh.error_status = after.error_status;
  fresh.current_buffer = after.current_buffer;
  fresh.Store(ptr);
}

// the number of updates lost, with the new way or the old one
int Race(bool now) {
  alignas(64) uint32_t ctx[16] = {};
  std::atomic<bool> go{false};
  int lost_game = 0, lost_decoder = 0;
  constexpr int kTurns = 400000;
  std::thread decoder([&] {
    while (!go.load()) {
    }
    for (int n = 1; n <= kTurns; ++n) {
      const XMA_CONTEXT_DATA before(ctx);
      XMA_CONTEXT_DATA after = before;
      after.output_buffer_write_offset = (before.output_buffer_write_offset + 1) & 31;
      after.input_buffer_0_valid = 0;
      if (now)
        PublishDecodeProgress(ctx, before, after);
      else
        OldMerge(ctx, before, after);
      if (XMA_CONTEXT_DATA(ctx).output_buffer_write_offset != after.output_buffer_write_offset)
        ++lost_decoder;  // nobody else writes it
    }
  });
  go.store(true);
  for (int n = 1; n <= kTurns; ++n) {
    const uint32_t read = uint32_t(n) & 31;
    if (now) {
      UpdateContextWord(ctx, 9, 0x1Fu, read);
      UpdateContextWord(ctx, 0, 1u << 21, 1u << 21);  // input buffer 1 valid: the decoder never clears it here
    } else {
      XMA_CONTEXT_DATA c(ctx);
      c.output_buffer_read_offset = read;
      c.Store(ctx);
      XMA_CONTEXT_DATA d(ctx);
      d.input_buffer_1_valid = 1;
      d.Store(ctx);
    }
    const XMA_CONTEXT_DATA seen(ctx);
    if (seen.output_buffer_read_offset != read || !seen.input_buffer_1_valid)
      ++lost_game;
  }
  decoder.join();
  std::printf("%s: %d of the game's and %d of the decoder's updates lost in %d turns each\n", now ? "word updates" : "before",
              lost_game, lost_decoder, kTurns);
  return lost_game + lost_decoder;
}

int main() {
  std::mt19937 rng(775);
  Field("input read offset", rng, 2, 0x03FFFFFFu, 0, [](XMA_CONTEXT_DATA& c, uint32_t v) { c.input_buffer_read_offset = v; });
  Field("input buffer 0 packets", rng, 0, 0xFFFu, 0, [](XMA_CONTEXT_DATA& c, uint32_t v) { c.input_buffer_0_packet_count = v; });
  Field("input buffer 1 packets", rng, 1, 0xFFFu, 0, [](XMA_CONTEXT_DATA& c, uint32_t v) { c.input_buffer_1_packet_count = v; });
  Field("input buffer 0", rng, 5, ~0u, 0, [](XMA_CONTEXT_DATA& c, uint32_t v) { c.input_buffer_0_ptr = v; });
  Field("input buffer 1", rng, 6, ~0u, 0, [](XMA_CONTEXT_DATA& c, uint32_t v) { c.input_buffer_1_ptr = v; });
  Field("input buffer 0 valid", rng, 0, 1u << 20, 20, [](XMA_CONTEXT_DATA& c, uint32_t v) { c.input_buffer_0_valid = v; });
  Field("input buffer 1 valid", rng, 0, 1u << 21, 21, [](XMA_CONTEXT_DATA& c, uint32_t v) { c.input_buffer_1_valid = v; });
  Field("output buffer valid", rng, 1, 1u << 31, 31, [](XMA_CONTEXT_DATA& c, uint32_t v) { c.output_buffer_valid = v; });
  Field("output read offset", rng, 9, 0x1Fu, 0, [](XMA_CONTEXT_DATA& c, uint32_t v) { c.output_buffer_read_offset = v; });

  for (int n = 0; n < 200000 && !failures; ++n) {
    alignas(64) uint32_t a[16], b[16];
    for (int i = 0; i < 16; ++i)
      a[i] = b[i] = uint32_t(rng());
    const XMA_CONTEXT_DATA before(a);
    XMA_CONTEXT_DATA after = before;
    const uint32_t which = uint32_t(rng());
    if (which & 1) after.input_buffer_read_offset = uint32_t(rng());
    if (which & 2) after.output_buffer_write_offset = uint32_t(rng());
    if (which & 4) after.input_buffer_0_valid = 0;
    if (which & 8) after.input_buffer_1_valid = 0;
    if (which & 16) after.output_buffer_valid = 0;
    if (which & 32) after.loop_count = uint32_t(rng());
    if (which & 64) after.error_status = uint32_t(rng());
    if (which & 128) after.current_buffer = uint32_t(rng());
    PublishDecodeProgress(a, before, after);
    OldMerge(b, before, after);
    if (std::memcmp(a, b, sizeof(a)) != 0) {
      std::printf("FAIL: a decode step's publication\n");
      ++failures;
    }
  }
  Race(false);  // for the record: not a failure, the old way's
  if (Race(true))
    ++failures;
  std::printf("xma_word_update_test: %s (%d failures)\n", failures ? "FAIL" : "PASS", failures);
  return failures != 0;
}
