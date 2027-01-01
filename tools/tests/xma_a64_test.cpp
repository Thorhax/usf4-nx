// Port 1686 (host code round 2, 2026-12-27): FFmpeg's XMA frame decoder as the console runs it, before (RENUT_XMA_PLAIN: namespace A) and after ports
// 1685 and 1686 (B): both programs' machine code, translated by a64_on_pc.py, decodes the same frames; every sample must be the same bits (a NaN,
// which only damaged frames can give, any NaN). Then the instructions a whole frame takes, by function. xma_a64_test.py builds and runs it.
//   xma_a64_test A.elf B.elf FRAMES_OF_A_SOUND ROUNDS LISTING [FILE.xma...]
#include <algorithm>
#include <cmath>
#include <functional>
#include <random>
#include <string>
#include <vector>

#include "a64_machine.h"
#include "xma_waves.h"

#define SIDE(name)                             \
  namespace name {                             \
  extern const a64::Function functions[];      \
  extern const size_t function_count;          \
  extern const a64::Block blocks[];            \
  extern const size_t block_count;             \
  extern uint64_t runs[];                      \
  }
SIDE(A)
SIDE(B)

struct Side {
  const char* name;
  Machine m;
  const a64::Function* f;
  size_t functions;
  const a64::Block* blocks;
  size_t block_count;
  const uint64_t* runs;
  std::vector<uint64_t> total = std::vector<uint64_t>(block_count), before = total;  // the decoding's runs alone, of the waves' whole frames
  uint64_t decoder = 0;
  std::vector<uint64_t> memory[2];  // the first decoder's stays: FFmpeg keeps tables made for it
  std::vector<float> samples = std::vector<float>(1024);
  void Open(const Sound& s) {
    std::vector<uint64_t>& mine = memory[!memory[0].empty()];
    mine.assign(size_t(4) << 17, 0);
    m.Call("xa_memory", {(P(mine.data()) + 63) & ~63ull, (size_t(4) << 20) - 64});
    decoder = m.Call("xa_open", {uint64_t(s.rate), uint64_t(s.channels)});
    if (!decoder) a64::Trap("xa_open");
    before.assign(runs, runs + block_count);
  }
  int Decode(const Bytes& p) {
    std::fill(samples.begin(), samples.end(), 9.0f);
    return int(m.Call("xa_decode", {decoder, P(p.data()), p.size() - kAfterFrame, P(samples.data())}));
  }
  void Count() {
    for (size_t i = 0; i < block_count; ++i) total[i] += runs[i] - before[i];
  }
};

// every size of the FFT and of the half IMDCT: random numbers of all magnitudes, zeros among them
static bool Transforms(Side& a, Side& b, std::mt19937& rng) {
  size_t runs = 0;
  std::vector<uint64_t> memory[2] = {std::vector<uint64_t>(1 << 20), std::vector<uint64_t>(1 << 20)};
  Side* const sides[2] = {&a, &b};
  for (int mdct = 0; mdct < 2; ++mdct) {
    for (int bits = mdct ? 4 : 2; bits <= (mdct ? 14 : 12); ++bits) {
      uint64_t s[2];
      for (int k = 0; k < 2; ++k) {
        sides[k]->m.Call("xa_memory", {(P(memory[k].data()) + 63) & ~63ull, (size_t(8) << 20) - 64});
        s[k] = sides[k]->m.Call("xa_transform_open", {uint64_t(bits), uint64_t(mdct)});
        if (!s[k]) return std::printf("%s of 1 << %d: not opened\n", mdct ? "half IMDCT" : "FFT", bits), false;
      }
      const size_t n = size_t(1) << (mdct ? bits - 1 : bits + 1);
      std::vector<float> in(n), out[2] = {std::vector<float>(n + 8, 5.0f), std::vector<float>(n + 8, 5.0f)};  // (what lies behind stays)
      for (int turn = 0; turn < (bits < 11 ? 40 : 3); ++turn, ++runs) {
        for (float& v : in) {
          const uint32_t r = rng();
          const int e = turn % 4 == 0 ? 127 : 127 - 30 + int(r >> 9 & 63) - (turn % 4 == 3 ? 90 : 0);
          const uint32_t w = (r & 0x80000000u) | uint32_t(e < 0 ? 0 : e) << 23 | (rng() & 0x7FFFFF);
          std::memcpy(&v, &w, 4);
          if (turn % 4 == 2 && (r & 3)) v = (r & 4) ? 0.0f : -0.0f;
        }
        for (int k = 0; k < 2; ++k) sides[k]->m.Call("xa_transform", {s[k], uint64_t(mdct), P(out[k].data()), P(in.data())});
        if (std::memcmp(out[0].data(), out[1].data(), (n + 8) * 4)) {
          std::printf("%s of 1 << %d: other results\n", mdct ? "half IMDCT" : "FFT", bits);
          return false;
        }
      }
    }
  }
  std::printf("%zu FFTs (4 to 4096 points) and half IMDCTs (16 to 16384): the same bits\n", runs);
  return true;
}

int main(int argc, char** argv) {
  if (argc < 6) return 2;
  Side a{"before", Machine(argv[1], A::functions, A::function_count), A::functions, A::function_count, A::blocks, A::block_count, A::runs};
  Side b{"after", Machine(argv[2], B::functions, B::function_count), B::functions, B::function_count, B::blocks, B::block_count, B::runs};
  const size_t most = size_t(std::atoi(argv[3]));
  std::mt19937 rng(3);
  std::vector<Sound> sounds;
  for (int i = 6; i < argc; ++i)
    if (Sound s; Read(argv[i], s)) sounds.push_back(std::move(s));
  const size_t files = sounds.size();
  for (int i = std::atoi(argv[4]); i--;) sounds.push_back(RandomSound(rng));
  size_t frames = 0, decoded = 0, counted = 0;
  for (size_t k = 0; k < sounds.size(); ++k) {
    const Sound& s = sounds[k];
    a.Open(s);
    b.Open(s);
    size_t n = 0;
    for (const Bytes& f : s.frames) {
      if (++n > most) break;
      const Bytes p = Packet(f, Bits(f, 0, 15));
      const int ra = a.Decode(p), rb = b.Decode(p);
      bool same = ra == rb;
      for (size_t i = 0; i < a.samples.size(); ++i) same &= std::memcmp(&a.samples[i], &b.samples[i], 4) == 0 || (std::isnan(a.samples[i]) && std::isnan(b.samples[i]));
      if (!same) {
        std::printf("sound %zu, frame %zu: returned %d and %d, or other samples\nFAIL\n", k, n, ra, rb);
        return 1;
      }
      ++frames;
      decoded += ra == 1;
      counted += k < files;
    }
    if (k < files) a.Count(), b.Count();
  }
  std::printf("%zu waves, %zu random sounds, %zu frames (%zu decoded): the same samples\n", files, sounds.size() - files, frames, decoded);
  if (!Transforms(a, b, rng)) return std::printf("FAIL\n"), 1;
  if (counted) {
    std::FILE* const listing = std::fopen(argv[5], "w");  // every block's address, length and runs
    for (Side* side : {&a, &b}) {
      std::vector<std::pair<uint64_t, size_t>> order(side->functions);
      uint64_t all = 0;
      for (size_t i = 0; i < order.size(); ++i) order[i].second = i;
      for (size_t i = 0; i < side->block_count; ++i) {
        const uint64_t done = side->total[i] * uint64_t(side->blocks[i].instructions);
        order[size_t(side->blocks[i].function)].first += done;
        all += done;
        if (listing) std::fprintf(listing, "%llx %d %llu\n", static_cast<unsigned long long>(side->blocks[i].address), side->blocks[i].instructions, static_cast<unsigned long long>(side->total[i]));
      }
      std::sort(order.begin(), order.end(), std::greater<>());
      std::printf("%s: %.0f instructions a frame of the waves (%zu)\n", side->name, double(all) / double(counted), counted);
      for (size_t i = 0; i < 16 && i < order.size() && order[i].first; ++i)
        std::printf("  %9.0f  %s\n", double(order[i].first) / double(counted), side->f[order[i].second].name);
    }
    if (listing) std::fclose(listing);
  }
  std::printf("PASS\n");
  return 0;
}
