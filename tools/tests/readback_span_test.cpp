// Port 1086: the bytes of a readback buffer a frame's entries are read from (renut_engine/gpu/render/readback_span.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/readback_span_test.cpp -o readback_span_test && ./readback_span_test
#include "renut_engine/gpu/render/readback_span.h"

#include <cstdio>
#include <random>
#include <vector>

int main() {
  using namespace renut::gpu;
  int bad = 0;
  const auto expect = [&](bool ok, const char *what) {
    if (!ok && ++bad < 20)
      std::printf("FAIL: %s\n", what);
  };
  std::mt19937 rng(1086);
  // The level readbacks as draw.cpp queues them: up to 16 entries of at most 128x128 texels of 4 or 8 bytes in rows of 128
  // texels, packed one behind the other. Every texel lies in the span, no two entries overlap, all fit the buffer.
  constexpr uint32_t side = 128, stride = side * side * 8, count = 16;
  constexpr uint64_t bytes = uint64_t(stride) * count;
  for (int round = 0; round < 3000; ++round) {
    struct Entry {
      uint32_t offset, width, height, texel;
    };
    std::vector<Entry> list;
    const uint32_t n = 1 + rng() % count;
    for (uint32_t i = 0; i < n; ++i) {
      const uint32_t w = 1 + rng() % side, h = round % 7 ? 1 + rng() % side : side, texel = rng() % 2 ? 4 : 8;
      const uint32_t offset =
          list.empty() ? 0 : ReadbackNextOffset(list.back().offset, list.back().height * side * list.back().texel);
      expect(offset % 512 == 0, "an offset on a 512-byte boundary");
      expect(offset <= i * stride, "never past the old fixed place");
      list.push_back({offset, w, h, texel});
    }
    ReadbackSpan span;
    for (const Entry &e : list)
      span.Add(e.offset, e.height, side * e.texel, e.width * e.texel, bytes);
    const uint64_t begin = span.Begin(), end = span.End(bytes);
    expect(!span.whole && begin < end && end <= bytes, "a span inside the buffer");
    uint64_t last = 0;
    for (const Entry &e : list) {
      expect(e.offset >= last, "entries do not overlap");
      last = e.offset + (uint64_t(e.height - 1) * side + e.width) * e.texel;
      expect(e.offset >= begin && last <= end, "every texel inside the span");
    }
    expect(begin == 0 && end == last, "nothing but the entries");
  }
  {  // one 64x32 level of 16-bit texels: 32 KB, not 2 MB
    ReadbackSpan span;
    span.Add(0, 32, side * 8, 64 * 8, bytes);
    expect(span.Begin() == 0 && span.End(bytes) == 31 * 1024 + 512, "one small level");
  }
  {  // nothing to read, and entries that do not fit
    ReadbackSpan none;
    none.Add(100, 0, 256, 16, 1000);
    none.Add(100, 4, 256, 0, 1000);
    expect(none.Begin() == 0 && none.End(1000) == 0, "nothing: an empty range");
    for (const auto &[o, r, p, b] : std::vector<std::array<uint64_t, 4>>{
             {900, 1, 0, 101}, {0, 5, 256, 16}, {1001, 1, 0, 1}, {0, UINT64_MAX, UINT64_MAX, 1}, {UINT64_MAX, 1, 0, 1}}) {
      ReadbackSpan out;
      out.Add(10, 1, 0, 5, 1000);
      out.Add(o, r, p, b, 1000);
      expect(out.Begin() == 0 && out.End(1000) == 1000, "an entry past the buffer: the whole buffer");
    }
    ReadbackSpan last;
    last.Add(900, 1, 0, 100, 1000);
    expect(last.Begin() == 900 && last.End(1000) == 1000, "an entry up to the last byte");
  }
  std::printf("readback_span_test: %s\n", bad ? "FAILED" : "OK");
  return bad ? 1 : 0;
}
