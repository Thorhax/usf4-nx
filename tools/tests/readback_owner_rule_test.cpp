// Port 1251: who owns the guest memory a late resolve readback writes (its texture freed, pointed elsewhere or its memory reused
// in between), and which pages it writes
// (renut_engine/gpu/render/readback_owner_rule.h; the readbacks themselves are render/draw.cpp's).
//   clang++ -std=c++20 -O2 -I app/src tools/tests/readback_owner_rule_test.cpp -o readback_owner_rule_test && ./readback_owner_rule_test
#include "renut_engine/gpu/render/readback_owner_rule.h"

#include <cstdio>
#include <cstring>
#include <deque>
#include <set>
#include <vector>

using namespace renut::gpu;

namespace {
int bad = 0;
void expect(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++bad;
  }
}
uint64_t Rand() {
  static uint64_t seed = 12345;
  seed = seed * 6364136223846793005ull + 1442695040888963407ull;
  return seed >> 20;
}
// TiledOffset2D (render/texture_layout.cpp).
uint32_t Tiled(uint32_t x, uint32_t y, uint32_t pitch, uint32_t log2_bytes) {
  const uint32_t tiles = ((pitch + 31) & ~31u) >> 5, shift = log2_bytes + 6;
  const uint32_t tile = (((x >> 5) + (y >> 5) * tiles) << shift) & 0x1FFFFFFFu;
  const uint32_t micro = (((x & 7) + ((y << 2) & 0x18)) << shift) >> 6;
  const uint32_t a = 2 * (tile + (micro & ~0xFu)) + (micro & 0xF) + (((y >> 3) & 1) << shift) + ((y & 1) << 4);
  const uint32_t b = ((2 * ((x >> 3) + ((y >> 2) & 2))) & 6) + ((y >> 4) & 1);
  return ((b & 1) << 11) + (((a >> 6) & 7) << 8) + ((b & ~1u) << 5) + ((a & ~0x1FFu) << 3) + (a & 0x3F);
}

// The pages given are exactly the pages the texels land in (a tiled block's: every page of the tiles it touches).
void Pages() {
  for (int i = 0; i < 4000; ++i) {
    const bool tiled = Rand() & 1;
    const uint32_t width = 1 + Rand() % 64, height = 1 + Rand() % 64, x = Rand() % 40, y = Rand() % 40;
    const uint32_t pitch = ((x + width + 31) & ~31u) + 32 * (Rand() % 3), rows = (y + height + 31) & ~31u;
    const uint32_t pa = uint32_t(0x1000 + Rand() % 1000) << 12 | (tiled ? 0 : uint32_t(Rand() % 4) * 1024);
    // now and then a level whose storage ends before the block does
    const uint32_t bytes = Rand() % 4 ? pitch * rows * 4 : pitch * 32 * 4;
    std::set<uint32_t> want, got;
    for (uint32_t ty = 0; ty < height; ++ty)
      for (uint32_t tx = 0; tx < width; ++tx) {
        const uint64_t at = tiled ? Tiled(x + tx, y + ty, pitch, 2) : (uint64_t(y + ty) * pitch + x + tx) * 4u;
        if (at + 4 <= bytes)
          want.insert(uint32_t((pa + at) >> 12));
      }
    ForReadbackPages(pa, bytes, tiled, x, y, width, height, pitch,
                     [&](uint32_t tx, uint32_t ty) { return Tiled(tx, ty, pitch, 2); }, [&](uint32_t page) { got.insert(page); });
    expect(want == got, tiled ? "a tiled block's pages" : "a linear block's pages");
  }
  size_t n = 0;
  uint32_t page = 0;
  ForReadbackPages(0x1234000, 4, false, 0, 0, 1, 1, 1, [](uint32_t, uint32_t) { return 0u; }, [&](uint32_t p) { ++n, page = p; });
  expect(n == 1 && page == 0x1234, "a 1x1 float: its page");
  ForReadbackPages(0x1234000, 0, true, 0, 0, 8, 8, 32, [](uint32_t, uint32_t) { return 0u; }, [&](uint32_t) { ++n; });
  ForReadbackPages(0x1234000, 4096, true, 0, 0, 0, 8, 32, [](uint32_t, uint32_t) { return 0u; }, [&](uint32_t) { ++n; });
  expect(n == 1, "nothing for an empty block");
}

// The game, the render thread and the GPU's results, with a page as one word of content.
struct Machine {
  ReadbackOwners owners;
  uint64_t page[4] = {};
  struct Resolve {
    uint64_t claim, value;
    std::vector<uint32_t> pages;
    bool overtaken = false;  // the truth: the CPU wrote one of its pages after the game's call (a recorded one: after it was queued)
    bool known = true;
  };
  std::deque<Resolve> called, queued;
  // The game calls Resolve. 'claimed': how many of the pages the call can tell; 'recorded': a command buffer's, claimed when queued.
  void Call(uint64_t value, std::vector<uint32_t> pages, bool recorded = false) {
    Resolve r{0, value, pages};
    r.known = !recorded;
    if (!recorded) {
      r.claim = owners.Begin();
      for (uint32_t p : pages)
        owners.Claim(p, r.claim, page[p]);
    }
    called.push_back(r);
  }
  // The render thread draws it: 'taken' false when it reads nothing back after all.
  void Queue(bool taken = true) {
    Resolve r = called.front();
    called.pop_front();
    if (!taken)
      return;
    if (!r.known)
      r.claim = owners.Begin(), r.known = true;
    for (uint32_t p : r.pages)
      owners.Cover(p, r.claim, page[p]);
    queued.push_back(r);
  }
  void Cpu(uint32_t p, uint64_t value) {
    if (page[p] == value)
      return;  // the same content: not told apart
    page[p] = value;
    for (auto *list : {&called, &queued})
      for (Resolve &r : *list)
        if (r.known)
          for (uint32_t of : r.pages)
            r.overtaken |= of == p;
  }
  bool Complete() {
    const Resolve r = queued.front();
    queued.pop_front();
    bool stands = true;
    for (uint32_t p : r.pages)
      stands = owners.Stands(p, r.claim, page[p]) && stands;
    if (stands)
      for (uint32_t p : r.pages) {
        page[p] = r.value;
        owners.Wrote(p, page[p]);
      }
    expect(stands == !r.overtaken, stands ? "a readback written over the CPU's data" : "a readback dropped though nothing wrote there");
    return stands;
  }
};

void Owners() {
  {
    Machine m;  // a texture resolved every frame, called two frames ahead of the GPU, never written by the CPU
    for (uint64_t f = 1; f < 50; ++f) {
      m.Call(f, {0});
      if (f > 1)
        m.Queue();
      if (f > 2)
        expect(m.Complete(), "our own earlier write is no other owner");
    }
  }
  {
    Machine m;  // freed and given to something else before either comes back: one queued, one only called
    m.Call(1, {0});
    m.Queue();
    m.Call(2, {0});
    m.Cpu(0, 99);
    m.Queue();
    expect(!m.Complete() && !m.Complete() && m.page[0] == 99, "the new owner's data stays");
    m.Call(3, {0});
    m.Queue();
    expect(m.Complete() && m.page[0] == 3, "a later resolve is written again");
  }
  {
    Machine m;  // written between two resolves: the first is dropped, the second is not
    m.Call(1, {0});
    m.Cpu(0, 50);
    m.Call(2, {0});
    m.Queue(), m.Queue();
    expect(!m.Complete() && m.page[0] == 50 && m.Complete() && m.page[0] == 2, "only what the write overtook");
  }
  {
    Machine m;  // one page of two
    m.Call(1, {0, 1});
    m.Call(2, {1});
    m.Cpu(0, 7);
    m.Queue(), m.Queue();
    expect(!m.Complete() && m.page[1] == 0 && m.Complete() && m.page[1] == 2, "a block is dropped whole, its other page is not lost");
  }
  {
    ReadbackOwners o;  // a page the call did not know of is claimed when the readback is queued; one never claimed is not written
    const uint64_t claim = o.Begin();
    o.Claim(5, claim, 11);
    o.Cover(5, claim, 12);
    o.Cover(6, claim, 21);
    expect(!o.Stands(5, claim, 12) && o.Stands(6, claim, 21) && !o.Stands(7, claim, 0), "covered at the queue");
  }
  {
    ReadbackOwners o;  // more pages than are kept: what was outstanding is dropped, not written blindly
    const uint64_t old = o.Begin();
    o.Claim(1, old, 1);
    const uint64_t many = o.Begin();
    for (uint32_t p = 0; p < 3 * ReadbackOwners::kMostPages; ++p)
      o.Claim(100 + p, many, p);
    o.Cover(1, old, 1);
    const uint64_t fresh = o.Begin();
    o.Claim(1, fresh, 1);
    expect(o.Pages() <= ReadbackOwners::kMostPages && !o.Stands(1, old, 1) && o.Stands(1, fresh, 1), "the table's bound");
  }
  // any order of calls, CPU writes, queues and completions: written exactly when the CPU wrote none of its pages since the call
  Machine m;
  uint64_t value = 1000;
  size_t written = 0, dropped = 0;
  for (int i = 0; i < 400000; ++i) {
    const uint64_t r = Rand() % 16;
    if (r < 5 && m.called.size() < 6) {
      std::vector<uint32_t> pages{uint32_t(Rand() % 4)};
      if (Rand() & 1)
        pages.push_back((pages[0] + 1) % 4);
      if (Rand() % 8 == 0)
        pages.push_back(pages[0]);  // a page given twice
      m.Call(++value, pages, Rand() % 6 == 0);
    } else if (r < 10 && !m.called.empty() && m.queued.size() < 6) {
      m.Queue(Rand() % 10 != 0);
    } else if (r == 10) {
      m.Cpu(uint32_t(Rand() % 4), ++value);
    } else if (r > 10 && !m.queued.empty()) {
      ++(m.Complete() ? written : dropped);
    }
  }
  expect(written > 1000 && dropped > 1000, "both happen in the run");
}

void Headers() {
  // an 8x8 tiled 8_8_8_8 texture (8in32) at physical page 1FCA5, pitch 32
  const uint32_t was[6] = {0x80400002u, 0x1FCA5086u, 7u | 7u << 13, 0x00000D10u, 0u, 0x00000200u};
  uint32_t now[6];
  const auto reset = [&] { std::memcpy(now, was, sizeof(now)); };
  const auto state = [&](bool stack = false, bool readable = true, bool had = true, bool has = true) {
    return ReadbackHeaderNow(stack, readable, had, has, was, now);
  };
  reset();
  expect(state() == ReadbackHeader::Same, "the same header");
  now[0] ^= 0x5555u << 2, now[1] ^= 0x300u, now[3] = 0xFFFFFFFFu, now[4] = 0x3FFu, now[5] ^= 3u;
  expect(state() == ReadbackHeader::Same, "the sampler's bits are not the memory's");
  // re-pointed: another base address, format, byte order, size, pitch, tiling, mip address, dimension
  const uint32_t flips[][2] = {{1, 1u << 12}, {1, 1u << 31}, {1, 1u}, {1, 1u << 6}, {1, 1u << 10}, {2, 1u}, {2, 1u << 13},
                               {0, 1u << 22}, {0, 1u << 31}, {0, 1u}, {5, 1u << 12}, {5, 1u << 9}, {5, 1u << 11}};
  for (const auto &f : flips) {
    reset();
    now[f[0]] ^= f[1];
    expect(state() == ReadbackHeader::Changed, "a header pointed at something else");
    expect(state(true) == ReadbackHeader::Same, "a header on the stack says nothing");
  }
  // freed: its reference count at 0 (the header otherwise as it was), its memory reused (zeros), its memory gone
  reset();
  expect(state(false, true, true, false) == ReadbackHeader::Released, "released");
  expect(state(false, true, false, false) == ReadbackHeader::Same, "a header that never had a count");
  std::memset(now, 0, sizeof(now));
  expect(state() == ReadbackHeader::Changed, "the header's memory zeroed");
  expect(state(false, false) == ReadbackHeader::Unreadable, "the header's memory gone");
}
}  // namespace

int main() {
  Pages();
  Owners();
  Headers();
  std::printf(bad ? "readback_owner_rule_test: %d failed\n" : "readback_owner_rule_test: ok\n", bad);
  return bad != 0;
}
