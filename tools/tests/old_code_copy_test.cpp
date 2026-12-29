// Port 1214 (fh1-nx, KazekiKitten): sdk/src/ui/switch_old_copy.h, what is handed out of the loader's copy of the code.
//   clang++ -std=c++20 -O2 -static -I sdk/src/ui tools/tests/old_code_copy_test.cpp -o t.exe && ./t.exe
#include "switch_old_copy.h"

#include <cstdio>
#include <vector>

using namespace rex::old_copy;

static int g_bad = 0;
#define CHECK(x) do { if (!(x)) { std::printf("FAIL %d: %s\n", __LINE__, #x); ++g_bad; } } while (0)

int main() {
  constexpr uint64_t kHeap = 0x2000000000ull, KB = 1024, MB = KB * KB;
  // Katamari's shape: text, read-only data, the relocated read-only part, the data.
  const Piece all[4] = {{kHeap, 44 * MB}, {kHeap + 44 * MB, 15 * MB + 512 * KB}, {kHeap + 59 * MB + 512 * KB, 512 * KB},
                        {kHeap + 60 * MB, 35 * MB}};
  Piece r = Range(all, 4, 3);
  CHECK(r.at == kHeap && r.size == 60 * MB);
  r = Range(all, 2, -1);  // the data left where it was
  CHECK(r.at == kHeap && r.size == 59 * MB + 512 * KB);
  CHECK(Range(all, 0, -1).size == 0);
  CHECK(Range(all, 4, 0).size == 0);
  const Piece hole[3] = {{kHeap, 4 * MB}, {kHeap + 5 * MB, 4 * MB}, {kHeap + 9 * MB, MB}};
  r = Range(hole, 3, -1);
  CHECK(r.at == kHeap && r.size == 4 * MB);

  // The kernel's map: ranges with holes and lent pages.
  std::vector<Memory> map = {{kHeap - MB, MB, true}, {kHeap, 60 * MB, true}, {kHeap + 60 * MB, 100 * MB, true}};
  int asked = 0;
  const auto query = [&](uint64_t at) {
    ++asked;
    for (const Memory& m : map)
      if (at >= m.at && at - m.at < m.size) return m;
    return Memory{};
  };
  const Piece range = Range(all, 4, 3);
  const uint64_t a = Take(range, 0, 32 * MB, 64 * KB, query);
  CHECK(a == kHeap && asked == 1);
  const uint64_t b = Take(range, a + 32 * MB, 24 * MB, 2 * MB, query);
  CHECK(b == kHeap + 32 * MB);
  CHECK(Take(range, b + 24 * MB, 4 * MB, 4 * KB, query) == kHeap + 56 * MB);
  CHECK(Take(range, b + 24 * MB, 4 * MB + 1, 4 * KB, query) == 0);  // into the data's copy: never
  CHECK(Take(range, 0, 60 * MB, 4 * KB, query) == kHeap && Take(range, 0, 60 * MB + 1, 4 * KB, query) == 0);
  CHECK(Take(range, kHeap + 60 * MB, 1, 1, query) == 0);
  CHECK(Take(range, kHeap + 100, 4 * KB, 64 * KB, query) == kHeap + 64 * KB);
  CHECK(Take(range, 0, 0, 4 * KB, query) == 0 && Take(range, 0, 1, 0, query) == 0 && Take(range, 0, 1, 3, query) == 0);
  CHECK(Take(Piece{}, 0, 1, 1, query) == 0);
  CHECK(Take(range, 0, ~0ull, 4 * KB, query) == 0 && Take(range, ~0ull, 1, 4 * KB, query) == 0);
  // Several plain ranges in a row are as good as one; a lent page, a hole or an answer about another place is a no.
  map = {{kHeap, 10 * MB, true}, {kHeap + 10 * MB, 30 * MB, true}, {kHeap + 40 * MB, 4 * KB, false}, {kHeap + 40 * MB + 4 * KB, 90 * MB, true}};
  CHECK(Take(range, 0, 32 * MB, 4 * KB, query) == kHeap);
  CHECK(Take(range, 0, 40 * MB, 4 * KB, query) == kHeap && Take(range, 0, 40 * MB + 1, 4 * KB, query) == 0);
  map = {{kHeap, 10 * MB, true}};
  CHECK(Take(range, 0, 32 * MB, 4 * KB, query) == 0);
  CHECK(Take(range, 0, MB, 4 * KB, [&](uint64_t) { return Memory{kHeap - 10 * MB, 10 * MB, true}; }) == 0);
  CHECK(Take(range, 0, MB, 4 * KB, [&](uint64_t) { return Memory{kHeap, 0, true}; }) == 0);
  CHECK(Take(range, 0, MB, 4 * KB, [&](uint64_t) { return Memory{kHeap, 60 * MB, false}; }) == 0);
  std::printf(g_bad ? "old_code_copy_test: %d failed\n" : "old_code_copy_test: OK\n", g_bad);
  return g_bad ? 1 : 0;
}
