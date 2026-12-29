#!/usr/bin/env python3
"""Port 1530 (renut_deko3d_sunk_stencil): the stencil half of a held clear waits for a draw that tests the stencil. plume's own functions
(plume_deko3d_commands.cpp: the held clears, setFramebuffer, the barriers, the decompressions, the copies' start; plume_deko3d.h: what
stands before a draw) against a stand-in for deko3d whose GPU is images of words and which knows what the console does not forgive:
a depth sampled or copied while its tiles are compressed, a read that no barrier ordered after the write, a texture cache that still
holds the old texels. Random frames as the renderer records them (its layouts, a move from one read
layout to another left out, a view of the stencil made late) must show the same words as with every clear made at once.
Port 1545 (renut_covered_clears): the clears of a colour target without multisampling held as well, and dropped by the draw that the
renderer says writes all of it; not by one that is not recorded, not whole, or into other targets than it said.
  python tools/tests/sunk_stencil_test.py [--mutants]"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PLUME = os.path.join(ROOT, 'app', 'thirdparty', 'plume')
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'


def read(*path):
    return open(os.path.join(ROOT, *path), encoding='utf-8').read().replace('\r\n', '\n')


text = read('app', 'thirdparty', 'plume', 'plume_deko3d_commands.cpp')
header = read('app', 'thirdparty', 'plume', 'plume_deko3d.h')
sunk = read('app', 'thirdparty', 'plume', 'plume_deko3d_sunk_clear.h')
surfaces = read('app', 'src', 'renut_engine', 'gpu', 'render', 'surfaces.cpp')


def function(source, start, indent='    '):
    a = source.index(start)
    a = source.rindex('\n', 0, a) + 1
    return source[a:source.index('\n%s}\n' % indent, a) + len(indent) + 3]


def between(source, start, end):
    a = source.index(start)
    return source[a:source.index(end, a)]


def plume_code(text):
    parts = [between(text, '    static constexpr uint32_t layoutBit(', '    // sasrt-nx (2026-11-08, Deko3DOptions::diagBarriers): why, for the counts.')]
    for name in ('void Deko3DCommandList::holdBarrier(', 'void Deko3DCommandList::flushPending()', 'void Deko3DCommandList::flushTilesAndPending()',
                 'static inline void markUsed(', 'void Deko3DCommandList::waitForDecompression()'):
        parts.append(function(text, name))
    parts.append(function(text, 'inline void Deko3DCommandList::resolveBoundDepth('))
    parts.append(function(text, 'void Deko3DCommandList::resolveDirtyDepth('))
    for name in ('void Deko3DCommandList::deferBoundDepth()', 'void Deko3DCommandList::resolvePendingDepth(', 'bool Deko3DCommandList::lazyResolvable(',
                 'void Deko3DCommandList::resolveUnboundDepth(', 'void Deko3DCommandList::resolveForBarriers(', 'void Deko3DCommandList::barriers(',
                 'void Deko3DCommandList::leaveDepth(', 'void Deko3DCommandList::takePendingDepth(', 'void Deko3DCommandList::setFramebuffer('):
        parts.append(function(text, name))
    parts.append(between(text, '    // ---- Port 1289', '    [[gnu::noinline, gnu::cold]] static void noteClear('))
    parts.append(function(text, 'bool Deko3DCommandList::useTextures('))
    for name in ('void Deko3DHoldColourClears(', 'void Deko3DNextDrawCovers('):  # port 1545
        parts.append(function(text, name))
    return ''.join(parts)


def header_code(header):
    """The class's inline functions the test runs as they are."""
    a = header.index('        void flushBarriersRaw() {')
    parts = [between(header, '        void flushBarriersRaw() {', '        bool holdClear(')]
    parts.append(function(header, 'void sunkUse(const Deko3DTexture *t, RenderTextureLayout layout)', '        '))
    return ''.join(parts)


STUB = r'''
#include "plume_deko3d_sunk_clear.h"
#include "plume_deko3d_depth_marks.h"
#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstring>
#include <memory>
#include <random>
#include <string>
#include <vector>
namespace plume {
@KINDS@
enum { DkImageType_2D = 2, DkImageType_2DMS = 7 };
enum DkBarrier { DkBarrier_None, DkBarrier_Tiles, DkBarrier_Fragments, DkBarrier_Primitives, DkBarrier_Full };
enum : uint32_t { DkInvalidateFlags_Image = 1, DkInvalidateFlags_Shader = 2, DkInvalidateFlags_Descriptors = 4, DkInvalidateFlags_Zcull = 8,
  Deko3DDataInvalidate = 1u << 30, Deko3DWhyCopy = 1, Deko3DWhyMerged = 2 };
enum { DkColorMask_RGBA = 15 };
struct DkImage {
  int w = 0, h = 0; bool depth = false; std::vector<uint32_t> p[2];  // colour: one plane; depth: depth, stencil
  bool packed = false;    // compressed tiles since the last decompression
  bool written = false;   // by the 3D engine, no wait since
  bool cached = false, stale = false;  // texels in the texture cache; written since
};
struct DkImageView { DkImage *pImage = nullptr; int type = 0, format = 0; uint16_t layerOffset = 0; uint8_t mipLevelOffset = 0; };
struct DkScissor { uint32_t x, y, width, height; };
struct Gpu {
  const DkImageView *color[8] = {}, *depth = nullptr; uint32_t colors = 0; bool srgb = false; DkScissor s{0, 0, 16384, 16384};
  uint64_t clears = 0, stencil_clears = 0, resolves = 0, full = 0; std::vector<DkImage *> images;
};
using DkCmdBuf = Gpu *;
static uint32_t Convert(uint32_t v, int format, bool srgb) { return v * 31 + uint32_t(format) * 7 + (srgb ? 3 : 0); }
static void Wrote(DkImage *i) { i->written = true; if (i->depth) i->packed = true; if (i->cached) i->stale = true; }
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
  g->colors = n; g->depth = d;
}
static void dkCmdBufClearColorFloat(DkCmdBuf g, uint32_t i, int, float r, float gg, float b, float a) {
  uint32_t v[4]; const float f[4] = {r, gg, b, a}; memcpy(v, f, 16);
  const uint32_t word = Convert(v[0] ^ v[1] * 3 ^ v[2] * 5 ^ v[3] * 7, g->color[i]->format, g->srgb);
  Pixels(g, g->color[i], [&](int k) { g->color[i]->pImage->p[0][k] = word; }); g->clears++; Wrote(g->color[i]->pImage);
}
static void dkCmdBufClearDepthStencil(DkCmdBuf g, bool d, float z, uint8_t mask, uint8_t s) {
  uint32_t v; memcpy(&v, &z, 4);
  Pixels(g, g->depth, [&](int k) { if (d) g->depth->pImage->p[0][k] = v; if (mask) g->depth->pImage->p[1][k] = s; });
  g->clears++; g->stencil_clears += mask != 0; Wrote(g->depth->pImage);
}
static void dkCmdBufResolveDepthValues(DkCmdBuf g) {
  if (!g->depth) return;
  DkImage *i = g->depth->pImage; i->packed = false; i->written = true; if (i->cached) i->stale = true; g->resolves++;
}
static void writeFramebufferSrgb(DkCmdBuf g, bool on) { g->srgb = on; }
static int bad = 0;
static const char *g_where = "";
static int g_world = 0, g_step = 0;
static void Wrong(const char *what) { if (bad++ < 8) std::printf("  %s, step %d, %s: %s\n", g_world ? "held" : "at once", g_step, g_where, what); }

struct RenderTexture {};
struct RenderFramebuffer {};
struct RenderBufferBarrier {};
struct RenderCommandList {};
enum class RenderTextureFlag : uint32_t { RENDER_TARGET = 1, DEPTH_TARGET = 2 };
static uint32_t operator&(uint32_t a, RenderTextureFlag b) { return a & uint32_t(b); }
enum class RenderTextureLayout { UNKNOWN, GENERAL, SHADER_READ, COLOR_WRITE, DEPTH_WRITE, DEPTH_READ, COPY_SOURCE, COPY_DEST, RESOLVE_SOURCE, RESOLVE_DEST, PRESENT };
using RenderBarrierStages = uint32_t;
struct RenderBarrierStage { enum : uint32_t { NONE = 0, GRAPHICS = 1, COMPUTE = 2, COPY = 4 }; };
struct RenderTextureBarrier { RenderTexture *texture; RenderTextureLayout layout; RenderTextureBarrier(RenderTexture *t, RenderTextureLayout l) : texture(t), layout(l) {} };
struct RenderRect { int32_t left = 0, top = 0, right = 0, bottom = 0; RenderRect() = default; RenderRect(int32_t l, int32_t t, int32_t r, int32_t b) : left(l), top(t), right(r), bottom(b) {} };
struct RenderColor { float r, g, b, a; RenderColor(float r, float g, float b, float a) : r(r), g(g), b(b), a(a) {} };
struct Deko3DTexture : RenderTexture {
  struct { uint32_t width = 0, height = 0, depth = 1, mipLevels = 1, arraySize = 1, flags = 0; } desc;
  DkImage image; int type = DkImageType_2DMS; bool valid = true, compressed = true;
  mutable std::atomic<bool> stencilViewed{false}; mutable bool holdsColour = false;
  mutable bool depthPending = false, depthUnresolved = true; mutable DkImageView depthPendingView;
  mutable uint64_t usedWaitEpoch = 0, writtenWaitEpoch = 0, sampledEpoch = 0; mutable uint32_t condDraw = 0;
  std::unique_ptr<int> rowAlias; const Deko3DTexture *aliasOf = nullptr; mutable uint8_t clearKind = 0; mutable bool rowAliased = false;
  struct SunkClears { Deko3DSunkClears held; DkImageView view{}; bool srgb = false; bool read = false; };
  mutable std::unique_ptr<SunkClears> sunk;
  mutable Deko3DMarkCounts counts; mutable uint32_t sunkHeld = 0, markedIn = 0;  // (port 1976's marks: depth_marks_test.py, which has this stand-in too)
  bool hasSunkClears() const { return sunkHeld != 0; }
  DkImageView defaultView() const { DkImageView v; v.pImage = const_cast<DkImage *>(&image); v.type = type; v.format = 9; return v; }
};
struct Deko3DFramebuffer : RenderFramebuffer {
  DkImageView colors[8]; uint32_t colorCount = 0; DkImageView depth; bool hasDepth = false, depthCompressed = false; const Deko3DTexture *depthTexture = nullptr;
  const Deko3DTexture *colorTextures[8] = {}; uint64_t serial = 0; bool srgb[8] = {}; uint32_t width = 0, height = 0, tileBytes = 0;
  uint32_t reachWidth = ~0u, reachHeight = ~0u;
  void measure() {  // as plume's (port 1454)
    const auto t = [this](const Deko3DTexture *t, const DkImageView &v) {
      reachWidth = std::min(reachWidth, std::max(t->desc.width >> v.mipLevelOffset, 1u)); reachHeight = std::min(reachHeight, std::max(t->desc.height >> v.mipLevelOffset, 1u)); };
    for (uint32_t i = 0; i < colorCount; i++) t(colorTextures[i], colors[i]);
    if (hasDepth) t(depthTexture, depth);
  }
};
struct Deko3DGraphicsPipeline { bool valid = true, stencilEnabled = false; };
struct Deko3DOptions { uint8_t marksFromFirst = 1, marksOver = 1;
  bool sunkClears = true, sunkStencil = true, coveredClears = true, depthResolve = true, depthResolveLazy = true, lazyDepthResolve = false, preciseDepthResolve = true;
  bool leanBarriers = true, trackedTargetWait = true, leanBarrierSkip = true, trackedImageInvalidate = true, trackedReadWait = true, dataOnlyInvalidate = true;
  bool diagBarriers = false, mergeBarriers = true, decompressMerge = true, sameTargetsKept = true, tiledCache = false, srgbRegisterKept = false; uint32_t tiledPasses = 0;
} g_options;
static Deko3DOptions &Deko3DGetOptions() { return g_options; }
struct Deko3DStats { std::atomic<uint64_t> clearsHeld{0}, clearsDropped{0}, clearsSent{0}, clearsSentAlone{0}, clearsStencilLeft{0}, clearsStencilSent{0}, clearsColourHeld{0}, clearsCovered{0},
  depthResolvesLater{0}, depthResolvesBound{0}, depthResolvesDeferred{0}; } g_stats;
static Deko3DStats &GetDeko3DStats() { return g_stats; }
struct Epochs { std::atomic<uint64_t> wait{1}, drop{1}; } g_epochs[2];  // a world each
static Epochs *g_epoch = g_epochs;
#define g_deko3dWaitEpoch (g_epoch->wait)
#define g_deko3dTexDropEpoch (g_epoch->drop)
static std::atomic<uint64_t> g_deko3dBindlessWaitEpoch{0}, g_deko3dBindlessDropEpoch{0};
static uint32_t g_deko3dAblate = 0; static bool g_deko3dTrace = false; static uint64_t g_marksUse = 0;
static uint64_t relaxed(const std::atomic<uint64_t> &a) { return a.load(std::memory_order_relaxed); }
static void Deko3DTraceToken(const char *) {}
static uint32_t barrierWhy(uint32_t, RenderBarrierStages, uint32_t) { return 0; }
static void noteFramebuffer(const Deko3DFramebuffer *, const Deko3DFramebuffer *) {}
struct Deko3DCondDraws { uint32_t count = 0; static void read(uint32_t &) {} };
struct TilePass { uint32_t left = 0; bool on = false; void Refuse() {} void StartPass(uint32_t, uint32_t, uint32_t, bool, uint32_t) {} };
struct Deko3DCommandList : RenderCommandList {
  enum NextDraw : uint8_t { kNextPlain, kNextDiscarded, kNextBehind, kNextIndirect, kNextCounts, kNextOver }; uint8_t nextDraw = 0; uint32_t sampleMaskSet = 0xFFFFFFFFu;
  uint16_t sampleMaskAsked = 0xFFFFu; void sampleMaskFor(const Deko3DFramebuffer *) {}  // (sample_mask_targets_test.py's)
  void dropCovered(const Deko3DTexture *);
  DkCmdBuf cmd = nullptr; const Deko3DFramebuffer *framebuffer = nullptr; const Deko3DGraphicsPipeline *graphicsPipeline = nullptr;
  bool sunkBound = false, sunkStencil = false, workSinceFragmentWait = false, depthDirty = false, dispatchSinceIdle = false, copyRunFenced = false;
  uint64_t boundTargetsSerial = 0, bufferWaits = 0; uint8_t srgbSet = 0xFF; DkScissor kept{0, 0, 16384, 16384};
  bool pendingBarrier = false; DkBarrier pendingBarrierMode = DkBarrier_None; uint32_t pendingBarrierInvalidate = 0, pendingBarrierWhy = 0;
  TilePass tilePass; Deko3DCondDraws condDraws; const Deko3DTexture *sampled = nullptr;
  void beginTiles() {} void endTiles() {}
  uint16_t depthMark = 0; void markTargets(const Deko3DTexture *) {} void loseMarks(const Deko3DTexture *, uint64_t) {}
  void takeMarksOut(const Deko3DTexture *) {} const Deko3DTexture *countsTaken(Deko3DMarkCounts::Plan &) const { return nullptr; } void leaveCounts(const Deko3DTexture *, const RenderRect *, uint32_t);
  template <int> static void bumpRound() {}
  enum { kDrawNews = 1 }; int drawNews = 0; uint8_t clearKindsNow() const { return @WHICH@; }  // (port 1664: begin()'s own words)
  static void addStat(std::atomic<uint64_t> &c, uint64_t n = 1) { c += n; }
  void restoreScissors() { dkCmdBufSetScissors(cmd, 0, &kept, 1); }
  void emitBarrier(DkBarrier mode, uint32_t invalidate) {
    for (DkImage *i : cmd->images) {
      if (mode >= DkBarrier_Fragments) { i->written = false; if (invalidate & DkInvalidateFlags_Image) i->cached = i->stale = false; }
    }
    cmd->full += mode == DkBarrier_Full;
    if (mode >= DkBarrier_Fragments) {
      if (invalidate & DkInvalidateFlags_Image) g_deko3dTexDropEpoch++;
      g_deko3dWaitEpoch++;
      if (framebuffer) {  // markTargetsWritten
        for (uint32_t i = 0; i < framebuffer->colorCount; i++) framebuffer->colorTextures[i]->writtenWaitEpoch = g_deko3dWaitEpoch;
        if (framebuffer->hasDepth) framebuffer->depthTexture->writtenWaitEpoch = g_deko3dWaitEpoch;
      }
      if (sampled) { sampled->sampledEpoch = g_deko3dTexDropEpoch; sampled->usedWaitEpoch = g_deko3dWaitEpoch; }  // markBoundSampled
      workSinceFragmentWait = false;
    }
    pendingBarrier = false; pendingBarrierMode = DkBarrier_None; pendingBarrierInvalidate = 0;
  }
  void bindTargets(const Deko3DFramebuffer *f) {
    const DkImageView *c[8]; for (uint32_t i = 0; i < f->colorCount; i++) c[i] = &f->colors[i];
    dkCmdBufBindRenderTargets(cmd, c, f->colorCount, f->hasDepth ? &f->depth : nullptr); boundTargetsSerial = f->serial;
  }
  void bindTargetsAgain() { if (framebuffer) bindTargets(framebuffer); else dkCmdBufBindRenderTargets(cmd, nullptr, 0, nullptr); }
  void flushPending(); void flushTilesAndPending(); void holdBarrier(DkBarrier, uint32_t, uint32_t); void waitForDecompression();
  void resolveBoundDepth(bool); void resolveDirtyDepth(bool); void deferBoundDepth(); void resolvePendingDepth(const Deko3DTexture *, bool);
  static bool lazyResolvable(const Deko3DTexture *); void resolveUnboundDepth(const Deko3DTexture *);
  void resolveForBarriers(const RenderTextureBarrier *, const RenderTextureBarrier *);
  void barriers(RenderBarrierStages, const RenderBufferBarrier *, uint32_t, const RenderTextureBarrier *, uint32_t);
  void leaveDepth(const Deko3DFramebuffer *); void takePendingDepth(const Deko3DFramebuffer *); void setFramebuffer(const RenderFramebuffer *);
  bool holdClear(const Deko3DTexture *t, const DkImageView &view, uint32_t planes, const uint32_t (&value)[4], const RenderRect *rects, uint32_t rectsCount);
  void sendSunkBound(uint32_t); void sendSunkAlone(const Deko3DTexture *, uint32_t); void sendSunkFor(const Deko3DTexture *, uint32_t); void sendSunkClear(const Deko3DTexture *);
  void leaveSunk(const Deko3DTexture *, uint32_t, uint32_t, uint32_t); void settleSunk(const Deko3DTexture *, RenderTextureLayout); void readAgain(bool);
  static uint32_t sunkKept(const Deko3DTexture *); uint32_t sunkKeptByDraw() const;
  bool useTextures(const RenderTexture *, const RenderTexture *);
  void clearColor(uint32_t, RenderColor, const RenderRect *, uint32_t);
  void clearDepthStencil(bool, bool, float, uint32_t, const RenderRect *, uint32_t);
  template <class F> void each(const RenderRect *rects, uint32_t n, F f) {
    for (uint32_t i = 0; i < std::max(n, 1u); i++) {
      DkScissor s{0, 0, 16384, 16384};
      if (n) s = {uint32_t(std::max(rects[i].left, 0)), uint32_t(std::max(rects[i].top, 0)), uint32_t(std::max(rects[i].right - rects[i].left, 0)), uint32_t(std::max(rects[i].bottom - rects[i].top, 0))};
      dkCmdBufSetScissors(cmd, 0, &s, 1); flushBarriers(); f();
    }
    restoreScissors();
  }
  void clearColorNow(uint32_t a, RenderColor c, const RenderRect *r, uint32_t n) { each(r, n, [&] { dkCmdBufClearColorFloat(cmd, a, DkColorMask_RGBA, c.r, c.g, c.b, c.a); }); }
  void clearDepthStencilNow(bool d, bool st, float z, uint32_t s, const RenderRect *r, uint32_t n) {
    each(r, n, [&] { dkCmdBufClearDepthStencil(cmd, d, z, st ? 0xFF : 0, uint8_t(s)); });
    if (framebuffer && framebuffer->hasDepth && framebuffer->depthCompressed && g_options.depthResolve) depthDirty = true;
    if (framebuffer && framebuffer->depthTexture) framebuffer->depthTexture->depthUnresolved = true;
  }
  void setPipeline(const Deko3DGraphicsPipeline *p) {
    if (p == graphicsPipeline) return;
    graphicsPipeline = p;
@SETPIPELINE@
  }
@HEADER@
};
static void setScissor(Deko3DCommandList *l, const DkScissor &s) { dkCmdBufSetScissors(l->cmd, 0, &s, 1); }  // (port 1668)
static void writeFramebufferSrgb(Deko3DCommandList *l, bool on) { l->cmd->srgb = on; }  // (port 1661)
static bool usedSinceWait(const Deko3DTexture *) { return false; }  // (port 1660's list: sample_marks_test.cpp; here the textures are marked)
static bool sampledSinceDrop(const Deko3DTexture *) { return false; }
'''

MAIN = r'''
}
using namespace plume;
using L = RenderTextureLayout;
struct World {
  int id = 0;
  Gpu gpu; Deko3DTexture t[8]; Deko3DFramebuffer f[10]; Deko3DCommandList l; L layout[8] = {}; Deko3DGraphicsPipeline pipe[3];
  void Build(int which) {
    id = which; l.cmd = &gpu; pipe[1].stencilEnabled = true; pipe[2].valid = false;
    const int size[8][3] = {{12, 8, 0}, {12, 8, 1}, {8, 5, 1}, {12, 8, 1}, {12, 8, 0}, {12, 8, 1}, {12, 8, 0}, {8, 5, 0}};  // the last four: one sample a pixel
    for (int i = 0; i < 8; i++) {
      t[i].desc.width = uint32_t(size[i][0]); t[i].desc.height = uint32_t(size[i][1]); t[i].desc.flags = size[i][2] ? 2 : 1;
      t[i].type = i < 4 ? DkImageType_2DMS : DkImageType_2D;
      t[i].image.w = size[i][0]; t[i].image.h = size[i][1]; t[i].image.depth = size[i][2];
      for (auto &p : t[i].image.p) p.assign(size_t(size[i][0] * size[i][1]), 0);
      gpu.images.push_back(&t[i].image);
      if (which) Deko3DHoldColourClears(&t[i]);  // (only the fifth and the last are colour targets of one sample)
      if (t[i].holdsColour != (which && (i == 4 || i >= 6))) Wrong("another texture than the colour target without multisampling holds its clears");
    }
    const auto view = [&](int i, int format) { DkImageView v; v.pImage = &t[i].image; v.type = t[i].type; v.format = format; return v; };
    const int fb[10][2] = {{0, 1}, {0, 2}, {0, 3}, {-1, 1}, {4, 5}, {0, -1}, {4, -1}, {4, 2}, {6, -1}, {7, 5}};  // (the eighth: a depth smaller than the colour; the last: a larger one, for depth_marks_test.py)
    for (int i = 0; i < 10; i++) {
      f[i].serial = uint64_t(i) + 1;
      if (const int c = fb[i][0]; c >= 0) { f[i].colorTextures[0] = &t[c]; f[i].colors[0] = view(c, 1); f[i].colorCount = 1; }
      if (const int d = fb[i][1]; d >= 0) { f[i].hasDepth = f[i].depthCompressed = true; f[i].depthTexture = &t[d]; f[i].depth = view(d, 9); }
      f[i].measure();
    }
  }
  int Index(const Deko3DTexture *x) const { return int(x - t); }
  // The renderer's move (MoveLayoutLocked): none from one read layout to another.
  static bool Reads(L l) { return l == L::SHADER_READ || l == L::DEPTH_READ || l == L::COPY_SOURCE || l == L::RESOLVE_SOURCE; }
  void Move(int i, L to) {
    if (layout[i] == to) return;
    if (Reads(layout[i]) && Reads(to)) { layout[i] = to; return; }
    const bool copy = to == L::COPY_SOURCE || to == L::COPY_DEST || layout[i] == L::COPY_SOURCE || layout[i] == L::COPY_DEST;
    layout[i] = to;
    const RenderTextureBarrier b(&t[i], to);
    l.barriers(copy ? RenderBarrierStage::COPY : RenderBarrierStage::GRAPHICS, nullptr, 0, &b, 1);
  }
  void Bind(int k, bool depth_read) {
    if (f[k].colorCount) Move(Index(f[k].colorTextures[0]), L::COLOR_WRITE);
    if (f[k].hasDepth) Move(Index(f[k].depthTexture), depth_read ? L::DEPTH_READ : L::DEPTH_WRITE);
    l.setFramebuffer(&f[k]);
  }
  // Sampling: what the texture unit would see, and whether the console could show anything else.
  void Sample(int i, bool stencil) {
    DkImage &m = t[i].image;
    g_where = stencil ? "stencil sampled" : m.depth ? "depth sampled" : "colour sampled";
    if (m.packed) Wrong("its tiles are still compressed");
    if (m.written) Wrong("no barrier after its last write");
    if (m.stale) Wrong("the texture cache holds old texels");
    m.cached = true;
    t[i].sampledEpoch = g_deko3dTexDropEpoch; t[i].usedWaitEpoch = g_deko3dWaitEpoch;
  }
  // A draw with the pipeline bound: reads and writes the bound targets, the stencil only with its test on. 'also' a texture sampled.
  uint64_t Draw(uint32_t seed, int also) {
    l.sampled = also >= 0 ? &t[also] : nullptr;
    l.flushBarriersForDraw();
    const Deko3DFramebuffer *b = l.framebuffer;
    std::mt19937 r(seed);
    uint64_t seen = 0;
    if (also >= 0) { Sample(also, false); for (uint32_t x : t[also].image.p[0]) seen = seen * 31 + x; }
    const auto touch = [&](const DkImageView &v, int from, int planes, bool write) { for (int k = 0; k < 6; k++) for (int p = from; p < planes; p++) { auto &x = v.pImage->p[p]; const size_t at = r() % x.size(); seen = seen * 31 + x[at]; if (write) x[at] = x[at] * 5 + r() % 7 + uint32_t(seen); } if (write) Wrote(v.pImage); };
    if (b->hasDepth) {
      const bool writes = layout[Index(b->depthTexture)] == L::DEPTH_WRITE, stencil = l.graphicsPipeline->stencilEnabled;
      if (writes) { touch(b->depth, 0, 1, true); l.depthDirty = true; b->depthTexture->depthUnresolved = true; } else touch(b->depth, 0, 1, false);
      if (stencil) touch(b->depth, 1, 2, writes);
    }
    for (uint32_t i = 0; i < b->colorCount; i++) { const uint32_t add = uint32_t(seen); for (auto &x : b->colors[i].pImage->p[0]) x = x * 3 + add; Wrote(b->colors[i].pImage); }
    l.workSinceFragmentWait = true;
    l.sampled = nullptr;
    return seen;
  }
  // Port 1545: a draw that writes every pixel the bound targets have of the colour target, and reads none of it. 'how' 0: as the renderer
  // says before it; else it says so of a draw that then writes nothing (discarded, no sample, no pipeline) or of another image (4).
  void Cover(uint32_t seed, int how) {
    const Deko3DFramebuffer *b = l.framebuffer;
    const Deko3DGraphicsPipeline *p = l.graphicsPipeline;
    if (how == 1) l.nextDraw = Deko3DCommandList::kNextDiscarded;
    if (how == 2) l.sampleMaskSet = 0xFFFE;
    if (how == 3) l.graphicsPipeline = &pipe[2];
    if (id) Deko3DNextDrawCovers(&l, how == 4 ? &t[6] : b->colorTextures[0]);
    if (how != 3) l.flushBarriersForDraw();  // (a pipeline that is none: the draw returns first)
    if (!how) {
      const DkScissor kept = gpu.s; gpu.s = {0, 0, 16384, 16384};
      Pixels(&gpu, &b->colors[0], [&](int k) { b->colors[0].pImage->p[0][k] = seed + uint32_t(k); }); Wrote(b->colors[0].pImage);
      gpu.s = kept; l.workSinceFragmentWait = true;
    }
    l.nextDraw = 0; l.sampleMaskSet = 0xFFFFFFFFu; l.graphicsPipeline = p;
  }
  bool said = false;  // port 1979 (renut_stencil_reads_said): each read of the stencil is told, and the view marks nothing
  void StencilView(int i) {  // SurfaceStencilSlotLocked: the view, then the same move once more when the surface is read already
    if (said) return Deko3DReadsStencil(&l, &t[i]);
    if (t[i].stencilViewed) return;
    t[i].stencilViewed = true;
    if (Reads(layout[i])) { const RenderTextureBarrier b(&t[i], layout[i]); l.barriers(RenderBarrierStage::GRAPHICS, nullptr, 0, &b, 1); }
  }
  void CopyFrom(int i) {
    Move(i, L::COPY_SOURCE);
    l.useTextures(nullptr, &t[i]); l.flushBarriers();
    g_where = "copied from";
    if (t[i].image.packed) Wrong("its tiles are still compressed");
    if (t[i].image.written) Wrong("no barrier after its last write");  // (after a read's own wait the renderer asks for no full one)
    t[i].image.cached = t[i].image.stale = false;  // (sampled after a copy with no write between: the renderer asks for no drop, held clears or not)
  }
};
int main() {
  uint64_t covers = 0, clears[2] = {}, stencil_clears[2] = {}, resolves[2] = {}, reads = 0, draws = 0, stencil_reads = 0, copies = 0, both_reads = 0;
  for (uint32_t seed = 1; seed <= 6000 && !bad; ++seed) {
    std::mt19937 rng(seed);
    auto a = std::make_unique<World>(), b = std::make_unique<World>();  // clears at once; clears held, the stencil's longer
    a->Build(0); b->Build(1); a->said = b->said = seed % 2;
    World *w[2] = {a.get(), b.get()};
    const bool views = seed % 3 == 0, never_stencil = seed % 5 == 0;
    // (the options a user can set: the decompressions' and barriers' other ways)
    const bool lazy = seed % 7 != 0, precise = seed % 11 != 0, tracked = seed % 13 != 0, late = seed % 17 == 0;
    int off = 0;  // the A/B's off half: 1 the stencil no longer left behind, 2 no clear held
    const auto each = [&](auto f) {
      uint64_t r[2];
      for (int k = 0; k < 2; k++) {
        Deko3DOptions o; o.depthResolveLazy = lazy; o.preciseDepthResolve = precise; o.lazyDepthResolve = late;
        o.trackedImageInvalidate = o.trackedReadWait = o.trackedTargetWait = tracked;
        o.sunkClears = k && off != 2; o.sunkStencil = k && off == 0; o.coveredClears = k && off < 3;
        g_options = o; g_epoch = &g_epochs[k]; g_world = k; r[k] = f(*w[k]);
      }
      if (r[0] != r[1]) { std::printf("seed %u: a draw or a read saw something else\n", seed); bad = 1; }
    };
    each([&](World &x) { x.l.setPipeline(&x.pipe[0]); x.Bind(0, false); return uint64_t(0); });
    int bound = 0; bool depth_read = false;
    const auto target = [&](int i) { const auto &f = w[0]->f[bound]; return (f.colorCount && f.colorTextures[0] == &w[0]->t[i]) || (f.hasDepth && f.depthTexture == &w[0]->t[i]); };
    for (int step = 0; step < 90 && !bad; ++step) {
      g_step = step;
      if (rng() % 40 == 0) off = int(rng() % 4);
      switch (rng() % 14) {
      case 12: case 13: {  // port 1545: a pass over a colour target of one sample: bound, cleared (mostly), drawn over whole
        const uint32_t s = rng(), what = rng() % 8; const int how = rng() % 4 ? 0 : int(rng() % 5);
        if (rng() % 3) { bound = 4 + int(rng() % 4); if (bound == 5) bound = 6; }
        if (!w[0]->f[bound].colorCount || w[0]->f[bound].colorTextures[0] != &w[0]->t[4]) break;
        depth_read = false; covers++;
        each([&](World &x) {
          if (how == 4) { x.Bind(8, false); x.l.clearColor(0, RenderColor(2, 0, 0, float(s % 5)), nullptr, 0); }
          x.Bind(bound, false);
          if (what) x.l.clearColor(0, RenderColor(float(s % 3), 0, 0, 1), nullptr, 0);
          if (what == 1) x.Draw(s, -1);
          if (what == 2) { x.Move(4, L::SHADER_READ); x.l.flushBarriers(); x.Sample(4, false); x.Bind(bound, false); }
          if (what == 3 && x.f[bound].hasDepth) x.l.clearDepthStencil(true, true, 0.5f, 1, nullptr, 0);
          x.Cover(s, how);
          uint64_t h = 0;
          if (how == 4) { x.Move(6, L::SHADER_READ); x.l.flushBarriers(); x.Sample(6, false); for (uint32_t v : x.t[6].image.p[0]) h = h * 31 + v; }
          return h;
        });
        break;
      }
      case 0: case 1: bound = int(rng() % 9); if (bound == 8) bound = 9; depth_read = rng() % 5 == 0; each([&](World &x) { x.Bind(bound, depth_read); return uint64_t(0); }); break;
      case 2: case 3: case 4: {
        if (depth_read) { depth_read = false; }
        each([&](World &x) { x.Bind(bound, false); return uint64_t(0); });
        const Deko3DFramebuffer &f = w[0]->f[bound];
        RenderRect r[4]; uint32_t n = 0;
        const uint32_t shape = rng() % 5;
        if (shape == 1) { n = 1; r[0] = RenderRect(0, 0, 12, 8); }
        if (shape == 2) { n = 1; const int x = int(rng() % 12) - 2, y = int(rng() % 8) - 1; r[0] = RenderRect(x, y, x + int(rng() % 14), y + int(rng() % 9)); }
        if (shape == 3) { n = 4; for (int i = 0; i < 4; i++) r[i] = RenderRect(i * 3, 0, i * 3 + 3, 8); }
        const float v = float(rng() % 3); const uint32_t s = rng() % 3, what = rng() % 8;
        each([&](World &x) {
          for (uint32_t i = 0; i < f.colorCount; i++) if (what != 5) x.l.clearColor(i, RenderColor(v, 0, float(i), 1), r, n);
          if (f.hasDepth && what != 6) x.l.clearDepthStencil(what != 4, what != 3, v, s, r, n);
          return uint64_t(0);
        });
        break;
      }
      case 5: { const int p = never_stencil ? 0 : rng() % 3 == 0; each([&](World &x) { x.l.setPipeline(&x.pipe[p]); return uint64_t(0); }); break; }
      case 6: case 7: case 8: {  // a draw, at times with another texture sampled, or the bound depth itself where it is only read
        const uint32_t s = rng(); int also = -1;
        if (rng() % 3 == 0) { also = int(rng() % 6); if (target(also)) also = -1; }
        if (depth_read && w[0]->f[bound].hasDepth && rng() % 2) { also = w[0]->Index(w[0]->f[bound].depthTexture); both_reads++; }
        each([&](World &x) { if (also >= 0 && x.layout[also] != L::DEPTH_READ) x.Move(also, L::SHADER_READ); return x.Draw(s, also); });
        draws++;
        break;
      }
      case 9: case 10: {  // sampled by a pass elsewhere: the depth, and with a view the stencil
        const int i = int(rng() % 6);
        const bool stencil = views && w[0]->t[i].image.depth && rng() % 2;
        if (target(i) && depth_read) break;
        each([&](World &x) {  // (a bound target: read by a dispatch, and drawn into again without a bind)
          x.Move(i, L::SHADER_READ); if (stencil) x.StencilView(i);
          x.l.flushBarriers(); x.Sample(i, false); if (stencil) x.Sample(i, true);
          uint64_t h = 0; for (int p = 0; p <= int(stencil); p++) for (uint32_t v : x.t[i].image.p[p]) h = h * 31 + v;
          if (target(i)) x.Move(i, x.t[i].image.depth ? L::DEPTH_WRITE : L::COLOR_WRITE);
          return h;
        });
        ++reads; stencil_reads += stencil;
        break;
      }
      default: {
        const int i = int(rng() % 6);
        if (target(i) || rng() % 2) break;
        each([&](World &x) { x.CopyFrom(i); uint64_t h = 0; for (auto &p : x.t[i].image.p) for (uint32_t v : p) h = h * 31 + v; return h; });
        ++copies;
      }
      }
      const World &x = *w[1];
      if (x.gpu.s.width != 16384) { std::printf("seed %u: the scissor was not put back\n", seed); bad = 1; }
    }
    for (int k = 0; k < 2; k++) { clears[k] += w[k]->gpu.clears; stencil_clears[k] += w[k]->gpu.stencil_clears; resolves[k] += w[k]->gpu.resolves; }
    if (bad) std::printf("seed %u\n", seed);
  }
  std::printf("%llu draws (%llu that sample the depth they test), %llu reads (%llu of a stencil), %llu copies; clears %llu at once, %llu held; with a stencil %llu and %llu; decompressions %llu and %llu\n",
              (unsigned long long)draws, (unsigned long long)both_reads, (unsigned long long)reads, (unsigned long long)stencil_reads, (unsigned long long)copies, (unsigned long long)clears[0], (unsigned long long)clears[1],
              (unsigned long long)stencil_clears[0], (unsigned long long)stencil_clears[1], (unsigned long long)resolves[0], (unsigned long long)resolves[1]);
  if (stencil_clears[1] * 2 > stencil_clears[0]) { std::printf("the stencil's clears did not halve\n"); bad = 1; }
  // Katamari's frame at 4x, ten times, on two depth images in turn (late resolves): the scene, three draws with the stencil at its
  // end; the last resolve's strips; two passes elsewhere; the interface's pass, which clears the stencil and never looks at it.
  for (int stencil_draws = 0; stencil_draws < 2; stencil_draws++) {
    auto x = std::make_unique<World>(); x->Build(1); g_epoch = &g_epochs[1]; g_options = Deko3DOptions();
    const RenderRect whole(0, 0, 12, 8);
    const auto strips = [&](int k) { x->Bind(k, false); for (int i = 0; i < 4; i++) { const RenderRect r(i * 3, 0, i * 3 + 3, 8); x->l.clearColor(0, RenderColor(0, 0, 0, 0), &r, 1); x->l.clearDepthStencil(true, true, 0, 0, &r, 1); } };
    for (int frame = 0; frame < 10; frame++) {
      x->l.setPipeline(&x->pipe[0]);
      x->Bind(0, false); x->l.clearColor(0, RenderColor(0, 0, 0, 1), &whole, 1); x->l.clearDepthStencil(true, true, 0, 0, &whole, 1);
      for (int d = 0; d < 5; d++) x->Draw(uint32_t(d), -1);
      if (stencil_draws) { x->l.setPipeline(&x->pipe[1]); for (int d = 0; d < 3; d++) x->Draw(uint32_t(d), -1); x->l.setPipeline(&x->pipe[0]); }
      x->Move(1, L::SHADER_READ); strips(2);
      x->Bind(4, false); x->Draw(7, 1);
      x->Bind(2, false); x->l.clearColor(0, RenderColor(0, 0, 0, 0), &whole, 1); x->l.clearDepthStencil(true, true, 0, 0, &whole, 1);
      for (int d = 0; d < 4; d++) x->Draw(uint32_t(d), -1);
      strips(0);
    }
    std::printf("a tiled frame %s: %.1f clears with a stencil, %.1f in all, %.1f decompressions\n", stencil_draws ? "whose scene ends with stencil draws" : "without stencil draws",
                double(x->gpu.stencil_clears) / 10, double(x->gpu.clears) / 10, double(x->gpu.resolves) / 10);
    if (x->gpu.stencil_clears != (stencil_draws ? 10u : 0u)) bad = 1;
  }
  // Port 1545: passes over one colour target, each cleared and then drawn over whole, and read by the next thing; the last is not whole.
  for (int covered = 0; covered < 2; covered++) {
    auto x = std::make_unique<World>(); x->Build(1); g_epoch = &g_epochs[1]; g_options = Deko3DOptions(); g_options.coveredClears = covered;
    x->l.setPipeline(&x->pipe[0]);
    for (int frame = 0; frame < 10; frame++) {
      for (int k = 0; k < 4; k++) { x->Bind(6, false); x->l.clearColor(0, RenderColor(0, 0, 0, 1), nullptr, 0); x->Cover(9, 0); x->Move(4, L::SHADER_READ); x->l.flushBarriers(); x->Sample(4, false); }
      x->Bind(6, false); x->l.clearColor(0, RenderColor(0, 0, 0, 1), nullptr, 0); x->Draw(1, -1);
    }
    std::printf("five passes, four drawn over whole: %.1f clears\n", double(x->gpu.clears) / 10);
    if (x->gpu.clears != (covered ? 10u : 50u)) bad = 1;
  }
  std::printf("%llu passes that start with a draw over all; %llu clears of the colour target held, %llu never sent for it\n", (unsigned long long)covers,
              (unsigned long long)g_stats.clearsColourHeld.load(), (unsigned long long)g_stats.clearsCovered.load());
  if (g_stats.clearsCovered < 5000) bad = 1;
  return bad != 0;
}
'''


def build_and_run(text, header, sunk, name):
    a = text.index('        if (sunkStencil & p->stencilEnabled)') if '        if (sunkStencil & p->stencilEnabled)' in text else -1
    hook = text[a:text.index(';\n', a) + 2] if a >= 0 else ''
    # Port 1664: begin()'s own words for the kinds of target whose clears are held, worked out at each clear here (the options change within a list).
    kinds = re.search(r'\n        clearKinds = (.*?);\n', text, re.S).group(1)
    stub = STUB.replace('@KINDS@', between(header, '    enum Deko3DClearKind ', '    struct Deko3DTexture : RenderTexture {')).replace('@WHICH@', kinds)
    code = stub.replace('@SETPIPELINE@', hook).replace('@HEADER@', header_code(header)) + plume_code(text).replace('clearKinds', 'clearKindsNow()') + MAIN
    with tempfile.TemporaryDirectory() as tmp:
        open(os.path.join(tmp, 'plume_deko3d_sunk_clear.h'), 'w', encoding='utf-8').write(sunk)
        cpp = os.path.join(tmp, 't.cpp')
        open(cpp, 'w', encoding='utf-8').write(code)
        exe = os.path.join(tmp, 't.exe')
        env = dict(os.environ, PATH=os.path.dirname(CLANG) + os.pathsep + os.environ['PATH'])
        r = subprocess.run([CLANG, '-std=c++20', '-O1', '-static', '-I', tmp, '-I', PLUME, cpp, '-o', exe], capture_output=True, text=True, env=env)
        if r.returncode:
            return None, r.stderr[:4000]
        r = subprocess.run([exe], capture_output=True, text=True, env=env, timeout=300)
        return r.returncode == 0, r.stdout.strip()


def main():
    wrong = []

    def check(name, ok, seen=''):
        print('%-110s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
        if not ok:
            wrong.append(name)

    ok, out = build_and_run(text, header, sunk, 'as it is')
    print(out)
    check("the stencil's clears left behind change no draw, no read and no copy", ok)
    # The text the program does not run: the view that marks a texture, and the renderer's second move after it.
    view = read('app', 'thirdparty', 'plume', 'plume_deko3d.cpp')
    at = view.index('view->view.dsSource = DkDsSource_Stencil;')
    check('a view of the stencil marks its texture', 'stencilViewed.store(true' in view[at:at + 160] and view.count('DkDsSource_Stencil') == 1)
    slot = function(surfaces, 'uint32_t SurfaceStencilSlotLocked(', '')
    check('the renderer moves a surface once more when its stencil view is made late',
          slot.index('createTextureView') < slot.index('ReadOnlyLayout(surface->layout)') < slot.index('cmd->barriers('))
    check('a draw asks for the held clears after its barriers', re.search(r'flushBarriersRaw\(\);\s*copyRunFenced = false;\s*if \(tilePass\.left \| uint32_t\(sunkBound\)\)', header))
    pipeline = text[text.index('void Deko3DCommandList::setPipeline('):]
    check('a pipeline that tests the stencil asks for them', 0 < pipeline.index('graphicsPipeline = p;') < pipeline.index('if (sunkStencil & p->stencilEnabled)') < pipeline.index('if (!p->valid)'))
    round_ = read('app', 'src', 'renut_engine', 'gpu', 'sasrt_gpu_round.cpp')
    check('the key and the A/B set the option', re.search(r'g_deko3dOptions\.sunkStencil = sunk_stencil && .*!= 630;', round_))
    check("port 1545's key and A/B set its option", re.search(r'g_deko3dOptions\.coveredClears = covered_clears && .*!= 670;', round_))
    draw = read('app', 'src', 'renut_engine', 'gpu', 'render', 'draw.cpp')
    at = draw.index('record::NextDrawCovers(cmd,')
    after = draw[at:draw.index('cmd->drawInstanced(', at)]
    check('nothing is recorded between the promise and its draw', not re.search(r'\b(return|barriers|Bind\w*Locked|setPipeline|setFramebuffer|clear\w+)\(', after)
          and after.count('SetIndexBuffer(') == 1, after)
    slots = [surfaces.index(s) for s in ('surface.texture->setName(', 'HoldColourClears(surface, *surface.texture)', 'cmd->clearColor(0, plume::RenderColor(0.0f')]
    check("a target's image is named before its first clear", slots == sorted(slots))
    if '--mutants' in sys.argv:
        for name, where, old, new in MUTANTS:
            src = {'text': text, 'header': header, 'sunk': sunk}
            assert src[where].count(old) >= 1, name
            src[where] = src[where].replace(old, new)
            ok, out = build_and_run(src['text'], src['header'], src['sunk'], name)
            check('broken on purpose: ' + name, ok is False, 'not seen' if ok else out)
    print('sunk_stencil_test: %s' % ('WRONG: ' + ', '.join(wrong) if wrong else 'all ok'))
    return 1 if wrong else 0


MUTANTS = [
    ('a pipeline that tests the stencil is not noticed', 'text', 'if (sunkStencil & p->stencilEnabled) [[unlikely]]  // port 1530\n            sunkBound = true;', 'if (false)\n            sunkBound = true;'),
    ('a draw leaves the stencil whatever its pipeline', 'text', 'return t && p && !p->stencilEnabled ? sunkKept(t) : 0u;', 'return t && p ? sunkKept(t) : 0u;'),
    ('a view of the stencil is not looked for', 'text', '!t->stencilViewed.load(std::memory_order_relaxed)', 'true'),
    ('a read of the stencil sends nothing', 'text', '        cl->sendSunkFor(t, 0);\n        g_marksUse = 0;\n        const RenderTextureBarrier b', '        g_marksUse = 0;\n        const RenderTextureBarrier b'),
    ('a read of the stencil has no barrier', 'text', '        cl->barriers(RenderBarrierStage::GRAPHICS, nullptr, 0, &b, 1);\n', ''),
    ('a smaller colour target forgets what stays', 'text', '                if (t->sunkHeld) {\n                    sunkStencil = true;\n                    sunkBound = !graphicsPipeline || graphicsPipeline->stencilEnabled;\n                } else {', '                if (!t->sunkHeld) {'),
    ('a copy does not settle', 'header', 'settleSunk(t, layout);', '(void)layout;'),
    ('a copy sends them without its barrier', 'header', 'settleSunk(t, layout);', '(sendSunkFor(t, 0), (void)layout);'),
    ('every read layout leaves the stencil', 'text', 'bit == layoutBit(RenderTextureLayout::SHADER_READ) ? sunkKept(t) : 0u', 'sunkKept(t)'),
    ('no decompression after a stencil clear of a depth that is sampled', 'text', '        resolveBoundDepth(true);\n        flushBarriersRaw();\n    }\n\n    // Held clears', '    }\n\n    // Held clears'),
    ('its barrier is not flushed before the draw', 'text', '        resolveBoundDepth(true);\n        flushBarriersRaw();\n', '        resolveBoundDepth(true);\n'),
    ('what stays forgets its pipeline', 'text', 'sunkBound = !graphicsPipeline || graphicsPipeline->stencilEnabled;', 'sunkBound = false;'),
    ('what stays keeps its depth', 'sunk', 'const uint32_t left = clears[i].planes & planes;', 'const uint32_t left = clears[i].planes;'),
    ('all goes', 'sunk', '        count = kept;\n    }\n\n    // Everything held lies', '        count = 0;\n    }\n\n    // Everything held lies'),
    ('a discarded draw drops the clear', 'text', 'nextDraw != kNextPlain || ', ''),
    ('a draw without a pipeline drops the clear', 'text', '!graphicsPipeline || !graphicsPipeline->valid ||\n            nextDraw', 'nextDraw'),
    ('a draw without its sample drops the clear', 'text', '!(sampleMaskSet & 1u) || ', ''),
    ("another image's draw drops the clear", 'text', 'f->colorTextures[0] != t || ', ''),
    ('a draw cut by a smaller depth target drops the clear', 'text', ' || t->desc.width > f->reachWidth ||\n            t->desc.height > f->reachHeight', ''),
    ('a dropped clear is still counted as held', 'text', 't->sunkHeld = t->sunk->held.count = 0;\n    }\n\n    // Port 1530: a stencil', 't->sunk->held.count = 0;\n    }\n\n    // Port 1530: a stencil'),
    ('a dropped clear stays in the list', 'text', 't->sunkHeld = t->sunk->held.count = 0;\n    }\n\n    // Port 1530: a stencil', 't->sunkHeld = 0;\n    }\n\n    // Port 1530: a stencil'),
    ('a multisampled target is named too', 'text', 't->type == DkImageType_2D && t->desc.mipLevels <= 1 && !t->aliasOf &&\n            (t->desc', 't->desc.mipLevels <= 1 && !t->aliasOf &&\n            (t->desc'),
    ('the depth stays instead of the stencil', 'text', 'std::memory_order_relaxed) ? Deko3DSunkClears::kStencil : 0u;', 'std::memory_order_relaxed) ? Deko3DSunkClears::kDepth : 0u;'),
]

if __name__ == '__main__':
    sys.exit(main())
