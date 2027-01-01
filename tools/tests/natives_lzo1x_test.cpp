// Port 1162: natives/transformers-dotm/lzo1x_decompress.h. A packer that uses every instruction of the LZO1X format
// makes random streams whose text is known; the decoder gives that text back. With NATIVES_TEST_FFMPEG also the same
// result as FFmpeg's decoder (libavutil/lzo.c, compiled in). Then each stream cut short, with bytes changed and with too
// little room: never an access outside the buffers (they stand against the ends of their allocations; build with
// -fsanitize=address to see one), and nothing taken that FFmpeg refuses (but one
// shape it does not know).
//   clang++ -O2 -std=c++23 tools/tests/natives_lzo1x_test.cpp -o out/tools/natives_lzo1x_test.exe
//   with FFmpeg's: clang -O2 -c -DHAVE_AV_CONFIG_H -Isdk/thirdparty/FFmpeg sdk/thirdparty/FFmpeg/libavutil/lzo.c, then its
//   object and -DNATIVES_TEST_FFMPEG
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <memory>
#include <random>
#include <vector>

namespace banjo::hot {
inline uint8_t* Raw(uint8_t* base, uint32_t a) { return base + a; }
static uint64_t cards;
inline void Card(uint8_t*, uint32_t, uint32_t n) { cards += n; }
}  // namespace banjo::hot
#include "../../natives/transformers-dotm/lzo1x_decompress.h"

#if defined(NATIVES_TEST_FFMPEG)
extern "C" int av_lzo1x_decode(void* out, int* outlen, const void* in, int* inlen);
extern "C" void av_log(void*, int, const char*, ...) {}
extern "C" void av_memcpy_backptr(uint8_t* dst, int back, int cnt) {  // (libavutil/mem.c's, a byte at a time)
  for (; cnt > 0; --cnt, ++dst) *dst = dst[-back];
}
#endif

namespace {
std::mt19937_64 rng(1);
uint32_t R(uint32_t n) { return uint32_t(rng() % n); }
using Bytes = std::vector<uint8_t>;
uint64_t kinds[6];  // matches made: after literals, near, middle, far

void More(Bytes& s, size_t n) {  // what is over the instruction's own bits, n >= 1
  while (n > 255) s.push_back(0), n -= 255;
  s.push_back(uint8_t(n));
}

// One stream and its text.
void Make(Bytes& s, Bytes& text) {
  s.clear();
  text.clear();
  int state = 0;
  const int alphabet = R(2) ? 256 : 1 + R(4);
  const auto lit = [&](size_t n) {
    while (n--) {
      const uint8_t c = uint8_t(R(alphabet));
      s.push_back(c);
      text.push_back(c);
    }
  };
  if (R(2)) {  // the first byte's own run
    const uint32_t n = 1 + R(238);
    s.push_back(uint8_t(n + 17));
    lit(n);
    state = n < 4 ? int(n) : 4;
  } else {
    const uint32_t n = 4 + R(40);
    if (n <= 18) s.push_back(uint8_t(n - 3));
    else s.push_back(0), More(s, n - 18);
    lit(n);
    state = 4;
  }
  for (int k = R(160); k > 0; --k) {
    const size_t have = text.size();
    const uint32_t kind = R(6);
    size_t len = 0, dist = 0;
    if (kind == 0 && state == 0) {  // a run of literals
      const uint32_t n = R(8) ? 4 + R(20) : 4 + R(900);
      if (n <= 18) s.push_back(uint8_t(n - 3));
      else s.push_back(0), More(s, n - 18);
      lit(n);
      state = 4;
      continue;
    }
    const uint32_t after = R(4);
    if (kind == 1 && state >= 1) {  // the short match after literals
      const size_t from = state == 4 ? 0x801 : 1;
      if (have < from) continue;
      dist = from + R(uint32_t(std::min<size_t>(have - from + 1, 1024)));
      len = state == 4 ? 3 : 2;
      s.push_back(uint8_t(((dist - from) & 3) << 2 | after));
      s.push_back(uint8_t((dist - from) >> 2));
    } else if (kind == 2) {  // 3-8 bytes, up to 2 KB back
      len = 3 + R(6);
      dist = 1 + R(uint32_t(std::min<size_t>(have, 2048)));
      s.push_back(uint8_t((len - 1) << 5 | ((dist - 1) & 7) << 2 | after));
      s.push_back(uint8_t((dist - 1) >> 3));
    } else if (kind == 3 || kind == 4) {  // up to 16 KB back
      len = R(6) ? 2 + 1 + R(31) : 34 + R(1200);
      dist = 1 + R(uint32_t(std::min<size_t>(have, 16384)));
      if (len <= 33) s.push_back(uint8_t(32 | (len - 2)));
      else s.push_back(32), More(s, len - 33);
      const uint32_t w = uint32_t(dist - 1) << 2 | after;
      s.push_back(uint8_t(w));
      s.push_back(uint8_t(w >> 8));
    } else {  // 16 KB to 48 KB back
      if (have < 0x4001) {
        if (state == 0 && R(3) == 0) {  // grow the text
          const uint32_t n = 9000;
          s.push_back(0);
          More(s, n - 18);
          lit(n);
          state = 4;
        }
        continue;
      }
      len = R(6) ? 3 + R(7) : 10 + R(1200);
      dist = 0x4001 + R(uint32_t(std::min<size_t>(have - 0x4000, 0x7FFF)));
      const uint32_t d = uint32_t(dist - 0x4000);
      const uint8_t high = uint8_t(d >> 14 << 3);
      if (len <= 9) s.push_back(uint8_t(16 | high | (len - 2)));
      else s.push_back(uint8_t(16 | high)), More(s, len - 9);
      const uint32_t w = (d & 0x3FFF) << 2 | after;
      s.push_back(uint8_t(w));
      s.push_back(uint8_t(w >> 8));
    }
    ++kinds[kind];
    for (size_t i = 0; i < len; ++i) text.push_back(text[text.size() - dist]);
    lit(after);
    state = int(after);
  }
  s.insert(s.end(), {0x11, 0, 0});
}

int bad = 0;
void Fail(const char* what, int i) {
  if (++bad < 10) std::printf("  %s, stream %d\n", what, i);
}
}  // namespace

int main() {
  Bytes s, text;
  uint64_t total = 0, refused = 0, taken = 0;
  for (int i = 0; i < 4000; ++i) {
    Make(s, text);
    total += text.size();
    const auto run = [&](const Bytes& in, size_t room, int64_t& n) {
      // (exact allocations: an access past either end is outside)
      std::unique_ptr<uint8_t[]> src(new uint8_t[in.size() ? in.size() : 1]), dst(new uint8_t[room ? room : 1]);
      std::memcpy(src.get(), in.data(), in.size());
      size_t made = 0;
      n = lzo1x::Decode(src.get(), in.size(), dst.get(), room, made);
      if (made > room) Fail("made more than the room", i);
      return Bytes(dst.get(), dst.get() + (n > 0 ? n : 0));
    };
    int64_t n;
    if (run(s, text.size(), n) != text || n != int64_t(text.size())) Fail("the text differs", i);
    if (!text.empty()) {
      run(s, text.size() - 1, n);
      if (n >= 0) Fail("too little room taken", i);
    }
    for (int k = 0; k < 12; ++k) {
      Bytes t = s;
      if (k & 1) {
        t.resize(R(uint32_t(s.size())));
      } else {
        for (int c = 1 + R(3); c > 0; --c) t[R(uint32_t(t.size()))] = uint8_t(rng());
      }
      const Bytes got = run(t, text.size() + 64, n);
      ++(n < 0 ? refused : taken);
      if ((k & 1) && n >= 0) Fail("a cut stream taken", i);
#if defined(NATIVES_TEST_FFMPEG)
      // (FFmpeg refuses a stream whose first run of literals is followed by a short match, which the format allows and the
      // original decodes: liblzo's first_literal_run and match_next)
      const size_t second = t.empty() || t[0] <= 17 ? 0 : size_t(t[0]) - 16;
      if (n >= 0 && !(second && second < t.size() && t[second] < 16)) {
        Bytes in = t, out(text.size() + 64 + 12);
        in.resize(t.size() + 8);
        int in_left = int(t.size()), out_left = int(text.size() + 64);
        const int r = av_lzo1x_decode(out.data(), &out_left, in.data(), &in_left);
        out.resize(size_t(int(text.size() + 64) - out_left));
        if (r != 0 || in_left != 0 || out != got) Fail("FFmpeg differs", i);
      }
#endif
    }
  }
  // The function as the game calls it.
  struct Reg {
    union {
      uint64_t u64;
      uint32_t u32;
    };
  };
  struct Ctx {
    Reg r3, r4, r5, r6;
  } ctx{};
  Make(s, text);
  std::vector<uint8_t> mem(0x1000 + s.size() + text.size() + 0x100);
  std::memcpy(mem.data() + 0x100, s.data(), s.size());
  const uint32_t dst = uint32_t(0x200 + s.size()), at = 0x40, room = __builtin_bswap32(uint32_t(text.size() + 16));
  const auto call = [&](uint32_t to) {
    std::memcpy(mem.data() + at, &room, 4);
    ctx.r3.u64 = 0x100;
    ctx.r4.u64 = s.size();
    ctx.r5.u64 = to;
    ctx.r6.u64 = at;
    return lzo1x::Native(ctx, mem.data());
  };
  uint32_t n_be;
  if (!call(dst)) Fail("the call declined", 0);
  std::memcpy(&n_be, mem.data() + at, 4);
  if (ctx.r3.u64 != 0 || __builtin_bswap32(n_be) != text.size() || std::memcmp(mem.data() + dst, text.data(), text.size()))
    Fail("the call's result", 0);
  if (call(0x110)) Fail("an overlap taken", 0);
  if (!kinds[1] || !kinds[2] || !kinds[3] || kinds[5] < 1000) Fail("an instruction is missing", 0);
  std::printf("natives_lzo1x_test: 4000 streams, %.1f MB; damaged ones: %llu refused, %llu still whole; %s\n", double(total) / 1e6,
              (unsigned long long)refused, (unsigned long long)taken, bad ? "FAIL" : "PASS");
  return bad != 0;
}
