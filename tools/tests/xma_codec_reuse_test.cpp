// Ports 1216-1218 (fh1-nx, 2026-12-26): FFmpeg's xmaframes decoder as XmaContext uses it (tools/tests/xma_codec_reuse_test.py
// builds the few FFmpeg sources it needs and runs this).
//  - a decoder flushed after any frames, good and damaged, holds byte for byte what a freshly opened one holds (but the
//    addresses in it), and decodes the next sound to the same samples, with the same frames refused;
//  - the frame decoder called itself, with the caller's memory, gives what avcodec_send_packet / avcodec_receive_frame give,
//    frame by frame, and leaves the decoder in the same state;
//  - a frame whose memory does not fit the decoder is not written to;
//  - the pool: the context's own codec first, a parked one of the format, another format parked, the limit, 0 = off.
// The frames are random bits behind a true length: most are refused, some thousands decode, which is what is wanted here.
#include <rex/audio/xma/codec_pool.h>

#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

extern "C" {
#include "libavutil/log.h"
}

using Bytes = std::vector<uint8_t>;
namespace {
int failures = 0;
void Check(bool ok, const char* what, long a = 0, long b = 0) {
  if (!ok && ++failures <= 20) std::printf("FAIL: %s (%ld %ld)\n", what, a, b);
}

AVCodec* g_kind;
AVCodecContext* Open(int rate, int channels) {
  AVCodecContext* c = avcodec_alloc_context3(g_kind);
  c->sample_rate = rate;
  c->channels = channels;
  c->flags2 |= AV_CODEC_FLAG2_SKIP_MANUAL;
  if (avcodec_open2(c, g_kind, nullptr) < 0) avcodec_free_context(&c);
  return c;
}

// A packet as XmaContext::PreparePacket makes it: the padding byte, a frame of 'bits' bits (15 bits of length first).
Bytes Packet(std::mt19937& rng, uint32_t bits) {
  const uint32_t size = 1 + (bits + 7) / 8;
  Bytes p(size + AV_INPUT_BUFFER_PADDING_SIZE, 0);
  for (uint32_t i = 1; i < size; ++i) p[i] = uint8_t(rng());
  if (rng() & 1)  // half of them with a quiet middle: more of the bit patterns that decode
    for (uint32_t i = 6 + rng() % 8; i < size; ++i) p[i] = (rng() & 3) ? 0 : p[i];
  p[1] = uint8_t(bits >> 7);
  p[2] = uint8_t(bits << 1 | (p[2] & 1));
  p[0] = uint8_t(((size * 8 - 8 - bits) & 7) << 2);
  return p;
}

struct Result {
  bool got = false;
  float samples[2][512] = {};
};
bool Same(const Result& a, const Result& b, int channels) {
  return a.got == b.got && (!a.got || std::memcmp(a.samples, b.samples, size_t(channels) * sizeof(a.samples[0])) == 0);
}
AVPacket Of(const Bytes& b) {
  AVPacket p{};
  p.data = const_cast<uint8_t*>(b.data());
  p.size = int(b.size() - AV_INPUT_BUFFER_PADDING_SIZE);
  return p;
}
// XmaContext::DecodeSamples' direct way.
Result Direct(AVCodecContext* c, const Bytes& b) {
  Result r;
  AVPacket p = Of(b);
  AVFrame f{};
  f.data[0] = reinterpret_cast<uint8_t*>(r.samples[0]);
  f.data[1] = c->channels == 2 ? reinterpret_cast<uint8_t*>(r.samples[1]) : nullptr;
  f.extended_data = f.data;
  f.format = AV_SAMPLE_FMT_FLTP;
  f.channels = c->channels;
  f.nb_samples = 512;
  int got = 0;
  const int ret = c->codec->decode(c, &f, &got, &p);
  r.got = ret >= 0 && got;
  Check(!f.buf[0], "no buffer of FFmpeg's for a frame with memory of its own");
  return r;
}
// The way through FFmpeg's queue, the packet by reference to a small buffer as XmaContext::Setup makes it.
Result Queued(AVCodecContext* c, AVFrame* f, const Bytes& b, AVBufferRef* buf) {
  Result r;
  AVPacket p = Of(b);
  p.buf = buf;
  if (avcodec_send_packet(c, &p) >= 0 && avcodec_receive_frame(c, f) >= 0) {
    r.got = true;
    for (int i = 0; i < c->channels; ++i) std::memcpy(r.samples[i], f->extended_data[i], sizeof(r.samples[i]));
  }
  av_frame_unref(f);
  return r;
}
std::vector<uint64_t> State(const AVCodecContext* c) {
  std::vector<uint64_t> w(size_t(g_kind->priv_data_size) / 8);
  std::memcpy(w.data(), c->priv_data, w.size() * 8);
  return w;
}
double Now() {
  return std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
}  // namespace

int main() {
  av_log_set_level(AV_LOG_QUIET);
  g_kind = avcodec_find_decoder(AV_CODEC_ID_XMAFRAMES);
  if (!g_kind || !g_kind->flush) {
    std::printf("FAIL: no xmaframes decoder, or one without a flush\n");
    return 1;
  }
  std::mt19937 rng(20261226);
  long tried = 0, decoded = 0, compared = 0;
  double open_us = 0, flush_us = 0;
  int opens = 0;
  AVBufferRef* buf = av_buffer_alloc(AV_INPUT_BUFFER_PADDING_SIZE);
  for (const int channels : {1, 2})
    for (const int rate : {24000, 32000, 44100, 48000}) {
      // Frames that decode on a fresh decoder, and some that do not.
      std::vector<Bytes> good, bad;
      AVCodecContext* probe = Open(rate, channels);
      for (int i = 0; i < 60000 && good.size() < 300; ++i) {
        Bytes p = Packet(rng, 24 + rng() % (i % 7 ? 900 : 9000));
        avcodec_flush_buffers(probe);
        ++tried;
        if (Direct(probe, p).got) {
          good.push_back(std::move(p));
        } else if (bad.size() < 60) {
          bad.push_back(std::move(p));
        }
      }
      avcodec_free_context(&probe);
      Check(good.size() >= 100, "enough frames that decode", long(good.size()), rate);
      if (good.empty() || bad.empty()) continue;
      const auto any = [&]() -> const Bytes& {
        return rng() % 8 ? good[rng() % good.size()] : bad[rng() % bad.size()];
      };
      // The addresses in a decoder: where two fresh ones differ.
      AVCodecContext *fresh = Open(rate, channels), *other = Open(rate, channels);
      const std::vector<uint64_t> start = State(fresh), start2 = State(other);
      long addresses = 0;
      for (size_t i = 0; i < start.size(); ++i) addresses += start[i] != start2[i];
      Check(addresses < 64, "two fresh decoders differ in their addresses alone", addresses);
      const auto equal_but_addresses = [&](const AVCodecContext* c, const char* what) {
        const std::vector<uint64_t> now = State(c);
        for (size_t i = 0; i < now.size(); ++i)
          if (start[i] == start2[i] && now[i] != start[i]) {
            Check(false, what, long(i * 8), rate);
            return;
          }
      };
      AVFrame* frame = av_frame_alloc();
      AVCodecContext* used = Open(rate, channels);
      for (int sound = 0; sound < 60; ++sound) {
        for (int i = 0, n = 1 + int(rng() % 12); i < n; ++i) (void)Direct(used, any());
        if (sound & 1) (void)Queued(used, frame, any(), buf);  // (flushed out of FFmpeg's queue too)
        double t = Now();
        avcodec_flush_buffers(used);
        flush_us += Now() - t;
        equal_but_addresses(used, "a flushed decoder's state is a fresh one's");
        t = Now();
        AVCodecContext *a = Open(rate, channels), *q = Open(rate, channels);
        open_us += (Now() - t) / 2;
        ++opens;
        for (int i = 0; i < 12; ++i) {
          const Bytes& p = any();
          const Result want = Direct(a, p), got = Direct(used, p), queued = Queued(q, frame, p, buf);
          Check(Same(want, got, channels), "a flushed decoder decodes as a fresh one", sound, i);
          Check(Same(want, queued, channels), "the frame decoder itself gives what the queue gives", sound, i);
          decoded += want.got;
          ++compared;
        }
        // After the same frames both ways leave the same state (the bits' last buffer apart: an address).
        const std::vector<uint64_t> sa = State(a), sq = State(q), su = State(used);
        long direct_differs = 0, flushed_differs = 0;
        for (size_t i = 0; i < sa.size(); ++i) {
          const bool address = start[i] != start2[i];
          const auto near_address = [&](uint64_t x, uint64_t y) { return (x >> 32) == (y >> 32) && x != y && (x >> 32) != 0; };
          direct_differs += !address && sa[i] != sq[i] && !near_address(sa[i], sq[i]);
          flushed_differs += !address && sa[i] != su[i] && !near_address(sa[i], su[i]);
        }
        Check(direct_differs == 0, "the same state after the queue", direct_differs, sound);
        Check(flushed_differs == 0, "the same state after the same sound", flushed_differs, sound);
        avcodec_free_context(&a);
        avcodec_free_context(&q);
      }
      // Memory that does not fit is left alone: the decoder takes a buffer of its own.
      for (int wrong = 0; wrong < 4; ++wrong) {
        avcodec_flush_buffers(used);
        float mine[2][512];
        std::memset(mine, 0x5A, sizeof(mine));
        AVFrame f{};
        f.data[0] = reinterpret_cast<uint8_t*>(mine[0]);
        f.data[1] = reinterpret_cast<uint8_t*>(mine[1]);
        f.extended_data = f.data;
        f.format = wrong == 0 ? AV_SAMPLE_FMT_S16 : AV_SAMPLE_FMT_FLTP;
        f.channels = wrong == 1 ? 3 - channels : channels;
        f.nb_samples = wrong == 2 ? 256 : 512;
        if (wrong == 3) f.data[channels - 1] = nullptr;
        if (wrong == 3 && channels == 1) f.extended_data = nullptr;
        int got = 0;
        AVPacket p = Of(good[0]);
        p.buf = buf;
        g_kind->decode(used, &f, &got, &p);
        bool untouched = true;
        for (const uint8_t* b = reinterpret_cast<const uint8_t*>(mine); b < reinterpret_cast<const uint8_t*>(mine + 2); ++b)
          untouched &= *b == 0x5A;
        Check(untouched, "memory that does not fit is not written", wrong, channels);
        if (f.buf[0]) av_frame_unref(&f);
      }
      av_frame_free(&frame);
      avcodec_free_context(&used);
      avcodec_free_context(&fresh);
      avcodec_free_context(&other);
    }

  // The pool.
  {
    rex::audio::XmaCodecPool pool;
    AVCodecContext *a = Open(48000, 2), *const a0 = a;
    Check(!pool.Reuse(a, g_kind, 48000, 2) && !a, "no limit set: nothing is reused, the codec goes");
    pool.SetLimit(2);
    a = Open(48000, 2);
    AVCodecContext* const a1 = a;
    Check(pool.Reuse(a, g_kind, 48000, 2) && a == a1, "a context's own codec of the format stays");
    Check(!pool.Reuse(a, g_kind, 44100, 2) && !a && pool.Parked() == 1, "another format: parked, none there");
    a = Open(44100, 2);
    AVCodecContext* const a2 = a;
    Check(pool.Reuse(a, g_kind, 48000, 2) && a == a1 && pool.Parked() == 1, "the parked one comes back, this one goes in");
    AVCodecContext* none = nullptr;
    Check(!pool.Reuse(none, g_kind, 44100, 1) && !none, "another channel count is another format");
    Check(pool.Reuse(none, g_kind, 44100, 2) && none == a2 && pool.Parked() == 0, "a context without a codec takes one");
    AVCodecContext* unopened = avcodec_alloc_context3(g_kind);
    unopened->sample_rate = 48000;
    unopened->channels = 2;
    Check(!pool.Reuse(unopened, g_kind, 48000, 2) && !unopened && pool.Parked() == 0, "one never opened is freed");
    for (int i = 0; i < 5; ++i) {
      AVCodecContext* c = Open(24000, 1);
      pool.Park(c);
      Check(!c && pool.Parked() <= 2, "never more than the limit", i, long(pool.Parked()));
    }
    pool.SetLimit(1);
    Check(pool.Parked() == 1, "a smaller limit frees the oldest");
    pool.Park(a);
    pool.Park(none);
    Check(pool.Parked() == 1, "one place");
    (void)a0;
  }
  av_buffer_unref(&buf);
  Check(decoded > 3000, "thousands of decoded frames compared", decoded);
  std::printf("xma_codec_reuse_test: %s (%ld frames tried, %ld compared, %ld of them decoded; here an open takes %.0f us, a flush "
              "%.1f us; state %d bytes)\n",
              failures ? "FAIL" : "PASS", tried, compared, decoded, open_us / opens, flush_us / opens, g_kind->priv_data_size);
  return failures != 0;
}
