//   clang++ -std=c++20 -O2 -Wall -Wextra -I sdk/include tools/tests/xmo_samples_test.cpp -o out/xmo_samples_test.exe
// Port 1684 (host code round 2, 2026-12-27): the frames that XmaContext::DecodeXmoFrame takes out of a SampleRun (rex/audio/xma/xmo_samples.h), in its
// own memory and over a kept sound, as 16 bits and as floats, against the way before: all of the stream's floats in one vector, each frame converted from
// there. Packets of every length Opus has, streams that end inside a frame, jumps ahead, a kept sound that outgrows its memory while others read it.
#include <rex/audio/xma/frame_pcm.h>
#include <rex/audio/xma/xmo_samples.h>

#include <cstdio>
#include <cstdlib>
#include <limits>
#include <random>

using namespace rex::audio::xma;

static std::mt19937 rng(7);
static void Convert(const float* in, uint8_t* out, uint32_t count) {  // xma_context.cpp's ConvertOne, a sample at a time
  for (uint32_t i = 0; i < count; ++i) {
    float f;
    std::memcpy(&f, reinterpret_cast<const uint8_t*>(in) + 4 * i, 4);
    const uint16_t v = uint16_t(FrameSampleRule(f));
    out[2 * i] = uint8_t(v >> 8);
    out[2 * i + 1] = uint8_t(v);
  }
}
static void Check(bool ok, const char* what, int line) {
  if (ok) return;
  std::printf("FAIL: %s (line %d)\n", what, line);
  std::exit(1);
}
#define CHECK(x) Check((x), #x, __LINE__)

constexpr size_t kFrame = 512;
struct Sound {
  int channels;
  std::vector<std::vector<float>> packets;
  std::vector<float> all;
};
static Sound Make() {
  static const int kLengths[] = {120, 240, 480, 960, 1920, 2880, 5760, 60};
  Sound s{1 + int(rng() % 2), {}, {}};
  const bool usual = rng() % 3 != 0;
  for (int n = 1 + int(rng() % 60); n--;) {
    std::vector<float> p(size_t(usual ? 960 : kLengths[rng() % 8]) * s.channels);
    for (float& v : p) v = rng() % 400 ? float(int(rng() % 2400001) - 1200000) / 1e6f : rng() % 2 ? std::numeric_limits<float>::quiet_NaN() : -0.0f;
    s.all.insert(s.all.end(), p.begin(), p.end());
    s.packets.push_back(std::move(p));
  }
  return s;
}
struct Kept {
  SampleKeep pcm;
  std::vector<size_t> ends;
  size_t done = 0;
};
struct Reader {
  const Sound& s;
  Kept* kept;
  uint32_t unit;
  bool stereo;
  SampleRun run{};
  size_t next = 0, start = 0, frame = 0;

  void Next() {
    const std::vector<float>& p = s.packets[next];
    if (kept) {
      while (kept->done <= next) {
        const std::vector<float>& q = s.packets[kept->done++];
        uint8_t* const to = kept->pcm.room(q.size() * unit);
        if (unit == 2) Narrow(q.data(), to, q.size(), Convert);
        else std::memcpy(to, q.data(), q.size() * 4);
        kept->pcm.commit(q.size() * unit);
        kept->ends.push_back(kept->pcm.size());
      }
      run.See(kept->pcm.data(), kept->ends[next]);
    } else {
      uint8_t* const room = run.room(5760 * size_t(s.channels) * 4);
      std::memcpy(room, p.data(), p.size() * 4);
      if (unit == 2) Narrow(reinterpret_cast<const float*>(room), room, p.size(), Convert);
      run.commit(p.size());
    }
    ++next;
  }
  // a frame from stream sample `a` on, 16 bits in `out`
  void Frame(size_t a, uint8_t* out) {
    const size_t ch = size_t(s.channels), wide = stereo ? 2 : 1;
    while (start + run.size() / ch < a + kFrame && next < s.packets.size()) Next();
    if (a > start) {
      const size_t drop = std::min(a - start, run.size() / ch);
      run.drop(drop * ch);
      start += drop;
    }
    const size_t end = start + run.size() / ch, have = std::min(kFrame, end > a ? end - a : 0);
    std::memset(out, 0xEE, kFrame * 2 * wide);
    if (unit == 2) {
      const uint8_t* const from = run.read() + (have ? (a - start) * ch * 2 : 0);
      if (stereo && ch == 1) Twice(from, out, have);
      else if (have) std::memcpy(out, from, have * ch * 2);
      std::memset(out + have * 2 * wide, 0, (kFrame - have) * 2 * wide);
    } else {
      std::vector<float> f(kFrame * wide);
      const float* const in = reinterpret_cast<const float*>(run.read()) + (have ? (a - start) * ch : 0);
      for (size_t i = 0; i < have; ++i)
        for (size_t c = 0; c < wide; ++c) f[i * wide + c] = !stereo && ch == 2 ? 0.5f * (in[2 * i] + in[2 * i + 1]) : in[i * ch + (ch - 1) * c];
      Convert(f.data(), out, uint32_t(f.size()));
    }
  }
};
static void Before(const Sound& s, size_t a, bool stereo, uint8_t* out) {
  const size_t ch = size_t(s.channels), wide = stereo ? 2 : 1, total = s.all.size() / ch;
  std::vector<float> f(kFrame * wide);
  for (size_t i = 0; i < kFrame && a + i < total; ++i)
    for (size_t c = 0; c < wide; ++c) f[i * wide + c] = !stereo && ch == 2 ? 0.5f * (s.all[(a + i) * 2] + s.all[(a + i) * 2 + 1]) : s.all[(a + i) * ch + (ch - 1) * c];
  Convert(f.data(), out, uint32_t(f.size()));
}

int main() {
  size_t frames = 0, grown = 0;
  for (int round = 0; round < 3000; ++round) {
    const Sound s = Make();
    // the kept sound's memory as XmoStoreAcquire takes it: right, or too small (packets longer than 20 ms)
    const size_t right = s.packets.size() * 960 * size_t(s.channels);
    Kept keep2{SampleKeep(right * 2), {}, 0}, keep4{SampleKeep(right * 4), {}, 0};
    std::vector<Reader> readers;
    readers.reserve(12);
    for (int k = 0; k < 12; ++k) {
      const bool stereo = s.channels == 2 ? k % 3 != 2 : k % 2 == 0;
      const uint32_t unit = (s.channels == 2 && !stereo) || k >= 9 ? 4 : 2;  // (DecodeXmoFrame's rule, and floats for every kind)
      readers.push_back(Reader{s, k & 1 ? (unit == 2 ? &keep2 : &keep4) : nullptr, unit, stereo});
      if (readers.back().kept) readers.back().run.StartKept(unit);
      else readers.back().run.Start(unit);
    }
    const size_t total = s.all.size() / size_t(s.channels);
    std::vector<size_t> at(readers.size(), rng() % 300);  // (a pre-skip)
    for (size_t left = readers.size() * (total / kFrame + 3); left--;) {
      const size_t r = rng() % readers.size();
      if (at[r] > total + 2 * kFrame) continue;
      uint8_t now[2048], before[2048];
      readers[r].Frame(at[r], now);
      Before(s, at[r], readers[r].stereo, before);
      CHECK(std::memcmp(now, before, readers[r].stereo ? 2048 : 1024) == 0);
      ++frames;
      if (rng() % 8) at[r] += kFrame;                       // (else the same frame again: a loop of one)
      if (rng() % 40 == 0) at[r] += rng() % 9000;           // a jump ahead, decoded through
    }
    grown += keep2.pcm.size() > right * 2;
  }
  CHECK(grown > 100);
  std::printf("%zu frames by twelve kinds of readers, %zu kept sounds that outgrew their memory: the same samples\nxmo_samples_test: ok\n", frames, grown);
  return 0;
}
