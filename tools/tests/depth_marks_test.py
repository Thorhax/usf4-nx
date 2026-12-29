#!/usr/bin/env python3
"""Port 1976 (renut_taa_marks): the numbers that draws write into the stencil beside their depth, while the game's own clear of it is held back.
plume's own functions (plume_deko3d_depth_marks.h, plume_deko3d_commands.cpp: the marks, setFramebuffer, the held clears, the barriers, a draw behind
the picture, the stencil's reference) against sunk_stencil_test.py's stand-in for deko3d, whose draws here test and write pixel by pixel with the
depth and stencil state that is bound. Random frames are drawn twice, without marks and with them:
  - every draw, read and copy of the game sees the same colour, depth and stencil, and a pipeline without a mark has the state it would have;
  - the marks are said to be kept only if each pixel whose depth was written since has its draw's number, and is read without a wrong barrier or
    compressed tiles; they are lost only where something asked for the game's stencil (or where they never began).
  python tools/tests/depth_marks_test.py [--mutants]"""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sunk_stencil_test as sunk_test  # noqa: E402

between, function, read, CLANG, PLUME = sunk_test.between, sunk_test.function, sunk_test.read, sunk_test.CLANG, sunk_test.PLUME
MARKS_START, MARKS_END = '    // ---- Port 1976 (renut_taa_marks;', '    // ---- (port 1976)'


def swap(source, old, new):
    assert source.count(old) == 1, (source.count(old), old[:90])
    return source.replace(old, new)


def stand_in():
    s = sunk_test.STUB
    s = swap(s, '#include "plume_deko3d_depth_marks.h"\n', '#include "plume_deko3d_depth_marks.h"\n#include <map>\n#include <utility>\n')
    # deko3d's depth and stencil state, and what is bound of it.
    s = swap(s, 'struct Gpu {\n', '''enum DkCompareOp : uint32_t { DkCompareOp_Never = 1, DkCompareOp_Less, DkCompareOp_Equal, DkCompareOp_Lequal, DkCompareOp_Greater, DkCompareOp_NotEqual, DkCompareOp_Gequal, DkCompareOp_Always };
enum DkStencilOp : uint32_t { DkStencilOp_Keep = 1, DkStencilOp_Zero, DkStencilOp_Replace, DkStencilOp_Incr, DkStencilOp_Decr, DkStencilOp_Invert, DkStencilOp_IncrWrap, DkStencilOp_DecrWrap };
enum DkPrimitive { DkPrimitive_Triangles = 4 };
struct DkColorWriteState { uint32_t masks; };
struct DkViewport { float x, y, width, height, near, far; };
enum DkFace { DkFace_FrontAndBack = 3 };
struct DkDepthStencilState {
  uint32_t depthTestEnable = 1, depthWriteEnable = 1, stencilTestEnable = 0; DkCompareOp depthCompareOp = DkCompareOp_Less;
  DkStencilOp stencilFrontFailOp = DkStencilOp_Keep, stencilFrontPassOp = DkStencilOp_Replace, stencilFrontDepthFailOp = DkStencilOp_Keep; DkCompareOp stencilFrontCompareOp = DkCompareOp_Always;
  DkStencilOp stencilBackFailOp = DkStencilOp_Keep, stencilBackPassOp = DkStencilOp_Replace, stencilBackDepthFailOp = DkStencilOp_Keep; DkCompareOp stencilBackCompareOp = DkCompareOp_Always;
  bool operator==(const DkDepthStencilState &) const = default;
};
static void dkDepthStencilStateDefaults(DkDepthStencilState *s) { *s = DkDepthStencilState{}; }
struct Gpu {
  DkDepthStencilState ds; uint8_t write_mask = 0xFF, reference = 0, read_mask = 0xFF; uint32_t colour_masks = 0xF, sample_mask = 0xFFFF, taken_out = 0; uint64_t samples = 0; DkViewport viewport{0, 0, 12, 8, 0, 1}; bool flipped = false;
''')
    s = swap(s, 'static void writeFramebufferSrgb(DkCmdBuf g, bool on) { g->srgb = on; }\n', '''static void writeFramebufferSrgb(DkCmdBuf g, bool on) { g->srgb = on; }
static void dkCmdBufBindDepthStencilState(DkCmdBuf g, const DkDepthStencilState *s) { g->ds = *s; }
static void dkCmdBufSetStencil(DkCmdBuf g, DkFace, uint8_t write, uint8_t reference, uint8_t read) { g->write_mask = write; g->reference = reference; g->read_mask = read; }
static void dkCmdBufBindColorWriteState(DkCmdBuf g, const DkColorWriteState *s) { g->colour_masks = s->masks; }
static void dkCmdBufSetSampleMask(DkCmdBuf g, uint32_t m) { g->sample_mask = m; }
static void dkCmdBufSetViewports(DkCmdBuf g, int, const DkViewport *v, uint32_t) { g->viewport = *v; g->flipped = false; }
static void flipViewport(DkCmdBuf g, uint32_t, const DkViewport &) { g->flipped = true; }
static bool Passes(uint32_t op, uint32_t a, uint32_t b) {
  switch (op) { case 1: return false; case 2: return a < b; case 3: return a == b; case 4: return a <= b; case 5: return a > b; case 6: return a != b; case 7: return a >= b; default: return true; }
}
static uint32_t Did(uint32_t op, uint32_t old, uint32_t reference) {
  switch (op) { case 2: return 0; case 3: return reference; case 4: return std::min(old + 1, 255u); case 5: return old ? old - 1 : 0; case 6: return ~old & 0xFF; case 7: return (old + 1) & 0xFF; case 8: return (old - 1) & 0xFF; default: return old; }
}
// The triangle that takes the marks out: every pixel of the depth bound alone, with the state that is.
static void Wrong(const char *what);
static void dkCmdBufDraw(DkCmdBuf g, DkPrimitive, uint32_t vertices, uint32_t, uint32_t, uint32_t) {
  if (vertices != 3 || g->colors || !g->depth || !(g->sample_mask & 1) || g->flipped || g->viewport.x || g->viewport.y || g->viewport.width != float(g->depth->pImage->w) || g->viewport.height != float(g->depth->pImage->h) ||
      g->ds.depthWriteEnable || !g->ds.stencilTestEnable) Wrong("not a triangle over the whole of the depth alone");
  Pixels(g, g->depth, [&](int k) {
    uint32_t &s = g->depth->pImage->p[1][size_t(k)]; const bool yes = Passes(g->ds.stencilFrontCompareOp, g->reference & g->read_mask, s & g->read_mask);
    const bool passes = yes && (!g->ds.depthTestEnable || Passes(g->ds.depthCompareOp, 0, g->depth->pImage->p[0][size_t(k)])); g->samples += passes;
    s = (s & ~uint32_t(g->write_mask)) | (Did(!yes ? g->ds.stencilFrontFailOp : passes ? g->ds.stencilFrontPassOp : g->ds.stencilFrontDepthFailOp, s, g->reference) & g->write_mask);
  });
  Wrote(g->depth->pImage); g->taken_out++;
}
''')
    s = swap(s, 'struct Deko3DGraphicsPipeline { bool valid = true, stencilEnabled = false; };\n', '''enum class RenderComparisonFunction { NEVER = 1, LESS, EQUAL, LESS_EQUAL, GREATER, NOT_EQUAL, GREATER_EQUAL, ALWAYS };
enum class RenderStencilOp { KEEP = 1, ZERO, REPLACE };
struct RenderStencilFaceDesc { RenderComparisonFunction compareFunction = RenderComparisonFunction::NEVER; RenderStencilOp passOp = RenderStencilOp::KEEP, failOp = RenderStencilOp::KEEP, depthFailOp = RenderStencilOp::KEEP; };
struct RenderGraphicsPipelineDesc { bool depthEnabled = false, depthWriteEnabled = false, stencilEnabled = false; RenderComparisonFunction depthFunction = RenderComparisonFunction::NEVER; uint32_t stencilReadMask = 0, stencilWriteMask = 0, stencilReference = 0; RenderStencilFaceDesc stencilFrontFace, stencilBackFace; };
template <class List> void censusDraw(List *, uint32_t, uint32_t) {}
template <class List> void censusAfter(List *) {}
struct RenderPipeline {};
struct Deko3DGraphicsPipeline : RenderPipeline {
  bool valid = true, stencilEnabled = false, writesDepthStencil = false, blends = false; DkDepthStencilState depthStencil; uint8_t stencilReadMask = 0xFF, stencilWriteMask = 0xFF, stencilReference = 0; DkColorWriteState colorWrite{0xF}; DkPrimitive primitive = DkPrimitive_Triangles;
  Deko3DDepthMarks::Kind markKind = Deko3DDepthMarks::kNone; uint32_t markedNumber = 0, groupNumber[8] = {}, stateNumber = 0, setGroups = 0;
};
''')
    s = swap(s, '  uint16_t depthMark = 0; void markTargets(const Deko3DTexture *) {} void loseMarks(const Deko3DTexture *, uint64_t) {}\n  void takeMarksOut(const Deko3DTexture *) {} const Deko3DTexture *countsTaken(Deko3DMarkCounts::Plan &) const { return nullptr; } void leaveCounts(const Deko3DTexture *, const RenderRect *, uint32_t);\n', '''  uint16_t depthMark = 0; uint32_t boundState = 0, boundGroups[8] = {};
  void setPipelineMarked(const Deko3DGraphicsPipeline *p); void bindMark(); void markTargets(const Deko3DTexture *depth); void loseMarks(const Deko3DTexture *t, uint64_t why); void setStencilReference(uint32_t);
  void takeMarksOut(const Deko3DTexture *); const Deko3DTexture *countsTaken(Deko3DMarkCounts::Plan &) const; void leaveCounts(const Deko3DTexture *, const RenderRect *, uint32_t);
  template <class Draw> bool drawCounting(Draw &&draw, uint32_t count, uint32_t kind); void shareStencil(const Deko3DTexture *); uint32_t nextCounts = 0; uint8_t referenceSet = 0; const Deko3DTexture *condNext = nullptr;
  bool markOver = false, markAlone = false; template <class Draw> bool drawOver(Draw &&draw, uint32_t count, uint32_t kind, uint32_t next); void overIs(bool over); void loseOver(const Deko3DTexture *t, uint32_t why);  // port 1998
  DkViewport viewports[2] = {{1, 2, 7, 5, 0, 1}}; uint32_t viewportCount = 1; uint16_t viewportsFlipped = 0; void flushDescriptorInvalidate() {} void noteUserClip() {}
''')
    # (the real one is looked at below: the groups by their numbers, all of them left out for the same state)
    s = swap(s, '''    if (p == graphicsPipeline) return;
    graphicsPipeline = p;
@SETPIPELINE@
''', '''    if (depthMark) return setPipelineMarked(p);
    if (p == graphicsPipeline) return;
    graphicsPipeline = p;
@SETPIPELINE@
    if (!p->valid || p->stateNumber == boundState) return;
    boundState = p->stateNumber;
    if (p->setGroups >> 3 & 1 && boundGroups[3] != p->groupNumber[3]) { boundGroups[3] = p->groupNumber[3]; dkCmdBufBindColorWriteState(cmd, &p->colorWrite); }
    if (p->setGroups >> 5 & 1 && boundGroups[5] != p->groupNumber[5]) { boundGroups[5] = p->groupNumber[5]; dkCmdBufBindDepthStencilState(cmd, &p->depthStencil); }
    if (p->setGroups >> 6 & 1 && boundGroups[6] != p->groupNumber[6]) { boundGroups[6] = p->groupNumber[6]; dkCmdBufSetStencil(cmd, DkFace_FrontAndBack, p->stencilWriteMask, p->stencilReference, p->stencilReadMask); }
''')
    return s + r'''
static uint32_t g_word[4]; static uint32_t g_pushed = 0;
static void Deko3DPushUniform(RenderCommandList *, uint64_t address, uint32_t size, uint32_t offset, const void *data, uint32_t bytes) {
  if (address != 0x1000 || size != 256 || offset || bytes != 16) Wrong("the count is written elsewhere");
  memcpy(g_word, data, 16); g_pushed++;
}
'''


DRAW = r'''  // A draw with the pipeline bound: pixel by pixel with the state that is. 'also': a texture sampled. 'behind': port 1538's.
  std::map<const Deko3DTexture *, std::vector<int>> want;  // the number each pixel is to have; -1: nothing was drawn there since
  uint32_t number = 0;                                    // the draw's
  std::map<const Deko3DTexture *, std::vector<char>> touched;  // the pixels the game has counted at since they had their number: they may have none now
  uint64_t counted = 0, over = 0;
  bool alone = false;  // the renderer has said that a draw may not be made twice, for a query that was open
  // 'triangles': port 1978's: a draw of so many, one behind the other, that the renderer has said something about; 'everywhere': each over every pixel.
  uint64_t Draw(uint32_t seed, int also, bool behind = false, uint32_t triangles = 0, bool everywhere = false, bool say = true) {
    if (triangles && say && !open) Deko3DNextDrawCounts(&l, Deko3DMarkCounts::Say(triangles, everywhere));
    l.sampled = also >= 0 ? &t[also] : nullptr;
    l.flushBarriersForDraw();
    const Deko3DFramebuffer *b = l.framebuffer;
    const Deko3DGraphicsPipeline *p = l.graphicsPipeline;
    uint64_t seen = 0;
    if (also >= 0) { Sample(also, false); for (uint32_t x : t[also].image.p[0]) seen = seen * 31 + x; }
    if (id && (open || alone)) { Deko3DDepthMark(&l, number | (open ? Deko3DDepthMarks::kAlone : 0u)); alone = open; }  // (render/fsr3_objects.cpp, MarkDrawLocked)
    const uint32_t next = l.nextDraw; l.nextDraw = 0;
    bool above = false;  // port 1998: made beside the counts
    const auto raster = [&](bool counts) {
    std::mt19937 r(seed);
    if (!counts && p->valid && p->stencilEnabled && !(took & 1u << Deko3DMarksLoss::kDraw)) { took |= 1u << Deko3DMarksLoss::kDraw; asked = Deko3DMarksLoss::Test(stencilTestOf(p)) >> 8; }
    if (behind) writeDepthTest(&l, true);
    if (!(gpu.sample_mask & 1)) return;  // (it writes nothing)
    const DkDepthStencilState ds = gpu.ds;
    // The game's own state, but for what a mark adds.
    DkDepthStencilState own = p->depthStencil;
    if (behind) { own = DkDepthStencilState{}; own.depthWriteEnable = 0; }
    const bool before = above && ds.stencilTestEnable;  // (the draw in front: its pixels, and neither colours nor a depth)
    if (before && (ds.depthWriteEnable || gpu.colour_masks)) Wrong("the draw in front of one over a count is seen");
    if (ds.depthTestEnable != own.depthTestEnable || (ds.depthWriteEnable != own.depthWriteEnable && !before) || ds.depthCompareOp != own.depthCompareOp) Wrong("another depth test than the pipeline's");
    const bool game = own.stencilTestEnable;
    if (game && !counts && (!(ds == own) || gpu.reference != reference() || gpu.write_mask != p->stencilWriteMask || gpu.read_mask != p->stencilReadMask)) Wrong("another stencil test than the pipeline's");
    if (!id && !(ds == own)) Wrong("marked without being asked");
    if (b->hasDepth) {
      DkImage &m = b->depth.pImage[0];
      std::vector<int> *const marks = want.count(b->depthTexture) ? &want[b->depthTexture] : nullptr;
      const bool draws = own.depthTestEnable && own.depthCompareOp == DkCompareOp_Equal && !own.depthWriteEnable && !game && !p->blends && number;
      bool wrote = false;
      const uint32_t base = counts || !triangles ? 0 : 1;  // (a draw of the game's own test looks at the stencil itself)
      for (uint32_t i = 0; i < std::max(triangles, 1u); i++) Pixels(&gpu, &b->depth, [&](int k) {
        const uint32_t z = r() % 4, add = r();
        if (r() % 3 == 0 && !everywhere) return;  // (not of its triangles)
        uint32_t &depth = m.p[0][size_t(k)], &stencil = m.p[1][size_t(k)];
        const uint32_t old = stencil;
        const bool s = !ds.stencilTestEnable || Passes(ds.stencilFrontCompareOp, gpu.reference & gpu.read_mask, old & gpu.read_mask);
        const bool d = s && (!ds.depthTestEnable || Passes(ds.depthCompareOp, z, depth));
        if (ds.stencilTestEnable) stencil = (old & ~uint32_t(gpu.write_mask)) | (Did(!s ? ds.stencilFrontFailOp : d ? ds.stencilFrontPassOp : ds.stencilFrontDepthFailOp, old, gpu.reference) & gpu.write_mask);
        gpu.samples += d;
        if (d && ds.depthWriteEnable && ds.depthTestEnable) depth = z;
        if (d && gpu.colour_masks) seen = seen * 31 + add + uint32_t(k);
        if (counts && stencil > 127 && touched.count(b->depthTexture)) touched[b->depthTexture][size_t(k)] = 1;
        if (marks && d && ((own.depthTestEnable && own.depthWriteEnable && !game) || draws)) (*marks)[size_t(k)] = int(number), touched[b->depthTexture][size_t(k)] = above && stencil > 127;
        if (base && game && d) (void)0; else if (game && d && !counts) seen = seen * 31 + old;
        wrote = true;
      });
      if (wrote && (ds.stencilTestEnable || (ds.depthTestEnable && ds.depthWriteEnable))) Wrote(&m);
      if (b->depthCompressed && p->writesDepthStencil) { l.depthDirty = true; b->depthTexture->depthUnresolved = true; }  // noteDepthWrite
    }
    if (behind) writeDepthTest(&l, false);
    };
    if (next == Deko3DCommandList::kNextCounts && l.drawCounting([&] { raster(true); }, 3, 0)) {
      if (open) Wrong("counted beside the marks while a query is open");
      counted++; took |= 1u << Deko3DMarksLoss::kDrawnOver;
      if (!(gpu.ds == p->depthStencil) || gpu.reference != p->stencilReference || gpu.write_mask != p->stencilWriteMask || gpu.read_mask != p->stencilReadMask || gpu.colour_masks != p->colorWrite.masks) Wrong("the pipeline's state is not back");
      if (l.framebuffer->hasDepth && l.framebuffer->depthCompressed) { l.depthDirty = true; l.framebuffer->depthTexture->depthUnresolved = true; }
    } else if (l.markOver && (l.nextDraw = Deko3DCommandList::kNextOver, above = true, l.drawOver([&] { raster(false); }, 3, 0, next))) {  // (as drawOther does)
      if (open) Wrong("made beside a count twice while a query is open");
      over++;
      if (!(gpu.ds == p->depthStencil) || gpu.colour_masks != p->colorWrite.masks) Wrong("the pipeline's state is not back");
      if (!l.markOver || l.nextDraw != Deko3DCommandList::kNextOver) Wrong("the draw after this one is not made beside the counts");
    } else { above = false; raster(false); if (l.markOver) l.nextDraw = Deko3DCommandList::kNextOver; else if (l.nextDraw) Wrong("the next draw is another one than it should be"); }
    for (uint32_t i = 0; i < b->colorCount; i++) { const uint32_t add = uint32_t(seen); for (auto &x : b->colors[i].pImage->p[0]) x = x * 3 + add; Wrote(b->colors[i].pImage); }
    l.workSinceFragmentWait = true;
    l.sampled = nullptr;
    return seen;
  }
  // A query of the game (Deko3DReportCounter of the samples that pass, at its begin and at its end).
  bool open = false; uint64_t query_at = 0, out_at = 0, out_in_query = 0;
  uint64_t Query() {
    l.flushBarriers();
    open = !open; if (open) { query_at = gpu.samples; out_at = gpu.taken_out; return 0; }
    out_in_query += gpu.taken_out - out_at; return gpu.samples - query_at;
  }
  int set_reference = -1;  // by the call, since the pipeline
  uint8_t reference() const { return set_reference >= 0 ? uint8_t(set_reference) : l.graphicsPipeline->stencilReference; }
  void Pipe(int k) { if (&pipe[k] != l.graphicsPipeline && pipe[k].valid && pipe[k].stencilEnabled) set_reference = -1; l.setPipeline(&pipe[k]); }
  // The renderer's: the draw after this one is of thing 'n' (0: of none that moves).
  void Mark(uint32_t n) { number = n > 127 && id && of >= 0 && t[of].counts.state ? 0 : n; if (id) Deko3DDepthMark(&l, n); }
  bool shares = false;
  void Begin(int i, bool shared) {
    want.clear(); touched.clear(); number = 0; took = 0; asked = 0;
    if (!id) return;
    held = false;  // (a clear of all of its stencil, and nothing that has seen it)
    if (t[i].sunk && !t[i].stencilViewed && t[i].type == DkImageType_2D)
      for (uint32_t k = 0; k < t[i].sunkHeld; k++) { const auto &c = t[i].sunk->held.clears[k]; held |= (c.planes & Deko3DSunkClears::kStencil) && c.rect.left <= 0 && c.rect.top <= 0 && c.rect.right >= t[i].image.w && c.rect.bottom >= t[i].image.h; }
    if (t[i].counts.state == Deko3DMarkCounts::kCounts) held = false;
    Deko3DDepthMarksBegin(&l, &t[i], shared);
    want[&t[i]].assign(t[i].image.p[1].size(), -1); of = i; touched[&t[i]].assign(t[i].image.p[1].size(), 0);
    shares = t[i].counts.state != Deko3DMarkCounts::kNone && t[i].markedIn;
    if (shares && (!shared || !held)) Wrong("shared without being asked");
  }
  int of = -1; bool held = false; uint64_t kept = 0, lost = 0, marked = 0;
  uint32_t took = 0, whys[16] = {}; uint64_t asked = 0;  // what may have sent the clear since Begin; the stencil test of the first draw that asked
  // The scene's end: its depth is read by the next pass, and the marks with it.
  void End(bool reader) {
    if (!id || of < 0) return;
    const uint64_t before = g_deko3dMarks[3]; const uint32_t pushed = g_pushed;
    Move(of, L::SHADER_READ);
    Deko3DDepthMarksEnd(&l, reader ? 0x1000 : 0, 256, 77, 3);
    if (l.depthMark) Wrong("marks after their end");
    if (g_pushed != pushed + uint32_t(reader)) Wrong("the count was not written, or not asked for");
    if (reader) {
      const uint64_t news = g_deko3dMarks[3] - before;
      const bool all = news == 1;
      if (!all && news != uint64_t(1) << 32) Wrong("neither kept nor lost");
      if (g_word[0] != (all ? 77u : 0u)) Wrong("the count does not say so");
      kept += all; lost += !all;
      if (!all) {
        const uint64_t w = g_deko3dMarksWhy[3]; const auto why = Deko3DMarksLoss::Why(w & 0xFF); whys[why]++;
        char text[256] = ""; Deko3DMarksLoss::Tell(w, 12, 8, text, sizeof(text)); if (!text[0] || strlen(text) > 250) Wrong("the reason has no words");
        const bool begun = why == Deko3DMarksLoss::kNoClear || why == Deko3DMarksLoss::kNotWhole || why == Deko3DMarksLoss::kImage || why == Deko3DMarksLoss::kCounts;
        if (begun == held) Wrong(held ? "said never to have begun" : "said to have been lost on the way");
        if (held && !(took & 1u << why)) Wrong("lost for another reason than is said");
        if (why == Deko3DMarksLoss::kDraw && (w >> 8) != asked) Wrong("another stencil test than the draw's");
        if (why == Deko3DMarksLoss::kNotWhole && !(w >> 8 & 15)) Wrong("no clear of a part");
      }
      l.flushBarriers();
      if (all) {
        if (!held) Wrong("marks in a stencil that no clear is held of");
        const auto game = t[of].image.p[1];
        Sample(of, true); g_where = "the marks";
        for (size_t k = 0; k < game.size(); k++) if (const int n = want[&t[of]][k]; n >= 0) { marked += n > 0; if (game[k] != uint32_t(n) && !(touched[&t[of]][k] && (game[k] == 0 || game[k] > 127)) && !(n == 0 && game[k] > 127)) {  // (from 128 on: a count of the game's, which is no number)
           Wrong("a pixel has another draw's number"); break; } }
      }
    }
    want.clear(); of = -1;
  }
'''

PIPES = r'''    // test, write, compare, stencil, blends
    struct Of { bool test, write; DkCompareOp op; bool stencil, blends; };
    const Of of_[10] = {{true, true, DkCompareOp_Lequal, false, false}, {true, false, DkCompareOp_Always, true, false}, {}, {true, false, DkCompareOp_Equal, false, false}, {false, false, DkCompareOp_Always, false, false},
      {true, false, DkCompareOp_Lequal, false, true}, {true, true, DkCompareOp_Less, true, false}, {true, false, DkCompareOp_Equal, false, true}, {true, true, DkCompareOp_Lequal, false, true}, {true, true, DkCompareOp_Always, false, false}};
    std::map<uint64_t, uint32_t> numbers; uint32_t next = 100; std::mt19937 random(g_seed);
    const auto number_of = [&](uint64_t key) { uint32_t &n = numbers[key]; if (!n) n = next++; return n; };
    for (int i = 0; i < 10; i++) {
      Deko3DGraphicsPipeline &p = pipe[i]; const Of &o = of_[i];
      p.valid = i != 2; p.stencilEnabled = o.stencil; p.blends = o.blends; p.writesDepthStencil = o.write || o.stencil;
      p.depthStencil.depthTestEnable = o.test; p.depthStencil.depthWriteEnable = o.write; p.depthStencil.depthCompareOp = o.op ? o.op : DkCompareOp_Less; p.depthStencil.stencilTestEnable = o.stencil;
      if (o.stencil) { p.stencilReference = uint8_t(i); p.stencilWriteMask = i == 6 ? 0x0F : 0xFF; p.depthStencil.stencilFrontCompareOp = p.depthStencil.stencilBackCompareOp = i == 6 ? DkCompareOp_Always : DkCompareOp_NotEqual; p.depthStencil.stencilFrontDepthFailOp = p.depthStencil.stencilBackDepthFailOp = DkStencilOp_Incr; }
      p.markKind = Deko3DDepthMarks::KindOf(o.test, o.write, o.op == DkCompareOp_Equal, o.stencil, o.blends);
      p.setGroups = 0x3F | (o.stencil ? 0x40u : 0u);
      const uint64_t state = uint64_t(o.test) | uint64_t(o.write) << 1 | uint64_t(o.stencil) << 2 | uint64_t(p.depthStencil.depthCompareOp) << 3 | uint64_t(o.stencil ? i : 0) << 8;
      p.groupNumber[5] = number_of(state); p.groupNumber[6] = o.stencil ? number_of(1000 + uint64_t(i)) : 0; p.stateNumber = number_of(1 << 20 | state << 1 | uint64_t(o.blends));
      p.markedNumber = p.markKind ? number_of(1 << 30 | state) : 0; p.setGroups |= 8; p.groupNumber[3] = 90;
    }
    // Port 1978's: up, down, ask and wipe (a volume's front and back faces, the quad that darkens), the same where the depth test fails, a question that
    // leaves the counts, a wipe with a depth test that keeps some; then any test at all; and the two that take the marks out.
    struct Test { uint32_t compare, fail, pass, depth_fail, reference; bool test; };
    const Test tests[8] = {{8, 1, 4, 1, 1, true}, {8, 1, 5, 1, 1, true}, {4, 2, 2, 2, 1, false}, {8, 1, 1, 7, 0, true}, {8, 1, 1, 5, 0, true}, {6, 1, 1, 1, 0, false}, {2, 1, 2, 2, 0, true}, {4, 2, 2, 1, 1, true}};
    for (int i = 10; i < 26; i++) {
      Deko3DGraphicsPipeline &p = pipe[i]; Test o; bool colours = true;
      if (i < 18) o = tests[i - 10], colours = random() % 2;
      else { const auto op = [&] { return random() % 3 ? 1 + random() % 2 : 1 + random() % 8; }; o = {1 + random() % 8, op(), op(), op(), random() % 5 ? random() % 3 : random() % 256, random() % 3 != 0}; colours = random() % 2; }
      p.valid = p.stencilEnabled = p.writesDepthStencil = true; p.colorWrite.masks = colours ? 0xF : 0;
      DkDepthStencilState &s = p.depthStencil; s.depthTestEnable = o.test; s.depthWriteEnable = i >= 18 && o.test && random() % 8 == 0; s.depthCompareOp = DkCompareOp_Lequal; s.stencilTestEnable = 1;
      s.stencilFrontCompareOp = s.stencilBackCompareOp = DkCompareOp(o.compare); s.stencilFrontFailOp = s.stencilBackFailOp = DkStencilOp(o.fail);
      s.stencilFrontPassOp = s.stencilBackPassOp = DkStencilOp(o.pass); s.stencilFrontDepthFailOp = s.stencilBackDepthFailOp = DkStencilOp(o.depth_fail);
      p.stencilReference = uint8_t(o.reference); p.stencilReadMask = i >= 18 && random() % 6 == 0 ? 0x7F : 0xFF; p.stencilWriteMask = i >= 18 && random() % 6 == 0 ? 0x0F : 0xFF;
      p.setGroups = 0x7F; p.groupNumber[3] = colours ? 90 : 91; p.groupNumber[5] = 300 + uint32_t(i); p.groupNumber[6] = 400 + uint32_t(i); p.stateNumber = 500 + uint32_t(i);
    }
    {  // the renderer's own text (render/fsr3_objects.cpp, MarksOutReadyLocked)
      plume::RenderGraphicsPipelineDesc desc; int at = 26; const Deko3DGraphicsPipeline *low = nullptr, *high = nullptr;
      const auto make = [&](const plume::RenderGraphicsPipelineDesc &d) {
        const int i = at++; Deko3DGraphicsPipeline &p = pipe[i]; DkDepthStencilState &s = p.depthStencil;
        p.valid = p.stencilEnabled = p.writesDepthStencil = true; p.colorWrite.masks = 0;
        s.depthTestEnable = d.depthEnabled; s.depthWriteEnable = d.depthWriteEnabled; s.depthCompareOp = DkCompareOp(int(d.depthFunction)); s.stencilTestEnable = d.stencilEnabled;
        s.stencilFrontCompareOp = DkCompareOp(int(d.stencilFrontFace.compareFunction)); s.stencilBackCompareOp = DkCompareOp(int(d.stencilBackFace.compareFunction));
        s.stencilFrontFailOp = DkStencilOp(int(d.stencilFrontFace.failOp)); s.stencilBackFailOp = DkStencilOp(int(d.stencilBackFace.failOp));
        s.stencilFrontPassOp = DkStencilOp(int(d.stencilFrontFace.passOp)); s.stencilBackPassOp = DkStencilOp(int(d.stencilBackFace.passOp));
        s.stencilFrontDepthFailOp = DkStencilOp(int(d.stencilFrontFace.depthFailOp)); s.stencilBackDepthFailOp = DkStencilOp(int(d.stencilBackFace.depthFailOp));
        if (stencilTestOf(&p).twoSided) Wrong("a triangle that takes the marks out does other things from behind");
        p.stencilReadMask = uint8_t(d.stencilReadMask); p.stencilWriteMask = uint8_t(d.stencilWriteMask); p.stencilReference = uint8_t(d.stencilReference);
        p.setGroups = 0x7F; p.groupNumber[3] = 91; p.groupNumber[5] = 300 + uint32_t(i); p.groupNumber[6] = 400 + uint32_t(i); p.stateNumber = 500 + uint32_t(i);
        return &p;
      };
@MARKSOUT@      Deko3DTakesMarksOut(low, high);
    }
'''

MAIN = r'''
static bool rng_at(uint32_t seed) { return std::mt19937(seed)() % 2; }
int main() {
  uint64_t kept = 0, lost = 0, marked = 0, frames = 0, quiet = 0, quiet_kept = 0, whys[16] = {};
  uint64_t over = 0, over_scenes = 0, over_kept = 0;
  uint64_t shadows = 0, shadows_kept = 0, counted = 0, taken_out = 0, shared_scenes = 0, out_in_query = 0;
  for (uint32_t seed = 1; seed <= 7000 && !bad; ++seed) {
    std::mt19937 rng(seed); g_seed = seed;
    auto a = std::make_unique<World>(), b = std::make_unique<World>();
    a->Build(0); b->Build(1); a->said = b->said = seed % 5 != 0;
    World *w[2] = {a.get(), b.get()};
    // (a game that never asks for its stencil keeps the marks in every scene: 'plain')
    const bool plain = seed % 3 == 0, shade = seed % 9 == 1, views = !plain && seed % 4 == 0, lazy = seed % 7 != 0, precise = seed % 11 != 0, tracked = seed % 13 != 0, late = seed % 17 == 0;
    const int over_mode = seed % 8 == 3 ? 0 : 1 + int(seed / 2 % 2);
    const auto each = [&](auto f) {
      uint64_t r[2];
      for (int k = 0; k < 2; k++) {
        Deko3DOptions o; o.depthResolveLazy = lazy; o.preciseDepthResolve = precise; o.lazyDepthResolve = late;
        o.marksFromFirst = seed % 5 != 1;  // (port 1995)
        o.marksOver = uint8_t(over_mode);  // (port 1998)
        o.trackedImageInvalidate = o.trackedReadWait = o.trackedTargetWait = tracked;
        g_options = o; g_epoch = &g_epochs[k]; g_world = k; r[k] = f(*w[k]);
      }
      if (r[0] != r[1]) { std::printf("seed %u, step %d: a draw or a read saw something else\n", seed, g_step); bad = 1; }
    };
    each([&](World &x) { x.Pipe(4); x.Bind(5, false); return uint64_t(0); });
    const int scene = seed % 8 ? 4 : 7, other = 3;  // targets of one sample: colour and depth 5; and depth 2, which has more (no marks there)
    for (int frame = 0; frame < 4 && !bad; frame++) {
      const int fb = rng() % 8 ? scene : other; const int depth = a->Index(a->f[fb].depthTexture);
      const float to = float(rng() % 2) * 1e-45f * 3; const uint32_t s = rng() % 3;
      const uint32_t what = rng() % 16;  // (at times only a part is cleared, or the depth alone, or nothing)
      each([&](World &x) {
        x.Bind(fb, false);
        const RenderRect part(1, 1, 5, 4), whole(0, 0, 12, 8);
        if (what == 0) x.l.clearDepthStencil(true, true, to, s, &part, 1); else if (what == 1) x.l.clearDepthStencil(true, false, to, s, nullptr, 0);
        else if (what != 2) x.l.clearDepthStencil(true, true, to, s, what & 1 ? &whole : nullptr, what & 1);
        return uint64_t(0);
      });
      if (rng() % 6 == 0) { const uint32_t d = rng(); each([&](World &x) { x.Pipe(0); return x.Draw(d, -1); }); }  // a draw before the first of the scene's
      const bool sharing = rng() % 3 != 0;
      each([&](World &x) { x.Begin(depth, sharing); return uint64_t(0); });
      const bool shares = b->shares; shared_scenes += shares; uint32_t drawn = 0, betweens = 0; bool cleared = false, corner = false, given_up = false;
      frames++;
      bool on = true, reads = false;
      for (int step = 0; step < 26 && !bad; ++step) {
        g_step = frame * 100 + step;
        if (!plain && rng() % (b->open ? 2 : 24) == 0) each([&](World &x) { return x.Query(); });
        const bool query = b->open;  // (such a draw is not said to count: the renderer looks whether one is open)
        switch (int kind = int(rng() % (plain ? 12 : shade ? 15 : 24)); shade && kind > 11 ? 19 : kind) {
        case 0: case 1: { static const int kPlain[7] = {0, 2, 3, 4, 5, 7, 8}; const int p = kPlain[rng() % 7]; each([&](World &x) { x.Pipe(p); return uint64_t(0); }); break; }
        case 2: case 3: case 4: case 5: case 6: {  // the renderer's draw: its number, then its pipeline, then a texture's barrier, then it
          const uint32_t d = rng(), n = on && rng() % 3 ? 1 + rng() % (rng() % 2 ? 2 : 255) : 0; static const int kDraw[8] = {0, 0, 3, 9, 8, 5, 7, 4}; const int p = rng() % 3 && b->l.graphicsPipeline != &b->pipe[2] && !b->l.graphicsPipeline->stencilEnabled ? int(b->l.graphicsPipeline - b->pipe) : kDraw[rng() % 8], also = rng() % 4 ? -1 : rng() % 2 ? 0 : 2;
          const bool behind = p == 8 && rng() % 2, say = n || rng() % 2 || b->number;
          if (!on || (also >= 0 && a->f[scene].hasDepth && also == depth)) break;
          each([&](World &x) { if (say) x.Mark(n); else x.number = 0; if (x.l.graphicsPipeline != &x.pipe[p]) x.Pipe(p); if (also >= 0) x.Move(also, L::SHADER_READ); return x.Draw(d, also, behind); });
          break;
        }
        case 7: {  // the depth is read in the scene's middle (soft particles), and drawn into again
          const bool again = rng() % 2;
          each([&](World &x) { x.Move(depth, L::SHADER_READ); x.l.flushBarriers(); x.Sample(depth, false); uint64_t h = 0; for (uint32_t v : x.t[depth].image.p[0]) h = h * 31 + v;
            if (again || !on) x.Move(depth, on ? L::DEPTH_WRITE : L::SHADER_READ); else if (on) { x.Bind(fb, false); x.number = 0; } return h; });
          if (!again && on) corner = false;
          break;
        }
        case 8: each([&](World &x) { x.Bind(6, false); return uint64_t(0); }); on = false; break;  // a pass elsewhere
        case 9: case 10: { const bool small = scene == 4 && fb == scene && !shade && !plain && rng() % 5 == 0; each([&](World &x) { x.Bind(small ? 9 : fb, false); x.number = 0; return uint64_t(0); }); on = true; corner = small; break; }  // (at times with a colour target that is less than the depth)
        case 11: {  // another clear of the depth, and of its stencil
          if (!on) break;
          const bool stencil = rng() % 2; const uint32_t v = rng() % 3; cleared |= stencil;
          each([&](World &x) { x.took |= 1u << Deko3DMarksLoss::kOtherClear; x.l.clearDepthStencil(true, stencil, to, v, nullptr, 0); return uint64_t(0); });
          break;
        }
        case 12: { const uint32_t v = rng() % 256; each([&](World &x) { x.l.setStencilReference(v); x.set_reference = int(v); return uint64_t(0); }); break; }
        case 13: {  // the game's own stencil
          if (!on || rng() % 2) break;
          const uint32_t d = rng(); const int p = rng() % 2 ? 1 : 6; reads = true;
          each([&](World &x) { x.Mark(rng() % 1 + 5); x.Pipe(p); return x.Draw(d, -1); });
          break;
        }
        case 14: if (views && a->layout[depth] == L::SHADER_READ) { reads = true; each([&](World &x) { x.took |= 1u << Deko3DMarksLoss::kBarrier | 1u << Deko3DMarksLoss::kCopy | 1u << Deko3DMarksLoss::kDraw; x.StencilView(depth); x.l.flushBarriers(); x.Sample(depth, true); uint64_t h = 0; for (uint32_t v : x.t[depth].image.p[1]) h = h * 31 + v; return h; }); } break;
        case 15: if (rng() % 4 == 0) { reads = true; each([&](World &x) { x.took |= 1u << Deko3DMarksLoss::kBarrier | 1u << Deko3DMarksLoss::kCopy; x.CopyFrom(depth); uint64_t h = 0; for (auto &p : x.t[depth].image.p) for (uint32_t v : p) h = h * 31 + v; x.Bind(fb, false); x.number = 0; return h; }); on = true; corner = false; } break;
        case 17: case 18: {  // the game counts, or asks, in any order
          if (!on || rng() % 3) break;
          const uint32_t d = rng(), n = 1 + rng() % (rng() % 12 ? 5 : 90); const int p = 10 + int(rng() % 16); const bool say = rng() % 8 != 0, everywhere = rng() % 3 == 0; reads = true;
          each([&](World &x) { x.Pipe(p); return x.Draw(d, -1, false, n, everywhere, say); });
          break;
        }
        case 19: case 20: case 21: {  // a stencil shadow: the volume's faces up and down, then the quad
          if (!on) break;
          const uint32_t d = rng(), e = rng(), n = 1 + rng() % 9; const bool fails = rng() % 3 == 0, half = !shade && rng() % 3 == 0, unseen = !shade && rng() % 6 == 0;  // (half: the quad does not come; unseen: it writes no sample)
          // Port 1998: things drawn before the quad.
          const uint32_t between = rng() % 3 ? 0 : 1 + rng() % 3, bn = rng() % 2 ? 1 + rng() % 120 : 0; const int bp = std::array{0, 8, 9, 0}[rng() % 4];
          const bool again = between && rng() % 2;  // (and the faces that count down once more, with nothing said of them: they need the game's own values)
          betweens += between; given_up |= between && (!over_mode || (bn && over_mode < 2));
          each([&](World &x) { x.Pipe(fails ? 13 : 10); uint64_t h = x.Draw(d, -1, false, n); x.Pipe(fails ? 14 : 11); h = h * 31 + x.Draw(e, -1, false, n); for (uint32_t i = 0; i < between; i++) { x.Mark(bn); if (!i || rng_at(e + i)) x.Pipe(bp); h = h * 31 + x.Draw(d + 77 * i + 1, -1); } if (between) x.Mark(0); if (half && again) { x.Pipe(fails ? 14 : 11); h = h * 31 + x.Draw(e + 5, -1, false, n, false, false); } if (half) return h; x.Pipe(12); if (unseen) x.gpu.sample_mask = x.l.sampleMaskSet = 0xFFFE; h = h * 31 + x.Draw(d ^ e, -1, false, 1, true); x.gpu.sample_mask = x.l.sampleMaskSet = 0xFFFF; return h; });
          drawn++; reads |= half || corner || unseen || query;
          break;
        }
        default: if (on && rng() % 4 == 0) { const uint32_t v = rng() % 3; const bool gone = rng() % 2; reads = true;  // (gone: with a pipeline that is none bound meanwhile)
          each([&](World &x) { x.took |= 1u << Deko3DMarksLoss::kOtherClear | 1u << Deko3DMarksLoss::kClearNow; const RenderRect part(0, 0, 3, 3); if (gone) x.Pipe(0), x.Pipe(2); x.l.clearDepthStencil(false, true, 0, v, &part, 1); if (!gone) return uint64_t(0); x.Pipe(0); return x.Draw(v, -1); }); }
        }
      }
      const bool reader = rng() % 5 != 0; const uint64_t before = b->kept; const bool held = b->held;
      g_step = frame * 100 + 90;
      if (rng() % 4 == 0) each([&](World &x) { x.Pipe(0); x.Pipe(2); return uint64_t(0); });
      each([&](World &x) { x.Move(depth, L::SHADER_READ); x.End(reader); return uint64_t(0); });
      if (reader && held && !reads && !drawn) { quiet++; quiet_kept += b->kept - before; }
      given_up |= betweens > Deko3DMarkCounts::kMostOvers;
      if (reader && shares && !reads && drawn && !cleared && !given_up) { shadows++; shadows_kept += b->kept - before; if (betweens) over_scenes++, over_kept += b->kept - before; }
      if (rng() % 2) each([&](World &x) { x.Pipe(0); x.Bind(fb, false); return x.Draw(99, -1); });  // (not marked any more)
      if (!plain && rng() % 2) each([&](World &x) { x.Bind(fb, false); x.Pipe(1); return x.Draw(98, -1); });
    }
    if (b->open) each([&](World &x) { return x.Query(); });
    out_in_query += b->out_in_query;
    each([&](World &x) { uint64_t h = 0; for (int i : {2, 5}) { x.CopyFrom(i); for (auto &p : x.t[i].image.p) for (uint32_t v : p) h = h * 31 + v; } return h; });
    over += b->over; if (a->over) Wrong("a list without marks draws over counts");
    counted += b->counted; taken_out += b->gpu.taken_out; if (a->counted || a->gpu.taken_out) Wrong("a list without marks counts");
    kept += b->kept; lost += b->lost; marked += b->marked; for (int i = 0; i < 16; i++) whys[i] += b->whys[i];
    if (bad) std::printf("seed %u\n", seed);
  }
  std::printf("%llu scenes: the marks kept in %llu, lost or never begun in %llu; %llu pixels of things that move; of %llu scenes that nothing asked the stencil of %llu kept them\n", (unsigned long long)frames,
              (unsigned long long)kept, (unsigned long long)lost, (unsigned long long)marked, (unsigned long long)quiet, (unsigned long long)quiet_kept);
  std::printf("lost for: no clear held %llu, one of a part %llu, the image %llu, a draw %llu, a move %llu, a copy %llu, another clear %llu, one at once %llu\n", (unsigned long long)whys[1], (unsigned long long)whys[2],
              (unsigned long long)whys[3], (unsigned long long)whys[4], (unsigned long long)whys[5], (unsigned long long)whys[6], (unsigned long long)whys[7], (unsigned long long)whys[8]);
  std::printf("shared %llu, drawn over a count %llu, counts of a pass before %llu; %llu draws counted beside marks, %llu triangles took marks out; of %llu scenes with a shadow and nothing else %llu kept them\n", (unsigned long long)shared_scenes,
              (unsigned long long)whys[10], (unsigned long long)whys[9], (unsigned long long)counted, (unsigned long long)taken_out, (unsigned long long)shadows, (unsigned long long)shadows_kept);
  std::printf("%llu of those triangles while a query of the game was open\n", (unsigned long long)out_in_query);
  std::printf("%llu draws made beside the counts under them; of %llu scenes with a thing between a shadow's faces and its quad %llu kept their marks\n", (unsigned long long)over, (unsigned long long)over_scenes, (unsigned long long)over_kept);
  if (over < 800 || over_scenes < 60 || over_kept != over_scenes) { std::printf("what is drawn over the counts does not stand beside them, or too little\n"); bad = 1; }
  if (out_in_query < 50 || !whys[9] || !whys[10] || shadows_kept != shadows || shadows < 100 || counted < 5000 || taken_out < 500) { std::printf("the counts do not stand beside the marks, or too few\n"); bad = 1; }
  if (whys[0] || !whys[1] || !whys[2] || !whys[3] || !whys[4] || !(whys[5] + whys[6])) { std::printf("a reason never came, or none was said\n"); bad = 1; }
  if (quiet_kept != quiet || kept < 4500 || lost < 2000 || marked < 50000) { std::printf("not kept as they should be, or too few\n"); bad = 1; }
  return bad != 0;
}
'''


def source(src):
    text, header, sunk = src['text'], src['header'], src['sunk']
    a = text.index('        if (sunkStencil & p->stencilEnabled)')
    hook = text[a:text.index(';\n', a) + 2]
    kinds = re.search(r'\n        clearKinds = (.*?);\n', text, re.S).group(1)
    stub = stand_in().replace('@KINDS@', between(header, '    enum Deko3DClearKind ', '    struct Deko3DTexture : RenderTexture {')).replace('@WHICH@', kinds)
    stub = stub.replace('@SETPIPELINE@', hook).replace('@HEADER@', sunk_test.header_code(header))
    marks = between(text, MARKS_START, MARKS_END)
    code = sunk_test.plume_code(text) + function(text, 'void Deko3DCommandList::setStencilReference(') + function(text, 'static void writeDepthTest(')
    world = sunk_test.MAIN[:sunk_test.MAIN.index('int main() {')]
    a, b = world.index('  // A draw with the pipeline bound: reads'), world.index("  // Port 1545: a draw that writes every pixel")
    world = world[:a] + DRAW + world[b:]
    world = swap(world, 'Deko3DGraphicsPipeline pipe[3];', 'Deko3DGraphicsPipeline pipe[28]; ')
    world = swap(world, 'pipe[1].stencilEnabled = true; pipe[2].valid = false;\n', '\n' + PIPES.replace('@MARKSOUT@', between(src['objects'], '  // (no sample passes: they fail the depth test', '  if (!low || !high) {').replace(
        's.device->createGraphicsPipeline(desc)', 'make(desc)')))
    world = swap(world, 'struct World {\n', 'static uint32_t g_seed = 0;\nstruct World {\n')
    code += between(text, '    // Port 1978 (renut_taa_marks_shadows; Deko3DMarkCounts): the bound', '    [[gnu::noinline]] static void drawOther(')
    return stub + 'static Deko3DDepthMarks g_depthMarks; std::atomic<uint64_t> g_deko3dMarks[8] = {}, g_deko3dMarksWhy[8] = {};\n' + code.replace('clearKinds', 'clearKindsNow()') + \
        marks.replace('static Deko3DDepthMarks g_depthMarks;', '').replace('std::atomic<uint64_t> g_deko3dMarks[8] = {};', '').replace('std::atomic<uint64_t> g_deko3dMarksWhy[8] = {};', '') + world + MAIN


def build_and_run(src):
    with tempfile.TemporaryDirectory() as tmp:
        for name, key in (('plume_deko3d_sunk_clear.h', 'sunk'), ('plume_deko3d_depth_marks.h', 'marks')):
            open(os.path.join(tmp, name), 'w', encoding='utf-8').write(src[key])
        cpp, exe = os.path.join(tmp, 't.cpp'), os.path.join(tmp, 't.exe')
        open(cpp, 'w', encoding='utf-8').write(source(src))
        env = dict(os.environ, PATH=os.path.dirname(CLANG) + os.pathsep + os.environ['PATH'])
        r = subprocess.run([CLANG, '-std=c++20', '-O1', '-static', '-I', tmp, '-I', PLUME, cpp, '-o', exe], capture_output=True, text=True, env=env)
        if r.returncode:
            return None, r.stderr[:4000]
        r = subprocess.run([exe], capture_output=True, text=True, env=env, timeout=300)
        return r.returncode == 0, r.stdout.strip()


def main():
    wrong = []

    def check(name, ok, seen=''):
        print('%-120s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
        if not ok:
            wrong.append(name)

    src = {'text': sunk_test.text, 'header': sunk_test.header, 'sunk': sunk_test.sunk, 'marks': read('app', 'thirdparty', 'plume', 'plume_deko3d_depth_marks.h'),
           'objects': read('app', 'src', 'renut_engine', 'gpu', 'render', 'fsr3_objects.cpp')}
    ok, out = build_and_run(src)
    print(out)
    check('the game sees nothing of the marks, and they are right wherever they are said to be there', ok)
    # The text the program has a stand-in for.
    text = src['text']
    pipeline = function(text, 'void Deko3DCommandList::setPipeline(')
    at = [pipeline.index(s) for s in ('if (depthMark) [[unlikely]]\n            return setPipelineMarked(p);', 'graphicsPipeline = p;', 'if (sunkStencil & p->stencilEnabled)', 'if (!p->valid)',
                                      'const bool state = p->stateNumber != boundState;', 'boundState = p->stateNumber;', 'differ = words::Differ(boundGroups, p->groupNumber) & p->setGroups;')]
    check('a pipeline is bound as the stand-in does it', at == sorted(at))
    gives = function(text, 'void Deko3DGiveStateNumbers(')
    check("the marked state's number is no line's", re.search(r'markKind != Deko3DDepthMarks::kNone\) \{.*?marked = s\.beyond\+\+;\s*p\.markedNumber = marked;', gives, re.S))
    begin = function(text, 'void Deko3DCommandList::begin()')
    check('a list begins without a mark, and with nothing known to be bound', 'depthMark = 0;' in begin and 'std::fill(std::begin(boundGroups), std::end(boundGroups), 0);' in begin)
    cleared = function(text, 'void Deko3DCommandList::clearDepthStencilNow(')
    check('a clear of the stencil at once loses them', re.search(r'if \(clearStencil && framebuffer->depthTexture->markedIn\) \[\[unlikely\]\]\s*loseMarks\(framebuffer->depthTexture, Deko3DMarksLoss::Of\(Deko3DMarksLoss::kClearNow,', cleared))
    view = function(read('app', 'thirdparty', 'plume', 'plume_deko3d.cpp'), 'std::unique_ptr<RenderTextureView> Deko3DTexture::createView(')
    check("a view of the marks is not one of the game's stencil", re.search(r'if \(!marks\)\s*stencilViewed\.store\(true', view))
    surfaces = read('app', 'src', 'renut_engine', 'gpu', 'render', 'surfaces.cpp')
    slot = function(surfaces, 'uint32_t SurfaceStencilSlotLocked(', '')
    at = [slot.index(s) for s in ('ReadsStencil(cmd, surface->texture.get());', 'if (surface->stencil_slot != UINT32_MAX)', 'if (said)', 'Deko3DCreateMarkView(surface->texture.get());', 'createTextureView(')]
    check('the renderer says each time that it reads the stencil, also of a view it has (port 1979)', at == sorted(at))
    draws = read('app', 'src', 'renut_engine', 'gpu', 'render', 'draw.cpp')
    check('and it reads it nowhere else', len(re.findall(r'SurfaceStencilSlotLocked\(', draws)) == 1 and draws.index('SurfaceStencilSlotLocked(surface)') < draws.index('cmd->drawInstanced(3, 1, 0, 0);', draws.index('SurfaceStencilSlotLocked(surface)')))
    play = function(read('app', 'src', 'renut_engine', 'gpu', 'banjo_renut_record.cpp'), 'void PlayBehind(', '')
    at = [play.index(s) for s in ('NextDrawBehind(cmd)', 'Deko3DMarkCounts::kSaid)', 'Deko3DNextDrawCounts(cmd, number)', 'Deko3DDepthMark(cmd, number)', 'if (image)', 'Deko3DDepthMarksBegin(cmd, image, second != nullptr)', 'Deko3DReadsStencil(cmd, second)', 'Deko3DDepthMarksEnd(')]
    check('the recorded commands are told apart', at == sorted(at))
    counts = draws[draws.index('gnu::cold]] u32 Fsr3StencilDrawLocked('):]
    counts = counts[:counts.index('\n}\n')]
    check('no draw is made beside the marks while a query is open', re.search(r'if \([^;]*native::g_occlusion_query_open[^;]*\)\s*return 0;', counts))
    objects = src['objects']
    draw = function(objects, 'void MarkDrawLocked(', '')
    check('each scene starts without a number', re.search(r'why = loss;\s*numbered = false;', src['marks']))
    check('the renderer says the number again for each draw that moves, and none into a depth that is only read', 'if (said | k.sent)' in draw and 'native::g_occlusion_query_open ? plume::Deko3DDepthMarks::kAlone : 0u)' in draw and 'depth->layout != plume::RenderTextureLayout::DEPTH_WRITE ? 0' in draw)
    for name in ('void drawOther(', 'void drawIndexedOther('):
        other = function(text, '[[gnu::noinline%s]] static %s' % (', gnu::cold' if 'Indexed' in name else '', name))
        check('%s) goes beside the counts, and so does the draw after it (port 1998)' % name[5:-1], re.search(
            r'if \(cl->markOver\) \{[^\n]*\n\s*cl->nextDraw = Deko3DCommandList::kNextOver;[^\n]*\n\s*if \(cl->drawOver\(.*?, next\)\)\n\s*return;\n\s*\}\n\s*const bool discard', other, re.S))
    check('a list begins with no such pipeline', 'markOver = false;' in begin)
    # (they are said to change while the game runs: read once at the start they did not, and every timing of them by the bench's cycle was of the same thing)
    stage = read('app', 'src', 'renut_engine', 'gpu', 'backend', 'stage_round.cpp')
    apply = stage[stage.index('void ApplyMarks() {'):stage.index('[[gnu::cold]] void Apply() {')]
    check('TAA takes over what the marks are set to in every frame', 'stage_round::ApplyMarks();\n  const bool check' in read('app', 'src', 'renut_engine', 'gpu', 'render', 'taa.cpp') and
          'static' not in apply and all('REXCVAR_GET(%s)' % key in apply for key in re.findall(r'REXCVAR_DEFINE_\w+\((renut_taa_marks_\w+)', stage)))
    if '--mutants' in sys.argv:  # (and then a word: only those with it in their name)
        only = sys.argv[sys.argv.index('--mutants') + 1:]
        for name, where, old, new in MUTANTS:
            if only and only[0] not in name:
                continue
            broken = dict(src)
            for a, b in zip([old], [new]) if isinstance(old, str) else zip(old, new):
                assert broken[where].count(a) == 1, (name, broken[where].count(a))
                broken[where] = broken[where].replace(a, b)
            ok, out = build_and_run(broken)
            check('broken on purpose: ' + name, ok is False, 'not seen' if ok else out)
    print('depth_marks_test: %s' % ('WRONG: ' + ', '.join(wrong) if wrong else 'all ok'))
    return 1 if wrong else 0


MUTANTS = [
    ('the held clear is sent and nobody told', 'text', '            if (t->markedIn) [[unlikely]]\n                loseMarks(t, 0);  // port 1976\n', ''),
    ('marks begin with no clear held', 'text', 'if (!loss && !(t->hasSunkClears() && t->sunk->held.Whole(Deko3DSunkClears::kStencil, t->desc.width, t->desc.height))) {', 'if (false) {'),
    ('the clear held is of a part', 'sunk', 'clears[i].rect.Holds(all)', 'true'),
    ('the clear held is of the depth alone', 'sunk', '(clears[i].planes & plane) == plane && ', ''),
    ('targets bound keep the number', 'text', 'const uint16_t mark = depth && g_depthMarks.On(depth->markedIn);', 'const uint16_t mark = depth && g_depthMarks.On(depth->markedIn) ? std::max<uint16_t>(depthMark, 1) : 0;'),
    ('other targets are marked too', 'text', 'if (depthMark == mark)\n            return;', 'if (depthMark == mark || !mark)\n            return;'),
    ('an invalid pipeline between forgets nothing', 'text', '            boundState = 0;  // (what is bound is of the pipeline before: the next one looks at each group)\n', ''),
    ('a pipeline with a stencil test of its own is marked', 'marks', 'return stencil || !test ? kNone', 'return !test ? kNone'),
    ('a pipeline without a depth test is marked', 'marks', 'return stencil || !test ? kNone : write', 'return stencil ? kNone : write || !test'),
    ('equal draws are not marked', 'marks', 'kind == kEquals && mark > 1', 'false'),
    ('equal draws of nothing that moves wipe the number', 'marks', 'kind == kEquals && mark > 1', 'kind == kEquals && mark != kOff'),
    ('blended equal draws are marked', 'marks', 'equal && !blends ? kEquals', 'equal ? kEquals'),
    ('the tiles an equal draw compresses are not noted', 'text', 'if (p->markKind == Deko3DDepthMarks::kEquals && framebuffer && framebuffer->depthTexture)', 'if (false)'),
    ('they are noted only when the number changes', 'text', '        if (!cl->depthMark)\n            return;\n        cl->markAlone', '        if (!cl->depthMark || cl->depthMark == number + 1)\n            return;\n        cl->markAlone'),
    ('a thing over a count takes the count', 'marks', 't.readMask = part ? kBase : 0xFF;', 't.readMask = 0xFF; if (part) t.compare = 8;'),
    ('a thing over a count takes one mark for a count', 'marks', 't.compare = part ? 3 : 7;', 't.compare = part ? 3 : 3;'),
    ('the draw in front of it writes its depth', 'text', '        s.depthWriteEnable = t.depthWrite;  // (port 1998; the game\'s counting draws write none)\n', ''),
    ('its colours stay off', 'text', '        if (p->colorWrite.masks)\n            dkCmdBufBindColorWriteState(cmd, &p->colorWrite);\n        draw();\n        censusAfter(this);\n        return true;', '        draw();\n        censusAfter(this);\n        return true;'),
    ('it is made twice while a query is open', 'text', ': markAlone ', ': false '),
    ('a thing over a count is not noted for the next pipeline', 'text', '        markOver = over;\n', '        markOver |= over;\n'),
    ('the number is not said for the same state', 'text', 'if (boundGroups[6] != Deko3DDepthMarks::Values(depthMark)) {', 'if (boundGroups[6] < Deko3DDepthMarks::Values(1)) {'),
    ('the marks stay in the next pipeline', 'text', 'boundGroups[5] = bound;\n        depthMark = mark;', 'depthMark = mark;'),
    ('the reference of the game stays the marks\'', 'text', '            boundGroups[6] = Deko3DDepthMarks::Values(depthMark);\n', ''),
    ('a draw behind the picture leaves them out after it', 'text', 'if (!behind && cl->depthMark) {', 'if (false) {'),
    ('a draw behind the picture says its state is still bound', 'text', '            cl->boundGroups[5] = 0;\n            return cl->bindMark();', '            return cl->bindMark();'),
    ('the reference set by the game stays', 'text', '        if (depthMark) [[unlikely]]\n            bindMark();  // port 1976\n    }', '    }'),
    ('they are kept whatever happened', 'marks', '        if (!On(of))\n            return;\n        kept = false;', '        if (!On(of))\n            return;'),
    ('a read of the stencil sends nothing', 'text', '        cl->sendSunkFor(t, 0);\n        g_marksUse = 0;\n        const RenderTextureBarrier b', '        g_marksUse = 0;\n        const RenderTextureBarrier b'),
    ('a read of the stencil has no barrier', 'text', '        cl->barriers(RenderBarrierStage::GRAPHICS, nullptr, 0, &b, 1);\n', ''),
    ('a quad in a smaller target ends the counting', 'text', ' && framebuffer->reachWidth >= t->desc.width &&\n                            framebuffer->reachHeight >= t->desc.height', ''),
    ('a quad that writes no sample ends the counting', 'text', ' && (sampleMaskSet & 1u) && framebuffer', ' && framebuffer'),
    ('a mark is drawn over a count', 'text', 'const bool over = marks && framebuffer &&', 'const bool over = false && framebuffer &&'),
    ('whoever looks at the stencil gets the counts as they are', 'text', '(depth && !keep && t->counts.state == Deko3DMarkCounts::kCounts)', 'false'),
    ('a query of the game counts the triangles that take the marks out', 'objects', ('desc.depthEnabled = true;', 'face.depthFailOp = plume::RenderStencilOp::ZERO;', 'face.failOp = face.passOp = plume::RenderStencilOp::KEEP;'),
     ('desc.depthEnabled = false;', 'face.passOp = plume::RenderStencilOp::ZERO;', 'face.failOp = face.depthFailOp = plume::RenderStencilOp::KEEP;')),
    ('the marks are not taken out', 'text', 'const bool counts = depth && !keep && t->counts.state == Deko3DMarkCounts::kCounts;', 'const bool counts = false;'),
    ('a clear of a part forgets the marks around it', 'text', '            sendSunkClear(t);\n        t->counts = {};', '            (void)0;\n        t->counts = {};'),
    ('what the stencil had before is not cleared', 'text', 'clearDepthStencilNow((c.planes & Deko3DSunkClears::kDepth) != 0, (c.planes & Deko3DSunkClears::kStencil) != 0, depth,', 'clearDepthStencilNow((c.planes & Deko3DSunkClears::kDepth) != 0, false, depth,'),
    ('a clear to another number is shared', 'text', 'zeros = !(t->sunk->held.clears[i].planes & Deko3DSunkClears::kStencil) || !uint8_t(t->sunk->held.clears[i].value[1]);', '(void)0;'),
    ('the state of a counting draw stays', 'text', '        dkCmdBufBindDepthStencilState(cmd, &p->depthStencil);  // (as boundGroups still says)\n        dkCmdBufSetStencil(cmd, DkFace_FrontAndBack, p->stencilWriteMask', '        dkCmdBufSetStencil(cmd, DkFace_FrontAndBack, p->stencilWriteMask'),
    ('the state of a draw over a count stays', 'text', '        dkCmdBufBindDepthStencilState(cmd, &p->depthStencil);  // (as boundGroups still says)\n        boundGroups[6] = 0;', '        boundGroups[6] = 0;'),
    ('a volume counts down before it says that it does', 'text', 'if ((up || (down && p->colorWrite.masks)) && !Deko3DWithoutSeconds()) {', 'if (false) {'),
    ('a count is asked for as the game asks', 'marks', 'p.then.reference = uint8_t(kBase + r);', 'p.then.reference = uint8_t(r);'),
    ('a reference set on its own is lost', 'text', '        if (reference)\n            setStencilReference(referenceSet);\n', ''),
    ('a quad over a part ends the counting', 'marks', '} else if (p.wipes && everywhere) {', '} else if (p.wipes) {'),
    ('a number too high is given', 'text', 'if (number > Deko3DMarkCounts::kMostMarks && ', 'if (false && '),
    ('no 0 is written over a number', 'marks', '(from == kFromFirst && !numbered)', 'from == kFromFirst'),
    ('no 0 is written where other numbers may be', 'marks', 'mark == 1 && zeros && (', 'mark == 1 && ('),
    ('they go on after their end', 'marks', '        const bool was = kept;\n        kept = false;', '        const bool was = kept;'),
]

if __name__ == '__main__':
    sys.exit(main())
