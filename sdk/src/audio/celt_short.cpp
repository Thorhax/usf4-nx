/**
 * Port 1681 (host code round 2, 2026-12-27): a short way through libopus 1.3's CELT decoder for the packets our media is made of.
 *
 * The Opus re-encodes (NAME.xmo, NAME.opcm) are decoded by devkitPro's prebuilt libopus.a, whose CELT half is plain scalar C: about 200,000
 * cycles a 20 ms packet, a packet a frame, the largest part of the sound's work. This file stands in front of celt_decode_with_ec (the linker's
 * --wrap, src/filesystem/CMakeLists.txt) and decodes the usual packet (20 ms, CELT only, the 48 kHz mode, not silent) on the library's own
 * decoder state; every other packet goes to the library as before. The result is the library's, bit for bit: the same float operations in the
 * same order with the same fused products as its machine code has (this file is compiled with -ffp-contract=off, so a fused operation is written
 * out). tools/tests/opus_bits_test.py runs the machine code of both over many packets and compares the samples, the return values and the whole
 * decoder state after each.
 *
 * How it is faster: the packet is read in one pass (integers only: nothing the range decoder does depends on a sample), and the samples are made
 * in a second one, which has the choice of the order: four rotations side by side, a fold's source made only where a fold reads it.
 *
 * The formulas, tables and the order of the operations are libopus':
 *
 * Copyright 2001-2011 Xiph.Org, Skype Limited, Octasic, Jean-Marc Valin, Timothy B. Terriberry, CSIRO, Gregory Maxwell, Mark Borgerding,
 * Erik de Castro Lopo
 *
 * Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:
 * - Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.
 * - Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the
 *   documentation and/or other materials provided with the distribution.
 * - Neither the name of Internet Society, IETF or IETF Trust, nor the names of specific contributors, may be used to endorse or promote products
 *   derived from this software without specific prior written permission.
 * THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS ``AS IS'' AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED
 * TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR
 * CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
 * PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
 * LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
 * SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
 */
#if defined(REX_CELT_SHORT)  // (the Switch, with the libopus.a this file knows: src/filesystem/CMakeLists.txt)

#include "celt_short.h"

#include <arm_neon.h>
#include <math.h>
#include <string.h>

#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>

#if defined(REX_CELT_SHORT_ALONE)  // tools/tests/opus_bits_test.py: libopus and this file, nothing else of the SDK
namespace {
constexpr bool Wanted() { return true; }
constexpr bool LeftOut() { return false; }
}  // namespace
#else
#include <rex/audio/downmix.h>  // SoundOff
#include <rex/cvar.h>

REXCVAR_DEFINE_BOOL(audio_opus_short_decode, true, "Audio",
                    "Switch: the usual packets of the sounds an installer re-encoded to Opus (20 ms, music) are decoded by "
                    "celt_short.cpp in place of the library's own code, the same samples bit for bit in about half the time; every "
                    "other packet by the library. false: every packet by the library; read at the first packet")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
namespace {
bool Wanted() { return REXCVAR_GET(audio_opus_short_decode); }
bool LeftOut() { return rex::audio::SoundOff(5); }  // A/B 1184
}  // namespace
#endif

#define CELT_IN [[gnu::always_inline]] inline
#define CELT_APART [[gnu::noinline]]
// Before a loop: as it stands, neither unrolled nor made a vector loop. A packet comes once a frame or so, by when this code has left the cache,
// so its lines cost more than a loop's turns (GCC's own vector form of a search over at most 21 bands took 900 bytes).
#define CELT_PLAIN _Pragma("GCC unroll 1") _Pragma("GCC novector")
// Inside a loop: a value that stays the same, which the compiler shall not know, or it makes a copy of the whole loop for each case of it
// (mono and stereo, short blocks and long, ...: 29 KB of code for a packet instead of 10).
#define CELT_KEEP(v) __asm__("" : "+r"(v))

namespace {

// ---- libopus 1.3's own structures (celt/modes.h, mdct.h, kiss_fft.h, entcode.h, celt_decoder.c; float build, 64 bits) ----
struct Cpx {
  float r, i;
};
struct Fft {
  int nfft;
  float scale;
  int shift;
  int16_t factors[16];
  const int16_t* bitrev;
  const Cpx* twiddles;
};
struct Mode {
  int32_t Fs;
  int overlap, nbEBands, effEBands;
  float preemph[4];
  const int16_t* eBands;
  int maxLM, nbShortMdcts, shortMdctSize, nbAllocVectors;
  const uint8_t* allocVectors;
  const int16_t* logN;
  const float* window;
  struct {
    int n, maxshift;
    const Fft* kfft[4];
    const float* trig;
  } mdct;
  struct {
    int size;
    const int16_t* index;
    const uint8_t *bits, *caps;
  } cache;
};
static_assert(offsetof(Mode, eBands) == 32 && offsetof(Mode, window) == 72 && offsetof(Mode, mdct) == 80 && offsetof(Mode, cache) == 128);
struct EcDec {
  uint8_t* buf;
  uint32_t storage, end_offs, end_window;
  int nend_bits, nbits_total;
  uint32_t offs, rng, val, ext;
  int rem, error;
};
static_assert(offsetof(EcDec, nbits_total) == 24 && offsetof(EcDec, rng) == 32 && offsetof(EcDec, error) == 48);
struct Decoder {
  const Mode* mode;
  int overlap, channels, stream_channels, downsample, start, end, signalling, disable_inv, arch;
  uint32_t rng;
  int error, last_pitch_index, loss_count, skip_plc, postfilter_period, postfilter_period_old;
  float postfilter_gain, postfilter_gain_old;
  int postfilter_tapset, postfilter_tapset_old;
  float preemph_memD[2];
  float decode_mem[1];
};
static_assert(offsetof(Decoder, rng) == 44 && offsetof(Decoder, preemph_memD) == 88 && offsetof(Decoder, decode_mem) == 96);

constexpr int kLM = 3, kM = 8, kN = 960, kBands = 21, kOverlap = 120, kHistory = 2048, kLpcOrder = 24, kMaxPacket = 1275;
constexpr int kMaxLeaves = 416;  // quant_partition halves a band at most four times and nothing shorter than 3: 208 leaves a channel

}  // namespace

extern "C" {
int __real_celt_decode_with_ec(Decoder* st, const uint8_t* data, int len, float* pcm, int frame_size, EcDec* dec, int accum);
extern const float eMeans[25];
void anti_collapse(const Mode* m, float* X_, uint8_t* collapse_masks, int LM, int C, int size, int start, int end, const float* logE, const float* prev1logE,
                   const float* prev2logE, const int* pulses, uint32_t seed, int arch);
}

namespace {

// ---- the range decoder (entdec.c) ----
// The packet is copied between zeros, so that a read past either end is the 0 the library's checks give there. rng is above 2^23 after each
// symbol, as in the library; the bytes a symbol used up are taken in one step instead of a loop of a byte each.
struct Bits {
  uint32_t val, rng, offs;
  int used;           // nbits_total
  uint32_t raw = 0;   // bits taken from the packet's end
  const uint8_t* at;  // the packet's copy
  uint32_t size;
  int error = 0;

  static constexpr uint32_t kBefore = 16, kAfter = 32;

  CELT_IN void Normalize() {
    const uint32_t bytes = uint32_t(__builtin_clz(2 * rng - 1)) >> 3;  // 0 above 2^23, 1 above 2^15, ... (rng is 1 to 2^31)
    const uint32_t shift = bytes * 8;
    uint32_t w;
    memcpy(&w, at + (offs <= size ? offs : size + 1) - 1, 4);  // the last byte read and the three after it
    w = ~(__builtin_bswap32(w) << 7);
    val = uint32_t((((uint64_t(val) << 32) | w) << shift) >> 32) & 0x7FFFFFFF;
    rng <<= shift;
    offs += bytes;
    used += int(shift);
  }
  CELT_IN int Tell() const { return used - (32 - __builtin_clz(rng)); }
  CELT_IN int TellFrac() const {
    static constexpr uint32_t kCorrection[8] = {35733, 38967, 42495, 46340, 50535, 55109, 60097, 65535};
    const int zeros = __builtin_clz(rng);
    const uint32_t r = rng >> (16 - zeros);
    const uint32_t b = (r >> 12) - 8;
    return used * 8 - ((32 - zeros) * 8 + int(b + (r > kCorrection[b])));
  }
  CELT_IN int BitLogp(int logp) {
    const uint32_t s = rng >> logp;
    const bool one = val < s;
    val = one ? val : val - s;
    rng = one ? s : rng - s;
    Normalize();
    return one;
  }
  CELT_IN int Icdf(const uint8_t* icdf, int ftb) {
    const uint32_t r = rng >> ftb;
    uint32_t s = rng, t;
    int symbol = -1;
    CELT_PLAIN
    do {
      t = s;
      s = r * icdf[++symbol];
    } while (val < s);
    val -= s;
    rng = t - s;
    Normalize();
    return symbol;
  }
  // [low, high) of total, ext = rng / total
  CELT_IN void Update(uint32_t ext, uint32_t low, uint32_t high, uint32_t total) {
    const uint32_t s = ext * (total - high);
    val -= s;
    rng = low > 0 ? ext * (high - low) : rng - s;
    Normalize();
  }
  CELT_IN uint32_t Symbol(uint32_t total, uint32_t& ext) {
    ext = rng / total;
    const uint32_t s = val / ext;
    return total - (s + 1 < total ? s + 1 : total);
  }
  CELT_IN uint32_t Raw(int bits) {  // up to 25
    uint32_t w;
    const uint32_t back = raw >> 3;
    memcpy(&w, at + size - (back <= size ? back : size) - 4, 4);
    const uint32_t v = (__builtin_bswap32(w) >> (raw & 7)) & ((1u << bits) - 1);
    raw += uint32_t(bits);
    used += bits;
    return v;
  }
  CELT_IN uint32_t Uint(uint32_t total) {
    uint32_t ext;
    const int top = 32 - __builtin_clz(total - 1);
    if (top > 8) {
      const int low = top - 8;
      const uint32_t t = ((total - 1) >> low) + 1;
      const uint32_t s = Symbol(t, ext);
      Update(ext, s, s + 1, t);
      const uint32_t v = s << low | Raw(low);
      if (v <= total - 1) [[likely]] return v;
      error = 1;
      return total - 1;
    }
    const uint32_t s = Symbol(total, ext);
    Update(ext, s, s + 1, total);
    return s;
  }
};
// The same for what a packet asks for a few times: one copy of the code.
CELT_APART int Flag(Bits& b, int logp) { return b.BitLogp(logp); }
CELT_APART int Choice(Bits& b, const uint8_t* icdf, int ftb) { return b.Icdf(icdf, ftb); }
CELT_APART uint32_t Number(Bits& b, uint32_t total) { return b.Uint(total); }
CELT_APART uint32_t RawBits(Bits& b, int bits) { return b.Raw(bits); }
CELT_APART int Eighths(const Bits& b) { return b.TellFrac(); }

// ---- the tables made once from the library's ----
struct Tables {
  const Mode* mode = nullptr;  // the mode they are of: null, none yet or one this file does not know
  alignas(16) uint8_t alloc[11][24]{};
  uint8_t cache_bits[392 + 64]{};
  uint16_t first[60]{};  // the place of the 480-point transform's input i in its bit-reversed order (i and the seven at i + 60 k make a group of 8)
  // each stage's twiddles, four of a kind: (t1.r, t1.i, t2.r, t2.i, ...)
  alignas(16) float long4[2 * 6 * 4]{}, long3[8 * 4 * 4]{}, long5[24 * 8 * 4]{};
  alignas(16) float short3[4 * 4]{}, short5[12 * 8]{};
  float a5[4]{}, e3 = 0;  // radix 5's ya, yb and radix 3's e
  struct Shape {  // of the bands, for one and two channels
    uint16_t cap[24], threshold[24], width[24];
  } shape[2]{};
  uint8_t short_first[15]{};

  void Make(const Mode* m) {
    static constexpr int16_t kEBands[22] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 14, 16, 20, 24, 28, 34, 40, 48, 60, 78, 100};
    if (m->Fs != 48000 || m->overlap != kOverlap || m->nbEBands != kBands || m->effEBands != kBands || m->maxLM != kLM || m->nbShortMdcts != kM || m->shortMdctSize != 120 ||
        m->nbAllocVectors != 11 || m->mdct.n != 1920 || m->mdct.maxshift != 3 || m->cache.size != 392 || memcmp(m->eBands, kEBands, sizeof(kEBands)) != 0) {
      return;
    }
    const Fft &f0 = *m->mdct.kfft[0], &f3 = *m->mdct.kfft[3];
    static constexpr int16_t kFactors0[10] = {5, 96, 3, 32, 4, 8, 2, 4, 4, 1}, kFactors3[6] = {5, 12, 3, 4, 4, 1};
    if (f0.nfft != 480 || f3.nfft != 60 || memcmp(f0.factors, kFactors0, sizeof(kFactors0)) != 0 || memcmp(f3.factors, kFactors3, sizeof(kFactors3)) != 0) return;
    for (int i = 0; i < 60; ++i) {
      first[i] = uint16_t(f0.bitrev[i]);
      static constexpr int kPlace[8] = {0, 4, 1, 5, 2, 6, 3, 7};
      for (int k = 0; k < 8; ++k)
        if (f0.bitrev[i + 60 * k] != f0.bitrev[i] + kPlace[k]) return;
    }
    for (int i = 0; i < 15; ++i) {
      short_first[i] = uint8_t(f3.bitrev[i]);
      for (int k = 0; k < 4; ++k)
        if (f3.bitrev[i + 15 * k] != f3.bitrev[i] + k) return;
    }
    memcpy(cache_bits, m->cache.bits, 392);
    for (int c = 1; c <= 2; ++c) {
      for (int i = 0; i < kBands; ++i) {
        const int w = kEBands[i + 1] - kEBands[i], least = (3 * w << kLM << 3) >> 4;
        shape[c - 1].cap[i] = uint16_t((m->cache.caps[kBands * (2 * kLM + c - 1) + i] + 64) * c * (w << kLM) >> 2);  // init_caps
        shape[c - 1].threshold[i] = uint16_t(least > c << 3 ? least : c << 3);
        shape[c - 1].width[i] = uint16_t(c * w << kLM);
      }
    }
    for (int r = 0; r < 11; ++r) memcpy(alloc[r], m->allocVectors + r * kBands, kBands);
    const Cpx* const tw = f0.twiddles;
    const auto stage = [tw](float* out, int m, int step, int kinds) {
      for (int j = 0; j < m; ++j) {
        for (int k = 0; k < kinds; ++k) {
          out[(j / 4 * 2 * kinds + 2 * k) * 4 + j % 4] = tw[j * step * (k + 1)].r;
          out[(j / 4 * 2 * kinds + 2 * k + 1) * 4 + j % 4] = tw[j * step * (k + 1)].i;
        }
      }
    };
    stage(long4, 8, 15, 3);
    stage(long3, 32, 5, 2);
    stage(long5, 96, 1, 4);
    for (int j = 0; j < 4; ++j)
      for (int k = 0; k < 2; ++k) short3[j * 4 + 2 * k] = tw[j * 40 * (k + 1)].r, short3[j * 4 + 2 * k + 1] = tw[j * 40 * (k + 1)].i;
    for (int j = 0; j < 12; ++j)
      for (int k = 0; k < 4; ++k) short5[j * 8 + 2 * k] = tw[j * 8 * (k + 1)].r, short5[j * 8 + 2 * k + 1] = tw[j * 8 * (k + 1)].i;
    a5[0] = tw[96].r, a5[1] = tw[96].i, a5[2] = tw[192].r, a5[3] = tw[192].i;
    e3 = tw[160].i;
    mode = m;
  }
};

// ---- the coarse energy (quant_bands.c, laplace.c) ----
constexpr uint8_t kEnergyModel[2][42] = {  // e_prob_model of 960 samples a frame
    {42,  121, 96,  66, 108, 43, 111, 40, 117, 44, 123, 32, 120, 36, 119, 33, 127, 33, 134, 34, 139, 21, 147, 23, 152, 20, 158, 25, 154, 26, 166, 21, 173, 16, 184, 13, 184, 10,
     150, 13,  139, 15},
    {22,  178, 63,  114, 74, 82, 84,  83, 92,  82, 103, 62, 96,  72, 96,  67, 101, 73, 107, 72, 113, 55, 118, 52, 125, 52, 118, 52, 117, 55, 135, 49, 137, 39, 157, 32, 145, 29,
     97,  33,  77,  40}};

// ec_laplace_decode. The library divides val to get the symbol's place in 32768 and compares that; here the bounds are multiplied by the unit
// instead (place >= x is val < unit * (32768 - x)), and the product of the bound found is the one the update needs.
CELT_IN int Laplace(Bits& b, uint32_t fs, int decay) {
  const uint32_t unit = b.rng >> 15;
  uint32_t above = unit * (32768 - fs);  // where the symbols after 0 start
  if (b.val >= above) {                  // 0
    b.val -= above;
    b.rng -= above;
    b.Normalize();
    return 0;
  }
  int value = 1;
  uint32_t low = fs;
  fs = ((32768 - 32 - fs) * uint32_t(16384 - decay) >> 15) + 1;
  CELT_PLAIN
  while (fs > 1 && b.val < unit * (32768 - low - 2 * fs)) {
    fs *= 2;
    low += fs;
    fs = ((fs - 2) * uint32_t(decay) >> 15) + 1;
    ++value;
  }
  if (fs <= 1) [[unlikely]] {
    const uint32_t s = b.val / unit;
    const uint32_t place = 32768 - (s + 1 < 32768 ? s + 1 : 32768);
    const int more = int(place - low) >> 1;
    value += more;
    low += 2 * uint32_t(more);
  }
  uint32_t high = low + fs;
  if (high > 32768) high = 32768;
  uint32_t under = unit * (32768 - high);
  if (b.val >= under) {
    value = -value;
  } else {
    low += fs;
    high = low + fs < 32768 ? low + fs : 32768;
    under = unit * (32768 - high);
  }
  b.val -= under;
  b.rng = unit * (high - low);
  b.Normalize();
  return value;
}

CELT_APART int LastEnergy(Bits& b, int left) {  // too few bits left for Laplace's
  static constexpr uint8_t kSmall[3] = {2, 1, 0};
  if (left < 2) return left >= 1 ? -Flag(b, 1) : -1;
  const int v = Choice(b, kSmall, 2);
  return (v >> 1) ^ -(v & 1);
}
CELT_APART void CoarseEnergy(Bits& in, int end, int C, float* energy, int budget) {
  Bits b = in;
  const int intra = b.Tell() + 3 <= budget ? Flag(b, 3) : 0;
  const uint8_t* const model = kEnergyModel[intra];
  const float coef = intra ? 0.0f : 16384 / 32768.0f, beta = intra ? 4915 / 32768.0f : 6554 / 32768.0f;
  float before[2] = {0, 0};
  CELT_PLAIN
  for (int i = 0; i < end; ++i) {
    const int pi = 2 * (i < 20 ? i : 20);
    CELT_PLAIN
    for (int c = 0; c < C; ++c) {
      const int left = budget - b.Tell();
      int v;
      if (left >= 15) [[likely]] {
        v = Laplace(b, uint32_t(model[pi]) << 7, model[pi + 1] << 6);
      } else {
        in = b;
        v = LastEnergy(in, left);
        b = in;
      }
      const float q = float(v);
      float& e = energy[i + c * kBands];
      const float old = e >= -9.0f ? e : -9.0f;
      e = __builtin_fmaf(coef, old, before[c]) + q;
      before[c] = __builtin_fmaf(-beta, q, before[c] + q);
    }
  }
  in = b;
}

// ---- the bits a band (rate.c, clt_compute_allocation for the decoder) ----
struct Allocation {
  alignas(16) int bits[24];  // pulses
  alignas(16) int fine[24];
  int priority[24];
  int coded, intensity, dual, balance;
};
constexpr uint8_t kLog2Frac[24] = {0, 8, 13, 16, 19, 21, 23, 24, 26, 27, 28, 29, 30, 31, 32, 32, 33, 34, 34, 35, 36, 36, 37, 37};
alignas(16) constexpr int32_t kOneUp[24] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24};

// The sum the two searches compare: from the last band that reaches its threshold down, what each asks for up to its cap; above it, the floor
// where a band reaches that. (The bands from end on: threshold INT_MAX, cap 0, nothing asked for.)
CELT_IN int Asked(const int32x4_t* ask, const int32x4_t* threshold, const int32x4_t* cap, int32x4_t floor) {
  int32x4_t last = vdupq_n_s32(0);
  CELT_PLAIN
  for (int v = 0; v < 6; ++v) last = vmaxq_s32(last, vandq_s32(vreinterpretq_s32_u32(vcgeq_s32(ask[v], threshold[v])), vld1q_s32(kOneUp + 4 * v)));
  last = vdupq_n_s32(vmaxvq_s32(last));
  int32x4_t sum = vdupq_n_s32(0);
  CELT_PLAIN
  for (int v = 0; v < 6; ++v) {
    const uint32x4_t below = vcgeq_s32(last, vld1q_s32(kOneUp + 4 * v));
    const int32x4_t least = vandq_s32(floor, vreinterpretq_s32_u32(vcgeq_s32(ask[v], floor)));
    sum = vaddq_s32(sum, vbslq_s32(below, vminq_s32(ask[v], cap[v]), least));
  }
  return vaddvq_s32(sum);
}

CELT_APART void Allocate(const Tables& t, Bits& b, int end, const int* offsets, int trim, int total, int C, Allocation& out) {
  const int16_t* const edges = t.mode->eBands;
  const int floor_bits = C << 3;
  total = total > 0 ? total : 0;
  const int skip_rsv = total >= 8 ? 8 : 0;
  total -= skip_rsv;
  int intensity_rsv = 0, dual_rsv = 0;
  if (C == 2) {
    intensity_rsv = kLog2Frac[end];
    if (intensity_rsv > total) {
      intensity_rsv = 0;
    } else {
      total -= intensity_rsv;
      dual_rsv = total >= 8 ? 8 : 0;
      total -= dual_rsv;
    }
  }
  const Tables::Shape& shape = t.shape[C - 1];
  const uint16_t *const caps = shape.cap, *const thresholds = shape.threshold;
  int32x4_t threshold[6], cap[6], tilt[6], width[6], offset[6], ask[6], low[6], more[6];
  int32x4_t boosted = vdupq_n_s32(1);
  CELT_PLAIN
  for (int v = 0; v < 6; ++v) {
    const auto wide = [v](const uint16_t* from) { return vreinterpretq_s32_u32(vmovl_u16(vld1_u16(from + 4 * v))); };
    const int32x4_t after = vsubq_s32(vdupq_n_s32(end), vld1q_s32(kOneUp + 4 * v));  // end - 1 - band
    const int32x4_t in_range = vreinterpretq_s32_u32(vcgeq_s32(after, vdupq_n_s32(0)));
    threshold[v] = vbslq_s32(vreinterpretq_u32_s32(in_range), wide(thresholds), vdupq_n_s32(INT32_MAX));
    cap[v] = vandq_s32(in_range, wide(caps));
    width[v] = vandq_s32(in_range, wide(shape.width));
    tilt[v] = vmulq_s32(vmulq_n_s32(vshrq_n_s32(width[v], kLM), trim - 5 - kLM), after);  // (times 64, and that shifted out again)
    offset[v] = vld1q_s32(offsets + 4 * v);
    boosted = vmaxq_s32(boosted, vandq_s32(vreinterpretq_s32_u32(vcgtzq_s32(offset[v])), vld1q_s32(kOneUp + 4 * v)));
  }
  const int skip_start = vmaxvq_s32(boosted) - 1;  // the last band with bits of its own, else the first
  const int32x4_t floor = vdupq_n_s32(floor_bits), zero = vdupq_n_s32(0);
  const auto row = [&](int r, int32x4_t* bits) {  // what row r of the table gives each band, with the tilt
    const uint8x16_t a = vld1q_u8(t.alloc[r]);
    const uint8x8_t a2 = vld1_u8(t.alloc[r] + 16);
    const uint16x8_t h[3] = {vmovl_u8(vget_low_u8(a)), vmovl_high_u8(a), vmovl_u8(a2)};
    CELT_PLAIN
    for (int v = 0; v < 6; ++v) {
      const int32x4_t n = vreinterpretq_s32_u32(v & 1 ? vmovl_high_u16(h[v >> 1]) : vmovl_u16(vget_low_u16(h[v >> 1])));
      const int32x4_t x = vshrq_n_s32(vmulq_s32(n, width[v]), 2);
      bits[v] = vandq_s32(vmaxq_s32(zero, vaddq_s32(x, tilt[v])), vreinterpretq_s32_u32(vcgtq_s32(x, zero)));
    }
  };
  int lo = 1, hi = 10;
  do {
    const int mid = (lo + hi) >> 1;
    row(mid, ask);
    CELT_PLAIN
    for (int v = 0; v < 6; ++v) ask[v] = vaddq_s32(ask[v], offset[v]);
    if (Asked(ask, threshold, cap, floor) > total) {
      hi = mid - 1;
    } else {
      lo = mid + 1;
    }
  } while (lo <= hi);
  hi = lo--;
  row(lo, low);
  if (hi >= 11) {
    CELT_PLAIN
    for (int v = 0; v < 6; ++v) more[v] = vandq_s32(vmaxq_s32(zero, vaddq_s32(cap[v], tilt[v])), vreinterpretq_s32_u32(vcgtq_s32(cap[v], zero)));
  } else {
    row(hi, more);
  }
  CELT_PLAIN
  for (int v = 0; v < 6; ++v) {
    if (lo > 0) low[v] = vaddq_s32(low[v], offset[v]);
    more[v] = vmaxq_s32(zero, vsubq_s32(vaddq_s32(more[v], offset[v]), low[v]));
  }
  // interp_bits2pulses
  lo = 0;
  hi = 64;
  CELT_PLAIN
  for (int i = 0; i < 6; ++i) {
    const int mid = (lo + hi) >> 1;
    CELT_PLAIN
    for (int v = 0; v < 6; ++v) ask[v] = vaddq_s32(low[v], vshrq_n_s32(vmulq_n_s32(more[v], mid), 6));
    if (Asked(ask, threshold, cap, floor) > total) {
      hi = mid;
    } else {
      lo = mid;
    }
  }
  int32x4_t last = zero, sum = zero;
  CELT_PLAIN
  for (int v = 0; v < 6; ++v) {
    ask[v] = vaddq_s32(low[v], vshrq_n_s32(vmulq_n_s32(more[v], lo), 6));
    last = vmaxq_s32(last, vandq_s32(vreinterpretq_s32_u32(vcgeq_s32(ask[v], threshold[v])), vld1q_s32(kOneUp + 4 * v)));
  }
  last = vdupq_n_s32(vmaxvq_s32(last));
  int* const bits = out.bits;
  CELT_PLAIN
  for (int v = 0; v < 6; ++v) {
    const uint32x4_t below = vcgeq_s32(last, vld1q_s32(kOneUp + 4 * v));
    const int32x4_t least = vandq_s32(floor, vreinterpretq_s32_u32(vcgeq_s32(ask[v], floor)));
    const int32x4_t x = vminq_s32(vbslq_s32(below, ask[v], least), cap[v]);
    vst1q_s32(bits + 4 * v, x);
    sum = vaddq_s32(sum, x);
  }
  int psum = vaddvq_s32(sum);
  int coded = end;
  for (;; --coded) {  // the bands left out from the top
    const int j = coded - 1;
    if (j <= skip_start) {
      total += skip_rsv;
      break;
    }
    int left = total - psum;
    const int each = int(uint32_t(left) / uint32_t(edges[coded]));
    left -= edges[coded] * each;
    const int rem = left - edges[j] > 0 ? left - edges[j] : 0;
    int band_bits = bits[j] + each * (edges[coded] - edges[j]) + rem;
    if (band_bits >= (thresholds[j] > floor_bits + 8 ? int(thresholds[j]) : floor_bits + 8)) {
      if (Flag(b, 1)) break;
      psum += 8;
      band_bits -= 8;
    }
    psum -= bits[j] + intensity_rsv;
    if (intensity_rsv > 0) intensity_rsv = kLog2Frac[j];
    psum += intensity_rsv;
    if (band_bits >= floor_bits) {
      psum += floor_bits;
      bits[j] = floor_bits;
    } else {
      bits[j] = 0;
    }
  }
  int intensity = 0, dual = 0;
  if (intensity_rsv > 0) intensity = int(Number(b, uint32_t(coded + 1)));
  if (intensity <= 0) {
    total += dual_rsv;
    dual_rsv = 0;
  }
  if (dual_rsv > 0) dual = Flag(b, 1);
  int left = total - psum;
  const int each = int(uint32_t(left) / uint32_t(edges[coded]));
  left -= edges[coded] * each;
  CELT_PLAIN
  for (int j = 0; j < coded; ++j) {
    const int w = edges[j + 1] - edges[j];
    const int some = left < w ? left : w;
    bits[j] += each * w + some;
    left -= some;
  }
  int balance = 0, j = 0;
  const int16_t* const logs = t.mode->logN;
  CELT_PLAIN
  for (; j < coded; ++j) {  // (N is 8 at least: the branches for one and two bins are not here)
    const int n = (edges[j + 1] - edges[j]) << kLM;
    const int bit = bits[j] + balance;
    int excess = bit - caps[j] > 0 ? bit - caps[j] : 0;
    int x = bit - excess;
    const int den = C * n + (C == 2 && !dual && j < intensity ? 1 : 0);
    const int scaled = den * (logs[j] + (kLM << 3));
    int shift = (scaled >> 1) - den * 21;
    if (x + shift < den * 2 << 3) {
      shift += scaled >> 2;
    } else if (x + shift < den * 3 << 3) {
      shift += scaled >> 3;
    }
    int f = x + shift + (den << 2);
    f = f > 0 ? f : 0;
    f = int(uint32_t(f) / uint32_t(den)) >> 3;
    if (C * f > (x >> 3)) f = x >> (C - 1) >> 3;
    f = f < 8 ? f : 8;
    int priority = f * (den << 3) >= x + shift;
    x -= C * f << 3;
    if (excess > 0) {
      int extra = excess >> (C - 1 + 3);
      extra = extra < 8 - f ? extra : 8 - f;
      f += extra;
      const int taken = extra * C << 3;
      priority = taken >= excess - balance;
      excess -= taken;
    }
    bits[j] = x;
    out.fine[j] = f;
    out.priority[j] = priority;
    balance = excess;
  }
  CELT_PLAIN
  for (; j < end; ++j) {
    out.fine[j] = bits[j] >> (C - 1) >> 3;
    bits[j] = 0;
    out.priority[j] = out.fine[j] < 1;
  }
  out.coded = coded;
  out.intensity = intensity;
  out.dual = dual;
  out.balance = balance;
}

// ---- the pulses (cwrs.c) ----
// U(n, k), the number of ways to put k pulses in n places with none... (cwrs.c explains it): row min(n, k), column max(n, k). As in the library
// only numbers of 32 bits are ever looked at; the others wrap.
//
// Of the numbers i that say where k pulses lie in n places (k < n), those from U(k, n) up to U(k + 1, n) have none in the first place and go on
// as i - U(k, n) with n - 1 places. As U(k + 1, n) = U(k + 1, n - 1) + U(k, n) + U(k, n - 1), the sum of U(k, m) over m up to n is
// (U(k, n) + U(k + 1, n)) / 2, so i less that middle stays the same from one empty place to the next, and the place is empty exactly while it is in
// [-h, h), h = (U(k + 1, n) - U(k, n)) / 2: the empty places are a walk down two rows for the first h too small. (At n = k the walk has to stop:
// U(k + 1, k), which is only ever read here, is U(k, k) in the table.)
struct PulseCounts {
  uint32_t u[15][178];
};
constexpr PulseCounts MakePulseCounts() {
  PulseCounts t{};
  for (int c = 1; c < 178; ++c) t.u[1][c] = 1;
  for (int r = 2; r < 15; ++r) {
    t.u[r][r] = 0;
    for (int c = r; c < 178; ++c) {  // U(r, c) = U(r - 1, c) + U(r, c - 1) + U(r - 1, c - 1)
      const uint32_t left = c - 1 < r ? t.u[c - 1][r] : t.u[r][c - 1];
      t.u[r][c] = t.u[r - 1][c] + left + t.u[r - 1][c - 1];
    }
  }
  for (int r = 1; r < 14; ++r) t.u[r + 1][r] = t.u[r][r];
  return t;
}
alignas(64) constexpr PulseCounts kCounts = MakePulseCounts();
CELT_IN uint32_t Count(int n, int k) { return n < k ? kCounts.u[n][k] : kCounts.u[k][n]; }

// decode_pulses: y[n] and the sum of its squares. n >= 2, k >= 1.
CELT_IN uint32_t Pulses(Bits& b, int n, int k, int32_t* y) {
  int32_t* const all = y;
  {
    int j = 0;
    CELT_PLAIN
    for (; j + 4 <= n; j += 4) vst1q_s32(all + j, vdupq_n_s32(0));
    CELT_PLAIN
    for (; j < n; ++j) all[j] = 0;
  }
  uint32_t i = b.Uint(Count(n, k) + Count(n, k + 1));
  uint32_t squares = 0;
  CELT_PLAIN
  while (k > 1) {
    if (n == 2) {
      const uint32_t p = 2 * uint32_t(k) + 1;
      const int s = -int(i >= p);
      i -= p & uint32_t(s);
      const int before = k;
      k = int((i + 1) >> 1);
      if (k) i -= 2 * uint32_t(k) - 1;
      const int d = before - k;
      y[0] = (d + s) ^ s;
      const int s1 = -int(i);
      y[1] = (k + s1) ^ s1;
      return squares + uint32_t(d * d) + uint32_t(k * k);
    }
    const int before = k;
    uint32_t p;
    int s;
    if (k >= n) {
      const uint32_t* const row = kCounts.u[n];
      p = row[k + 1];
      s = -int(i >= p);
      i -= p & uint32_t(s);
      if (row[n] > i) {
        k = n;
        CELT_PLAIN
        do {
          p = kCounts.u[--k][n];
        } while (p > i);
      } else {
        CELT_PLAIN
        while ((p = row[k]) > i) --k;
      }
    } else {
      const uint32_t *const none = kCounts.u[k], *const some = kCounts.u[k + 1];
      const int64_t off = int64_t(i) - int64_t((uint64_t(none[n]) + some[n]) >> 1);
      const uint32_t need = 2 * uint32_t(off < 0 ? -off : off + 1);  // (at most U(k + 1, n) - U(k, n), or this place is not empty)
      const int before_run = n;
      uint32_t width;
      CELT_PLAIN
      while (need <= (width = some[n] - none[n])) --n;
      y += before_run - n;
      if (n == k) {  // (as many pulses as places: the way above)
        i = uint32_t(off + int64_t((uint64_t(none[n]) + none[n + 1]) >> 1));
        continue;
      }
      s = off < 0 ? 0 : -1;
      i = uint32_t(off < 0 ? off + int64_t(width >> 1) + int64_t(none[n]) : off - int64_t(width >> 1));
      CELT_PLAIN
      do {
        p = kCounts.u[--k][n];
      } while (p > i);
    }
    i -= p;
    const int d = before - k;
    *y++ = (d + s) ^ s;
    squares += uint32_t(d * d);
    --n;
  }
  if (k) {  // one pulse left: 0 to n - 1 are a 1 at that place, from there on a -1 from the last place back
    const uint32_t back = 2 * uint32_t(n) - 1 - i;
    y[i < back ? i : back] = i < uint32_t(n) ? 1 : -1;
    ++squares;
  }
  return squares;
}

// ---- the leaves' rotation (vq.c, exp_rotation) ----
// The rotation's cosines, kept for the packet: a function of (n, factor * k) alone.
struct Rotations {
  uint32_t key[64];
  float c[64], s[64];
  Rotations() { memset(key, 0, sizeof(key)); }
  CELT_IN int Get(int n, int fk) {
    const uint32_t k = uint32_t(n) << 16 | uint32_t(fk);  // (never 0)
    const int at = int((k * 0x9E3779B1u) >> 26);
    if (key[at] != k) [[unlikely]] Make(at, k, n, fk);
    return at;
  }
  CELT_APART void Make(int at, uint32_t k, int n, int fk) {
    const float gain = float(n) / float(n + fk);
    const float theta = gain * gain * 0.5f;
    c[at] = float(cos(double(theta * 1.5707964f)));
    s[at] = float(cos(double((1.0f - theta) * 1.5707964f)));
    key[at] = k;
  }
};

// Four blocks of len pulses side by side: scaled, turned, and stored as floats in their places. (Fewer than four: a block twice, which stores
// the same twice.)
CELT_APART void Rotate(float* const x[4], int len, int stride2, float32x4_t gain, float32x4_t c, float32x4_t s) {
  float32x4_t t[176];
  int j = 0;
  for (; j + 4 <= len; j += 4) {
    const int32x4_t a0 = vld1q_s32(reinterpret_cast<const int32_t*>(x[0] + j)), a1 = vld1q_s32(reinterpret_cast<const int32_t*>(x[1] + j));
    const int32x4_t a2 = vld1q_s32(reinterpret_cast<const int32_t*>(x[2] + j)), a3 = vld1q_s32(reinterpret_cast<const int32_t*>(x[3] + j));
    const int32x4_t b0 = vzip1q_s32(a0, a2), b1 = vzip2q_s32(a0, a2), b2 = vzip1q_s32(a1, a3), b3 = vzip2q_s32(a1, a3);
    t[j] = vmulq_f32(vcvtq_f32_s32(vzip1q_s32(b0, b2)), gain);
    t[j + 1] = vmulq_f32(vcvtq_f32_s32(vzip2q_s32(b0, b2)), gain);
    t[j + 2] = vmulq_f32(vcvtq_f32_s32(vzip1q_s32(b1, b3)), gain);
    t[j + 3] = vmulq_f32(vcvtq_f32_s32(vzip2q_s32(b1, b3)), gain);
  }
  CELT_PLAIN
  for (; j < len; ++j) {
    int32x4_t a = vld1q_dup_s32(reinterpret_cast<const int32_t*>(x[0] + j));
    a = vld1q_lane_s32(reinterpret_cast<const int32_t*>(x[1] + j), a, 1);
    a = vld1q_lane_s32(reinterpret_cast<const int32_t*>(x[2] + j), a, 2);
    a = vld1q_lane_s32(reinterpret_cast<const int32_t*>(x[3] + j), a, 3);
    t[j] = vmulq_f32(vcvtq_f32_s32(a), gain);
  }
  if (stride2) {  // exp_rotation1(x, len, stride2, s, c)
    const float32x4_t minus = vnegq_f32(c);
    for (int i = 0; i < len - stride2; ++i) {
      const float32x4_t x1 = t[i], x2 = t[i + stride2];
      t[i + stride2] = vfmaq_f32(vmulq_f32(c, x1), x2, s);
      t[i] = vfmaq_f32(vmulq_f32(minus, x2), x1, s);
    }
    for (int i = len - 2 * stride2 - 1; i >= 0; --i) {
      const float32x4_t x1 = t[i], x2 = t[i + stride2];
      t[i + stride2] = vfmaq_f32(vmulq_f32(c, x1), x2, s);
      t[i] = vfmaq_f32(vmulq_f32(minus, x2), x1, s);
    }
  }
  {  // exp_rotation1(x, len, 1, c, s)
    const float32x4_t minus = vnegq_f32(s);
    float32x4_t x1 = t[0];
    for (int i = 0; i < len - 1; ++i) {
      const float32x4_t x2 = t[i + 1];
      t[i] = vfmaq_f32(vmulq_f32(minus, x2), x1, c);
      x1 = vfmaq_f32(vmulq_f32(s, x1), x2, c);
    }
    t[len - 1] = x1;
    if (len >= 3) {
      float32x4_t x2 = t[len - 2];
      for (int i = len - 3; i >= 0; --i) {
        const float32x4_t y1 = t[i];
        t[i + 1] = vfmaq_f32(vmulq_f32(s, y1), x2, c);
        x2 = vfmaq_f32(vmulq_f32(minus, x2), y1, c);
      }
      t[0] = x2;
    }
  }
  j = 0;
  for (; j + 4 <= len; j += 4) {
    const float32x4_t b0 = vzip1q_f32(t[j], t[j + 2]), b1 = vzip2q_f32(t[j], t[j + 2]), b2 = vzip1q_f32(t[j + 1], t[j + 3]), b3 = vzip2q_f32(t[j + 1], t[j + 3]);
    vst1q_f32(x[0] + j, vzip1q_f32(b0, b2));
    vst1q_f32(x[1] + j, vzip2q_f32(b0, b2));
    vst1q_f32(x[2] + j, vzip1q_f32(b1, b3));
    vst1q_f32(x[3] + j, vzip2q_f32(b1, b3));
  }
  CELT_PLAIN
  for (; j < len; ++j) {
    vst1q_lane_f32(x[0] + j, t[j], 0);
    vst1q_lane_f32(x[1] + j, t[j], 1);
    vst1q_lane_f32(x[2] + j, t[j], 2);
    vst1q_lane_f32(x[3] + j, t[j], 3);
  }
}
CELT_IN int Stride2(int n, int stride) {
  if (n < 8 * stride) return 0;
  int s = 1;
  CELT_PLAIN
  while ((s * s + s) * stride + (stride >> 2) < n) ++s;
  return s;
}

// The leaves of one length without short blocks wait here until four are together.
constexpr std::array<uint8_t, 177> MakeBins() {
  std::array<uint8_t, 177> bins{};
  uint8_t next = 1;  // 0: a length no band is halved to
  for (int width : {1, 2, 4, 6, 8, 12, 18, 22})
    for (int n = width * kM, cut = 0; n >= 2 && cut <= 4; n >>= 1, ++cut) {
      if (!bins[size_t(n)]) bins[size_t(n)] = next++;
      if (n & 1) break;
    }
  return bins;
}
constexpr std::array<uint8_t, 177> kBin = MakeBins();
constexpr int BinCount() {
  int most = 0;
  for (uint8_t b : kBin) most = b > most ? b : most;
  return most + 1;
}
constexpr int kBins = BinCount();
struct Bins {
  uint8_t held[kBins];
  uint8_t length[kBins];
  float* x[kBins][4];
  float gain[kBins][4], c[kBins][4], s[kBins][4];
  Bins() { memset(held, 0, sizeof(held)); }
  CELT_IN void Add(float* at, int n, float g, float cosine, float sine) {
    const int b = kBin[n];
    const int k = held[b];
    x[b][k] = at;
    gain[b][k] = g;
    c[b][k] = cosine;
    s[b][k] = sine;
    length[b] = uint8_t(n);
    held[b] = uint8_t((k + 1) & 3);
    if (k == 3) Turn(b);
  }
  CELT_IN void Turn(int b) { Rotate(x[b], length[b], Stride2(length[b], 1), vld1q_f32(gain[b]), vld1q_f32(c[b]), vld1q_f32(s[b])); }
  void Rest() {
    CELT_PLAIN
    for (int b = 0; b < kBins; ++b) {
      const int k = held[b];
      if (!k) continue;
      CELT_PLAIN
      for (int i = k; i < 4; ++i) x[b][i] = x[b][0], gain[b][i] = gain[b][0], c[b][i] = c[b][0], s[b][i] = s[b][0];
      Turn(b);
    }
  }
};

// ---- the bands (bands.c) ----
struct Fold {  // a leaf without pulses: noise, or the band folded from
  uint16_t x;  // its place in both channels' bins
  int16_t low;  // its place in the lower band's; below 0: noise
  uint16_t n;
  float gain;
};
struct Band {
  uint16_t folds;      // the end of its part of Plan::fold
  uint16_t source;     // where in the lower bands' copy the fold starts
  int8_t change;       // tf_change
  uint8_t kind;        // 0: one channel (or two on their own), 1: mid and side
  uint8_t inverted;
  float mid;
};
struct Plan {
  uint32_t needed = 0;  // the bands whose copy is folded from later
  int dual_until = 0;   // the bands below it have two copies
  Band band[kBands];
  uint8_t masks[2 * kBands + 6];
  Fold fold[kMaxLeaves];
};

constexpr uint8_t kSpreadFactor[4] = {0, 15, 10, 5};

CELT_IN int Frac16(int a, int b) { return (16384 + int32_t(int16_t(a)) * int16_t(b)) >> 15; }
CELT_IN int BitexactCos(int x) {
  const int x2 = (4096 + x * x) >> 13;
  return 1 + (32767 - x2) + Frac16(x2, -7651 + Frac16(x2, 8277 + Frac16(-626, x2)));
}
CELT_IN int BitexactLog2tan(int isin, int icos) {
  const int lc = 32 - __builtin_clz(uint32_t(icos)), ls = 32 - __builtin_clz(uint32_t(isin));
  icos <<= 15 - lc;
  isin <<= 15 - ls;
  return (ls - lc) * 2048 + Frac16(isin, Frac16(isin, -2597) + 7932) - Frac16(icos, Frac16(icos, -2597) + 7932);
}
CELT_IN int Quality(int n, int b, int offset, int pulse_cap) {  // compute_qn
  static constexpr int16_t kExp2[8] = {16384, 17866, 19483, 21247, 23170, 25267, 27554, 30048};
  const int n2 = 2 * n - 1;
  int qb = (b + n2 * offset) / n2;
  const int most = b - pulse_cap - 32;
  qb = qb < most ? qb : most;
  qb = qb < 64 ? qb : 64;
  if (qb < 4) return 1;
  const int qn = kExp2[qb & 7] >> (14 - (qb >> 3));
  return (qn + 1) >> 1 << 1;
}
CELT_IN float SquareRoot(float v) {  // (sqrtf asks for a negative one and sets errno)
  float r;
  __asm__("fsqrt %s0, %s1" : "=w"(r) : "w"(v));
  return r;
}
CELT_IN int Root(uint32_t v) { return int(SquareRoot(float(v))); }  // isqrt32: exact below 2^24 (the test goes through all this file asks for)

struct Split {
  int mid, side, delta, theta;
};
CELT_APART Split SplitOf(int theta, int n) {
  if (theta == 0) return {32767, 0, -16384, 0};
  if (theta == 16384) return {0, 32767, 16384, 16384};
  const int mid = BitexactCos(theta), side = BitexactCos(16384 - theta);
  return {mid, side, Frac16((n - 1) << 7, BitexactLog2tan(side, mid)), theta};
}

// Everything the bands' bits say. The pulses go to their places in X (scaled and turned, or on their way to it in the bins); what is folded or
// noise is listed for Resynthesis.
struct Reader {
  const Tables& t;
  Bits b;
  float* X;
  Plan& plan;
  Bins& bins;
  Rotations& rotations;
  int spread;
  int folds = 0;
  int remaining = 0;

  struct Part {  // one half of a band, or all of it
    int x, bits;
    bool low;  // folds from the lower bands
    float gain;
    unsigned fill;
    bool gives;  // what it leaves over goes to the other half
  };

  CELT_IN unsigned Leaf(int x, int n, int bits, int B, int low, const uint8_t* cache, float gain, unsigned fill) {
    // bits2pulses: the last of the row's values below bits - 1, or the one after it where that is nearer
    const int most = cache[0], want = bits - 1;
    int q;
    if (want <= 0) {
      q = 0;
    } else {
      // the row: how many values it has, then the values; the places less one, so that the count is not one of them
      static constexpr uint8_t kPlaces[48] = {255, 0,  1,  2,  3,  4,  5,  6,  7,  8,  9,  10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22,
                                              23,  24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46};
      const uint8x16_t w = vdupq_n_u8(uint8_t(want < 255 ? want : 255)), m = vdupq_n_u8(uint8_t(most));
      uint8x16_t count = vdupq_n_u8(0);
      CELT_PLAIN
      for (int v = 0; v < 3; ++v) {
        count = vsubq_u8(count, vandq_u8(vcltq_u8(vld1q_u8(kPlaces + 16 * v), m), vcltq_u8(vld1q_u8(cache + 16 * v), w)));
      }
      const int lo = want > 255 ? most : vaddvq_u8(count);
      const int hi = lo < most ? lo + 1 : most;
      q = want - (lo == 0 ? -1 : cache[lo]) <= cache[hi] - want ? lo : hi;
    }
    int cost = q == 0 ? 0 : cache[q] + 1;
    remaining -= cost;
    CELT_PLAIN
    while (remaining < 0 && q > 0) [[unlikely]] {
      remaining += cost;
      --q;
      cost = q == 0 ? 0 : cache[q] + 1;
      remaining -= cost;
    }
    float* const at = X + x;
    if (q != 0) {
      const int k = q < 8 ? q : (8 + (q & 7)) << ((q >> 3) - 1);
      const uint32_t squares = Pulses(b, n, k, reinterpret_cast<int32_t*>(at));
      const float g = gain * (1.0f / SquareRoot(float(squares)));
      unsigned mask = 1;
      if (B > 1) {
        const int len = int(uint32_t(n) / uint32_t(B));
        mask = 0;
        CELT_PLAIN
        for (int i = 0; i < B; ++i) {
          int32_t any = 0;
          CELT_PLAIN
          for (int j = 0; j < len; ++j) any |= reinterpret_cast<const int32_t*>(at)[i * len + j];
          mask |= unsigned(any != 0) << i;
        }
      }
      int turns = spread;
      CELT_KEEP(turns);
      if (2 * k < n && turns != 0) {
        const int r = rotations.Get(n, kSpreadFactor[turns] * k);
        if (B == 1) {
          bins.Add(at, n, g, rotations.c[r], rotations.s[r]);
        } else {
          const int len = int(uint32_t(n) / uint32_t(B)), stride2 = Stride2(n, B);
          CELT_PLAIN
          for (int i = 0; i < B; i += 4) {
            float* const lanes[4] = {at + i * len, at + (i + 1) * len, at + (B > 2 ? i + 2 : 0) * len, at + (B > 2 ? i + 3 : 1) * len};
            Rotate(lanes, len, stride2, vdupq_n_f32(g), vdupq_n_f32(rotations.c[r]), vdupq_n_f32(rotations.s[r]));
          }
        }
      } else {
        int j = 0;
        CELT_PLAIN
        for (; j + 4 <= n; j += 4) vst1q_f32(at + j, vmulq_n_f32(vcvtq_f32_s32(vld1q_s32(reinterpret_cast<const int32_t*>(at + j))), g));
        CELT_PLAIN
        for (; j < n; ++j) at[j] = float(reinterpret_cast<const int32_t*>(at)[j]) * g;
      }
      return mask;
    }
    const unsigned mask = (1u << B) - 1;
    fill &= mask;
    if (!fill) {
      memset(at, 0, size_t(n) * 4);
      return 0;
    }
    plan.fold[folds++] = {uint16_t(x), int16_t(low), uint16_t(n), gain};
    return low < 0 ? mask : fill;
  }

  // quant_partition: a band, halved while it has more bits than one codeword takes. The halves still to do wait on a stack.
  CELT_IN unsigned Partition(int i, int x, int n, int bits, int B, int low, float gain, unsigned fill) {
    struct Later {
      int x, n, bits, B, low, lm, shift;
      unsigned fill;
      float gain;
      int first_bits, remaining_before;
      bool gives;  // the first half's bits left over go to this one
    } stack[4];
    int depth = 0, lm = kLM, shift = 0;
    unsigned masks = 0;
    const int16_t* const index = t.mode->cache.index;
    const int log_n = t.mode->logN[i];
    for (;;) {
      const uint8_t* cache;
      for (;;) {
        cache = t.cache_bits + index[(lm + 1) * kBands + i];
        if (lm == -1 || bits <= cache[cache[0]] + 12 || n <= 2) break;
        // compute_theta
        n >>= 1;
        --lm;
        const int B0 = B;
        if (B == 1) fill = (fill & 1) | (fill << 1);
        B = (B + 1) >> 1;
        const int pulse_cap = log_n + lm * 8;
        const int qn = Quality(n, bits, (pulse_cap >> 1) - 4, pulse_cap);
        int theta = 0, spent = 0;
        if (qn != 1) {
          const int tell = b.TellFrac();
          if (B0 > 1) {
            theta = int(b.Uint(uint32_t(qn + 1)));
          } else {
            const int half = qn >> 1;
            const uint32_t total = uint32_t((half + 1) * (half + 1));
            uint32_t ext;
            const int m = int(b.Symbol(total, ext));
            int size, from;
            if (m < half * (half + 1) >> 1) {
              theta = (Root(8 * uint32_t(m) + 1) - 1) >> 1;
              size = theta + 1;
              from = theta * (theta + 1) >> 1;
            } else {
              theta = (2 * (qn + 1) - Root(8 * (total - uint32_t(m) - 1) + 1)) >> 1;
              size = qn + 1 - theta;
              from = int(total) - ((qn + 1 - theta) * (qn + 2 - theta) >> 1);
            }
            b.Update(ext, uint32_t(from), uint32_t(from + size), total);
          }
          theta = int(uint32_t(theta) * 16384 / uint32_t(qn));
          spent = b.TellFrac() - tell;
        }
        bits -= spent;
        const Split split = SplitOf(theta, n);
        if (theta == 0) {
          fill &= (1u << B) - 1;
        } else if (theta == 16384) {
          fill &= ((1u << B) - 1) << B;
        }
        int delta = split.delta;
        if (B0 > 1 && (theta & 0x3FFF)) {
          if (theta > 8192) {
            delta -= delta >> (4 - lm);
          } else {
            delta += n << 3 >> (5 - lm);
            delta = delta < 0 ? delta : 0;
          }
        }
        int mid_bits = (bits - delta) / 2;
        mid_bits = mid_bits < bits ? mid_bits : bits;
        mid_bits = mid_bits > 0 ? mid_bits : 0;
        const int side_bits = bits - mid_bits;
        remaining -= spent;
        const float mid = gain * (float(split.mid) * (1.0f / 32768)), side = gain * (float(split.side) * (1.0f / 32768));
        const int low_side = low < 0 ? low : low + n;
        Later& later = stack[depth++];
        later.n = n;
        later.B = B;
        later.lm = lm;
        later.remaining_before = remaining;
        if (mid_bits >= side_bits) {
          later.x = x + n;
          later.bits = side_bits;
          later.low = low_side;
          later.shift = shift + (B0 >> 1);
          later.fill = fill >> B;
          later.gain = side;
          later.first_bits = mid_bits;
          later.gives = theta != 0;
          bits = mid_bits;
          gain = mid;
        } else {
          later.x = x;
          later.bits = mid_bits;
          later.low = low;
          later.shift = shift;
          later.fill = fill;
          later.gain = mid;
          later.first_bits = side_bits;
          later.gives = theta != 16384;
          x += n;
          bits = side_bits;
          low = low_side;
          shift += B0 >> 1;
          fill >>= B;
          gain = side;
        }
      }
      masks |= Leaf(x, n, bits, B, low, cache, gain, fill) << shift;
      if (!depth) return masks;
      const Later& next = stack[--depth];
      x = next.x;
      n = next.n;
      B = next.B;
      low = next.low;
      lm = next.lm;
      shift = next.shift;
      fill = next.fill;
      gain = next.gain;
      const int over = next.first_bits - (next.remaining_before - remaining);
      bits = next.bits + (over > 24 && next.gives ? over - 24 : 0);
    }
  }

  // quant_band without its samples
  CELT_APART unsigned Quant(int i, const Part& part, int n, int B, int change) {
    unsigned fill = part.fill;
    static constexpr uint8_t kInterleave[16] = {0, 1, 1, 1, 2, 3, 3, 3, 2, 3, 3, 3, 2, 3, 3, 3};
    static constexpr uint8_t kDeinterleave[16] = {0x00, 0x03, 0x0C, 0x0F, 0x30, 0x33, 0x3C, 0x3F, 0xC0, 0xC3, 0xCC, 0xCF, 0xF0, 0xF3, 0xFC, 0xFF};
    int divide = 0;
    const int recombine = change > 0 ? change : 0;
    int each = n / B;
    CELT_PLAIN
    for (int k = 0; k < recombine; ++k) fill = unsigned(kInterleave[fill & 15] | kInterleave[fill >> 4] << 2);
    B >>= recombine;
    each <<= recombine;
    CELT_PLAIN
    while (!(each & 1) && change < 0) {
      fill |= fill << B;
      B <<= 1;
      each >>= 1;
      ++divide;
      ++change;
    }
    unsigned masks = Partition(i, part.x, n, part.bits, B, part.low ? 0 : -1, part.gain, fill);
    CELT_PLAIN
    for (int k = 0; k < divide; ++k) {
      B >>= 1;
      masks |= masks >> B;
    }
    CELT_PLAIN
    for (int k = 0; k < recombine; ++k) masks = kDeinterleave[masks];
    B <<= recombine;
    return masks & ((1u << B) - 1);
  }

  // quant_all_bands without its samples
  CELT_APART void Bands(int end, int C, int B, const Allocation& a, const int* changes, int total_bits, int disable_inv) {
    const int16_t* const edges = t.mode->eBands;
    int balance = a.balance, dual = a.dual, lower = 0;
    bool update_lower = true;
    uint8_t* const masks = plan.masks;
    plan.dual_until = dual ? a.intensity : 0;
    CELT_PLAIN
    for (int i = 0; i < end; ++i) {
      CELT_KEEP(B);
      CELT_KEEP(C);
      CELT_KEEP(dual);
      const int from = kM * edges[i], n = kM * edges[i + 1] - from;
      const int tell = Eighths(b);
      if (i) balance -= tell;
      remaining = total_bits - tell - 1;
      int bits = 0;
      if (i < a.coded) {
        const int share = balance / (a.coded - i < 3 ? a.coded - i : 3);
        bits = a.bits[i] + share;
        bits = bits < remaining + 1 ? bits : remaining + 1;
        bits = bits < 16383 ? bits : 16383;
        bits = bits > 0 ? bits : 0;
      }
      if ((from - n >= 0 || i == 1) && (update_lower || lower == 0)) lower = i;
      const int change = changes[i];
      Band& band = plan.band[i];
      band.change = int8_t(change);
      band.kind = 0;
      bool folds_low = false;
      unsigned x_mask, y_mask;
      uint32_t bands = 0;
      int turns = spread;
      CELT_KEEP(turns);
      if (lower != 0 && (turns != 3 || B > 1 || change < 0)) {
        folds_low = true;
        const int source = kM * edges[lower] - n > 0 ? kM * edges[lower] - n : 0;
        band.source = uint16_t(source);
        int first = lower;
        CELT_PLAIN
        while (kM * edges[--first] > source) {
        }
        int last = lower - 1;
        CELT_PLAIN
        while (++last < i && kM * edges[last] < source + n) {
        }
        x_mask = y_mask = 0;
        CELT_PLAIN
        for (int k = first; k < last; ++k) {
          x_mask |= masks[k * C];
          y_mask |= masks[k * C + C - 1];
        }
        bands = (1u << last) - (1u << first);
      } else {
        x_mask = y_mask = (1u << B) - 1;
      }
      if (dual && i == a.intensity) dual = 0;
      const int before = folds;
      // the band's one or two halves, in the order they are read
      Part part[2];
      part[0] = {from, bits, folds_low, 1.0f, x_mask | y_mask, false};
      int parts = 1;
      if (dual) {
        part[0].bits = bits / 2;
        part[0].fill = x_mask;
        part[1] = {kN + from, bits / 2, folds_low, 1.0f, y_mask, false};
        parts = 2;
      } else if (C == 2) {
        Stereo(i, from, n, B, i >= a.intensity, disable_inv, band, part);
        parts = 2;
      }
      unsigned done[2] = {0, 0};
      CELT_PLAIN
      for (int k = 0; k < parts; ++k) {
        const int left = remaining;
        done[k] = Quant(i, part[k], n, B, change);
        const int over = part[k].bits - (left - remaining);
        if (part[k].gives && over > 24) part[1].bits += over - 24;
      }
      if (dual) {
        x_mask = done[0];
        y_mask = done[1];
      } else {
        x_mask = y_mask = done[0] | done[1];
      }
      CELT_PLAIN
      for (int k = before; k < folds; ++k) {
        if (plan.fold[k].low >= 0) {
          plan.needed |= bands;
          break;
        }
      }
      band.folds = uint16_t(folds);
      masks[i * C] = uint8_t(x_mask);
      masks[i * C + C - 1] = uint8_t(y_mask);
      balance += a.bits[i] + tell;
      update_lower = bits > n << 3;
    }
  }

  // quant_band_stereo without its samples (n is 8 at least): the band's bits shared out to the middle and the side
  CELT_IN void Stereo(int i, int x, int n, int B, bool intensity, int disable_inv, Band& band, Part* part) {
    int bits = part[0].bits;
    unsigned fill = part[0].fill;
    const int pulse_cap = t.mode->logN[i] + kLM * 8;
    const int qn = intensity ? 1 : Quality(n, bits, (pulse_cap >> 1) - 4, pulse_cap);
    const int tell = Eighths(b);
    int theta = 0;
    band.kind = 1;
    band.inverted = 0;
    if (qn != 1) {
      const int x0 = qn / 2;
      const uint32_t total = uint32_t(3 * (x0 + 1) + x0);
      uint32_t ext;
      const int s = int(b.Symbol(total, ext));
      const int edge = (x0 + 1) * 3;
      theta = s < edge ? s / 3 : x0 + 1 + (s - edge);
      const int from = theta <= x0 ? 3 * theta : theta - 1 - x0 + edge;
      b.Update(ext, uint32_t(from), uint32_t(from + (theta <= x0 ? 3 : 1)), total);
      theta = int(uint32_t(theta) * 16384 / uint32_t(qn));
    } else if (bits > 16 && remaining > 16) {
      const int inverted = Flag(b, 2);
      band.inverted = uint8_t(disable_inv ? 0 : inverted);
    }
    const int spent = Eighths(b) - tell;
    bits -= spent;
    remaining -= spent;
    const Split split = SplitOf(theta, n);
    if (theta == 0) {
      fill &= (1u << B) - 1;
    } else if (theta == 16384) {
      fill &= ((1u << B) - 1) << B;
    }
    band.mid = (1.0f / 32768) * float(split.mid);
    const float side = (1.0f / 32768) * float(split.side);
    int mid_bits = (bits - split.delta) / 2;
    mid_bits = mid_bits < bits ? mid_bits : bits;
    mid_bits = mid_bits > 0 ? mid_bits : 0;
    const int side_bits = bits - mid_bits;
    const bool side_first = mid_bits < side_bits;
    part[side_first] = {x, mid_bits, part[0].low, 1.0f, fill, theta != 0};
    part[!side_first] = {kN + x, side_bits, false, side, fill >> B, theta != 16384};
    part[1].gives = false;
  }
};

// ---- the bands' samples ----
constexpr float kHalfRoot = 0.70710678f;

CELT_IN void HaarPair(float32x4_t& a, float32x4_t& b) {
  const float32x4_t k = vdupq_n_f32(kHalfRoot);
  const float32x4_t t = vmulq_f32(b, k), u = vmulq_f32(b, vnegq_f32(k));
  b = vfmaq_f32(u, a, k);
  a = vfmaq_f32(t, a, k);
}
// haar1: from x to y (which may be x). n is a multiple of 2 * stride, and of 8.
CELT_APART void Haar(const float* x, float* y, int n, int stride) {
  if (stride == 1) {
    for (int j = 0; j < n; j += 8) {
      const float32x4_t p = vld1q_f32(x + j), q = vld1q_f32(x + j + 4);
      float32x4_t a = vuzp1q_f32(p, q), b = vuzp2q_f32(p, q);
      HaarPair(a, b);
      vst1q_f32(y + j, vzip1q_f32(a, b));
      vst1q_f32(y + j + 4, vzip2q_f32(a, b));
    }
  } else if (stride == 2) {
    for (int j = 0; j < n; j += 8) {
      const float64x2_t p = vreinterpretq_f64_f32(vld1q_f32(x + j)), q = vreinterpretq_f64_f32(vld1q_f32(x + j + 4));
      float32x4_t a = vreinterpretq_f32_f64(vzip1q_f64(p, q)), b = vreinterpretq_f32_f64(vzip2q_f64(p, q));
      HaarPair(a, b);
      vst1q_f32(y + j, vreinterpretq_f32_f64(vzip1q_f64(vreinterpretq_f64_f32(a), vreinterpretq_f64_f32(b))));
      vst1q_f32(y + j + 4, vreinterpretq_f32_f64(vzip2q_f64(vreinterpretq_f64_f32(a), vreinterpretq_f64_f32(b))));
    }
  } else {
    for (int j = 0; j < n; j += 2 * stride) {
      for (int i = 0; i < stride; i += 4) {
        float32x4_t a = vld1q_f32(x + j + i), b = vld1q_f32(x + j + stride + i);
        HaarPair(a, b);
        vst1q_f32(y + j + i, a);
        vst1q_f32(y + j + stride + i, b);
      }
    }
  }
}
constexpr uint8_t kOrder[] = {1, 0, 3, 0, 2, 1, 7, 0, 4, 3, 6, 1, 5, 2, 15, 0, 8, 7, 12, 3, 11, 4, 14, 1, 9, 6, 13, 2, 10, 5};  // ordery_table
// deinterleave_hadamard, from x to y
CELT_APART void Deinterleave(const float* x, float* y, int each, int stride, bool hadamard) {
  const uint8_t* const order = kOrder + stride - 2;
  CELT_PLAIN
  for (int i = 0; i < stride; ++i) {
    float* const to = y + (hadamard ? order[i] : i) * each;
    const float* from = x + i;
    CELT_PLAIN
    for (int j = 0; j < each; ++j, from += stride) to[j] = *from;
  }
}
// interleave_hadamard, from x to y
CELT_APART void Interleave(const float* x, float* y, int each, int stride, bool hadamard) {
  const uint8_t* const order = kOrder + stride - 2;
  CELT_PLAIN
  for (int i = 0; i < stride; ++i) {
    const float* const from = x + (hadamard ? order[i] : i) * each;
    float* to = y + i;
    CELT_PLAIN
    for (int j = 0; j < each; ++j, to += stride) *to = from[j];
  }
}

// A leaf without pulses, and renormalise_vector
CELT_APART uint32_t FoldLeaf(float* x, const float* low, int n, float gain, uint32_t seed) {
  constexpr uint32_t kA = 1664525, kC = 1013904223;
  constexpr uint32_t kA2 = kA * kA, kA3 = kA2 * kA, kA4 = kA3 * kA, kC2 = kC * kA + kC, kC3 = kC2 * kA + kC, kC4 = kC3 * kA + kC;
  static constexpr uint32_t kFirstA[4] = {kA, kA2, kA3, kA4}, kFirstC[4] = {kC, kC2, kC3, kC4};
  uint32x4_t s = vmlaq_n_u32(vld1q_u32(kFirstC), vld1q_u32(kFirstA), seed);
  const uint32x4_t a4 = vdupq_n_u32(kA4), c4 = vdupq_n_u32(kC4);
  float32x4_t sum = vdupq_n_f32(0);
  const float32x4_t step = vdupq_n_f32(1.0f / 256);
  int j = 0;
  for (; j + 4 <= n; j += 4) {
    float32x4_t v;
    if (low) {
      // + 1/256 where bit 15 is set, else -
      const uint32x4_t sign = vandq_u32(vshlq_n_u32(vmvnq_u32(s), 16), vdupq_n_u32(0x80000000u));
      v = vaddq_f32(vld1q_f32(low + j), vreinterpretq_f32_u32(vorrq_u32(vreinterpretq_u32_f32(step), sign)));
    } else {
      v = vcvtq_f32_s32(vshrq_n_s32(vreinterpretq_s32_u32(s), 20));
    }
    vst1q_f32(x + j, v);
    sum = vfmaq_f32(sum, v, v);
    s = vmlaq_u32(c4, s, a4);
  }
  const float32x2_t two = vadd_f32(vget_high_f32(sum), vget_low_f32(sum));
  float energy = vpadds_f32(two);
  uint32_t last = seed;
  if (j < n) {
    uint32_t lanes[4];
    vst1q_u32(lanes, s);
    CELT_PLAIN
    for (int k = 0; j < n; ++j, ++k) {
      const float v = low ? low[j] + (lanes[k] & 0x8000 ? 1.0f / 256 : -1.0f / 256) : float(int32_t(lanes[k]) >> 20);
      x[j] = v;
      energy = __builtin_fmaf(v, v, energy);
      last = lanes[k];
    }
  } else {
    // the seed of the last sample: one step back from the next one's
    constexpr uint32_t kBack = [] {  // A's inverse modulo 2^32
      uint32_t v = kA;
      for (int i = 0; i < 5; ++i) v *= 2 - kA * v;
      return v;
    }();
    last = (vgetq_lane_u32(s, 0) - kC) * kBack;
  }
  const float g = (1.0f / SquareRoot(energy + 1e-15f)) * gain;
  j = 0;
  CELT_PLAIN
  for (; j + 4 <= n; j += 4) vst1q_f32(x + j, vmulq_n_f32(vld1q_f32(x + j), g));
  CELT_PLAIN
  for (; j < n; ++j) x[j] *= g;
  return last;
}

// stereo_merge and the side's sign
CELT_IN void Merge(float* x, float* y, float mid, int n, bool inverted) {
  float32x4_t xy = vdupq_n_f32(0), yy = xy;
  for (int j = 0; j < n; j += 4) {
    const float32x4_t a = vld1q_f32(x + j), b = vld1q_f32(y + j);
    xy = vfmaq_f32(xy, b, a);
    yy = vfmaq_f32(yy, b, b);
  }
  const float cross = vpadds_f32(vadd_f32(vget_high_f32(xy), vget_low_f32(xy))) * mid;
  const float side = vpadds_f32(vadd_f32(vget_high_f32(yy), vget_low_f32(yy)));
  const float both = __builtin_fmaf(mid, mid, side);
  const float left = both - (cross + cross), right = both + (cross + cross);
  if (right < 6e-4f || left < 6e-4f) [[unlikely]] {
    const uint32x4_t sign = vdupq_n_u32(inverted ? 0x80000000u : 0);
    for (int j = 0; j < n; j += 4) vst1q_f32(y + j, vreinterpretq_f32_u32(veorq_u32(vreinterpretq_u32_f32(vld1q_f32(x + j)), sign)));
    return;
  }
  const float left_gain = 1.0f / SquareRoot(left), right_gain = 1.0f / SquareRoot(right);
  const float32x4_t m = vdupq_n_f32(mid), lg = vdupq_n_f32(left_gain), rg = vdupq_n_f32(inverted ? -right_gain : right_gain);
  for (int j = 0; j < n; j += 4) {
    const float32x4_t a = vld1q_f32(x + j), b = vld1q_f32(y + j);
    vst1q_f32(x + j, vmulq_f32(vfmaq_f32(vnegq_f32(b), a, m), lg));
    vst1q_f32(y + j, vmulq_f32(vfmaq_f32(b, a, m), rg));
  }
}

// quant_band's samples after its leaves: the leaves' order and the changes of resolution undone
CELT_IN void Unfold(float* x, float* scratch, int n, int B, int change) {
  const bool long_blocks = B == 1;
  const int recombine = change > 0 ? change : 0;
  int each = int(uint32_t(n) / uint32_t(B)), divide = 0;
  B >>= recombine;
  each <<= recombine;
  CELT_PLAIN
  while (!(each & 1) && change < 0) {
    B <<= 1;
    each >>= 1;
    ++divide;
    ++change;
  }
  const float* now = x;
  if (B > 1) {
    Interleave(x, scratch, each >> recombine, B << recombine, long_blocks);
    now = scratch;
  }
  CELT_PLAIN
  for (int k = 0; k < divide; ++k) {
    B >>= 1;
    each <<= 1;
    Haar(now, x, each * B, B);
    now = x;
  }
  CELT_PLAIN
  for (int k = 0; k < recombine; ++k) {
    Haar(now, x, n, 1 << k);
    now = x;
  }
  if (now != x) memcpy(x, now, size_t(n) * 4);
}
// what a fold reads: the lower band in the order of this band's leaves
CELT_IN const float* FoldSource(const float* low, float* scratch, float* scratch2, int n, int B, int change) {
  const bool long_blocks = B == 1;
  const int recombine = change > 0 ? change : 0;
  int each = n / B;
  CELT_PLAIN
  for (int k = 0; k < recombine; ++k) {
    Haar(low, scratch, n, 1 << k);
    low = scratch;
  }
  B >>= recombine;
  each <<= recombine;
  CELT_PLAIN
  while (!(each & 1) && change < 0) {
    Haar(low, scratch, each * B, B);
    low = scratch;
    B <<= 1;
    each >>= 1;
    ++change;
  }
  if (B > 1) {
    Deinterleave(low, scratch2, each >> recombine, B << recombine, long_blocks);
    low = scratch2;
  }
  return low;
}

CELT_APART uint32_t Resynthesis(const Plan& plan, const int16_t* edges, int end, int C, int B, float* X, uint32_t seed) {
  alignas(16) float copy[2][78 * kM], scratch[176], scratch2[176];
  int fold = 0;
  CELT_PLAIN
  for (int i = 0; i < end; ++i) {
    const Band& band = plan.band[i];
    const int from = kM * edges[i], n = kM * edges[i + 1] - from;
    if (plan.dual_until == i && i) {  // from here on the two copies are one, their mean
      CELT_PLAIN
      for (int k = 0; k < i; ++k) {
        if (!(plan.needed >> k & 1)) continue;
        CELT_PLAIN
        for (int j = kM * edges[k]; j < kM * edges[k + 1]; j += 4)
          vst1q_f32(copy[0] + j, vmulq_n_f32(vaddq_f32(vld1q_f32(copy[0] + j), vld1q_f32(copy[1] + j)), 0.5f));
      }
    }
    const bool dual = i < plan.dual_until;
    const float* low = nullptr;
    int low_of = -1;
    CELT_PLAIN
    for (; fold < band.folds; ++fold) {
      const Fold& f = plan.fold[fold];
      const float* source = nullptr;
      if (f.low >= 0) {
        const int channel = f.x >= kN;
        if (low_of != channel) {
          low = FoldSource(copy[dual ? channel : 0] + band.source, scratch, scratch2, n, B, band.change);
          low_of = channel;
        }
        source = low + f.low;
      }
      seed = FoldLeaf(X + f.x, source, f.n, f.gain, seed);
    }
    if (B > 1 || band.change != 0) {
      CELT_PLAIN
      for (int c = 0; c < C; ++c) Unfold(X + c * kN + from, scratch, n, B, band.change);
    }
    if (plan.needed >> i & 1) {
      const float32x4_t root = vdupq_n_f32(SquareRoot(float(n)));
      CELT_PLAIN
      for (int c = 0; c <= int(dual); ++c)
        CELT_PLAIN
        for (int j = from; j < from + n; j += 4) vst1q_f32(copy[c] + j, vmulq_f32(vld1q_f32(X + c * kN + j), root));
    }
    if (band.kind == 1) Merge(X + from, X + kN + from, band.mid, n, band.inverted);
  }
  return seed;
}

// ---- the transform (mdct.c, kiss_fft.c, denormalise_bands) ----
struct C4 {
  float32x4_t r, i;
};
CELT_IN C4 Add(C4 a, C4 b) { return {vaddq_f32(a.r, b.r), vaddq_f32(a.i, b.i)}; }
CELT_IN C4 Sub(C4 a, C4 b) { return {vsubq_f32(a.r, b.r), vsubq_f32(a.i, b.i)}; }
CELT_IN C4 Times(C4 a, float32x4_t tr, float32x4_t ti) { return {vfmaq_f32(vnegq_f32(vmulq_f32(a.i, ti)), a.r, tr), vfmaq_f32(vmulq_f32(a.i, tr), a.r, ti)}; }
template <int kR>
CELT_IN C4 TimesLane(C4 a, float32x4_t t) {
  return {vfmaq_laneq_f32(vnegq_f32(vmulq_laneq_f32(a.i, t, kR + 1)), a.r, t, kR), vfmaq_laneq_f32(vmulq_laneq_f32(a.i, t, kR), a.r, t, kR + 1)};
}
CELT_IN C4 Load(const float* r, const float* i) { return {vld1q_f32(r), vld1q_f32(i)}; }
CELT_IN void Store(float* r, float* i, C4 v) {
  vst1q_f32(r, v.r);
  vst1q_f32(i, v.i);
}
CELT_IN void Transpose(float32x4_t& a, float32x4_t& b, float32x4_t& c, float32x4_t& d) {
  const float32x4_t x = vzip1q_f32(a, c), y = vzip2q_f32(a, c), z = vzip1q_f32(b, d), w = vzip2q_f32(b, d);
  a = vzip1q_f32(x, z);
  b = vzip2q_f32(x, z);
  c = vzip1q_f32(y, w);
  d = vzip2q_f32(y, w);
}
CELT_IN float32x4_t Reversed(float32x4_t v) {
  v = vrev64q_f32(v);
  return vextq_f32(v, v, 2);
}
// the first radix 4 stage: f[0..3] in, f[0..3] out
CELT_IN void First4(C4& f0, C4& f1, C4& f2, C4& f3) {
  const C4 s0 = Sub(f0, f2), a = Add(f0, f2), b = Add(f1, f3), s1 = Sub(f1, f3);
  f2 = Sub(a, b);
  f0 = Add(a, b);
  f1 = {vaddq_f32(s0.r, s1.i), vsubq_f32(s0.i, s1.r)};
  f3 = {vsubq_f32(s0.r, s1.i), vaddq_f32(s0.i, s1.r)};
}
CELT_IN void Radix3(C4& f0, C4& f1, C4& f2, C4 s1, C4 s2, float32x4_t e) {
  const C4 s3 = Add(s1, s2), s0 = Sub(s1, s2);
  const float32x4_t half = vdupq_n_f32(0.5f);
  const float32x4_t mr = vfmsq_f32(f0.r, s3.r, half), mi = vfmsq_f32(f0.i, s3.i, half);
  f0 = Add(f0, s3);
  f2 = {vfmaq_f32(mr, s0.i, e), vfmsq_f32(mi, s0.r, e)};
  f1 = {vfmsq_f32(mr, s0.i, e), vfmaq_f32(mi, s0.r, e)};
}
CELT_IN void Radix5(C4& f0, C4& f1, C4& f2, C4& f3, C4& f4, C4 s1, C4 s2, C4 s3, C4 s4, float32x4_t a) {  // a: ya.r, ya.i, yb.r, yb.i
  const C4 s7 = Add(s1, s4), s10 = Sub(s1, s4), s8 = Add(s2, s3), s9 = Sub(s2, s3);
  const C4 s5 = {vaddq_f32(f0.r, vfmaq_laneq_f32(vmulq_laneq_f32(s8.r, a, 2), s7.r, a, 0)), vaddq_f32(f0.i, vfmaq_laneq_f32(vmulq_laneq_f32(s8.i, a, 2), s7.i, a, 0))};
  const C4 s11 = {vaddq_f32(f0.r, vfmaq_laneq_f32(vmulq_laneq_f32(s8.r, a, 0), s7.r, a, 2)), vaddq_f32(f0.i, vfmaq_laneq_f32(vmulq_laneq_f32(s8.i, a, 0), s7.i, a, 2))};
  f0 = Add(f0, Add(s7, s8));
  const float32x4_t s6 = vfmaq_laneq_f32(vmulq_laneq_f32(s9.i, a, 3), s10.i, a, 1), u = vfmaq_laneq_f32(vmulq_laneq_f32(s9.r, a, 3), s10.r, a, 1);
  f1 = {vsubq_f32(s5.r, s6), vaddq_f32(s5.i, u)};
  f4 = {vaddq_f32(s5.r, s6), vsubq_f32(s5.i, u)};
  const C4 s12 = {vfmaq_laneq_f32(vnegq_f32(vmulq_laneq_f32(s10.i, a, 3)), s9.i, a, 1), vfmaq_laneq_f32(vnegq_f32(vmulq_laneq_f32(s9.r, a, 1)), s10.r, a, 3)};
  f2 = Add(s11, s12);
  f3 = Sub(s11, s12);
}

// The 480-point transform with the rotation before it: even[i] is bin 2 i, odd[i] bin 959 - 2 i. zr, zi: the spectrum's halves.
CELT_APART void LongTransform(const Tables& t, const float* even, const float* odd, float* zr, float* zi) {
  const float* const trig = t.mode->mdct.trig;
  // the rotation and the stages of 4 and 2: eight inputs 60 apart make eight neighbours
  static constexpr uint32_t kSignR[4] = {0, 0, 0, 0x80000000u}, kSignI[4] = {0, 0x80000000u, 0, 0}, kSignT[4] = {0, 0, 0x80000000u, 0x80000000u};
  static constexpr uint32_t kOdd[4] = {0, ~0u, 0, ~0u}, kHigh[4] = {0, 0, ~0u, ~0u};
  static constexpr float kTurn[4] = {1, kHalfRoot, 1, kHalfRoot};
  for (int i = 0; i < 60; i += 4) {
    C4 f[8];
    for (int k = 0; k < 8; ++k) {  // (k: the input at i + 60 k)
      const int at = i + 60 * k;
      const float32x4_t x1 = vld1q_f32(even + at), x2 = vld1q_f32(odd + at), a = vld1q_f32(trig + at), b = vld1q_f32(trig + 480 + at);
      f[k] = {vfmaq_f32(vnegq_f32(vmulq_f32(x2, b)), x1, a), vfmaq_f32(vmulq_f32(x1, b), x2, a)};
    }
    First4(f[0], f[2], f[4], f[6]);
    First4(f[1], f[3], f[5], f[7]);
    Transpose(f[0].r, f[2].r, f[4].r, f[6].r);
    Transpose(f[0].i, f[2].i, f[4].i, f[6].i);
    Transpose(f[1].r, f[3].r, f[5].r, f[7].r);
    Transpose(f[1].i, f[3].i, f[5].i, f[7].i);
    const uint32x4_t sign_r = vld1q_u32(kSignR), sign_i = vld1q_u32(kSignI), sign_t = vld1q_u32(kSignT), is_odd = vld1q_u32(kOdd), high = vld1q_u32(kHigh);
    const float32x4_t turn = vld1q_f32(kTurn);
    for (int l = 0; l < 4; ++l) {
      const C4 a = f[2 * l], b = f[2 * l + 1];
      // b turned by 0, 1, 2 and 3 eighths (the factor of the odd ones in the fused step): (r, i), (r + i, i - r), (i, -r), (i - r, -(i + r))
      const auto flip = [](float32x4_t v, uint32x4_t s) { return vreinterpretq_f32_u32(veorq_u32(vreinterpretq_u32_f32(v), s)); };
      const float32x4_t both_r = vaddq_f32(b.i, flip(b.r, sign_r)), both_i = vaddq_f32(b.i, flip(b.r, sign_i));
      const float32x4_t tr = vbslq_f32(is_odd, both_r, vbslq_f32(high, b.i, b.r)), ti = flip(vbslq_f32(is_odd, both_i, vbslq_f32(high, b.r, b.i)), sign_t);
      float *const r = zr + t.first[i + l], *const m = zi + t.first[i + l];
      vst1q_f32(r, vfmaq_f32(a.r, tr, turn));
      vst1q_f32(m, vfmaq_f32(a.i, ti, turn));
      vst1q_f32(r + 4, vfmsq_f32(a.r, tr, turn));
      vst1q_f32(m + 4, vfmsq_f32(a.i, ti, turn));
    }
  }
  for (int g = 0; g < 480; g += 32) {
    for (int j = 0; j < 8; j += 4) {
      float *const r = zr + g + j, *const m = zi + g + j;
      const float* const w = t.long4 + j * 6;
      const C4 f0 = Load(r, m), s0 = Times(Load(r + 8, m + 8), vld1q_f32(w), vld1q_f32(w + 4)), s1 = Times(Load(r + 16, m + 16), vld1q_f32(w + 8), vld1q_f32(w + 12)),
               s2 = Times(Load(r + 24, m + 24), vld1q_f32(w + 16), vld1q_f32(w + 20));
      const C4 s5 = Sub(f0, s1), a = Add(f0, s1), s3 = Add(s0, s2), s4 = Sub(s0, s2);
      Store(r + 16, m + 16, Sub(a, s3));
      Store(r, m, Add(a, s3));
      Store(r + 8, m + 8, {vaddq_f32(s5.r, s4.i), vsubq_f32(s5.i, s4.r)});
      Store(r + 24, m + 24, {vsubq_f32(s5.r, s4.i), vaddq_f32(s5.i, s4.r)});
    }
  }
  const float32x4_t e = vdupq_n_f32(t.e3);
  for (int g = 0; g < 480; g += 96) {
    for (int j = 0; j < 32; j += 4) {
      float *const r = zr + g + j, *const m = zi + g + j;
      const float* const w = t.long3 + j * 4;
      C4 f0 = Load(r, m), f1, f2;
      Radix3(f0, f1, f2, Times(Load(r + 32, m + 32), vld1q_f32(w), vld1q_f32(w + 4)), Times(Load(r + 64, m + 64), vld1q_f32(w + 8), vld1q_f32(w + 12)), e);
      Store(r, m, f0);
      Store(r + 32, m + 32, f1);
      Store(r + 64, m + 64, f2);
    }
  }
  const float32x4_t a5 = vld1q_f32(t.a5);
  for (int j = 0; j < 96; j += 4) {
    float *const r = zr + j, *const m = zi + j;
    const float* const w = t.long5 + j * 8;
    C4 f0 = Load(r, m), f1, f2, f3, f4;
    Radix5(f0, f1, f2, f3, f4, Times(Load(r + 96, m + 96), vld1q_f32(w), vld1q_f32(w + 4)), Times(Load(r + 192, m + 192), vld1q_f32(w + 8), vld1q_f32(w + 12)),
           Times(Load(r + 288, m + 288), vld1q_f32(w + 16), vld1q_f32(w + 20)), Times(Load(r + 384, m + 384), vld1q_f32(w + 24), vld1q_f32(w + 28)), a5);
    Store(r, m, f0);
    Store(r + 96, m + 96, f1);
    Store(r + 192, m + 192, f2);
    Store(r + 288, m + 288, f3);
    Store(r + 384, m + 384, f4);
  }
}

CELT_IN void Overlap(float* out, const float* window) {  // the mirror on both sides (TDAC)
  for (int i = 0; i < kOverlap / 2; i += 4) {
    const float32x4_t x2 = vld1q_f32(out + i), x1 = Reversed(vld1q_f32(out + kOverlap - 4 - i));
    const float32x4_t w1 = vld1q_f32(window + i), w2 = Reversed(vld1q_f32(window + kOverlap - 4 - i));
    vst1q_f32(out + i, vfmaq_f32(vnegq_f32(vmulq_f32(w1, x1)), w2, x2));
    vst1q_f32(out + kOverlap - 4 - i, Reversed(vfmaq_f32(vmulq_f32(w2, x1), w1, x2)));
  }
}

// The rotation after the long transform, in the samples' order.
CELT_APART void LongOutput(const Tables& t, const float* zr, const float* zi, float* out) {
  const float* const trig = t.mode->mdct.trig;
  float* y = out + kOverlap / 2;
  for (int i = 0; i < 480; i += 4, y += 8) {
    const int k = 476 - i;
    const float32x4_t re = vld1q_f32(zi + i), im = vld1q_f32(zr + i), t0 = vld1q_f32(trig + i), t1 = vld1q_f32(trig + 480 + i);
    const float32x4_t re2 = vld1q_f32(zi + k), im2 = vld1q_f32(zr + k), t2 = vld1q_f32(trig + k), t3 = vld1q_f32(trig + 480 + k);
    const float32x4_t a = vfmaq_f32(vmulq_f32(im, t1), re, t0);
    const float32x4_t b = Reversed(vfmaq_f32(vnegq_f32(vmulq_f32(im2, t2)), re2, t3));
    vst1q_f32(y, vzip1q_f32(a, b));
    vst1q_f32(y + 4, vzip2q_f32(a, b));
  }
  Overlap(out, t.mode->window);
}

// The eight short transforms of a transient: four side by side.
CELT_APART void ShortTransforms(const Tables& t, const float* bins, float* const* outs, int channels) {
  const float* const trig = t.mode->mdct.trig + 1680;
  const float32x4_t e = vdupq_n_f32(t.e3), a5 = vld1q_f32(t.a5);
  for (int four = 0; four < 8; four += 4) {
    C4 z[60];
    for (int i = 0; i < 15; ++i) {
      C4 f[4];
      for (int k = 0; k < 4; ++k) {
        const int at = i + 15 * k;
        const float32x4_t x1 = vld1q_f32(bins + four + 16 * at), x2 = vld1q_f32(bins + four + 8 * (119 - 2 * at));
        const float32x4_t a = vld1q_dup_f32(trig + at), b = vld1q_dup_f32(trig + 60 + at);
        f[k] = {vfmaq_f32(vnegq_f32(vmulq_f32(x2, b)), x1, a), vfmaq_f32(vmulq_f32(x1, b), x2, a)};
      }
      First4(f[0], f[1], f[2], f[3]);
      C4* const to = z + t.short_first[i];
      for (int k = 0; k < 4; ++k) to[k] = f[k];
    }
    for (int g = 0; g < 60; g += 12) {
      for (int j = 0; j < 4; ++j) {
        C4* const f = z + g + j;
        const float32x4_t w = vld1q_f32(t.short3 + 4 * j);
        Radix3(f[0], f[4], f[8], TimesLane<0>(f[4], w), TimesLane<2>(f[8], w), e);
      }
    }
    for (int j = 0; j < 12; ++j) {
      C4* const f = z + j;
      const float32x4_t w = vld1q_f32(t.short5 + 8 * j), w2 = vld1q_f32(t.short5 + 8 * j + 4);
      Radix5(f[0], f[12], f[24], f[36], f[48], TimesLane<0>(f[12], w), TimesLane<2>(f[24], w), TimesLane<0>(f[36], w2), TimesLane<2>(f[48], w2), a5);
    }
    float32x4_t y[120];
    for (int i = 0; i < 60; ++i) {
      const float32x4_t t0 = vld1q_dup_f32(trig + i), t1 = vld1q_dup_f32(trig + 60 + i);
      y[2 * i] = vfmaq_f32(vmulq_f32(z[i].r, t1), z[i].i, t0);
      y[119 - 2 * i] = vfmaq_f32(vnegq_f32(vmulq_f32(z[i].r, t0)), z[i].i, t1);
    }
    for (int i = 0; i < 120; i += 4) Transpose(y[i], y[i + 1], y[i + 2], y[i + 3]);
    for (int c = 0; c < channels; ++c) {
      for (int k = 0; k < 4; ++k) {
        float* const out = outs[c] + 120 * (four + k);
        for (int i = 0; i < 120; i += 4) vst1q_f32(out + kOverlap / 2 + i, y[i + k]);
      }
    }
  }
  for (int c = 0; c < channels; ++c)
    for (int k = 0; k < 8; ++k) Overlap(outs[c] + 120 * k, t.mode->window);
}

// denormalise_bands: X times each band's level, up to bin `bound`; long blocks want the bins by twos (LongTransform).
CELT_APART void Denormalise(const int16_t* edges, int end, int bound, const float* x, const float* energy, float* even, float* odd) {
  int j = 0;
  CELT_PLAIN
  for (int i = 0; i < end && j < bound; ++i) {
    float level = energy[i] + eMeans[i];
    level = level < 32.0f ? level : 32.0f;
    const float32x4_t g = vdupq_n_f32(float(exp(0.6931471805599453094 * double(level))));
    int to = kM * edges[i + 1];
    to = to < bound ? to : bound;
    if (odd) {
      for (; j < to; j += 8) {
        const float32x4_t a = vmulq_f32(vld1q_f32(x + j), g), b = vmulq_f32(vld1q_f32(x + j + 4), g);
        vst1q_f32(even + j / 2, vuzp1q_f32(a, b));
        vst1q_f32(odd + 476 - j / 2, Reversed(vuzp2q_f32(a, b)));
      }
    } else {
      for (; j < to; j += 8) {
        vst1q_f32(even + j, vmulq_f32(vld1q_f32(x + j), g));
        vst1q_f32(even + j + 4, vmulq_f32(vld1q_f32(x + j + 4), g));
      }
    }
  }
  if (odd) {
    memset(even + j / 2, 0, size_t(kN - j) * 2);
    memset(odd, 0, size_t(kN - j) * 2);
  } else {
    memset(even + j, 0, size_t(kN - j) * 4);
  }
}

// celt_synthesis
CELT_APART void Synthesis(const Tables& t, const Decoder* st, const float* X, const float* energy, float* const* outs, int end, int C, int CC, bool transient) {
  alignas(16) float bins[2][kN];
  const int16_t* const edges = t.mode->eBands;
  int bound = kM * edges[end];
  if (st->downsample != 1) bound = bound < kN / st->downsample ? bound : kN / st->downsample;
  for (int c = 0; c < C; ++c) Denormalise(edges, end, bound, X + c * kN, energy + c * kBands, bins[c], transient ? nullptr : bins[c] + 480);
  int spectra = C;
  if (CC == 1 && C == 2) {
    const float32x4_t half = vdupq_n_f32(0.5f);
    CELT_PLAIN
    for (int j = 0; j < kN; j += 4) vst1q_f32(bins[0] + j, vfmaq_f32(vmulq_f32(vld1q_f32(bins[1] + j), half), vld1q_f32(bins[0] + j), half));
    spectra = 1;
  }
  for (int s = 0; s < spectra; ++s) {
    const int channels = spectra == CC ? 1 : 2;  // one spectrum for both
    if (transient) {
      ShortTransforms(t, bins[s], outs + s, channels);
    } else {
      alignas(16) float zr[480], zi[480];
      LongTransform(t, bins[s], bins[s] + 480, zr, zi);
      for (int c = 0; c < channels; ++c) LongOutput(t, zr, zi, outs[s + c]);
    }
  }
}

// deemphasis: a chain of two operations a sample, which nothing can break; both channels at once.
// comb_filter in place: the pitch's echo of the postfilter, faded over from the last one's in the first 120 samples. Its period is 15 at least, so
// that eight samples only need finished ones (13 back is the nearest).
struct Taps {
  float32x4_t mid, near, far;  // the gains of the sample a period back, of the two beside it and of the two beside those
  const float* from;           // the first of the five for x[0]

  CELT_IN Taps(const float* x, int period, float g, int set) {
    static constexpr float kGains[3][3] = {{0.3066406250f, 0.2170410156f, 0.1296386719f}, {0.4638671875f, 0.2680664062f, 0.f}, {0.7998046875f, 0.1000976562f, 0.f}};
    mid = vdupq_n_f32(g * kGains[set][0]);
    near = vdupq_n_f32(g * kGains[set][1]);
    far = vdupq_n_f32(g * kGains[set][2]);
    from = x - (period > 15 ? period : 15) - 2;
  }
  template <class Gain>
  CELT_IN float32x4_t On(float32x4_t v, int i, Gain gain) const {
    const float32x4_t a = vld1q_f32(from + i), e = vld1q_f32(from + i + 4);
    v = vfmaq_f32(v, vextq_f32(a, e, 2), gain(mid));
    v = vfmaq_f32(v, vaddq_f32(vextq_f32(a, e, 3), vextq_f32(a, e, 1)), gain(near));
    return vfmaq_f32(v, vaddq_f32(e, a), gain(far));
  }
};
CELT_APART void CombFilter(float* x, int T0, int T1, int n, float g0, float g1, int set0, int set1, const float* window) {
  if (g0 == 0 && g1 == 0) return;
  const Taps before(x, T0, g0, set0), after(x, T1, g1, set1);
  int i = 0;
  if (!(g0 == g1 && before.from == after.from && set0 == set1)) {
    CELT_PLAIN
    for (; i < kOverlap; i += 4) {
      const float32x4_t w = vld1q_f32(window + i), f = vmulq_f32(w, w), rest = vsubq_f32(vdupq_n_f32(1), f);
      const float32x4_t v = before.On(vld1q_f32(x + i), i, [rest](float32x4_t g) { return vmulq_f32(rest, g); });
      vst1q_f32(x + i, after.On(v, i, [f](float32x4_t g) { return vmulq_f32(g, f); }));
    }
  }
  if (g1 == 0) return;
  const auto whole = [](float32x4_t g) { return g; };
  CELT_PLAIN
  for (; i < n; i += 8) {
    const float32x4_t v = after.On(vld1q_f32(x + i), i, whole), w = after.On(vld1q_f32(x + i + 4), i + 4, whole);
    vst1q_f32(x + i, v);
    vst1q_f32(x + i + 4, w);
  }
}
// Each sample waits for the one before it (an addition and a product): what is not on that way is done four samples at a time beside it.
CELT_APART void Deemphasis(float* const* in, float* pcm, int CC, int downsample, float coef, float* memory) {
  constexpr float kSmall = 1e-30f, kScale = 1 / 32768.0f;
  const float32x4_t small = vdupq_n_f32(kSmall), scale = vdupq_n_f32(kScale);
  const float32x2_t c = vdup_n_f32(coef);
  if (downsample == 1) {
    if (CC == 2) {
      float32x2_t m = vld1_f32(memory);
      const float *l = in[0], *r = in[1];
      CELT_PLAIN
      for (int i = 0; i < kN; i += 4, pcm += 8) {
        const float32x4_t a = vld1q_f32(l + i), b = vld1q_f32(r + i);
        const float32x4_t p = vaddq_f32(vzip1q_f32(a, b), small), q = vaddq_f32(vzip2q_f32(a, b), small);
        const float32x2_t v0 = vadd_f32(vget_low_f32(p), m), v1 = vadd_f32(vget_high_f32(p), vmul_f32(c, v0));
        const float32x2_t v2 = vadd_f32(vget_low_f32(q), vmul_f32(c, v1)), v3 = vadd_f32(vget_high_f32(q), vmul_f32(c, v2));
        m = vmul_f32(c, v3);
        vst1q_f32(pcm, vmulq_f32(vcombine_f32(v0, v1), scale));
        vst1q_f32(pcm + 4, vmulq_f32(vcombine_f32(v2, v3), scale));
      }
      vst1_f32(memory, m);
    } else {
      float m = memory[0];
      const float* const l = in[0];
      CELT_PLAIN
      for (int i = 0; i < kN; i += 2, pcm += 2) {
        const float v0 = (l[i] + kSmall) + m, v1 = (l[i + 1] + kSmall) + coef * v0;
        m = coef * v1;
        pcm[0] = v0 * kScale;
        pcm[1] = v1 * kScale;
      }
      memory[0] = m;
    }
    return;
  }
  // the other rates: every downsample-th sample of the same filter
  const float *l = in[0], *r = in[CC - 1];
  float32x2_t m = CC == 2 ? vld1_f32(memory) : vdup_n_f32(memory[0]);
  int skip = 1;
  CELT_PLAIN
  for (int i = 0; i < kN; ++i) {
    const float32x2_t v = vadd_f32(vadd_f32(vld1_lane_f32(r + i, vld1_dup_f32(l + i), 1), vget_low_f32(small)), m);
    m = vmul_f32(c, v);
    if (--skip) continue;
    skip = downsample;
    const float32x2_t out = vmul_f32(v, vget_low_f32(scale));
    vst1_lane_f32(pcm, out, 0);
    if (CC == 2) vst1_lane_f32(pcm + 1, out, 1);
    pcm += CC;
  }
  vst1_lane_f32(memory, m, 0);
  if (CC == 2) vst1_lane_f32(memory + 1, m, 1);
}

// ---- the packet ----
// Whether this is a packet this file decodes. Nothing is changed before it says yes.
CELT_IN bool Usual(const Decoder* st, const uint8_t* data, int len, const float* pcm, int frame_size, const EcDec* dec, int accum) {
  if (!data || len < 8 || len > kMaxPacket || !pcm || !dec || accum || dec->buf != data || dec->storage != uint32_t(len) || dec->offs - 1 > 7 || dec->end_offs != 0 || dec->nend_bits != 0) return false;
  if (st->start != 0 || st->end < 13 || st->end > kBands || st->signalling || frame_size * st->downsample != kN) return false;
  if (st->channels < 1 || st->channels > 2 || st->stream_channels < 1 || st->stream_channels > 2) return false;
  // silence, which only a packet's first symbol says
  const int tell = dec->nbits_total - (32 - __builtin_clz(dec->rng));
  return tell == 1 && dec->val >= dec->rng >> 15;
}

// to[i] = of(to[i], from[i]) for both channels' bands (42)
template <class Of>
CELT_IN void Both(float* to, const float* from, Of of) {
  CELT_PLAIN
  for (int i = 0; i < 40; i += 4) vst1q_f32(to + i, of(vld1q_f32(to + i), vld1q_f32(from + i)));
  const float32x2_t none = vdup_n_f32(0);
  vst1_f32(to + 40, vget_low_f32(of(vcombine_f32(vld1_f32(to + 40), none), vcombine_f32(vld1_f32(from + 40), none))));
}

CELT_APART int Decode(const Tables& t, Decoder* st, const uint8_t* data, int len, float* pcm, EcDec* dec) {
  const Mode& mode = *t.mode;
  const int CC = st->channels, C = st->stream_channels, end = st->end;
  float* const energy = st->decode_mem + (kHistory + kOverlap) * CC + CC * kLpcOrder;
  float *const log1 = energy + 2 * kBands, *const log2 = log1 + 2 * kBands, *const ground = log2 + 2 * kBands;
  float *memory[2], *outs[2];
  CELT_PLAIN
  for (int c = 0; c < CC; ++c) {
    memory[c] = st->decode_mem + c * (kHistory + kOverlap);
    outs[c] = memory[c] + kHistory - kN;
  }

  alignas(16) uint8_t copy[Bits::kBefore + kMaxPacket + Bits::kAfter + 5];
  vst1q_u8(copy, vdupq_n_u8(0));
  memcpy(copy + Bits::kBefore, data, size_t(len));
  memset(copy + Bits::kBefore + len, 0, 8);
  Bits b{.val = dec->val, .rng = dec->rng, .offs = dec->offs, .used = dec->nbits_total, .at = copy + Bits::kBefore, .size = uint32_t(len)};

  st->skip_plc = st->loss_count != 0;
  if (C == 1) {
    CELT_PLAIN
    for (int i = 0; i < 20; i += 4) {
      const float32x4_t x = vld1q_f32(energy + i), y = vld1q_f32(energy + kBands + i);
      vst1q_f32(energy + i, vbslq_f32(vcgtq_f32(x, y), x, y));
    }
    energy[20] = energy[20] > energy[kBands + 20] ? energy[20] : energy[kBands + 20];
  }
  int total_bits = len * 8;
  (void)Flag(b, 15);  // not silent (Usual)
  int tell = b.Tell();
  float post_gain = 0;
  int post_pitch = 0, post_tapset = 0;
  if (tell + 16 <= total_bits) {
    if (Flag(b, 1)) {
      const int octave = int(Number(b, 6));
      post_pitch = (16 << octave) + int(RawBits(b, 4 + octave)) - 1;
      const int g = int(RawBits(b, 3));
      static constexpr uint8_t kTapset[3] = {2, 1, 0};
      if (b.Tell() + 2 <= total_bits) post_tapset = Choice(b, kTapset, 2);
      post_gain = 0.09375f * float(g + 1);
    }
    tell = b.Tell();
  }
  const bool transient = tell + 3 <= total_bits && Flag(b, 3);
  CoarseEnergy(b, end, C, energy, total_bits);

  // tf_decode
  int changes[kBands];
  {
    static constexpr int8_t kSelect[8] = {0, -2, 0, -3, 3, 0, 1, -1};
    int budget = total_bits, now = b.Tell(), logp = transient ? 2 : 4;
    const bool select_rsv = now + logp + 1 <= budget;
    budget -= select_rsv;
    int current = 0, changed = 0;
    CELT_PLAIN
    for (int i = 0; i < end; ++i) {
      if (now + logp <= budget) {
        current ^= Flag(b, logp);
        now = b.Tell();
        changed |= current;
      }
      changes[i] = current;
      logp = transient ? 4 : 5;
    }
    const int8_t* select = kSelect + 4 * int(transient);
    if (select_rsv && select[changed] != select[2 + changed] && Flag(b, 1)) select += 2;
    CELT_PLAIN
    for (int i = 0; i < end; ++i) changes[i] = select[changes[i]];
  }
  static constexpr uint8_t kSpread[4] = {25, 23, 2, 0}, kTrim[11] = {126, 124, 119, 109, 87, 41, 19, 9, 4, 2, 0};
  const int spread = b.Tell() + 4 <= total_bits ? Choice(b, kSpread, 5) : 2;

  alignas(16) int offsets[24];
  vst1q_s32(offsets + 12, vdupq_n_s32(0));  // (end is 13 at least: Usual)
  vst1q_s32(offsets + 16, vdupq_n_s32(0));
  vst1q_s32(offsets + 20, vdupq_n_s32(0));
  const int16_t* const edges = mode.eBands;
  const Tables::Shape& shape = t.shape[C - 1];
  int dynalloc_logp = 6;
  total_bits <<= 3;
  tell = Eighths(b);
  CELT_PLAIN
  for (int i = 0; i < end; ++i) {
    const int width = shape.width[i];
    const int least = width > 48 ? width : 48, quanta = width << 3 < least ? width << 3 : least;
    int logp = dynalloc_logp, boost = 0;
    CELT_PLAIN
    while (tell + (logp << 3) < total_bits && boost < shape.cap[i]) {
      const int more = Flag(b, logp);
      tell = Eighths(b);
      if (!more) break;
      boost += quanta;
      total_bits -= quanta;
      logp = 1;
    }
    offsets[i] = boost;
    if (boost > 0) dynalloc_logp = dynalloc_logp > 3 ? dynalloc_logp - 1 : 2;
  }
  const int trim = tell + 48 <= total_bits ? Choice(b, kTrim, 7) : 5;
  int bits = (len * 8 << 3) - Eighths(b) - 1;
  const int collapse_rsv = transient && bits >= (kLM + 2) << 3 ? 8 : 0;
  bits -= collapse_rsv;
  Allocation a;
  Allocate(t, b, end, offsets, trim, bits, C, a);

  CELT_PLAIN
  for (int i = 0; i < end; ++i) {  // unquant_fine_energy
    const int f = a.fine[i];
    if (f <= 0) continue;
    CELT_PLAIN
    for (int c = 0; c < C; ++c) {
      const float q = (float(int(RawBits(b, f))) + 0.5f) * float(1 << (14 - f));
      energy[i + c * kBands] += __builtin_fmaf(q, 1.0f / 16384, -0.5f);
    }
  }
  CELT_PLAIN
  for (int c = 0; c < CC; ++c) memmove(memory[c], memory[c] + kN, size_t(kHistory - kN + kOverlap / 2) * 4);

  alignas(16) float X[2 * kN];
  Plan plan;
  const int B = transient ? kM : 1;
  {
    Bins held;
    Rotations rotations;
    Reader reader{t, b, X, plan, held, rotations, spread};
    reader.Bands(end, C, B, a, changes, (len * 8 << 3) - collapse_rsv, st->disable_inv);
    held.Rest();
    b = reader.b;
  }
  const int collapse_on = collapse_rsv > 0 ? int(RawBits(b, 1)) : 0;
  {  // unquant_energy_finalise
    int left = len * 8 - b.Tell();
    CELT_PLAIN
    for (int priority = 0; priority < 2; ++priority) {
      CELT_PLAIN
      for (int i = 0; i < end && left >= C; ++i) {
        if (a.fine[i] >= 8 || a.priority[i] != priority) continue;
        CELT_PLAIN
        for (int c = 0; c < C; ++c, --left) {
          const float q = (float(int(RawBits(b, 1))) - 0.5f) * float(1 << (14 - a.fine[i] - 1));
          energy[i + c * kBands] = __builtin_fmaf(q, 1.0f / 16384, energy[i + c * kBands]);
        }
      }
    }
  }
  st->rng = Resynthesis(plan, edges, end, C, B, X, st->rng);
  if (collapse_on) anti_collapse(&mode, X, plan.masks, kLM, C, kN, 0, end, energy, log1, log2, a.bits, st->rng, st->arch);
  Synthesis(t, st, X, energy, outs, end, C, CC, transient);

  st->postfilter_period = st->postfilter_period > 15 ? st->postfilter_period : 15;
  st->postfilter_period_old = st->postfilter_period_old > 15 ? st->postfilter_period_old : 15;
  if (st->postfilter_gain_old != 0 || st->postfilter_gain != 0 || post_gain != 0) {  // (all 0: nothing to do)
    CELT_PLAIN
    for (int c = 0; c < CC; ++c) {
      CombFilter(outs[c], st->postfilter_period_old, st->postfilter_period, 120, st->postfilter_gain_old, st->postfilter_gain, st->postfilter_tapset_old, st->postfilter_tapset, mode.window);
      CombFilter(outs[c] + 120, st->postfilter_period, post_pitch, kN - 120, st->postfilter_gain, post_gain, st->postfilter_tapset, post_tapset, mode.window);
    }
  }
  st->postfilter_period_old = st->postfilter_period = post_pitch;
  st->postfilter_gain_old = st->postfilter_gain = post_gain;
  st->postfilter_tapset_old = st->postfilter_tapset = post_tapset;

  if (C == 1) memcpy(energy + kBands, energy, kBands * 4);
  if (!transient) {
    memcpy(log2, log1, 2 * kBands * 4);
    memcpy(log1, energy, 2 * kBands * 4);
    const float rise = st->loss_count < 10 ? kM * 0.001f : 1.0f;
    Both(ground, energy, [rise](float32x4_t x, float32x4_t y) {
      x = vaddq_f32(x, vdupq_n_f32(rise));
      return vbslq_f32(vcltq_f32(x, y), x, y);
    });
  } else {
    Both(log1, energy, [](float32x4_t x, float32x4_t y) { return vbslq_f32(vcltq_f32(x, y), x, y); });
  }
  CELT_PLAIN
  for (int i = end; i < kBands; ++i) {
    CELT_PLAIN
    for (int c = 0; c < 2; ++c) {
      energy[c * kBands + i] = 0;
      log1[c * kBands + i] = log2[c * kBands + i] = -28.0f;
    }
  }
  st->rng = b.rng;
  Deemphasis(outs, pcm, CC, st->downsample, mode.preemph[0], st->preemph_memD);
  st->loss_count = 0;

  // what the caller looks at (opus_decoder.c: rng), and the rest of the decoder as far as this file keeps it
  dec->rng = b.rng;
  dec->val = b.val;
  dec->offs = b.offs < uint32_t(len) ? b.offs : uint32_t(len);
  dec->nbits_total = b.used;
  dec->error = b.error;
  if (b.Tell() > 8 * len) return -3;  // OPUS_INTERNAL_ERROR
  if (b.error) st->error = 1;
  return kN / st->downsample;
}

}  // namespace

constinit rex::audio::celt_short::Counts rex::audio::celt_short::g_counts;

namespace {
constinit Tables g_tables;
constinit std::atomic<int> g_tables_state{0};  // 1: a thread makes them (the others take the library meanwhile), 2: made, 3: not wanted
CELT_APART bool MakeTables(const Mode* mode) {
  int none = 0;
  if (!g_tables_state.compare_exchange_strong(none, 1)) return false;
  if (!Wanted()) {
    g_tables_state.store(3, std::memory_order_relaxed);
    return false;
  }
  g_tables.Make(mode);
  g_tables_state.store(2, std::memory_order_release);
  return true;
}
}  // namespace

// (Out of the link-time optimisation, as every file with a __wrap_ function: app/CMakeLists.txt, _banjo_sdk_no_lto.)
extern "C" int __wrap_celt_decode_with_ec(Decoder* st, const uint8_t* data, int len, float* pcm, int frame_size, EcDec* dec, int accum) {
  using rex::audio::celt_short::g_counts;
  if (Usual(st, data, len, pcm, frame_size, dec, accum) && !LeftOut()) [[likely]] {
    if ((g_tables_state.load(std::memory_order_acquire) == 2 || MakeTables(st->mode)) && g_tables.mode == st->mode) [[likely]] {
      g_counts.usual.Add();
      return Decode(g_tables, st, data, len, pcm, dec);
    }
  }
  g_counts.others.Add();
  return __real_celt_decode_with_ec(st, data, len, pcm, frame_size, dec, accum);
}

#endif
