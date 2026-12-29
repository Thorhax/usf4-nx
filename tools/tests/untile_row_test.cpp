// Port 530 (mw3-nx v1.0.1): renut_engine/gpu/render/untile_row.h against the path it replaces.
//  - TiledRow2D::Offset equals TiledOffset2D (copied below from texture_layout.cpp) for every block of pitches 32 to 4096
//    blocks, rows 0 to 255, block sizes 4, 8 and 16 bytes.
//  - UntileSwapRow2D writes the bytes ReadLevel's run-and-swap path wrote (each block copied from its tiled offset, the
//    row then swapped 8in32 / 8in16), for rows starting at every allowed first block and of every length up to 80
//    blocks (a tail past the last whole 16 bytes too), and nothing past the row.
//  - UntileRowFits takes only 4-byte 8in32 and 8/16-byte 8in16 rows starting on a 16-byte group.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/untile_row_test.cpp -o urt && ./urt (exit 0: all pass)
//
// Port 1265 (MPayne3-nx, 2026-12-26), render/untile_tiles.h: a level's whole tiles copied in memory order, against each
// block from TiledOffset2D and the swap: every block size and swap, several pitches and first tiles, nothing written past
// the tiles; the sizes that fit; the linear row's copy.
#include "renut_engine/gpu/render/untile_row.h"
#include "renut_engine/gpu/render/untile_tiles.h"

#include <cstdio>
#include <cstring>
#include <vector>

using namespace renut::gpu;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    if (failures < 20)
      std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

// texture_layout.cpp's TiledOffset2D, as it stands (AlignMask(p, 32) = (p + 31) & ~31).
uint32_t RefTiledOffset2D(uint32_t x, uint32_t y, uint32_t pitch_blocks, uint32_t log2_block_bytes) {
  const uint32_t tiles_per_row = ((pitch_blocks + 31u) & ~31u) >> 5;
  const uint32_t shift = log2_block_bytes + 6;
  const uint32_t tile = (((x >> 5) + (y >> 5) * tiles_per_row) << shift) & 0x1FFFFFFFu;
  const uint32_t micro = (((x & 7) + ((y << 2) & 0x18)) << shift) >> 6;
  const uint32_t a = 2 * (tile + (micro & ~0xFu)) + (micro & 0xF) + (((y >> 3) & 1) << shift) + ((y & 1) << 4);
  const uint32_t b = ((2 * ((x >> 3) + ((y >> 2) & 2))) & 6) + ((y >> 4) & 1);
  return ((b & 1) << 11) + (((a >> 6) & 7) << 8) + ((b & ~1u) << 5) + ((a & ~0x1FFu) << 3) + (a & 0x3F);
}

// ReadLevel's old path for one row: each block from its tiled offset, then the row swapped in place.
void RefRow(const uint8_t *base, uint32_t pitch, uint32_t x0, uint32_t y, uint32_t bb, uint32_t log2, uint32_t endian,
            uint32_t count, uint8_t *out) {
  for (uint32_t x = 0; x < count; ++x)
    std::memcpy(out + size_t(x) * bb, base + RefTiledOffset2D(x0 + x, y, pitch, log2), bb);
  const uint32_t unit = (endian & 3) == 1 ? 2 : 4;
  for (size_t i = 0; i < size_t(count) * bb; i += unit)
    for (uint32_t k = 0; k < unit / 2; ++k) {
      const uint8_t t = out[i + k];
      out[i + k] = out[i + unit - 1 - k];
      out[i + unit - 1 - k] = t;
    }
}

}  // namespace

int main() {
  const uint32_t pitches[] = {32, 64, 96, 128, 160, 256, 320, 512, 1024, 4096};
  const uint32_t logs[] = {2, 3, 4};

  // Offsets.
  uint64_t offsets = 0;
  for (uint32_t pitch : pitches)
    for (uint32_t log2 : logs)
      for (uint32_t y = 0; y < 256; ++y) {
        const TiledRow2D row(pitch, y, log2);
        for (uint32_t x = 0; x < pitch; ++x) {
          ++offsets;
          if (row.Offset(x) != RefTiledOffset2D(x, y, pitch, log2)) {
            char what[96];
            std::snprintf(what, sizeof(what), "offset pitch %u log2 %u x %u y %u", pitch, log2, x, y);
            Check(false, what);
          }
        }
      }

  // Rows.
  uint64_t rows = 0;
  for (uint32_t pitch : {32u, 96u, 128u, 320u})
    for (uint32_t log2 : logs) {
      const uint32_t bb = 1u << log2;
      const uint32_t endian = bb == 4 ? 2 : 1;
      const uint32_t height = 72;
      size_t bytes = 0;
      for (uint32_t y = 0; y < height; ++y)
        for (uint32_t x = 0; x < pitch; ++x)
          bytes = std::max<size_t>(bytes, RefTiledOffset2D(x, y, pitch, log2) + bb);
      std::vector<uint8_t> src(bytes);
      uint32_t seed = 0x9E3779B9u ^ pitch ^ (log2 << 20);
      for (uint8_t &b : src) {
        seed = seed * 1664525u + 1013904223u;
        b = uint8_t(seed >> 24);
      }
      const uint32_t step = 16 / bb;
      std::vector<uint8_t> want(size_t(pitch) * bb + 32), got(size_t(pitch) * bb + 32);
      for (uint32_t y = 0; y < height; y += 3)
        for (uint32_t x0 = 0; x0 < pitch; x0 += step)
          for (uint32_t count = 1; count <= 80 && x0 + count <= pitch; count += (count < 20 ? 1 : 7)) {
            ++rows;
            std::fill(want.begin(), want.end(), 0xEE);
            std::fill(got.begin(), got.end(), 0xEE);
            Check(UntileRowFits(bb, endian, x0), "rows tested fit");
            RefRow(src.data(), pitch, x0, y, bb, log2, endian, count, want.data());
            UntileSwapRow2D(src.data(), pitch, x0, y, bb, log2, endian, count, got.data());
            if (want != got) {
              char what[96];
              std::snprintf(what, sizeof(what), "row pitch %u bb %u y %u x0 %u count %u", pitch, bb, y, x0, count);
              Check(false, what);
            }
          }
    }

  // Fits.
  Check(UntileRowFits(4, 2, 0) && UntileRowFits(4, 2, 4) && !UntileRowFits(4, 2, 2), "4-byte 8in32, group start");
  Check(!UntileRowFits(4, 1, 0) && !UntileRowFits(4, 0, 0) && !UntileRowFits(4, 3, 0), "4-byte other swaps not");
  Check(UntileRowFits(8, 1, 0) && UntileRowFits(8, 1, 2) && !UntileRowFits(8, 1, 1), "8-byte 8in16, group start");
  Check(!UntileRowFits(8, 2, 0), "8-byte 8in32 not");
  Check(UntileRowFits(16, 1, 0) && UntileRowFits(16, 1, 3) && !UntileRowFits(16, 2, 0), "16-byte 8in16");
  Check(!UntileRowFits(2, 1, 0) && !UntileRowFits(1, 0, 0), "1- and 2-byte blocks not");

  // Port 1265: whole tiles.
  uint64_t levels = 0;
  for (uint32_t log2 : logs) {
    Check(TileOrderOf(log2).ok, "a tile's order is found");
    const uint32_t bb = 1u << log2;
    for (uint32_t pitch : {32u, 64u, 90u, 160u, 256u}) {
      const uint32_t tiles_per_row = (pitch + 31) / 32, height = 96;
      std::vector<uint8_t> src(size_t(tiles_per_row) * (height / 32) * (1024u << log2));
      uint32_t seed = 0x51ED270Bu ^ pitch ^ (log2 << 20);
      for (uint8_t &b : src) {
        seed = seed * 1664525u + 1013904223u;
        b = uint8_t(seed >> 24);
      }
      for (uint32_t endian = 0; endian < 4; ++endian)
        for (uint32_t tx = 0; tx < tiles_per_row; ++tx)
          for (uint32_t ty = 0; ty < height / 32; ++ty)
            for (uint32_t tiles = 1; tx + tiles <= tiles_per_row; ++tiles) {
              ++levels;
              const uint32_t out_pitch = tiles * 32 * bb + 64;
              std::vector<uint8_t> want(size_t(out_pitch) * 33, 0xEE), got(want);
              const uint32_t flip = endian == 1 ? 1 : endian == 2 ? 3 : endian == 3 ? 2 : 0;
              for (uint32_t y = 0; y < 32; ++y)
                for (uint32_t x = 0; x < tiles * 32; ++x)
                  for (uint32_t i = 0; i < bb; ++i)
                    want[size_t(y) * out_pitch + x * bb + i] =
                        src[RefTiledOffset2D(tx * 32 + x, ty * 32 + y, pitch, log2) + (i ^ flip)];
              UntileTileRow(src.data() + TileOffset(pitch, tx * 32, ty * 32, log2), tiles, log2, endian, got.data(),
                            out_pitch);
              Check(want == got, "whole tiles");
            }
    }
  }
  Check(!TileOrderOf(0).ok && !TileOrderOf(1).ok && !TileOrderOf(5).ok, "1-, 2- and 32-byte blocks not");
  Check(UntileTilesFit(3, 32, 64, 32, 40) && !UntileTilesFit(3, 16, 0, 64, 64) && !UntileTilesFit(3, 0, 8, 64, 64) &&
            !UntileTilesFit(3, 0, 0, 31, 64) && !UntileTilesFit(3, 0, 0, 64, 31) && !UntileTilesFit(1, 0, 0, 64, 64),
        "tiles that fit");
  for (size_t n = 0; n < 300; ++n) {
    std::vector<uint8_t> in(n + 1), out(n + 2, 0xEE);
    for (size_t i = 0; i < n; ++i)
      in[i] = uint8_t(i * 7 + n);
    CopyRowAhead(out.data() + 1, in.data(), n);
    Check(out[0] == 0xEE && out[n + 1] == 0xEE && std::memcmp(out.data() + 1, in.data(), n) == 0, "a linear row");
  }

  if (failures) {
    std::printf("untile_row: %d failed (%llu offsets, %llu rows)\n", failures, (unsigned long long)offsets,
                (unsigned long long)rows);
    return 1;
  }
  std::printf("untile_row: all pass (%llu offsets, %llu rows, %llu rows of tiles)\n", (unsigned long long)offsets,
              (unsigned long long)rows, (unsigned long long)levels);
  return 0;
}
