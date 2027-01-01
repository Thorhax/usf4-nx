// Port 863: rex/system/access_gen_rule.h, the chunks a heap operation raises and the chunk a readable answer is kept under.
// The rule that makes a kept answer safe: when an operation touches any byte of a query range that is kept under one chunk,
// that chunk is among the ones the operation raises (a query across chunks, or past the table, is kept under the heap's
// generation, which every operation raises). Checked against random operations and queries, the table's edges, a size
// near 4 GB, an empty size and a range past the 64 chunks.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/access_gen_rule_test.cpp -o agr && ./agr
#include "rex/system/access_gen_rule.h"

#include <cstdio>
#include <random>

using namespace rex::memory;

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
}  // namespace

int main() {
  // Plain cases.
  uint32_t a = 9, b = 9;
  AccessGenChunks(0, 1, 0, &a, &b);
  Check(a == 0 && b == 0, "one byte at 0: chunk 0");
  AccessGenChunks((1u << 24) - 1, 2, 0, &a, &b);
  Check(a == 0 && b == 1, "two bytes across the first boundary: chunks 0 and 1");
  AccessGenChunks(5u << 24, 0, 0, &a, &b);
  Check(a == 5 && b == 5, "size 0 is one byte");
  AccessGenChunks((1u << 24) - 4, 4, 0, &a, &b);
  Check(a == 0 && b == 0, "the last four bytes of chunk 0, no slop: chunk 0");
  AccessGenChunks((1u << 24) - 4, 4, 1, &a, &b);
  Check(a == 0 && b == 1, "one byte of slop reaches the next chunk and raises it too");
  AccessGenChunks(63ull << 24, 1u << 24, 0, &a, &b);
  Check(a == 63 && b == 63, "the last chunk");
  AccessGenChunks(63ull << 24, (1u << 24) + 1, 0, &a, &b);
  Check(a == 0 && b == kAccessGenChunks - 1, "past the table: every chunk");
  AccessGenChunks(64ull << 24, 1, 0, &a, &b);
  Check(a == 0 && b == kAccessGenChunks - 1, "starting past the table: every chunk");
  AccessGenChunks(0xFFFFFFF0ull, 0xFFFFFFFFull, 0xFFFFFFFFull, &a, &b);
  Check(a == 0 && b == kAccessGenChunks - 1, "a size near 4 GB does not wrap");
  AccessGenChunks(~0ull - 3, 100, 0, &a, &b);
  Check(a == 0 && b == kAccessGenChunks - 1, "an offset near 2^64 does not wrap into chunk 0");

  Check(AccessGenChunkOf(0, 0) == 0, "chunk of a byte");
  Check(AccessGenChunkOf((3u << 24) + 5, (4u << 24) - 1) == 3, "a range ending at the chunk's last byte");
  Check(AccessGenChunkOf((3u << 24) + 5, 4u << 24) == kAccessGenNone, "a range across a boundary: the heap's");
  Check(AccessGenChunkOf(64ull << 24, (64ull << 24) + 1) == kAccessGenNone, "past the table: the heap's");
  Check(AccessGenChunkOf(9, 8) == kAccessGenNone, "lo > hi: the heap's");

  // The safety rule, at random.
  std::mt19937_64 rng(863);
  auto pick = [&](uint64_t n) { return n ? rng() % n : 0; };
  uint64_t checked = 0, kept_under_chunk = 0;
  for (int i = 0; i < 2000000; ++i) {
    const uint64_t span = (i & 1) ? (1ull << 30) : (1ull << 26);  // the whole table, or its first four chunks
    const uint64_t off = pick(span + (1ull << 25)), size = (i % 7 == 0) ? 0 : (1 + pick(i % 3 ? (1u << 20) : (1ull << 27)));
    const uint64_t slop = (i % 5 == 0) ? 0 : pick(1u << 16);
    uint32_t first, last;
    AccessGenChunks(off, size, slop, &first, &last);
    // the bytes the operation may change: [off, off + max(size, 1) - 1 + slop]
    const uint64_t end = off + (size ? size : 1) - 1 + slop;
    // a query that overlaps them
    const uint64_t qlo = off > 1000 && (i & 2) ? off - pick(1000) : off + pick(end - off + 1);
    const uint64_t qhi = qlo + pick(i % 4 ? 4096 : (1ull << 25));
    if (qhi < off || qlo > end) continue;  // no overlap
    ++checked;
    const uint32_t c = AccessGenChunkOf(qlo, qhi);
    if (c != kAccessGenNone) {
      ++kept_under_chunk;
      if (!(c >= first && c <= last)) {
        Check(false, "an answer kept under a chunk the overlapping operation did not raise");
        std::printf("  op [%llu, %llu] chunks %u..%u; query [%llu, %llu] chunk %u\n", (unsigned long long)off,
                    (unsigned long long)end, first, last, (unsigned long long)qlo, (unsigned long long)qhi, c);
        break;
      }
    }
  }
  Check(checked > 100000 && kept_under_chunk > 10000, "the random run saw enough overlapping, chunk-kept cases");
  std::printf("%llu overlapping pairs checked, %llu kept under a chunk\n", (unsigned long long)checked,
              (unsigned long long)kept_under_chunk);
  std::printf("%d failures\n", failures);
  return failures ? 1 : 0;
}
