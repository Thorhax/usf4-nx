#!/usr/bin/env python3
"""Port 1136: tools/dmc_ue3_shader_scan.cpp's LZX blocks with and without the pad byte after a stored block of odd size.
Builds the scanner's own source with a main of its own (tools/build_dmc_ue3_shader_scan.py; skipped without clang) and gives
its DecompXMemBlock made-up streams: stored blocks of 301, 302 and 397 bytes, as the LZX format says and as XMemCompress
writes them, and a torn one.
  python tools/tests/ue3_scan_lzx_pad_test.py
"""
import os
import subprocess
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import build_dmc_ue3_shader_scan as b  # noqa: E402

SOURCE = r"""
#define main scanner_main
#include "SCANNER"
#undef main

namespace {
// a stream of stored blocks: 16-bit little-endian words, bits from the top; a block's header (after the stream's one bit) is
// 3 bits of type and 24 of length, filled up to a word, then R0-R2 and the bytes
std::vector<uint8_t> Stored(const std::vector<std::vector<uint8_t>> &blocks, bool pad) {
  std::vector<uint8_t> out;
  bool first = true;
  for (size_t n = 0; n < blocks.size(); ++n) {
    const std::vector<uint8_t> &b = blocks[n];
    uint64_t bits = 0;
    int count = 0;
    const auto put = [&](uint32_t v, int size) {
      bits = (bits << size) | v;
      count += size;
    };
    if (first)
      put(0, 1);  // no call translation
    first = false;
    put(3, 3);
    put(uint32_t(b.size()), 24);
    while (count % 16)
      put(0, 1);
    for (int at = count - 16; at >= 0; at -= 16) {
      const uint16_t w = uint16_t(bits >> at);
      out.push_back(uint8_t(w));
      out.push_back(uint8_t(w >> 8));
    }
    for (int r = 0; r < 3; ++r) {
      const uint8_t one[4] = {1, 0, 0, 0};
      out.insert(out.end(), one, one + 4);
    }
    out.insert(out.end(), b.begin(), b.end());
    if (pad && (b.size() & 1) && n + 1 < blocks.size())
      out.push_back(0);
  }
  return out;
}
}  // namespace

int main() {
  std::vector<std::vector<uint8_t>> blocks;
  std::vector<uint8_t> want;
  for (const size_t size : {size_t(301), size_t(302), size_t(397)}) {
    std::vector<uint8_t> b;
    for (size_t i = 0; i < size; ++i)
      b.push_back(uint8_t(i * 7 + size));
    want.insert(want.end(), b.begin(), b.end());
    blocks.push_back(b);
  }
  int bad = 0;
  const auto expect = [&](bool ok, const char *what) {
    if (!ok) {
      std::printf("FAIL: %s\n", what);
      ++bad;
    }
  };
  for (const bool pad : {true, false}) {
    const std::vector<uint8_t> lzx = Stored(blocks, pad);
    // as XMemCompress frames it: 0xFF, the plain size and the packed size, big-endian
    std::vector<uint8_t> framed = {0xFF, uint8_t(want.size() >> 8), uint8_t(want.size()), uint8_t(lzx.size() >> 8), uint8_t(lzx.size())};
    framed.insert(framed.end(), lzx.begin(), lzx.end());
    std::vector<uint8_t> got(want.size(), 0xEE);
    const bool ok = DecompXMemBlock(framed.data(), framed.size(), got.data(), got.size(), 17);
    expect(ok && got == want, pad ? "a stream with the pad byte" : "a stream without it");
    // the claim itself: the stock decoder refuses the second kind
    MemFile in{}, out{};
    in.r = {lzx.data(), lzx.size(), 0};
    out.is_write = true;
    std::vector<uint8_t> stock(want.size(), 0xEE);
    out.w = {stock.data(), stock.size(), 0};
    auto *s = lzxd_init(&g_mem_sys, reinterpret_cast<mspack_file *>(&in), reinterpret_cast<mspack_file *>(&out), 17, 0, 0x8000,
                        off_t(want.size()), 0);
    const bool stock_ok = lzxd_decompress(s, off_t(want.size())) == MSPACK_ERR_OK && stock == want;
    lzxd_free(s);
    expect(stock_ok == pad, pad ? "the stock decoder takes the first kind" : "the stock decoder refuses the second kind");
    framed.resize(framed.size() / 3);
    expect(!DecompXMemBlock(framed.data(), framed.size(), got.data(), got.size(), 17), "a torn stream is refused by both");
  }
  std::printf("ue3_scan_lzx_pad_test: %s\n", bad ? "FAILED" : "OK");
  return bad ? 1 : 0;
}
"""

if not os.path.isfile(b.clang('clang++')) and os.name == 'nt':
    print('ue3_scan_lzx_pad_test: skipped, no clang')
    sys.exit(0)
with tempfile.TemporaryDirectory(prefix='ue3_scan_test_') as tmp:
    source = os.path.join(tmp, 'test.cpp')
    scanner = os.path.join(TOOLS, 'dmc_ue3_shader_scan.cpp').replace(os.sep, '/')
    open(source, 'w').write(SOURCE.replace('SCANNER', scanner))
    exe = b.build(os.path.join(tmp, 'test' + b.EXE), source, ('-Wno-unused-function',))
    sys.exit(subprocess.run([exe]).returncode)
