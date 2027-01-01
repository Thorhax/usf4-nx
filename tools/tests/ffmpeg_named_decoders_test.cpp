// tools/tests/ffmpeg_named_decoders_test.py: decodes one packet file with the library it is linked to and prints a hash of
// everything that came out. "break N": bits of N packets in 1000 are turned (error concealment must be the same too).
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
extern "C" {
#include <libavcodec/avcodec.h>
}
static uint64_t g_hash = 1469598103934665603ull;
static void Add(const uint8_t* p, size_t n) {
  for (size_t i = 0; i < n; ++i) g_hash = (g_hash ^ p[i]) * 1099511628211ull;
}
static uint32_t U32(FILE* f) {
  uint32_t v = 0;
  if (std::fread(&v, 4, 1, f) != 1) std::exit(3);
  return v;
}
int main(int argc, char** argv) {
  if (argc < 3) return 2;
  av_log_set_level(AV_LOG_QUIET);
  const uint32_t per_mille = uint32_t(std::atoi(argv[2]));
  FILE* f = std::fopen(argv[1], "rb");
  if (!f) return 2;
  const uint32_t id = U32(f);
  const AVCodec* codec = avcodec_find_decoder(AVCodecID(id));
  if (!codec) return 4;
  AVCodecContext* c = avcodec_alloc_context3(codec);
  c->width = c->coded_width = int(U32(f));
  c->height = c->coded_height = int(U32(f));
  c->channels = int(U32(f));
  c->sample_rate = int(U32(f));
  c->block_align = int(U32(f));
  c->bit_rate = U32(f);
  c->thread_count = 1;
  c->extradata_size = int(U32(f));
  c->extradata = static_cast<uint8_t*>(av_mallocz(size_t(c->extradata_size) + AV_INPUT_BUFFER_PADDING_SIZE));
  if (c->extradata_size && std::fread(c->extradata, size_t(c->extradata_size), 1, f) != 1) return 3;
  if (avcodec_open2(c, codec, nullptr) < 0) return 5;
  AVPacket* packet = av_packet_alloc();
  AVFrame* frame = av_frame_alloc();
  uint64_t seed = 88172645463325252ull, frames = 0, errors = 0, broken = 0;
  auto next = [&] { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; return seed; };
  for (uint32_t n = U32(f); n; --n) {
    const uint32_t size = U32(f);
    if (av_new_packet(packet, int(size)) < 0 || (size && std::fread(packet->data, size, 1, f) != 1)) return 3;
    if (size > 16 && next() % 1000 < per_mille) {
      ++broken;
      for (int k = int(next() % 6); k >= 0; --k) packet->data[8 + next() % (size - 8)] ^= uint8_t(1u << (next() % 8));
    }
    if (avcodec_send_packet(c, packet) < 0) ++errors;
    av_packet_unref(packet);
    while (avcodec_receive_frame(c, frame) >= 0) {
      ++frames;
      if (c->codec_type == AVMEDIA_TYPE_VIDEO) {
        for (int p = 0; p < 3; ++p)
          for (int y = 0; y < (p ? (frame->height + 1) / 2 : frame->height); ++y)
            Add(frame->data[p] + ptrdiff_t(y) * frame->linesize[p], size_t(p ? (frame->width + 1) / 2 : frame->width));
      } else {
        for (int ch = 0; ch < frame->channels; ++ch) Add(frame->extended_data[ch], size_t(frame->nb_samples) * 4);
      }
    }
  }
  std::printf("%016llx frames %llu errors %llu broken %llu\n", (unsigned long long)g_hash, (unsigned long long)frames,
              (unsigned long long)errors, (unsigned long long)broken);
  return 0;
}
