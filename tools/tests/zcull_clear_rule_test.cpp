// Port 1256: the clears sent for the Zcull data alone (renut_engine/gpu/render/zcull_clear_rule.h).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/zcull_clear_rule_test.cpp -o zcull_clear_rule_test && ./zcull_clear_rule_test
#include "renut_engine/gpu/render/zcull_clear_rule.h"

#include <cstdio>
#include <random>

using namespace renut::gpu;

static int bad = 0;
static void expect(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++bad;
  }
}

struct Image {
  uint64_t generation = 0, content = 0;               // 'content': a number for what its texels hold
  uint64_t clear_content = 0, clear_generation = ~0ull;  // the renderer's record of the last whole clear
  uint64_t writes = 0, clear_writes = ~0ull;
};

// The GPU: one image's Zcull data, valid for the depth image bound when it was cleared.
struct Gpu {
  const Image *bound = nullptr;
  bool valid = false;
  void Bind(const Image *d) {
    if (d && d != bound) {
      bound = d;
      valid = false;
    }
  }
};

int main() {
  // random frames over three depth images: with the keys on, whatever is sent leaves the texels as the game's own clears and
  // draws do, 'Stands' is never said of an image whose data is gone, and a draw on a cleared image always has it.
  for (uint32_t seed = 1; seed <= 40; ++seed) {
    std::mt19937 rng(seed);
    Image images[3];
    uint64_t want[3] = {}, next_generation = 1, next_content = 100;
    for (Image &i : images)
      i.generation = next_generation++;
    Gpu gpu;
    ZcullKept kept;
    bool since_last = false;  // (g_bound.framebuffer is not null)
    uint32_t left_out = 0, at_bind = 0;
    const auto bind = [&](Image *d) {
      kept.Bound(since_last, d, d ? d->generation : 0);
      since_last = true;
      gpu.Bind(d);
      if (d && kept.Stands(d, d->generation))
        expect(gpu.valid && gpu.bound == d, "Stands without the data");
    };
    const auto send_clear = [&](Image *d, uint64_t content) {
      expect(gpu.bound == d, "a clear of the bound image");
      d->content = content;
      gpu.valid = true;
      kept.Cleared(d, d->generation);
    };
    const auto holds = [](const Image &d) { return d.clear_generation == d.generation && d.clear_writes == d.writes; };
    for (int step = 0; step < 5000; ++step) {
      const uint32_t k = rng() % 3;
      Image &d = images[k];
      switch (rng() % 8) {
      case 0: case 1: {  // the game's whole clear, one of two values
        const uint64_t content = 1 + rng() % 2;
        bind(&d);
        const bool repeat = holds(d) && d.clear_content == content &&
                            ZcullLetsClearGo(true, true, kept.Stands(&d, d.generation));
        ++d.writes;
        if (repeat)
          ++left_out;
        else
          send_clear(&d, content);
        d.clear_content = content;
        d.clear_generation = d.generation;
        d.clear_writes = d.writes;
        want[k] = content;
        break;
      }
      case 2:  // an internal pass that binds a depth image of its own
        gpu.Bind(&images[rng() % 3]);
        gpu.valid = false;
        since_last = false;
        break;
      case 3:  // the target gets another image
        d.generation = next_generation++;
        d.content = want[k] = next_content++;
        if (gpu.bound == &d)
          gpu.valid = false;
        break;
      case 4:  // colour alone
        bind(nullptr);
        break;
      default: {  // a draw, which may write
        bind(&d);
        const bool clean = holds(d);
        if (ZcullClearAtBind({.stands = kept.Stands(&d, d.generation), .tests_depth = true, .holds_clear = clean,
                              .stencil_known = true, .stencil_used = true, .shared = false, .writable = true, .width = 1280,
                              .height = 720})) {
          send_clear(&d, d.clear_content);
          ++at_bind;
        }
        expect(d.content == want[k], "the draw sees what the game left");
        if (clean)
          expect(gpu.valid && gpu.bound == &d, "a pass on a cleared target starts with the data");
        if (rng() % 2) {
          ++d.writes;
          d.content = want[k] = next_content++;
        }
        break;
      }
      }
      for (int i = 0; i < 3; ++i)
        expect(images[i].content == want[i], "the same texels");
    }
    expect(left_out > 20 && at_bind > 20, "both happen");
  }
  // each condition alone stops the clear at the bind
  const ZcullClearInputs yes{.stands = false, .tests_depth = true, .holds_clear = true, .stencil_known = true,
                             .stencil_used = true, .shared = false, .writable = true, .width = 1280, .height = 720};
  expect(ZcullClearAtBind(yes), "the usual scene");
  for (int i = 0; i < 7; ++i) {
    ZcullClearInputs no = yes;
    switch (i) {
    case 0: no.stands = true; break;
    case 1: no.tests_depth = false; break;
    case 2: no.holds_clear = false; break;
    case 3: no.stencil_known = false; break;
    case 4: no.shared = true; break;
    case 5: no.writable = false; break;
    case 6: no.width = no.height = 256; break;
    }
    expect(!ZcullClearAtBind(no), "a condition not met");
  }
  ZcullClearInputs depth_only = yes;
  depth_only.stencil_known = depth_only.stencil_used = false;
  expect(ZcullClearAtBind(depth_only), "a stencil nothing uses");
  expect(ZcullLetsClearGo(false, true, false) && ZcullLetsClearGo(true, false, false) && !ZcullLetsClearGo(true, true, false),
         "the key off, a stencil clear, a lost one");
  std::printf(bad ? "zcull_clear_rule_test: %d failed\n" : "zcull_clear_rule_test: ok\n", bad);
  return bad != 0;
}
