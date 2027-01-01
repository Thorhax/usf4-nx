// Port 1660: which textures were sampled since the last drop of the texture cache and since the last wait, on a list of image ids
// (app/thirdparty/plume/plume_deko3d_sample_marks.h), against every texture's own marks as they were kept before.
//   clang++ -std=c++20 -O2 -I app/thirdparty/plume tools/tests/sample_marks_test.cpp -o sample_marks_test && ./sample_marks_test
#include "plume_deko3d_sample_marks.h"

#include <cstdio>
#include <map>
#include <memory>
#include <random>
#include <vector>

using Marks = plume::Deko3DSampleMarks;
using Rng = std::mt19937;

static int bad = 0;
static void expect(bool ok, const char *what, unsigned seed) {
  if (!ok && bad++ < 10)
    std::printf("FAIL (seed %u): %s\n", seed, what);
}

struct Texture { uint32_t name; bool alias; uint64_t read = 0, used = 0; };  // 'read', 'used': the epochs of its last sampling

// 'many': more textures than the list has room for between two drops. 'elsewhere': another thread gives ids away too.
static void run(unsigned seed, bool many, bool elsewhere, uint64_t &questions, uint64_t &sampled, uint64_t &full) {
  Rng r(seed);
  auto marks = std::make_unique<Marks>();
  const uint32_t kTextures = many ? 6000 : 60, kIds = many ? 5000 : 300;
  uint32_t serial = 1;
  std::vector<Texture> tex;
  std::vector<int> base;  // an alias's texture
  for (uint32_t i = 0; i < kTextures; i++) {
    const bool alias = i && r() % 8 == 0 && base[i - 1] < 0;
    base.push_back(alias ? int(i - 1) : -1);
    tex.push_back({alias ? tex[i - 1].name | Marks::kAlias : serial++, alias});
  }
  std::vector<uint32_t> set[2];
  std::vector<int> at[2];
  for (int s = 0; s < 2; s++)
    for (uint32_t i = 0; i < kIds; i++) {
      const int t = r() % 6 ? int(r() % kTextures) : -1;
      at[s].push_back(t);
      set[s].push_back(t < 0 ? 0u : tex[size_t(t)].name);
    }
  uint64_t drop = 1, wait = 1;
  int bound = 0;
  bool loose = false;  // a texture may count as sampled that was not
  for (int step = 0; step < (many ? 6000 : 20000); step++) {
    const uint32_t k = r() % 100;
    if (k < 70) {
      uint32_t ids[Marks::kAtOnce];
      const uint32_t n = r() % 5 ? 1 + r() % 4 : r() % (Marks::kAtOnce + 1);
      for (uint32_t i = 0; i < n; i++) {
        const uint32_t id = r() % 40 ? r() % kIds : kIds + r() % 50;  // (some that the set does not have)
        ids[i] = id | (r() % 4096) << 20;
        if (id >= kIds || at[bound][id] < 0)
          continue;
        for (int t = at[bound][id]; t >= 0; t = base[size_t(t)])
          tex[size_t(t)].read = drop, tex[size_t(t)].used = wait;
      }
      marks->Note(set[bound], ids, n);
    } else if (k < (many ? 71 : 76)) {
      wait++;
      marks->Waited();
    } else if (k < (many ? 72 : 80)) {
      drop++, wait++;
      marks->Dropped();
      if (!elsewhere)
        loose = false;
    } else if (k < 82) {
      bound = int(r() % 2);
    } else if (k < 84) {
      marks->Turn(nullptr);
    } else if (k < 88) {
      const int s = int(r() % 2), t = r() % 4 ? int(r() % kTextures) : -1;
      const uint32_t id = r() % kIds;
      if (elsewhere && r() % 2) {
        if (set[s][id])
          Marks::Elsewhere(), loose = true;
      } else {
        marks->Giving(set[s]);
      }
      set[s][id] = t < 0 ? 0u : tex[size_t(t)].name;
      at[s][id] = t;
    } else {
      const Texture &t = tex[r() % kTextures];
      const bool read = marks->Read(t.name & ~Marks::kAlias, t.alias), used = marks->Used(t.name & ~Marks::kAlias, t.alias);
      loose |= marks->allRead || marks->allUsed;
      questions += 2;
      sampled += read + used;
      expect(read || t.read != drop, "one sampled since the last drop is not on the list", seed);
      expect(used || t.used != wait, "one sampled since the last wait is not on the list", seed);
      if (!loose) {
        expect(!read || t.read == drop, "one on the list was not sampled since the last drop", seed);
        expect(!used || t.used == wait, "one on the list was not sampled since the last wait", seed);
      }
    }
  }
  full += marks->full;
  if (elsewhere)
    marks->Look();  // the flag taken back for the next run
}

int main() {
  uint64_t questions = 0, sampled = 0, full = 0, none = 0;
  for (unsigned seed = 1; seed <= 300; seed++)
    run(seed, false, false, questions, sampled, none);
  expect(sampled > questions / 20 && sampled < questions * 19 / 20, "the questions have both answers", 0);
  expect(!none, "a frame's textures fit", 0);
  for (unsigned seed = 1; seed <= 100; seed++)
    run(seed, false, true, questions, sampled, none);
  for (unsigned seed = 1; seed <= 30; seed++)
    run(seed, true, seed % 3 == 0, questions, sampled, full);
  expect(full > 0, "a list was full", 0);
  // Every stretch used once: an id noted 4095 stretches ago is not taken for one of this stretch.
  auto marks = std::make_unique<Marks>();
  const std::vector<uint32_t> set{7, 8, 9};
  const uint32_t id = 1;
  for (int i = 0; i < 9000; i++) {
    marks->Note(set, &id, i % 4095 ? 0u : 1u);
    expect(marks->Used(8, false) == (i % 4095 == 0), "a stretch comes again", unsigned(i));
    marks->Waited();
  }
  if (bad)
    return std::printf("sample_marks_test: %d wrong\n", bad), 1;
  std::printf("sample_marks_test: ok, %llu questions, %llu sampled, %llu times full\n", (unsigned long long)questions, (unsigned long long)sampled,
              (unsigned long long)full);
}
