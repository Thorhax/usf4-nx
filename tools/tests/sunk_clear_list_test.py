#!/usr/bin/env python3
"""Port 1289 (renut_deko3d_sunk_clears): plume's own functions that hold and send the clears of multisampled targets
(plume_deko3d_commands.cpp, from "---- Port 1289" to clearColorNow), compiled against a small stand-in for deko3d whose GPU is images
of words: random lists of binds, clears, draws and reads over targets of several sizes, formats and sRGB states leave the same words
as clears made at once, at every read and draw. And the list's text: every other use of a texture sends what is held first.
Port 1530's part (the stencil's clears held longer) is off here: tools/tests/sunk_stencil_test.py.
  python tools/tests/sunk_clear_list_test.py"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PLUME = os.path.join(ROOT, 'app', 'thirdparty', 'plume')
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
bad = []


def check(name, ok, seen=''):
    print('%-100s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


text = open(os.path.join(PLUME, 'plume_deko3d_commands.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
start = text.index('    // ---- Port 1289')
end = text.index('    [[gnu::noinline, gnu::cold]] static void noteClear(')
code = text[start:end]
header = open(os.path.join(PLUME, 'plume_deko3d.h'), encoding='utf-8').read().replace('\r\n', '\n')
# Port 1664: which clears may be held is taken from the options at a list's begin(); here the options change within a list: worked out again, by
# begin()'s own words.
kinds = re.search(r'\n        clearKinds = (.*?);\n', text, re.S).group(1)
KINDS = header[header.index('    enum Deko3DClearKind '):header.index('    struct Deko3DTexture : RenderTexture {')]
code = code.replace('clearKinds', 'clearKindsNow()')

STUB = r'''
#include "plume_deko3d_sunk_clear.h"
#include "plume_deko3d_depth_marks.h"
#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstring>
#include <memory>
#include <random>
#include <vector>
namespace plume {
@KINDS@
enum { DkImageType_2D = 2, DkImageType_2DMS = 7 };
enum DkBarrier { DkBarrier_Fragments = 2 };
enum { DkColorMask_RGBA = 15 };
struct DkImage { int w = 0, h = 0; bool depth = false; std::vector<uint32_t> p[2]; };  // colour: one plane; depth: depth, stencil
struct DkImageView { DkImage *pImage = nullptr; int type = 0, format = 0; uint16_t layerOffset = 0; uint8_t mipLevelOffset = 0; };
struct DkScissor { uint32_t x, y, width, height; };
struct Gpu {
  const DkImageView *color[8] = {}, *depth = nullptr; uint32_t colors = 0; bool srgb = false; DkScissor s{0, 0, 16384, 16384};
  uint64_t clears = 0, binds = 0;
};
using DkCmdBuf = Gpu *;
static uint32_t Convert(uint32_t v, int format, bool srgb) { return v * 31 + uint32_t(format) * 7 + (srgb ? 3 : 0); }  // a format's own words
template <class F> static void Pixels(Gpu *g, const DkImageView *v, F f) {
  int w = 1 << 30, h = 1 << 30;  // deko3d cuts at the smallest bound target
  for (uint32_t i = 0; i < g->colors; i++) { w = std::min(w, g->color[i]->pImage->w); h = std::min(h, g->color[i]->pImage->h); }
  if (g->depth) { w = std::min(w, g->depth->pImage->w); h = std::min(h, g->depth->pImage->h); }
  for (int y = int(g->s.y); y < std::min<int>(h, int(g->s.y + g->s.height)); y++)
    for (int x = int(g->s.x); x < std::min<int>(w, int(g->s.x + g->s.width)); x++) f(y * v->pImage->w + x);
}
static void dkCmdBufSetScissors(DkCmdBuf g, int, const DkScissor *s, int) { g->s = *s; }
static void dkCmdBufBindRenderTargets(DkCmdBuf g, const DkImageView *const *c, uint32_t n, const DkImageView *d) {
  for (uint32_t i = 0; i < n; i++) g->color[i] = c[i];
  g->colors = n; g->depth = d; g->binds++;
}
static void dkCmdBufClearColorFloat(DkCmdBuf g, uint32_t i, int, float r, float gg, float b, float a) {
  uint32_t v[4]; const float f[4] = {r, gg, b, a}; memcpy(v, f, 16);
  const uint32_t word = Convert(v[0] ^ v[1] * 3 ^ v[2] * 5 ^ v[3] * 7, g->color[i]->format, g->srgb);
  Pixels(g, g->color[i], [&](int k) { g->color[i]->pImage->p[0][k] = word; }); g->clears++;
}
static void dkCmdBufClearDepthStencil(DkCmdBuf g, bool d, float z, uint8_t mask, uint8_t s) {
  uint32_t v; memcpy(&v, &z, 4);
  Pixels(g, g->depth, [&](int k) { if (d) g->depth->pImage->p[0][k] = v; if (mask) g->depth->pImage->p[1][k] = s; }); g->clears++;
}
static void dkCmdBufResolveDepthValues(DkCmdBuf) {}
static void writeFramebufferSrgb(DkCmdBuf g, bool on) { g->srgb = on; }
struct RenderTexture {};
enum class RenderTextureLayout { COPY_SOURCE, SHADER_READ };
struct RenderCommandList {};
struct RenderTextureBarrier { RenderTextureBarrier(RenderTexture *, RenderTextureLayout) {} };
struct RenderBarrierStage { enum { COPY = 4, GRAPHICS = 1 }; };
enum class RenderTextureFlag : uint32_t { DEPTH_TARGET = 2 };
static uint32_t operator&(uint32_t a, RenderTextureFlag b) { return a & uint32_t(b); }
struct RenderRect { int32_t left = 0, top = 0, right = 0, bottom = 0; RenderRect() = default; RenderRect(int32_t l, int32_t t, int32_t r, int32_t b) : left(l), top(t), right(r), bottom(b) {} };
struct RenderColor { float r, g, b, a; RenderColor(float r, float g, float b, float a) : r(r), g(g), b(b), a(a) {} };
struct Deko3DTexture : RenderTexture {
  struct { uint32_t width = 0, height = 0, mipLevels = 1, arraySize = 1, flags = 0; struct { int sampleCount = 4; } multisampling; } desc;
  DkImage image; int type = DkImageType_2DMS; bool valid = true, compressed = true;
  mutable bool depthPending = false, depthUnresolved = true; mutable DkImageView depthPendingView;
  mutable uint64_t usedWaitEpoch = 0, writtenWaitEpoch = 0; mutable uint32_t condDraw = 0;
  std::unique_ptr<int> rowAlias; const Deko3DTexture *aliasOf = nullptr; mutable uint8_t clearKind = 0; mutable bool rowAliased = false;
  struct SunkClears { Deko3DSunkClears held; DkImageView view{}; bool srgb = false; bool read = false; };
  mutable std::atomic<bool> stencilViewed{false}; bool holdsColour = false;  // (port 1545: sunk_stencil_test.py)
  mutable std::unique_ptr<SunkClears> sunk;
  mutable Deko3DMarkCounts counts; mutable uint32_t sunkHeld = 0, markedIn = 0;
  bool hasSunkClears() const { return sunkHeld != 0; }
};
struct Deko3DFramebuffer { DkImageView colors[8]; uint32_t colorCount = 0; DkImageView depth; bool hasDepth = false; const Deko3DTexture *depthTexture = nullptr;
  const Deko3DTexture *colorTextures[8] = {}; uint64_t serial = 0; bool srgb[8] = {};
  uint32_t reachWidth = ~0u, reachHeight = ~0u;
  void measure() {  // as plume's (port 1454)
    const auto t = [this](const Deko3DTexture *t, const DkImageView &v) {
      reachWidth = std::min(reachWidth, std::max(t->desc.width >> v.mipLevelOffset, 1u)); reachHeight = std::min(reachHeight, std::max(t->desc.height >> v.mipLevelOffset, 1u)); };
    for (uint32_t i = 0; i < colorCount; i++) t(colorTextures[i], colors[i]);
    if (hasDepth) t(depthTexture, depth);
  }
};
struct Deko3DOptions { bool sunkClears = true, sunkStencil = false, coveredClears = false, depthResolve = true, depthResolveLazy = true; } g_options;
static Deko3DOptions &Deko3DGetOptions() { return g_options; }
struct Deko3DStats { std::atomic<uint64_t> clearsHeld{0}, clearsDropped{0}, clearsSent{0}, clearsSentAlone{0}, clearsStencilLeft{0}, clearsStencilSent{0}, clearsColourHeld{0}, clearsCovered{0}; } g_stats;
static Deko3DStats &GetDeko3DStats() { return g_stats; }
static std::atomic<uint64_t> g_deko3dWaitEpoch{1};
static uint32_t g_deko3dAblate = 0; static uint64_t g_marksUse = 0;
struct Deko3DCondDraws { static void read(uint32_t &) {} };
struct Deko3DGraphicsPipeline { bool stencilEnabled = true, valid = true; };
struct Deko3DCommandList : RenderCommandList {
  enum { kDrawNews = 1 }; int drawNews = 0; uint8_t clearKindsNow() const { return @WHICH@; }
  enum { kNextPlain, kNextCounts }; int nextDraw = 0; uint32_t sampleMaskSet = ~0u; void dropCovered(const Deko3DTexture *);
  const Deko3DGraphicsPipeline *graphicsPipeline = nullptr; bool sunkStencil = false;
  void barriers(int, const void *, uint32_t, const RenderTextureBarrier *, uint32_t) {} void resolveBoundDepth(bool) {} void flushBarriersRaw() {}
  static uint32_t sunkKept(const Deko3DTexture *); uint32_t sunkKeptByDraw() const; void settleSunk(const Deko3DTexture *, RenderTextureLayout); void readAgain(bool);
  DkCmdBuf cmd = nullptr; const Deko3DFramebuffer *framebuffer = nullptr; bool sunkBound = false, workSinceFragmentWait = false, depthDirty = false;
  uint64_t boundTargetsSerial = 0; uint8_t srgbSet = 0xFF; DkScissor kept{0, 0, 16384, 16384};
  void takeMarksOut(const Deko3DTexture *) {} const Deko3DTexture *countsTaken(Deko3DMarkCounts::Plan &) const { return nullptr; } void leaveCounts(const Deko3DTexture *, const RenderRect *, uint32_t);  // (port 1978)
  void loseMarks(const Deko3DTexture *, uint64_t) {} void sendSunkClear(const Deko3DTexture *);  // (port 1976: depth_marks_test.py)
  void flushBarriers() {} void emitBarrier(DkBarrier, uint32_t) {} void restoreScissors() { dkCmdBufSetScissors(cmd, 0, &kept, 1); }
  static bool lazyResolvable(const Deko3DTexture *) { return false; }
  bool holdClear(const Deko3DTexture *t, const DkImageView &view, uint32_t planes, const uint32_t (&value)[4], const RenderRect *rects, uint32_t rectsCount);
  static void addStat(std::atomic<uint64_t> &c, uint64_t n) { c += n; }
  void leaveSunk(const Deko3DTexture *t, uint32_t keep, uint32_t sent, uint32_t stencil);
  void bindTargetsAgain() {
    const DkImageView *c[8]; const uint32_t n = framebuffer ? framebuffer->colorCount : 0; for (uint32_t i = 0; i < n; i++) c[i] = &framebuffer->colors[i];
    dkCmdBufBindRenderTargets(cmd, c, n, framebuffer && framebuffer->hasDepth ? &framebuffer->depth : nullptr); if (framebuffer) boundTargetsSerial = framebuffer->serial;
  }
  void sendSunkBound(uint32_t); void sendSunkAlone(const Deko3DTexture *t, uint32_t); void sendSunkFor(const Deko3DTexture *t, uint32_t);
  void clearColor(uint32_t, RenderColor, const RenderRect *, uint32_t);
  void clearDepthStencil(bool, bool, float, uint32_t, const RenderRect *, uint32_t);
  template <class F> void each(const RenderRect *rects, uint32_t n, F f) {
    for (uint32_t i = 0; i < std::max(n, 1u); i++) {
      DkScissor s{0, 0, 16384, 16384};
      if (n) s = {uint32_t(std::max(rects[i].left, 0)), uint32_t(std::max(rects[i].top, 0)), uint32_t(std::max(rects[i].right - rects[i].left, 0)), uint32_t(std::max(rects[i].bottom - rects[i].top, 0))};
      dkCmdBufSetScissors(cmd, 0, &s, 1); f();
    }
    restoreScissors();
  }
  void clearColorNow(uint32_t a, RenderColor c, const RenderRect *r, uint32_t n) { each(r, n, [&] { dkCmdBufClearColorFloat(cmd, a, DkColorMask_RGBA, c.r, c.g, c.b, c.a); }); }
  void clearDepthStencilNow(bool d, bool st, float z, uint32_t s, const RenderRect *r, uint32_t n) {
    each(r, n, [&] { dkCmdBufClearDepthStencil(cmd, d, z, st ? 0xFF : 0, uint8_t(s)); });
    if (framebuffer && framebuffer->hasDepth) { depthDirty = true; framebuffer->depthTexture->depthUnresolved = true; }
  }
  void setFramebuffer(const Deko3DFramebuffer *f) {  // as plume's: the held clears of the new targets are looked for
    if (depthDirty && framebuffer && framebuffer->hasDepth) { framebuffer->depthTexture->depthPending = true; depthDirty = false; }
    framebuffer = f; sunkBound = false;
    if (!f) return;
    for (uint32_t i = 0; i < f->colorCount; i++) sunkBound |= f->colorTextures[i] && f->colorTextures[i]->hasSunkClears();
    sunkBound |= f->hasDepth && f->depthTexture && f->depthTexture->hasSunkClears();
    const DkImageView *c[8]; for (uint32_t i = 0; i < f->colorCount; i++) c[i] = &f->colors[i];
    dkCmdBufBindRenderTargets(cmd, c, f->colorCount, f->hasDepth ? &f->depth : nullptr); boundTargetsSerial = f->serial;
    writeFramebufferSrgb(cmd, f->colorCount && f->srgb[0]);
  }
};
static void setScissor(Deko3DCommandList *l, const DkScissor &s) { dkCmdBufSetScissors(l->cmd, 0, &s, 1); }  // (port 1668)
static void writeFramebufferSrgb(Deko3DCommandList *l, bool on) { l->cmd->srgb = on; }  // (port 1661)
'''.replace('@KINDS@', KINDS).replace('@WHICH@', kinds)

MAIN = r'''
}
using namespace plume;
static int bad = 0;
struct World {
  Gpu gpu; Deko3DTexture t[6]; Deko3DFramebuffer f[7]; Deko3DCommandList l;
  void Build() {
    l.cmd = &gpu;
    const int size[6][3] = {{12, 8, 0}, {12, 8, 1}, {8, 5, 1}, {12, 6, 0}, {12, 8, 0}, {12, 8, 1}};  // the last two: one sample a pixel
    for (int i = 0; i < 6; i++) {
      t[i].desc.width = uint32_t(size[i][0]); t[i].desc.height = uint32_t(size[i][1]); t[i].desc.flags = size[i][2] ? 2 : 1;
      t[i].desc.multisampling.sampleCount = i < 4 ? 4 : 1; t[i].type = i < 4 ? DkImageType_2DMS : DkImageType_2D;
      t[i].image.w = size[i][0]; t[i].image.h = size[i][1]; t[i].image.depth = size[i][2];
      for (auto &p : t[i].image.p) p.assign(size_t(size[i][0] * size[i][1]), 0);
    }
    const auto view = [&](int i, int format) { DkImageView v; v.pImage = &t[i].image; v.type = t[i].type; v.format = format; return v; };
    const struct { int c[2], d, format; bool srgb; } fb[7] = {{{0, -1}, 1, 1, false}, {{0, -1}, 2, 1, false}, {{3, -1}, 1, 1, false},
      {{0, -1}, 1, 1, true}, {{0, 3}, 1, 2, false}, {{-1, -1}, 1, 1, false}, {{4, -1}, 5, 1, false}};
    for (int i = 0; i < 7; i++) {
      f[i].serial = uint64_t(i) + 1;
      for (int c : fb[i].c) if (c >= 0) { f[i].colorTextures[f[i].colorCount] = &t[c]; f[i].srgb[f[i].colorCount] = fb[i].srgb; f[i].colors[f[i].colorCount++] = view(c, fb[i].format); }
      if (fb[i].d >= 0) { f[i].hasDepth = true; f[i].depthTexture = &t[fb[i].d]; f[i].depth = view(fb[i].d, 9); }
      f[i].measure();
    }
  }
  void Draw(uint32_t seed) {  // a draw reads and writes the bound targets
    if (l.sunkBound) l.sendSunkBound(l.sunkKeptByDraw());
    const Deko3DFramebuffer *b = l.framebuffer;
    std::mt19937 r(seed);
    const auto touch = [&](const DkImageView &v, int planes) { for (int k = 0; k < 6; k++) for (int p = 0; p < planes; p++) { auto &x = v.pImage->p[p]; const size_t at = r() % x.size(); x[at] = x[at] * 5 + r() % 7; } };
    for (uint32_t i = 0; i < b->colorCount; i++) touch(b->colors[i], 1);
    if (b->hasDepth) touch(b->depth, 2);
  }
};
int main() {
  uint64_t now_clears = 0, later_clears = 0, reads = 0;
  for (uint32_t seed = 1; seed <= 3000 && !bad; ++seed) {
    std::mt19937 rng(seed);
    auto a = std::make_unique<World>(), b = std::make_unique<World>();  // clears at once; clears held
    a->Build(); b->Build();
    World *w[2] = {a.get(), b.get()};
    int bound = 0;
    const auto each = [&](auto f) { g_options.sunkClears = false; f(*w[0]); g_options.sunkClears = true; f(*w[1]); };
    each([&](World &x) { x.l.setFramebuffer(&x.f[0]); });
    bool off = false;  // the A/B's off half: the held list keeps what it has
    for (int step = 0; step < 80; ++step) {
      const uint32_t k = rng();
      if (rng() % 50 == 0) off = !off;
      const auto both = [&](auto f) { g_options.sunkClears = false; f(*w[0]); g_options.sunkClears = !off; f(*w[1]); };
      switch (k % 10) {
      case 0: case 1: bound = int(rng() % 7); both([&](World &x) { x.l.setFramebuffer(&x.f[bound]); }); break;
      case 2: case 3: case 4: case 5: {
        const Deko3DFramebuffer &f = w[0]->f[bound];
        RenderRect r[4]; uint32_t n = 0;
        const uint32_t shape = rng() % 4;
        if (shape == 1) { n = 1; r[0] = RenderRect(0, 0, 12, 8); }
        if (shape == 2) { n = 1; const int x = int(rng() % 12) - 2, y = int(rng() % 8) - 1; r[0] = RenderRect(x, y, x + int(rng() % 14), y + int(rng() % 9)); }
        if (shape == 3) { n = 4; for (int i = 0; i < 4; i++) r[i] = RenderRect(i * 3, 0, i * 3 + 3, 8); }
        const float v = float(rng() % 3); const uint32_t s = rng() % 3, what = rng() % 7;
        both([&](World &x) {
          for (uint32_t i = 0; i < f.colorCount; i++) if (what != 5) x.l.clearColor(i, RenderColor(v, 0, float(i), 1), r, n);
          if (f.hasDepth && what != 6) x.l.clearDepthStencil(what != 4, what != 3, v, s, r, n);
        });
        break;
      }
      case 6: case 7: { const uint32_t s = rng(); both([&](World &x) { x.Draw(s); }); break; }
      default: {  // read one texture: sunkUse, as the barrier and the copies call it
        const int i = int(rng() % 6);
        both([&](World &x) { if (x.t[i].hasSunkClears()) x.l.sendSunkFor(&x.t[i], 0); });
        ++reads;
        for (int p = 0; p < 2; p++)
          if (w[0]->t[i].image.p[p] != w[1]->t[i].image.p[p]) { std::printf("seed %u step %d: texture %d plane %d differs\n", seed, step, i, p); bad = 1; }
        const World &x = *w[1];
        if (x.gpu.s.width != 16384) { std::printf("seed %u: the scissor was not put back\n", seed); bad = 1; }
        if (x.gpu.colors != x.f[bound].colorCount || (x.gpu.depth != nullptr) != x.f[bound].hasDepth || x.gpu.srgb != w[0]->gpu.srgb) { std::printf("seed %u: the targets were not put back\n", seed); bad = 1; }
        if (x.t[1].image.depth && !x.t[1].hasSunkClears() && w[0]->t[1].depthUnresolved && !x.t[1].depthUnresolved) bad = 1;
      }
      }
      if (bad) break;
    }
    now_clears += w[0]->gpu.clears; later_clears += w[1]->gpu.clears;
  }
  std::printf("%llu reads compared; clears made at once %llu, held %llu, of them alone %llu\n", (unsigned long long)reads, (unsigned long long)now_clears,
              (unsigned long long)later_clears, (unsigned long long)g_stats.clearsSentAlone.load());
  if (!(later_clears < now_clears)) bad = 1;
  // Katamari's frame: strips of colour and depth in the last resolve, a pass elsewhere, the whole clear, a draw.
  World x; x.Build(); g_options.sunkClears = true;
  for (int frame = 0; frame < 10; frame++) {
    x.l.setFramebuffer(&x.f[0]);
    RenderRect whole(0, 0, 12, 8);
    x.l.clearColor(0, RenderColor(0, 0, 0, 1), &whole, 1); x.l.clearDepthStencil(true, true, 0, 0, &whole, 1);
    x.Draw(1);
    for (int i = 0; i < 4; i++) { RenderRect r(i * 3, 0, i * 3 + 3, 8); x.l.clearColor(0, RenderColor(0, 0, 0, 0), &r, 1); x.l.clearDepthStencil(true, true, 0, 0, &r, 1); }
    x.l.setFramebuffer(&x.f[6]); x.Draw(2);
  }
  std::printf("a tiled frame: %.1f clears of 10\n", double(x.gpu.clears) / 10);
  if (x.gpu.clears != 20) bad = 1;
  // As the renderer makes a resolve's clears: the colour alone bound, then the depth alone, strip by strip; and a pass of an sRGB view.
  World y; y.Build();
  y.f[1].hasDepth = false;
  y.l.setFramebuffer(&y.f[0]); y.Draw(1);
  const uint64_t before = y.gpu.clears;
  for (int i = 0; i < 4; i++) {
    RenderRect r(i * 3, 0, i * 3 + 3, 8);
    y.f[1].depthTexture = nullptr;
    y.l.setFramebuffer(&y.f[1]); y.l.clearColor(0, RenderColor(0, 0, 0, 0), &r, 1);
    y.l.setFramebuffer(&y.f[5]); y.l.clearDepthStencil(true, true, 0, 0, &r, 1);
  }
  y.l.setFramebuffer(&y.f[3]); RenderRect whole(0, 0, 12, 8);
  y.l.clearColor(0, RenderColor(0, 0, 0, 1), &whole, 1); y.l.clearDepthStencil(true, true, 0, 0, &whole, 1); y.Draw(3);
  std::printf("strips cleared target by target, then a whole clear: %llu clears of 10\n", (unsigned long long)(y.gpu.clears - before));
  if (y.gpu.clears - before != 2) bad = 1;
  return bad;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    cpp = os.path.join(tmp, 't.cpp')
    open(cpp, 'w', encoding='utf-8').write(STUB + code + MAIN)
    exe = os.path.join(tmp, 't.exe')
    env = dict(os.environ, PATH=os.path.dirname(CLANG) + os.pathsep + os.environ['PATH'])
    r = subprocess.run([CLANG, '-std=c++20', '-O1', '-static', '-I', PLUME, cpp, '-o', exe], capture_output=True, text=True, env=env)
    check("plume's functions compile against the stand-in", r.returncode == 0, r.stderr[:3000])
    if r.returncode == 0:
        r = subprocess.run([exe], capture_output=True, text=True, env=env, timeout=120)
        print(r.stdout.strip())
        check('held clears leave what clears made at once leave', r.returncode == 0)

# the list's text
header = open(os.path.join(PLUME, 'plume_deko3d.h'), encoding='utf-8').read()
draw = header[header.index('void flushBarriersForDraw() {'):][:900]
check('a draw sends them after its barriers', 'if (tilePass.left | uint32_t(sunkBound))' in draw and 'sendSunkBound(sunkKeptByDraw());' in draw)
fns = {m.group(1): m.start() for m in re.finditer(r'\n    (?:\[\[[^\n]*?\]\] )?\w[\w ]*Deko3DCommandList::(\w+)\(', text)}
for name in ('copyTextureRegion', 'copyTexture', 'resolveTexture', 'resolveTextureLayer', 'resolveTextureRegion', 'blitScaled'):
    body = text[fns[name]:][:700]
    check('%s sends both textures\' first' % name, re.search(r'useTextures\(dst(?:Loc\.texture)?, src(?:Loc\.texture)?\)', body))
body = text[fns['useTextures']:][:500]
check('useTextures sends both before it marks them', body.count('sunkUse(') == 2 and body.rindex('sunkUse(') < body.index('markUsed('))
body = text[fns['barriers']:]
check('a barrier sends them before it looks at the depth', 0 < body.index('sendSunkFor(t, ') < body.index('resolveForBarriers(textureBarriers,'))
print('sunk_clear_list_test: %s' % ('WRONG: ' + ', '.join(bad) if bad else 'all ok'))
sys.exit(1 if bad else 0)
