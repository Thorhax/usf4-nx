// Port 1094: a tiled texture's content check with the store cards on (renut_engine/gpu/render/texture_whole_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/texture_whole_rule_test.cpp -o t && ./t
// A model of render/textures.cpp's check: guest bytes, a sampled hash that reads a few of them, the uploaded copy. After
// every check the copy must equal the guest bytes, whatever was written before it.
#include "renut_engine/gpu/render/texture_whole_rule.h"

#include <cstdio>
#include <random>
#include <vector>

using namespace renut::gpu;

struct Texture {
  std::vector<uint8_t> guest = std::vector<uint8_t>(256), copy = std::vector<uint8_t>(256, 0xEE);
  uint64_t content_hash = 0, whole_hash = 0, last_hash = 0;
  bool uploaded = false, whole_known = false, dirty = true;
  int uploads = 0, wholes = 0;

  static uint64_t Hash(const uint8_t *p, size_t n, size_t step) {
    uint64_t h = 0xCBF29CE484222325ull;
    for (size_t i = 0; i < n; i += step)
      h = (h ^ p[i]) * 0x100000001B3ull;
    return h;
  }
  void Check(bool rule) {
    uint64_t hash = last_hash;
    if (dirty) {
      dirty = false;
      hash = Hash(guest.data(), guest.size(), 32);
      if (rule)
        hash = WholeCheckedHash(hash, uploaded, content_hash, whole_hash, whole_known, [&] {
          ++wholes;
          return Hash(guest.data(), guest.size(), 1);
        });
      last_hash = hash;
    }
    if (!uploaded || hash != content_hash) {
      content_hash = hash;
      copy = guest;
      uploaded = true;
      ++uploads;
    }
  }
};

int main() {
  int bad = 0;
  const auto expect = [&](bool ok, const char *what) {
    if (!ok && ++bad < 20)
      std::printf("FAIL: %s\n", what);
  };
  {  // two textures with the same samples at one address (the track maps)
    Texture before, now;
    for (Texture *t : {&before, &now}) {
      t->Check(t == &now);
      t->guest[33] = 7;
      t->dirty = true;
      t->Check(t == &now);
    }
    expect(before.copy != before.guest, "the samples alone keep the old one");
    expect(now.copy == now.guest && now.uploads == 2, "the whole check does not");
    // written again with the same bytes: no upload
    now.dirty = true;
    now.Check(true);
    expect(now.uploads == 2, "the same bytes again: nothing uploaded");
  }
  {  // loaded once, never written: no whole hash
    Texture t;
    for (int i = 0; i < 100; ++i)
      t.Check(true);
    expect(t.uploads == 1 && t.wholes == 0, "a texture never written again costs nothing more");
  }
  std::mt19937 rng(1094);
  for (int round = 0; round < 2000; ++round) {
    Texture t;
    int changes = 0;
    for (int frame = 0; frame < 60; ++frame) {
      const uint32_t what = rng() % 6;
      if (what < 3) {  // a write: at a sample, between them, or of the same bytes
        const std::vector<uint8_t> was = t.guest;
        const size_t at = what == 0 ? (rng() % 8) * 32 : rng() % 256;
        if (what != 2)
          t.guest[at] = uint8_t(rng() % 3);
        t.dirty = true;
        changes += was != t.guest;
      }
      t.Check(true);
      expect(t.copy == t.guest, "after a check the copy is the guest's bytes");
    }
    // one upload more for each time a sampled change left the whole hash unknown, and the first
    expect(t.uploads <= 2 * changes + 2, "at most one upload more than each change needs");
  }
  std::printf("texture_whole_rule_test: %s\n", bad ? "FAILED" : "OK");
  return bad ? 1 : 0;
}
