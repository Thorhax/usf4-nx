// Port 1187 (mf2_nx, MasaGratoR): the GPU's untile (shaders/host/guest_untile_cs.hlsl) and its rules.
//  - The shader's arithmetic (guest_untile_math.hlsli, included here as C++) gives TiledOffset2D's offsets
//    (render/texture_layout.cpp, included as it is) and SwapEndian's words.
//  - The shader's loop, written here as its main() does it, over a raw copy of GpuUntileExtent's bytes of the storage makes
//    the rows the CPU's block-by-block untile makes; nothing past the copy is read, nothing outside the rows written.
//  - GpuUntileExtent is the largest offset any used block has (all blocks tried), GpuUntileFits' limits, the buffer's sizes.
//
// clang++ -std=c++20 -O2 -static -I app/src -I app/src/renut_engine/gpu tools/tests/guest_untile_test.cpp
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

namespace hlsl {
using uint = uint32_t;
#include "shaders/host/guest_untile_math.hlsli"
}  // namespace hlsl
#include "renut_engine/gpu/render/gpu_untile_rule.h"

using namespace renut::gpu;

namespace {
int failures = 0;
void Check(bool ok, const char *what) {
  if (!ok && ++failures < 20)
    std::printf("FAIL: %s\n", what);
}

// texture_layout.cpp's TiledOffset2D as it stands (that file needs the SDK; untile_row_test.cpp has the same copy).
uint32_t TiledOffset2D(uint32_t x, uint32_t y, uint32_t pitch_blocks, uint32_t log2_block_bytes) {
  const uint32_t tiles_per_row = ((pitch_blocks + 31u) & ~31u) >> 5;
  const uint32_t shift = log2_block_bytes + 6;
  const uint32_t tile = (((x >> 5) + (y >> 5) * tiles_per_row) << shift) & 0x1FFFFFFFu;
  const uint32_t micro = (((x & 7) + ((y << 2) & 0x18)) << shift) >> 6;
  const uint32_t a = 2 * (tile + (micro & ~0xFu)) + (micro & 0xF) + (((y >> 3) & 1) << shift) + ((y & 1) << 4);
  const uint32_t b = ((2 * ((x >> 3) + ((y >> 2) & 2))) & 6) + ((y >> 4) & 1);
  return ((b & 1) << 11) + (((a >> 6) & 7) << 8) + ((b & ~1u) << 5) + ((a & ~0x1FFu) << 3) + (a & 0x3F);
}

// SwapEndian's bytes: byte i of a word comes from byte i ^ 0, 1, 3, 2.
void SwapBytes(uint32_t endian, uint8_t *p, size_t n) {
  static const uint32_t flip[4] = {0, 1, 3, 2};
  for (size_t i = 0; i + 4 <= n; i += 4) {
    uint8_t w[4];
    std::memcpy(w, p + i, 4);
    for (uint32_t k = 0; k < 4; ++k)
      p[i + k] = w[k ^ flip[endian]];
  }
}

struct Push {
  uint32_t source, dest, w, h, pitch, origin, row_pitch, format;
};
// guest_untile_cs.hlsl's main(), its loads and stores checked against the buffers' ends
void Shader(const Push &g, const std::vector<uint8_t> &src, std::vector<uint8_t> &dst, uint32_t gx, uint32_t gy) {
  const auto load = [&](uint32_t at) {
    uint32_t v = 0;
    Check(at % 4 == 0 && size_t(at) + 4 <= src.size(), "a load inside the raw copy");
    if (size_t(at) + 4 <= src.size())
      std::memcpy(&v, &src[at], 4);
    return v;
  };
  const auto store = [&](uint32_t at, uint32_t v) {
    Check(at % 4 == 0 && size_t(at) + 4 <= dst.size(), "a store inside the rows");
    if (size_t(at) + 4 <= dst.size())
      std::memcpy(&dst[at], &v, 4);
  };
  for (uint32_t iy = 0; iy < gy * 8; ++iy)
    for (uint32_t ix = 0; ix < gx * 8; ++ix) {
      if (ix >= g.w || iy >= g.h)
        continue;
      const uint32_t endian = g.format & 3u, log2 = (g.format >> 8) & 7u;
      const uint32_t from =
          g.source + hlsl::GuestTiledOffset2D(ix + (g.origin & 0xFFFFu), iy + (g.origin >> 16), g.pitch, log2);
      const uint32_t to = g.dest + iy * g.row_pitch + (ix << log2);
      store(to, hlsl::GuestSwapWord(load(from), endian));
      if (log2 >= 3u)
        store(to + 4, hlsl::GuestSwapWord(load(from + 4), endian));
      if (log2 >= 4u) {
        store(to + 8, hlsl::GuestSwapWord(load(from + 8), endian));
        store(to + 12, hlsl::GuestSwapWord(load(from + 12), endian));
      }
    }
}
}  // namespace

int main() {
  for (uint32_t log2 = 0; log2 <= 4; ++log2)
    for (uint32_t pitch : {32u, 40u, 64u, 96u, 160u, 512u, 1024u, 2048u})
      for (uint32_t y = 0; y < 200; ++y)
        for (uint32_t x = 0; x < pitch; ++x)
          Check(hlsl::GuestTiledOffset2D(x, y, pitch, log2) == TiledOffset2D(x, y, pitch, log2), "the tiled offset");

  std::mt19937 rng(7);
  uint32_t fitted = 0;
  for (int round = 0; round < 600; ++round) {
    GpuUntileLevel l;
    l.log2_block_bytes = 2 + rng() % 3;
    l.blocks_w = 1 + rng() % 300;
    l.blocks_h = 1 + rng() % 300;
    if (rng() % 8 == 0)
      l.x_blocks = rng() % 32, l.y_blocks = rng() % 32;
    l.pitch_blocks = l.x_blocks + l.blocks_w + (rng() % 2 ? rng() % 64 : 0);
    const uint32_t endian = rng() % 4, bytes = 1u << l.log2_block_bytes;
    uint64_t last = 0;
    for (uint32_t y = 0; y < l.blocks_h; ++y)
      for (uint32_t x = 0; x < l.blocks_w; ++x)
        last = std::max<uint64_t>(last, TiledOffset2D(x + l.x_blocks, y + l.y_blocks, l.pitch_blocks, l.log2_block_bytes));
    const uint64_t extent = GpuUntileExtent(l, TiledOffset2D);
    Check(extent == last + bytes, "the extent is the last used byte's");
    if (!GpuUntileFits(l))
      continue;
    ++fitted;
    const uint32_t lead = (rng() % 4) * 512, at = (rng() % 4) * 512;
    std::vector<uint8_t> chunk(lead + size_t(extent));
    for (uint8_t &b : chunk)
      b = uint8_t(rng());
    const uint32_t row_pitch = (l.blocks_w * bytes + 255) & ~255u;
    std::vector<uint8_t> want(at + size_t(row_pitch) * l.blocks_h, 0xCD), got = want;
    for (uint32_t y = 0; y < l.blocks_h; ++y) {
      uint8_t *row = &want[at + size_t(y) * row_pitch];
      for (uint32_t x = 0; x < l.blocks_w; ++x)
        std::memcpy(row + x * bytes,
                    &chunk[lead + TiledOffset2D(x + l.x_blocks, y + l.y_blocks, l.pitch_blocks, l.log2_block_bytes)], bytes);
      SwapBytes(endian, row, size_t(l.blocks_w) * bytes);
    }
    Shader({lead, at, l.blocks_w, l.blocks_h, l.pitch_blocks, l.x_blocks | l.y_blocks << 16, row_pitch,
            endian | l.log2_block_bytes << 8},
           chunk, got, (l.blocks_w + 7) / 8, (l.blocks_h + 7) / 8);
    Check(got == want, "the same rows as the CPU's");
  }
  Check(fitted > 200, "levels the rule takes");

  const auto fits = [](uint32_t w, uint32_t h, uint32_t pitch, uint32_t log2, uint32_t x = 0, uint32_t y = 0) {
    return GpuUntileFits({pitch, x, y, w, h, log2});
  };
  Check(fits(1024, 1024, 1024, 3) && fits(128, 64, 128, 3) && fits(64, 64, 64, 4), "large levels");
  Check(!fits(64, 64, 64, 3), "a small level is the CPU's");
  Check(!fits(1024, 1024, 1024, 1) && !fits(1024, 1024, 1024, 5) && !fits(0, 64, 64, 3), "block sizes, empty levels");
  Check(!fits(256, 256, 1024, 3), "a strip of a wide storage is the CPU's");
  Check(!fits(256, 256, 256, 3, 8), "past the pitch");
  Check(!fits(8192, 8192, 8192, 4) && !fits(9000, 64, 9000, 3) && !fits(~0u, ~0u, ~0u, 4), "too large");

  const uint64_t mb = 1u << 20, cap = 32 * mb;
  Check(GpuUntileBufferSize(0, 0, mb, cap) == 4 * mb, "the first buffer");
  Check(GpuUntileBufferSize(4 * mb, 3 * mb, mb, cap) == 4 * mb, "room left");
  Check(GpuUntileBufferSize(4 * mb, 3 * mb, 2 * mb, cap) == 8 * mb, "doubled");
  Check(GpuUntileBufferSize(4 * mb, 0, 20 * mb, cap) == 32 * mb, "large enough for the level");
  Check(GpuUntileBufferSize(32 * mb, 30 * mb, 4 * mb, cap) == 0, "full at its cap: the CPU");
  Check(GpuUntileBufferSize(0, 0, 40 * mb, cap) == 0 && GpuUntileBufferSize(0, 0, mb, 0) == 0, "never past the cap");
  Check(GpuUntileBufferSize(24 * mb, 24 * mb, 25 * mb, 26 * mb) == 26 * mb, "a cap no power of two");
  std::printf("guest_untile_test: %u levels, %s\n", fitted, failures ? "FAILED" : "OK");
  return failures ? 1 : 0;
}
