// Port 1078 (renut_resolve_level_textures): render/level_texture_rule.h.
// clang++ -std=c++20 -O2 -I app/src tools/tests/level_texture_rule_test.cpp -o t && ./t
#include "renut_engine/gpu/render/level_texture_rule.h"

#include <cstdio>

using namespace renut::gpu;

static int g_failed = 0;
#define CHECK(x) \
  do { \
    if (!(x)) { \
      std::printf("FAILED line %d: %s\n", __LINE__, #x); \
      ++g_failed; \
    } \
  } while (0)

int main() {
  // Which fetch reads one level.
  CHECK(SingleLevelFetched(0, 0, false) == 0);   // level 0: the texture itself
  CHECK(SingleLevelFetched(0, 0, true) == 0);
  CHECK(SingleLevelFetched(0, 5, false) == 0);   // the whole chain
  CHECK(SingleLevelFetched(0, 5, true) == 0);    // its first level is level 0
  CHECK(SingleLevelFetched(3, 3, false) == 3);
  CHECK(SingleLevelFetched(3, 3, true) == 3);
  CHECK(SingleLevelFetched(2, 6, false) == 0);   // several levels
  CHECK(SingleLevelFetched(2, 6, true) == 2);    // the base map filter: the range's first one
  CHECK(SingleLevelFetched(4, 2, false) == 0);   // an empty range: as before

  // The levels a size has, and their sizes (Transformers: 640x704 and 1280x704, levels 1-4).
  CHECK(TextureHasLevel(640, 704, 1) && LevelTexels(640, 1) == 320 && LevelTexels(704, 1) == 352);
  CHECK(TextureHasLevel(1280, 704, 4) && LevelTexels(1280, 4) == 80 && LevelTexels(704, 4) == 44);
  CHECK(TextureHasLevel(512, 512, 9) && !TextureHasLevel(512, 512, 10));
  CHECK(TextureHasLevel(1024, 4, 10) && LevelTexels(4, 10) == 1);  // the short side stays at one texel
  CHECK(!TextureHasLevel(1024, 4, 11));
  CHECK(!TextureHasLevel(0, 64, 1) && !TextureHasLevel(64, 0, 1));
  CHECK(TextureHasLevel(8192, 8192, 13) && !TextureHasLevel(8192, 8192, 14) && !TextureHasLevel(8192, 8192, 15));

  // Port 628's cases stay its own.
  CHECK(LevelTakenByDestination(true, true, 8, 3, false, false, false, false, 0));  // none at the address: made with its levels
  CHECK(LevelTakenByDestination(true, true, 8, 3, true, true, true, true, 9));
  CHECK(!LevelTakenByDestination(false, true, 8, 3, true, true, true, true, 9));    // host mips on: no such levels
  CHECK(!LevelTakenByDestination(true, false, 8, 3, true, true, true, true, 9));    // multisampled or biased: not copied
  CHECK(!LevelTakenByDestination(true, true, 0, 3, false, false, false, false, 0));  // the header has one level
  CHECK(!LevelTakenByDestination(true, true, 8, 3, true, false, true, true, 9));    // an uploaded texture there
  CHECK(!LevelTakenByDestination(true, true, 8, 3, true, true, false, true, 9));    // another format
  CHECK(!LevelTakenByDestination(true, true, 8, 3, true, true, true, false, 9));    // another scale
  CHECK(!LevelTakenByDestination(true, true, 8, 3, true, true, true, true, 3));     // fewer levels there

  // The bounds.
  CHECK(!LevelTexturesFull(kLevelTextureMaxCount, kLevelTextureMaxBytes));
  CHECK(LevelTexturesFull(kLevelTextureMaxCount + 1, 0) && LevelTexturesFull(1, kLevelTextureMaxBytes + 1));
  CHECK(!LevelTextureOld(100, 100) && !LevelTextureOld(100, 99));
  CHECK(!LevelTextureOld(100, 100 + kLevelTextureOldFrames - 1) && LevelTextureOld(100, 100 + kLevelTextureOldFrames));
  CHECK(!LevelTextureOld(100, 800, 3600) && LevelTextureOld(100, 3700, 3600));

  // CPU locks.
  CHECK(LockWritesLevel(false, 0x1000, 0x2000, 0x1800, 0x1900));
  CHECK(LockWritesLevel(false, 0x1800, 0x1900, 0x1000, 0x2000));
  CHECK(!LockWritesLevel(true, 0x1000, 0x2000, 0x1800, 0x1900));   // a lock to read
  CHECK(!LockWritesLevel(false, 0x1000, 0x2000, 0x2000, 0x3000));  // side by side
  CHECK(!LockWritesLevel(false, 0x2000, 0x3000, 0x1000, 0x2000));
  CHECK(!LockWritesLevel(false, 0x1000, 0x2000, 0, 0));            // the level's bytes not known

  std::printf(g_failed ? "%d checks failed\n" : "level_texture_rule_test: OK\n", g_failed);
  return g_failed ? 1 : 0;
}
