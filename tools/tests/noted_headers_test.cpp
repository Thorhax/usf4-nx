// Port 1264 (MPayne3-nx, 2026-12-26): app/src/renut_engine/gpu/render/noted_headers.h, the surface headers noted at binds.
//  - One thread: after any sequence of notes and reads, FindKept answers what Find answers, for noted and unknown
//    addresses, more of them than a thread keeps.
//  - A bind that notes the same header leaves the kept copies as they are; a differing or a new one is seen at once.
//  - Two threads: a reader never sees a torn header, nor an older one than it saw before, and ends at the last one.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/noted_headers_test.cpp -o nht && ./nht (exit 0: all pass)
#include "renut_engine/gpu/render/noted_headers.h"

#include <cstdio>
#include <random>
#include <thread>

using namespace renut::gpu;

namespace {

long failures = 0;

void Check(bool ok, const char *what) {
  if (!ok && ++failures <= 20)
    std::printf("FAIL: %s\n", what);
}

struct Header {
  uint32_t words[6];
};
Header Make(uint32_t v) { return {{v, v + 1, v + 2, v + 3, v + 4, v + 5}}; }
bool Whole(const Header &h) {
  for (uint32_t i = 0; i < 6; ++i)
    if (h.words[i] != h.words[0] + i)
      return false;
  return true;
}

}  // namespace

int main() {
  {
    NotedHeaders<Header> table;
    NotedHeaders<Header>::Kept kept;
    std::mt19937 rng(1264);
    for (int i = 0; i < 2000000; ++i) {
      const uint32_t va = 0x40000000u + (rng() % 24) * 0x40;  // 24 addresses, the last 8 never noted
      if (rng() % 8 == 0 && va < 0x40000000u + 16 * 0x40) {
        table.Note(va, Make(rng() % 3));
        continue;
      }
      Header a = Make(9), b = Make(9);
      const bool found = table.Find(va, a), found_kept = table.FindKept(va, b, kept);
      Check(found == found_kept && a.words[0] == b.words[0] && Whole(b), "FindKept is Find");
    }
  }
  {
    NotedHeaders<Header> table;
    NotedHeaders<Header>::Kept kept;
    Header h = Make(0);
    Check(!table.FindKept(1, h, kept) && kept.count == 1 && h.words[0] == 0, "unknown: kept as such, nothing written");
    table.Note(1, Make(7));
    Check(table.FindKept(1, h, kept) && h.words[0] == 7 && kept.count == 1, "a new one is seen");
    table.Note(1, Make(7));
    const uint32_t generation = kept.generation;
    Check(table.FindKept(1, h, kept) && kept.generation == generation, "the same one changes nothing");
    table.Note(1, Make(8));
    Check(table.FindKept(1, h, kept) && h.words[0] == 8 && kept.generation != generation, "a differing one is seen");
  }
  {
    NotedHeaders<Header> table;
    constexpr uint32_t kLast = 300000;
    std::atomic<bool> stop{false};
    std::thread writer([&] {
      for (uint32_t v = 1; v <= kLast; ++v)
        table.Note(5, Make(v));
      stop = true;
    });
    NotedHeaders<Header>::Kept kept;
    uint32_t seen = 0;
    for (;;) {
      const bool done = stop;
      Header h = Make(0);
      if (table.FindKept(5, h, kept)) {
        Check(Whole(h), "not torn");
        Check(h.words[0] >= seen, "never older than before");
        seen = h.words[0];
      }
      if (done)
        break;
    }
    writer.join();
    Check(seen == kLast, "the last one");
  }
  std::printf(failures ? "%ld FAILED\n" : "noted_headers_test: all pass\n", failures);
  return failures ? 1 : 0;
}
