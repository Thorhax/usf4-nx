// Port 506 (dmc_devil-nx v1.0.1's upload ring reclaim; dmc_upload_ring_reclaim): render/upload_ring_sizes.h's smaller
// chunks, the sizes UploadRing::AddChunk tries after a reclaim. Each below the full size, none below the request, none
// zero, none twice, in DmC's order (8 MB, 4 MB, the request rounded up to 1 MB, the request).
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/upload_ring_sizes_test.cpp -o urs && ./urs (exit 0: all pass)
#include "renut_engine/gpu/render/upload_ring_sizes.h"

#include <cstdio>
#include <initializer_list>
#include <vector>

using renut::gpu::UploadChunkFallbacks;

namespace {

constexpr uint64_t MB = uint64_t(1) << 20;
int failures = 0;

void Expect(uint64_t size, uint64_t min_size, std::initializer_list<uint64_t> want) {
  uint64_t out[4] = {};
  const size_t n = UploadChunkFallbacks(size, min_size, out);
  const std::vector<uint64_t> got(out, out + n), expected(want);
  if (got != expected) {
    std::printf("FAIL: size %llu min %llu: got", (unsigned long long)size, (unsigned long long)min_size);
    for (uint64_t v : got)
      std::printf(" %llu", (unsigned long long)v);
    std::printf(", want");
    for (uint64_t v : expected)
      std::printf(" %llu", (unsigned long long)v);
    std::printf("\n");
    ++failures;
  }
  for (uint64_t v : got) {  // the rules, whatever the case
    if (v == 0 || v >= size || v < min_size) {
      std::printf("FAIL: size %llu min %llu: %llu breaks a rule\n", (unsigned long long)size,
                  (unsigned long long)min_size, (unsigned long long)v);
      ++failures;
    }
  }
}

}  // namespace

int main() {
  // A growth chunk: the 16 MB chunk for a small request.
  Expect(16 * MB, 64 * 1024 + 300, {8 * MB, 4 * MB, 1 * MB, 64 * 1024 + 300});
  // A request of 5.5 MB: 4 MB is below it, the request rounded is 6 MB.
  Expect(16 * MB, 5 * MB + MB / 2, {8 * MB, 6 * MB, 5 * MB + MB / 2});
  // A request of exactly 4 MB: 4 MB once (rounded to itself), not three times.
  Expect(16 * MB, 4 * MB, {8 * MB, 4 * MB});
  // A request bigger than a chunk: the full size is the request, nothing smaller is allowed.
  Expect(20 * MB, 20 * MB, {});
  // Init's chunk (the request is the chunk size): nothing smaller.
  Expect(16 * MB, 16 * MB, {});
  // A zero request: no zero-byte chunk.
  Expect(16 * MB, 0, {8 * MB, 4 * MB, 1 * MB});
  // A request of 9 MB: 8 MB and 4 MB are too small.
  Expect(16 * MB, 9 * MB, {9 * MB});
  if (failures == 0)
    std::printf("upload_ring_sizes_test: all pass\n");
  return failures == 0 ? 0 : 1;
}
