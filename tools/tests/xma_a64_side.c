// Port 1686 (host code round 2, 2026-12-27): xma_a64_test.py's program for the console: FFmpeg's XMA frame decoder opened and called without FFmpeg's
// wrappers and without a C library's memory: what it takes comes from the memory xa_memory was given (zeros).
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "libavcodec/avcodec.h"
#include "libavcodec/fft.h"
#include "libavutil/float_dsp.h"
extern AVCodec ff_xmaframes_decoder;
static uint8_t* pool;
static size_t used, size;
static void* take(size_t n) { void* p = pool + used; used += (n + 127) & ~(size_t)63; if (used > size) __builtin_trap(); return p; }
void* av_malloc(size_t n) { return take(n); }
void* av_mallocz(size_t n) { return take(n); }
void* av_malloc_array(size_t n, size_t m) { return take(n * m); }
void* av_calloc(size_t n, size_t m) { return take(n * m); }
void* av_realloc_f(void* p, size_t n, size_t m) { uint8_t* q = take(n * m); if (p) for (size_t i = 0; i < n * m; ++i) q[i] = ((uint8_t*)p)[i]; return q; }
void av_free(void* p) {}
void av_freep(void* p) { *(void**)p = NULL; }
void av_log(void* a, int l, const char* f, ...) {}
void avpriv_request_sample(void* a, const char* f, ...) {}
int av_get_cpu_flags(void) { return 1 << 5 | 1 << 6; }  // neon, armv8
void av_frame_unref(AVFrame* f) {}
int ff_get_buffer(AVCodecContext* c, AVFrame* f, int g) { __builtin_trap(); }
int pthread_once(void* o, void (*f)(void)) { static void* done[64]; for (int i = 0; i < 64; ++i) { if (done[i] == o) return 0; if (!done[i]) { done[i] = o; f(); return 0; } } return 0; }
int pthread_mutex_lock(void* m) { return 0; }
int pthread_mutex_unlock(void* m) { return 0; }
AVFrame* av_frame_alloc(void) { return take(sizeof(AVFrame)); }
void av_frame_free(AVFrame** f) { *f = NULL; }
AVCodecContext* xa_open(int rate, int channels) {
  AVCodecContext* c = take(sizeof(*c));
  c->sample_rate = rate; c->channels = channels; c->codec = &ff_xmaframes_decoder; c->codec_id = ff_xmaframes_decoder.id;
  c->priv_data = take(ff_xmaframes_decoder.priv_data_size);
  return ff_xmaframes_decoder.init(c) < 0 ? NULL : c;
}
void xa_memory(void* p, size_t n) { pool = p; used = 0; size = n; }
int xa_decode(AVCodecContext* c, const uint8_t* data, int size, float* out) {
  AVFrame frame; memset(&frame, 0, sizeof(frame));
  frame.data[0] = (uint8_t*)out; frame.data[1] = c->channels == 2 ? (uint8_t*)(out + 512) : NULL;
  frame.extended_data = frame.data; frame.format = AV_SAMPLE_FMT_FLTP; frame.channels = c->channels; frame.nb_samples = 512;
  AVPacket p; memset(&p, 0, sizeof(p)); p.data = (uint8_t*)data; p.size = size;
  int got = 0, ret = c->codec->decode(c, &frame, &got, &p);
  return ret < 0 ? ret : got;
}
// the transforms alone: an FFT of 1 << bits points (mdct 0), or the half IMDCT that takes and gives 1 << (bits - 1) floats
FFTContext* xa_transform_open(int bits, int mdct) {
  FFTContext* s = take(sizeof(*s));
  return (mdct ? ff_mdct_init(s, bits, 1, 1.0 / 32768.0) : ff_fft_init(s, bits, 1)) < 0 ? NULL : s;
}
void xa_transform(FFTContext* s, int mdct, float* out, const float* in) {
  if (mdct) s->imdct_half(s, out, in);
  else memcpy(out, in, sizeof(FFTComplex) << s->nbits), s->fft_calc(s, (FFTComplex*)out);
}
