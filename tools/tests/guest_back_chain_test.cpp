// Port 1303 (PES18-NX, 2026-12-27): sdk/include/rex/system/guest_back_chain.h: the callers of a chain of frames, and no word read
// outside the thread's stack whatever the chain holds.
//   clang++ -std=c++20 -I sdk/include tools/tests/guest_back_chain_test.cpp -o t && ./t
#include <cstdio>
#include <map>
#include <random>

#include <rex/system/guest_back_chain.h>

static int failed = 0;
#define CHECK(x) \
  do { if (!(x)) { ++failed; std::printf("FAILED line %d: %s\n", __LINE__, #x); } } while (0)

int main() {
  constexpr uint32_t kEnd = 0x70010000, kTop = 0x70020000;
  std::map<uint32_t, uint32_t> words;
  bool outside = false;
  const auto read = [&](uint32_t a) {
    outside |= a < kEnd || a > kTop - 4 || (a & 3);
    const auto it = words.find(a);
    return it == words.end() ? 0u : it->second;
  };
  uint32_t out[16];
  const auto walk = [&](uint32_t r1) { return rex::system::WalkGuestBackChain(r1, kEnd, kTop, read, out, 16); };

  // Three frames under the thread's first one (whose own back chain is 0).
  const uint32_t f0 = 0x7001F000, f1 = f0 + 0x70, f2 = f1 + 0x100, f3 = f2 + 0x60;
  words = {{f0, f1}, {f1 - 8, 0x82000100}, {f1, f2}, {f2 - 8, 0x82000200}, {f2, f3}, {f3 - 8, 0x82000300}, {f3, 0}};
  CHECK(walk(f0) == 3 && out[0] == 0x82000100 && out[1] == 0x82000200 && out[2] == 0x82000300);
  CHECK(walk(0) == 0 && walk(kTop) == 0 && walk(kEnd - 4) == 0 && walk(f0 + 1) == 0);
  words = {{f0, f0}};
  CHECK(walk(f0) == 0);  // a frame that is its own caller
  words = {{f0, f1}, {f1 - 8, 1}, {f1, f0}};
  CHECK(walk(f0) == 1);  // back down
  words = {{f0, kTop}, {kTop - 8, 7}};
  CHECK(walk(f0) == 1 && out[0] == 7);  // the first frame's caller is the stack's top
  CHECK(rex::system::WalkGuestBackChain(f0, kTop, kEnd, read, out, 16) == 0);
  CHECK(rex::system::WalkGuestBackChain(f0, 0, 0, read, out, 16) == 0);
  CHECK(!outside);

  std::mt19937 rng(1303);
  for (int i = 0; i < 200000; ++i) {
    words.clear();
    uint32_t sp = kEnd + (rng() % (kTop - kEnd));
    const uint32_t r1 = rng() % 4 ? sp & ~3u : rng();
    sp = r1;
    for (int k = 0; k < 20; ++k) {
      const uint32_t up = rng() % 5 == 0 ? uint32_t(rng()) : sp + 4 * (rng() % 0x400);
      words[sp] = up;
      sp = up;
    }
    if (walk(r1) > 16) CHECK(false);
  }
  CHECK(!outside);
  std::printf(failed ? "%d FAILED\n" : "all checks passed\n", failed);
  return failed != 0;
}
