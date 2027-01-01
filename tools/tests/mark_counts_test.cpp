// Port 1978 (renut_taa_marks_shadows): Deko3DMarkCounts::Of (thirdparty/plume/plume_deko3d_depth_marks.h): the draw with the other stencil test does
// to a stencil that holds marks and counts what the game's draw does to the game's. Every compare, every three operations, several references, for
// every value of the stencil, up to three triangles over a pixel, each of which passes the depth test or fails it.
//   clang++ -std=c++20 -O2 -I app/thirdparty/plume tools/tests/mark_counts_test.cpp && ./a.out
#include "plume_deko3d_depth_marks.h"

#include <cstdint>
#include <cstdio>
#include <initializer_list>

using plume::Deko3DMarkCounts;
using plume::Deko3DStencilTest;
using Plan = Deko3DMarkCounts::Plan;

namespace {
bool Compares(uint32_t op, uint32_t a, uint32_t b) {
  switch (op) {
  case 1: return false;
  case 2: return a < b;
  case 3: return a == b;
  case 4: return a <= b;
  case 5: return a > b;
  case 6: return a != b;
  case 7: return a >= b;
  default: return true;
  }
}
uint32_t Does(uint32_t op, uint32_t old, uint32_t reference) {
  switch (op) {
  case 2: return 0;
  case 3: return reference;
  case 4: return old < 255 ? old + 1 : 255;
  case 5: return old ? old - 1 : 0;
  case 6: return ~old & 255;
  case 7: return (old + 1) & 255;
  case 8: return (old - 1) & 255;
  default: return old;
  }
}
// The triangles of a draw over one pixel, bit i of 'near': the i-th passes the depth test. How often it is drawn.
uint32_t Draw(const Deko3DStencilTest &t, uint32_t &s, uint32_t triangles, uint32_t near) {
  uint32_t seen = 0;
  for (uint32_t i = 0; i < triangles; ++i) {
    const bool yes = Compares(t.compare, t.reference & t.readMask, s & t.readMask), depth = !t.depthTest || (near >> i & 1);
    const uint32_t to = Does(!yes ? t.fail : depth ? t.pass : t.depthFail, s, t.reference);
    s = (s & ~uint32_t(t.writeMask)) | (to & t.writeMask);
    seen = seen << 1 | uint32_t(yes && depth);
  }
  return seen;
}
uint32_t GameOf(uint32_t s) { return s < Deko3DMarkCounts::kBase ? 0 : s - Deko3DMarkCounts::kBase; }
}  // namespace

// Port 1998: a draw that writes depth over marks and counts: the game's stencil stays, and the pixel has the draw's number where no count is above 0.
bool OverRight() {
  uint64_t wrong = 0, marked = 0, kept = 0;
  for (uint32_t number = 0; number <= Deko3DMarkCounts::kMostMarks; ++number)
    for (uint32_t before = 0; before < 256; ++before)
      for (uint32_t triangles = 1; triangles <= 3; ++triangles)
        for (uint32_t near = 0; near < 1u << triangles; ++near) {
          uint32_t s = before;
          for (uint32_t part = 0; part < Deko3DMarkCounts::OverParts(number); ++part) {
            const Deko3DStencilTest t = Deko3DMarkCounts::Over(part, uint8_t(number), true);
            wrong += t.depthWrite || !t.depthTest || t.twoSided;
            Draw(t, s, triangles, near);
          }
          const bool room = GameOf(before) == 0;
          wrong += GameOf(s) != GameOf(before) || s != (near && room ? number : before);
          marked += near && room, kept += !room;
        }
  std::printf("a draw over counts: %llu pixels got its number, %llu counts stayed, %llu wrong\n", (unsigned long long)marked, (unsigned long long)kept, (unsigned long long)wrong);
  return !wrong && marked && kept;
}

int main() {
  if (!OverRight())
    return 1;
  uint64_t taken[4] = {}, values = 0, wrong = 0, wipes = 0, whole = 0;
  Deko3DStencilTest t;
  for (uint32_t bits = 0; bits < 8 * 8 * 8 * 8 * 2; ++bits)
    for (const uint32_t reference : {0, 1, 2, 5, 126, 127, 128, 255})
      for (const uint32_t mask : {0xFF, 0x7F}) {
        t.compare = uint8_t(1 + (bits & 7)), t.fail = uint8_t(1 + (bits >> 3 & 7)), t.pass = uint8_t(1 + (bits >> 6 & 7)), t.depthFail = uint8_t(1 + (bits >> 9 & 7));
        t.depthTest = bits >> 12 & 1, t.reference = uint8_t(reference), t.readMask = uint8_t(mask);
        const Plan p = Deko3DMarkCounts::Of(t);
        ++taken[p.kind];
        if (p.kind == Plan::kNo)
          continue;
        const bool up = p.kind == Plan::kUp, down = p.kind == Plan::kDown;
        bool left = false;  // some count that the game's draw does not set to 0
        for (uint32_t s = 0; s < 256; ++s)
          for (uint32_t triangles = 1; triangles <= 3; ++triangles)
            for (uint32_t near = 0; near < 1u << triangles; ++near) {
              if (up && GameOf(s) + triangles > Deko3DMarkCounts::kMostUps)  // (Takes does not let it come so far)
                continue;
              ++values;
              uint32_t game = GameOf(s), now = s, first = 0;
              const uint32_t seen = Draw(t, game, triangles, near);
              if (up || down)
                first = Draw(p.first, now, triangles, near);
              const uint32_t then = Draw(p.then, now, triangles, near);
              // The draw with the colours: the second, but of one that counts down.
              const bool marked = s < Deko3DMarkCounts::kBase, same = GameOf(now) == game && (down ? first : then) == seen;
              // A mark stays unless the game counted there.
              const bool stays = !marked || now == s || (up && now >= Deko3DMarkCounts::kBase && game);
              if ((!same || !stays) && wrong++ < 12)
                std::printf("WRONG compare %u fail %u pass %u depth fail %u reference %u mask %02X depth test %d: stencil %u, %u triangles (%u near): "
                            "the game has %u, drawn %X; here %u, drawn %X\n", t.compare, t.fail, t.pass, t.depthFail, reference, mask, t.depthTest, s, triangles,
                            near, game, seen, now, down ? first : then);
              left |= game != 0;
            }
        wipes += p.wipes, whole += !left;
        if (p.wipes && left && wrong++ < 12)
          std::printf("WRONG: said to leave no count: compare %u fail %u pass %u depth fail %u reference %u\n", t.compare, t.fail, t.pass, t.depthFail, reference);
        if (!p.wipes && !left && p.kind == Plan::kAsk && wrong++ < 12)
          std::printf("WRONG: it leaves no count, and that is not said: compare %u fail %u pass %u depth fail %u reference %u\n", t.compare, t.fail, t.pass,
                      t.depthFail, reference);
      }
  // What is never taken: two sides, a depth write, a write mask.
  for (int i = 0; i < 3; ++i) {
    Deko3DStencilTest o;
    o.pass = 4, o.depthTest = true, o.twoSided = i == 0, o.depthWrite = i == 1, o.writeMask = i == 2 ? 0x0F : 0xFF;
    if (Deko3DMarkCounts::Of(o).kind != Plan::kNo && wrong++ < 20)
      std::printf("WRONG: taken with two sides, a depth write or a write mask\n");
  }
  // Beautiful Katamari's shadow: up, down, the quad that asks "1 <= count" and sets all to 0.
  Deko3DStencilTest k;
  k.pass = 4, k.depthTest = true, k.reference = 1;
  const Plan volume = Deko3DMarkCounts::Of(k);
  k.pass = 5;
  const Plan back = Deko3DMarkCounts::Of(k);
  k.compare = 4, k.fail = k.pass = k.depthFail = 2, k.depthTest = false;
  const Plan quad = Deko3DMarkCounts::Of(k);
  Deko3DMarkCounts c;
  bool ok = volume.kind == Plan::kUp && back.kind == Plan::kDown && quad.kind == Plan::kAsk && quad.wipes && !c.Takes(volume, 1);
  c.state = Deko3DMarkCounts::kNoCounts;
  ok = ok && c.Takes(volume, 127) && !c.Takes(volume, 128) && c.Takes(back, 5000);
  c.Drawn(volume, 126, false);
  ok = ok && c.state == Deko3DMarkCounts::kCounts && c.ups == 126 && c.Takes(volume, 1) && !c.Takes(volume, 2);
  c.Drawn(back, 126, true);
  ok = ok && c.state == Deko3DMarkCounts::kCounts;
  c.Drawn(quad, 1, false);
  ok = ok && c.state == Deko3DMarkCounts::kCounts;
  c.Drawn(quad, 1, true);
  ok = ok && c.state == Deko3DMarkCounts::kNoCounts && c.ups == 0;
  const uint32_t said = Deko3DMarkCounts::Say(100000, true);
  ok = ok && (said & Deko3DMarkCounts::kSaid) && (said & Deko3DMarkCounts::kEverywhere) && (said & Deko3DMarkCounts::kTriangles) == 0xFFFF && !c.Takes(volume, said & Deko3DMarkCounts::kTriangles);
  if (!ok)
    std::printf("WRONG: the shadow of Beautiful Katamari\n");
  std::printf("%llu tests refused, %llu that count up, %llu down, %llu ask (%llu leave no count); %llu values, %llu wrong\n", (unsigned long long)taken[0],
              (unsigned long long)taken[1], (unsigned long long)taken[2], (unsigned long long)taken[3], (unsigned long long)wipes, (unsigned long long)values,
              (unsigned long long)wrong);
  std::printf("mark_counts_test: %s\n", wrong || !ok ? "WRONG" : "ok");
  return wrong || !ok;
}
