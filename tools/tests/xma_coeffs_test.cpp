// Port 1685 (host code round 2, 2026-12-27): FFmpeg's XMA decoder with the coefficients read by the window (wmaprodec.c) against the same file with
// FFmpeg's own reader (RENUT_XMA_PLAIN), and its samples taken from its own memory (port 1687, xmaframes.h) against those it copies out: the same frames, the same samples, the same refusals and the same decoder afterwards.
// xma_coeffs_test.py builds and runs it.
//   xma_coeffs_test ROUNDS SEED [FILE.xma...]     random frames, whole and damaged; the frames of XMA1 waves, whole and damaged
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string>
#include <vector>

extern "C" {
#include "libavcodec/avcodec.h"
#include "libavcodec/xmaframes.h"
#include "libavutil/log.h"
extern AVCodec ff_xmaframes_decoder, plain_xmaframes_decoder;
}

#include "xma_waves.h"

static AVCodecContext* Open(AVCodec* kind, int rate, int channels) {
  AVCodecContext* c = avcodec_alloc_context3(kind);
  c->sample_rate = rate;
  c->channels = channels;
  c->flags2 |= AV_CODEC_FLAG2_SKIP_MANUAL;
  if (avcodec_open2(c, kind, nullptr) < 0) std::abort();
  return c;
}
struct Samples {
  int ret = 0;
  bool got = false;
  float s[2][512] = {};
};
static void Decode(AVCodecContext* c, const Bytes& p, Samples& out) {
  AVPacket packet{};
  packet.data = const_cast<uint8_t*>(p.data());
  packet.size = int(p.size() - kAfterFrame);
  AVFrame* f = av_frame_alloc();
  int got = 0;
  out = Samples();
  out.ret = c->codec->decode(c, f, &got, &packet);
  out.got = got != 0;
  if (got)
    for (int k = 0; k < c->channels; ++k) std::memcpy(out.s[k], f->extended_data[k], sizeof(out.s[k]));
  av_frame_free(&f);
}

// Port 1687: the samples read by a taker (xmaframes.h); a frame it does not fit gets FFmpeg's buffer, as before.
struct Taker : XmaFrameTaker {
  Samples* out;
  int channels, calls;
};
static void Take(AVCodecContext* c, const Bytes& p, Samples& out, bool fits) {
  AVPacket packet{};
  packet.data = const_cast<uint8_t*>(p.data());
  packet.size = int(p.size() - kAfterFrame);
  Taker t{};
  t.take = [](XmaFrameTaker* me, const uint8_t* const* samples) {
    Taker& mine = *static_cast<Taker*>(me);
    for (int k = 0; k < mine.channels; ++k) std::memcpy(mine.out->s[k], samples[k], sizeof(mine.out->s[k]));
    ++mine.calls;
  };
  t.out = &out;
  t.channels = c->channels;
  AVFrame* f = av_frame_alloc();
  f->opaque = static_cast<XmaFrameTaker*>(&t);
  f->format = AV_SAMPLE_FMT_FLTP;
  f->channels = c->channels;
  f->nb_samples = fits ? 512 : 256;
  int got = 0;
  out = Samples();
  out.ret = c->codec->decode(c, f, &got, &packet);
  out.got = got != 0;
  if (t.calls != (fits && got) || (fits && f->buf[0])) out.ret = -12345;  // (taken when a frame is given, and only then)
  if (got && f->buf[0])
    for (int k = 0; k < c->channels; ++k) std::memcpy(out.s[k], f->extended_data[k], sizeof(out.s[k]));
  av_frame_free(&f);
}

int main(int argc, char** argv) {
  av_log_set_level(AV_LOG_QUIET);
  const int rounds = argc > 1 ? std::atoi(argv[1]) : 20;
  std::mt19937 rng(uint32_t(argc > 2 ? std::atoi(argv[2]) : 1));
  std::vector<Sound> sounds;
  for (int i = 3; i < argc; ++i)
    if (Sound s; Read(argv[i], s)) sounds.push_back(std::move(s));
  const size_t files = sounds.size();
  size_t given = 0, decoded = 0, bytes = 0;
  const auto run = [&](const Sound& s, int damage) {
    AVCodecContext *const a = Open(&plain_xmaframes_decoder, s.rate, s.channels), *const b = Open(&ff_xmaframes_decoder, s.rate, s.channels);
    const size_t state = size_t(plain_xmaframes_decoder.priv_data_size);
    std::vector<bool> pointer(state / 8);
    const auto word = [](const AVCodecContext* c, size_t i) { return static_cast<const uint64_t*>(c->priv_data)[i]; };
    for (size_t i = 0; i < pointer.size(); ++i) pointer[i] = word(a, i) != word(b, i);
    static Samples x, y;
    for (const Bytes& whole : s.frames) {
      Bytes frame = whole;
      const uint32_t bits = Bits(frame, 0, 15);
      if (damage && int(rng() % 100) < damage)
        for (int k = 1 + int(rng() % 3); k--;) {
          const uint32_t at = 15 + rng() % (bits - 15);
          frame[at >> 3] ^= uint8_t(1 << (7 - (at & 7)));
        }
      const Bytes p = Packet(frame, bits);
      Decode(a, p, x);
      if (given % 3)
        Take(b, p, y, given % 100 != 1);
      else
        Decode(b, p, y);
      ++given;
      bytes += p.size();
      decoded += x.got;
      bool same = std::memcmp(&x, &y, sizeof(x)) == 0;
      // (coeffs of a channel is a pointer into the decoder itself: each side's own)
      size_t other = 0;
      for (size_t i = 0; same && i < pointer.size(); ++i) {
        if (pointer[i] || word(a, i) == word(b, i)) continue;
        const uint64_t in_a = word(a, i) - reinterpret_cast<uint64_t>(a->priv_data), in_b = word(b, i) - reinterpret_cast<uint64_t>(b->priv_data);
        if (in_a == in_b && in_a < state) continue;
        const auto near_ = [&](uint64_t v) { return v > 0x10000 && v < 0x7FFFFFFFFFFFull; };
        if (near_(word(a, i)) && near_(word(b, i)) && in_a >= state) continue;  // (the packet's place, a table of the file's own)
        same = false;
        other = i * 8;
      }
      if (!same) {
        std::printf("frame %zu (%u bits, %d Hz, %d channels): returned %d and %d, a frame %d and %d; the first other word of the decoder at byte %zu of %zu\nFAIL\n", given, bits, s.rate, s.channels,
                    x.ret, y.ret, x.got, y.got, other, state);
        std::exit(1);
      }
    }
    AVCodecContext *c = a, *d = b;
    avcodec_free_context(&c);
    avcodec_free_context(&d);
  };
  for (const Sound& s : sounds) run(s, 0);
  const size_t clean = given, clean_decoded = decoded;
  for (int r = 0; r < rounds; ++r) {
    for (size_t i = 0; i < files; ++i) run(sounds[i], 30);
    run(RandomSound(rng), 0);
  }
  std::printf("%zu sounds, %zu whole frames (%zu decoded), %zu random or damaged ones (%zu decoded), %zu bytes: the same samples and decoders\n", files, clean, clean_decoded, given - clean,
              decoded - clean_decoded, bytes);
  // how long, on this machine (a hint only)
  if (files) {
    for (int turn = 0; turn < 4; ++turn) {
      AVCodec* const kind = turn & 1 ? &ff_xmaframes_decoder : &plain_xmaframes_decoder;
      static Samples x;
      double seconds = 0;
      size_t n = 0;
      for (const Sound& s : sounds) {
        AVCodecContext* c = Open(kind, s.rate, s.channels);
        std::vector<Bytes> packets;
        for (const Bytes& f : s.frames) packets.push_back(Packet(f, Bits(f, 0, 15)));
        const auto from = std::chrono::steady_clock::now();
        for (const Bytes& p : packets) Decode(c, p, x), ++n;
        seconds += std::chrono::duration<double>(std::chrono::steady_clock::now() - from).count();
        avcodec_free_context(&c);
      }
      std::printf("%s: %.2f us a frame here\n", turn & 1 ? "window" : "plain ", seconds / double(n) * 1e6);
    }
  }
  std::printf("PASS\n");
  return 0;
}
