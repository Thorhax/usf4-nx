// Port 1681 (host code round 2, 2026-12-27): sdk/src/audio/celt_short.cpp against the libopus it stands in front of: the console's machine
// code of both (a64_on_pc.py: namespace A without the wraps, B with them) decodes the same packets, and every sample, every return value
// and the decoder's whole state must be the same bits after every packet. opus_bits_test.py builds and runs it.
//   opus_bits_test A.elf B.elf ROUNDS SEED [counts]
#include <algorithm>
#include <cmath>
#include <functional>
#include <map>
#include <random>
#include <string>
#include <vector>

#if defined(OPUS_BITS_ENCODER)  // a libopus of the PC's that encodes, for packets of music; without it all are random bytes
#include <opus.h>
#endif

#include "a64_machine.h"

namespace A {
extern const a64::Function functions[];
extern const size_t function_count;
extern const a64::Block blocks[];
extern const size_t block_count;
extern uint64_t runs[];
}
namespace B {
extern const a64::Function functions[];
extern const size_t function_count;
extern const a64::Block blocks[];
extern const size_t block_count;
extern uint64_t runs[];
}


// A decoder of one machine.
struct Decoder {
  Machine& m;
  std::vector<uint64_t> state;
  std::vector<float> pcm = std::vector<float>(2 * 5760);
  Decoder(Machine& machine, int rate, int channels) : m(machine) {
    state.assign((size_t(uint32_t(m.Call("opus_decoder_get_size", {uint64_t(channels)}))) + 7) / 8, 0);
    if (int(m.Call("opus_decoder_init", {P(state.data()), uint64_t(rate), uint64_t(channels)})) != 0) a64::Trap("opus_decoder_init");
  }
  int Decode(const std::vector<uint8_t>* packet, int samples) {
    std::fill(pcm.begin(), pcm.end(), 12345.0f);
    return int(m.Call("opus_decode_float", {P(state.data()), packet ? P(packet->data()) : 0, packet ? packet->size() : 0, P(pcm.data()), uint64_t(samples), 0}));
  }
};

static std::mt19937 rng;
static unsigned R(unsigned n) { return rng() % n; }
static float F() { return float(rng()) / 4294967296.0f; }

// Something like a game's music and effects: notes with harmonics, noise, drum beats, silence, all of changing loudness.
struct Signal {
  int rate, channels;
  double phase[6]{}, step[6]{}, pan[6]{}, level[6]{};
  double beat = 0, noise = 0;
  int left = 0;
  void Next(std::vector<float>& out, int samples) {
    out.resize(size_t(samples) * channels);
    for (int i = 0; i < samples; ++i) {
      if (left-- <= 0) {
        left = rate / 8 + int(R(unsigned(rate)));
        const bool silent = R(12) == 0;
        for (int k = 0; k < 6; ++k) {
          step[k] = 2 * 3.14159265358979 * 55.0 * std::pow(2.0, R(72) / 12.0) / rate;
          level[k] = silent || R(3) == 0 ? 0 : 0.25 * F() * F();
          pan[k] = F();
        }
        noise = silent ? 0 : 0.1 * F() * F() * F();
        beat = silent ? 0 : 0.8 * F();
      }
      double l = 0, r = 0;
      for (int k = 0; k < 6; ++k) {
        phase[k] += step[k];
        const double v = level[k] * (std::sin(phase[k]) + 0.4 * std::sin(2 * phase[k]) + 0.2 * std::sin(5 * phase[k]));
        l += v * pan[k];
        r += v * (1 - pan[k]);
      }
      beat *= 0.9992;
      const double hit = beat * (2 * F() - 1);
      l += hit + noise * (2 * F() - 1);
      r += hit * 0.7 + noise * (2 * F() - 1);
      if (channels == 1) {
        out[size_t(i)] = float(0.5 * (l + r));
      } else {
        out[size_t(2 * i)] = float(l);
        out[size_t(2 * i + 1)] = float(r);
      }
    }
  }
};

int main(int argc, char** argv) {
  if (argc < 5) return 2;
  Machine a(argv[1], A::functions, A::function_count), b(argv[2], B::functions, B::function_count);
  const int rounds = std::atoi(argv[3]);
  const bool counts = argc > 5;  // clean 48 kHz stereo and mono streams alone, for the instructions a packet
  size_t packets = 0, odd = 0;
  for (int round = 0; round < rounds; ++round) {
    const uint32_t seed = uint32_t(std::atoi(argv[4])) * 1000003u + uint32_t(round);
    rng.seed(seed);
    const int rate = counts || R(4) ? 48000 : R(2) ? 24000 : 12000, channels = 1 + int(R(4) != 0), coded = counts || R(6) ? channels : 3 - channels;
    const int bitrate = counts ? 96000 : 16000 << R(5);
    static const int kFrames[] = {120, 240, 480, 960, 1920, 2880};
    const int frame = counts || R(3) ? 960 : kFrames[R(6)];
    const int trouble = counts || R(2) ? 0 : 1 + int(R(30));  // of 100 packets, so many that are lost, cut, changed or random
#if defined(OPUS_BITS_ENCODER)
    int error = 0;
    OpusEncoder* const e = opus_encoder_create(48000, coded, R(4) || counts ? OPUS_APPLICATION_AUDIO : OPUS_APPLICATION_RESTRICTED_LOWDELAY, &error);
    opus_encoder_ctl(e, OPUS_SET_BITRATE(bitrate));
    opus_encoder_ctl(e, OPUS_SET_COMPLEXITY(counts ? 10 : int(R(11))));
    if (!counts && R(4) == 0) opus_encoder_ctl(e, OPUS_SET_VBR(0));
#endif
    Signal signal{48000, coded};
    Decoder da(a, rate, channels), db(b, rate, channels);
    if (da.state.size() != db.state.size()) a64::Trap("the states' sizes differ");
    std::vector<bool> pointer(da.state.size());
    for (size_t i = 0; i < pointer.size(); ++i) pointer[i] = da.state[i] != db.state[i];
    std::vector<float> pcm;
    std::vector<uint8_t> packet(4000);
    for (int n = 0; n < (counts ? 200 : 60); ++n, ++packets) {
#if defined(OPUS_BITS_ENCODER)
      signal.Next(pcm, frame);
      packet.resize(4000);
      const int size = opus_encode_float(e, pcm.data(), frame, packet.data(), int(packet.size()));
      if (size <= 0) a64::Trap("the encoder");
      packet.resize(size_t(size));
#else
      packet.resize(size_t(bitrate * frame / 48000 / 8) + R(40));
      for (uint8_t& v : packet) v = uint8_t(rng());
      packet[0] = uint8_t((frame == 120 ? 28 : frame == 240 ? 29 : frame == 480 ? 30 : 31) << 3 | (coded == 2) << 2);  // CELT, the full band
#endif
      bool lost = false;
      if (int(R(100)) < trouble) {
        ++odd;
        switch (R(5)) {
          case 0: lost = true; break;
          case 1: packet.resize(1 + R(unsigned(packet.size()))); break;
          case 2: for (int k = 0; k < 4; ++k) packet[1 + R(unsigned(packet.size()))  % packet.size()] = uint8_t(rng()); break;
          default:
            packet.resize(2 + R(400));
            for (uint8_t& v : packet) v = uint8_t(rng());
            packet[0] = uint8_t(((16 + R(16)) << 3) | (R(2) << 2));  // CELT of any band width and length, one frame
        }
      }
      const int most = lost ? frame * rate / 48000 : 5760 * rate / 48000;
      const int ra = da.Decode(lost ? nullptr : &packet, most), rb = db.Decode(lost ? nullptr : &packet, most);
      bool same = ra == rb && std::memcmp(da.pcm.data(), db.pcm.data(), da.pcm.size() * sizeof(float)) == 0;
      size_t word = 0;
      for (size_t i = 0; i < pointer.size(); ++i) {
        // (SILK keeps pointers to its tables too: each side's own program, at 2'00000000h and 3'00000000h)
        if (da.state[i] >> 32 == 2 && db.state[i] >> 32 == 3) pointer[i] = true;
        if (!pointer[i] && da.state[i] != db.state[i]) {
          same = false;
          word = i;
          break;
        }
      }
      if (!same) {
        size_t s = 0;
        while (s < da.pcm.size() && std::memcmp(&da.pcm[s], &db.pcm[s], 4) == 0) ++s;
        std::printf("seed %u, packet %d (%zu bytes, toc %02x%s; %d Hz, %d channels): %d and %d samples, first other sample %zu (%.9g, %.9g), first other word of the state %zu of %zu (%016llx, %016llx)\n",
                    seed, n, packet.size(), packet[0], lost ? ", lost" : "", rate, channels, ra, rb, s, s < da.pcm.size() ? da.pcm[s] : 0.0f, s < da.pcm.size() ? db.pcm[s] : 0.0f, word,
                    da.state.size(), static_cast<unsigned long long>(da.state[word]), static_cast<unsigned long long>(db.state[word]));
        if (const char* to = std::getenv("OPUS_BITS_DUMP")) {  // the packet, both states and both outputs, to look for the place
          for (int k = 0; k < 5; ++k) {
            const void* const from[] = {packet.data(), da.state.data(), db.state.data(), da.pcm.data(), db.pcm.data()};
            const size_t bytes[] = {packet.size(), da.state.size() * 8, db.state.size() * 8, da.pcm.size() * 4, db.pcm.size() * 4};
            if (std::FILE* const f = std::fopen((std::string(to) + char('0' + k)).c_str(), "wb")) std::fwrite(from[k], 1, bytes[k], f), std::fclose(f);
          }
        }
        return 1;
      }
    }
#if defined(OPUS_BITS_ENCODER)
    opus_encoder_destroy(e);
#endif
  }
  std::printf("%zu packets, %zu of them lost, cut, changed or random: the same samples and states\n", packets, odd);
  if (counts) {
    std::FILE* const listing = argc > 6 ? std::fopen(argv[6], "w") : nullptr;
    struct Side {
      const char* name;
      const a64::Function* f;
      size_t n;
      const a64::Block* blocks;
      size_t block_count;
      const uint64_t* runs;
    };
    for (const Side& side : {Side{"libopus", A::functions, A::function_count, A::blocks, A::block_count, A::runs},
                             Side{"with celt_short.cpp", B::functions, B::function_count, B::blocks, B::block_count, B::runs}}) {
      std::vector<std::pair<uint64_t, size_t>> order(side.n);
      uint64_t all = 0;
      for (size_t i = 0; i < side.n; ++i) order[i].second = i;
      for (size_t i = 0; i < side.block_count; ++i) {
        const uint64_t done = side.runs[i] * uint64_t(side.blocks[i].instructions);
        order[size_t(side.blocks[i].function)].first += done;
        all += done;
        // (a file, if asked for: every block's address, length and runs, for a look at where the instructions are)
        if (listing) std::fprintf(listing, "%llx %d %llu\n", static_cast<unsigned long long>(side.blocks[i].address), side.blocks[i].instructions, static_cast<unsigned long long>(side.runs[i]));
      }
      std::sort(order.begin(), order.end(), std::greater<>());
      std::printf("%s: %.0f instructions a packet\n", side.name, double(all) / double(packets));
      for (size_t i = 0; i < 30 && i < order.size() && order[i].first; ++i)
        std::printf("  %9.0f  %8.1f calls  %s\n", double(order[i].first) / double(packets), double(*side.f[order[i].second].calls) / double(packets), side.f[order[i].second].name);
    }
    if (listing) std::fclose(listing);
  }
  return 0;
}
