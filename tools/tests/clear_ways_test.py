#!/usr/bin/env python3
"""Port 1621: a clear's usual way (render/draw.cpp ClearTargets) against the whole one (ClearTargetsWhole).

The program's own functions, taken out of draw.cpp and surfaces.cpp with the real HostSurface, run on the same random targets, draws,
resolves, wipes, tile strips and target changes, once by each way: the commands, what every other function was asked and every field
of every target have to be the same after each step. --mutants: breaks made on purpose have to be seen.

    python tools/tests/clear_ways_test.py [--mutants]
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

from run_bounded import run_bounded

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RENDER = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'render')
CLANG = shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'


def read(name):
    return open(os.path.join(RENDER, name), encoding='utf-8').read().replace('\r\n', '\n')


def function(source, start):
    a = source.index('\n' + start) + 1
    while source.find(';', a) < source.index('{', a):  # (declared before it is written)
        a = source.index('\n' + start, a) + 1
    return source[a:source.index('\n}\n', a) + 3]


def between(source, start, end):
    a = source.index(start)
    return source[a:source.index(end, a)]


def code(draw, surfaces, header, counts):
    parts = [between(header, 'struct DepthImage {', '#if defined(__aarch64__)\nstatic_assert(offsetof(HostSurface'), MOCK,
             '[[gnu::always_inline]] inline bool ClearMeetsKnown(' + between(header, 'const HostSurface *surface, int32_t width, int32_t height) {', 'void ClearMeetsLocked('),
             function(header, '[[gnu::always_inline]] inline uint32_t EdramTilesFilled('),
             function(surfaces, '[[gnu::noinline]] static void FindColorAliasesLocked('),
             'void ColorAliasesLocked(const HostSurface *s, std::vector<HostSurface *> &out) { if (s->depth) out.clear(); else FindColorAliasesLocked(s, out); }\n',
             function(surfaces, 'void ColorEdramWipedLocked('), function(surfaces, '[[gnu::noinline]] void ClearMeetsLocked('),
             function(draw, 'void NoteSiblingClear('), function(draw, 'plume::RenderRect ScaleRect('),
             'enum PassBit : unsigned {' + between(draw, '\n  kPwMade,', '[[gnu::cold, gnu::noinline]] uint64_t PassWordMake();'),
             PASS_WORD, between(counts, 'struct ClearFrom {', 'struct alignas(64) PassLine'), 'static ClearFrom g_clear_from;\n',
             between(draw, 'struct ClearD3DExtent {', '// Port 1061 (clos2-nx, 2026-12-26): draw.h SetClearStripsLocked. Fewer'),
             function(draw, '[[gnu::noinline]] void ClearWipedLocked('),
             between(draw, 'void ClearTargets(const Targets &t, u32 flags, const plume::RenderRect &rect, const float color[4], float depth, u32 stencil);\n// The colours, then',
                     '\n// dmc_devil-nx (e3cbf45e, its GPU batch items #8 / #56')]
    return PRELUDE + '\n'.join(parts) + MAIN


PRELUDE = r'''
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <random>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>
#include "renut_engine/gpu/render/clear_cover_rule.h"
#include "renut_engine/gpu/render/depth_keep_rule.h"
#include "renut_engine/gpu/render/zcull_clear_rule.h"
using u32 = uint32_t; using i32 = int32_t; using u8 = uint8_t;
using namespace renut::gpu;
static std::vector<uint64_t> g_log;  // what one way did
template <class... A> static void Log(A... a) { (g_log.push_back(uint64_t(a)), ...); }
static uint64_t Bits(float f) { uint32_t u; std::memcpy(&u, &f, 4); return u; }
namespace plume {
enum class RenderTextureLayout { UNKNOWN, SHADER_READ, DEPTH_WRITE, COLOR_WRITE };
enum class RenderFormat { UNKNOWN, A, B, D32_FLOAT, D32_FLOAT_S8_UINT };
struct RenderSampleCount { enum { COUNT_0 = 0, COUNT_1 = 1, COUNT_4 = 4, COUNT_8 = 8 }; };
using RenderSampleCounts = uint32_t;
struct RenderComponentMapping {}; struct RenderTextureView {}; struct RenderFramebuffer {}; struct RenderTexture {};
struct RenderColor { float c[4]; RenderColor(float r, float g, float b, float a) : c{r, g, b, a} {} };
struct RenderRect { int32_t left = 0, top = 0, right = 0, bottom = 0; RenderRect() = default; RenderRect(int32_t l, int32_t t, int32_t r, int32_t b) : left(l), top(t), right(r), bottom(b) {} };
struct RenderCommandList {
  void clearColor(uint32_t i, const RenderColor &c, const RenderRect *r, uint32_t n) { Log(1001, i, Bits(c.c[0]), Bits(c.c[1]), Bits(c.c[2]), Bits(c.c[3]), r->left, r->top, r->right, r->bottom, n); }
  void clearDepthStencil(bool z, bool s, float d, uint32_t st, const RenderRect *r, uint32_t n) { Log(1002, z, s, Bits(d), st, r->left, r->top, r->right, r->bottom, n); }
};
}
#define REXCVAR_GET(n) FLAGS_##n
#define RGPU_INFO(...) ((void)0)
struct RenderScale { uint32_t code = 0; bool operator==(const RenderScale &) const = default; int32_t Coord(int32_t v) const { return code ? v * 9 / 10 : v; } };
struct ClearRect { int32_t x1 = 0, y1 = 0, x2 = 0, y2 = 0; };
'''

MOCK = r'''
HostSurface::~HostSurface() {}
struct Targets {
  HostSurface *colors[4] = {}; uint32_t color_count = 0; HostSurface *depth = nullptr; uint32_t width = 0, height = 0; RenderScale scale;
  uint32_t guest_width = 0, guest_height = 0;
};
void SwapTargetBeforeClearLocked(HostSurface *, const plume::RenderRect &) { std::abort(); }  // (its key is off here)
namespace d3d { static uint32_t SurfaceWidth(u32 s) { return s & 0x3FFF; } static uint32_t SurfaceHeight(u32 s) { return s >> 16; } }
// The switches (a run's own; the rare ones that only ClearTargetsWhole knows stay off).
static bool k_repeat, k_overlap, k_order, k_zcull, k_restore, k_splits;
static bool IsDeko3DSw() { return true; }
namespace banjo::renut_gpu {
static bool DrawIntoSwapImageOn() { return false; }  // port 1546: with it on every clear goes the whole way (PassWordMake)
static int g_ab_off_plain = 0;
static bool ResolveTraceOn() { return false; } static bool EdramClearOverlapOn() { return k_overlap; } static bool WipeOverwrittenOn() { return false; }
}
static bool S4CaptureActive() { return false; } static void S4CaptureClearLocked(...) {}
namespace gpu_profile { static bool FrameDiagActive() { return false; } static uint32_t Label(const std::string &) { return 0; } template <class... A> static void Mark(A &&...) {} }
namespace fmt { template <class... A> std::string format(A &&...) { return {}; } }
static bool ClearRepeatOn() { return k_repeat; } static bool ClearRepeatKeepsZcullOn() { return k_zcull; } static bool EsOn() { return k_order; }
static bool SasrtResolveSplitOn() { return false; } static bool AsuraClearBindsClearedOnlyOn() { return false; } static bool SsasrPingPongKeyOn() { return false; }
static bool AsuraViewSync32bppOn() { return false; } static bool EdramCarryOn() { return false; } static bool AsuraShadowDirtyRectOn() { return false; } static bool AsuraClearAliases32bppOn() { return false; }
static bool Mua2ScaledFixed16(const HostSurface *) { return false; }
static bool FLAGS_renut_clear_split_small_depth = true;
static uint64_t PingPongClearToken(const float *) { return 0; } static void NoteEdramCarryClearLocked(HostSurface *) {} static uint64_t TextureFrameLocked() { return 0; }
static int Edram32Kind(const HostSurface *) { return -1; } static uint32_t PackEdram32(int, const float *) { return 0; } static void UnpackEdram32(int, uint32_t, float *) {} static uint32_t PackEdramDepthStencilWord(...) { return 0; }
static void DepthColorAliasesLocked(const HostSurface *, std::vector<HostSurface *> &out) { out.clear(); }
static struct { plume::RenderFramebuffer *framebuffer = nullptr; } g_bound;
struct Stats { plume::RenderCommandList list, *command_list = &list; }; static Stats &State() { static Stats s; return s; }
static uint64_t g_surface_write_seq, g_blur_color_write_last, g_clear_repeats, g_clears_whole, g_zcull_clears_kept, g_generation;
static ZcullKept g_zcull_kept;
uint64_t g_sasrt_table_epoch = 1;
struct TargetRef { uint64_t key; HostSurface *target; };
static std::vector<TargetRef> g_list; static const std::vector<TargetRef> &TargetListLocked() { return g_list; }
static void AddTarget(std::vector<HostSurface *> &l, HostSurface *t) { l.push_back(t); }
static void ColorEdramWipedExactLocked(const HostSurface *, const plume::RenderRect &, std::vector<HostSurface *> &) {}
static void SurfaceD3DSizeLocked(const HostSurface *s, uint32_t &w, uint32_t &h) { w = s->width; h = s->height; }
static uint32_t Id(const HostSurface *s) { return s ? s->guest_va : 0; }
enum MemoKind { kMemoClearMeets }; static uint64_t MemoMark() { return 0; } static bool MemoCheckDue(MemoKind) { return false; } static void MemoCompare(...) {}
enum PassCount { kPassClears, kPassClearsWhole }; static uint64_t g_counts[2]; static void CountPass(PassCount c) { ++g_counts[c]; }
// The depth targets a clear's rows reach: those of the same base, here (their clear is ClearDepthRowAliasesLocked's own).
static std::vector<std::pair<HostSurface *, int32_t>> DepthRowAliasesLocked(const HostSurface *d) {
  std::vector<std::pair<HostSurface *, int32_t>> out;
  for (const auto &[key, s] : g_list) if (s != d && s->depth && s->texture && (key & 0xFFF) == (d->table_key & 0xFFF)) out.emplace_back(s, 16);
  return out;
}
static void ClearDepthRowAliasesLocked(const HostSurface *d, u32 flags, const plume::RenderRect &rect, float depth, u32 stencil) {
  for (const auto &[a, shift] : DepthRowAliasesLocked(d)) { Log(1003, Id(a), flags & 0x30, rect.right, Bits(depth), stencil); ++a->writes; a->write_seq = ++g_surface_write_seq; }
}
static void DepthRestoreBeforeClearLocked(HostSurface *d, u32 flags, bool whole) { if (d->restore_held) { Log(1004, Id(d), flags, whole); d->restore_held = nullptr; if (!whole) { ++d->writes; } } }
static void DepthHandOverBeforeBindLocked(HostSurface *s, const plume::RenderRect *r, u32 flags) { Log(1005, Id(s), r ? r->right : -1, flags); s->handed = 0; s->generation = ++g_generation; }
static void HandOverBeforeColorClearLocked(HostSurface *s, const plume::RenderRect &r, bool fills, bool alias) { Log(1006, Id(s), r.right, fills, alias); if (!alias || fills) { s->handed = 0; s->generation = ++g_generation; } }
static void SasrtWarnStencilOnD32f(const HostSurface *d, bool clear, bool first) { if (first || d->format == plume::RenderFormat::D32_FLOAT) Log(1007, Id(d), clear, first); }
static uint64_t g_binds; static uint64_t g_bind_fails;
static bool BindTargets(const Targets &t, bool depth_writes, u32 mask = 0xFFFFu, bool kept = false) {
  Log(1008, t.color_count, Id(t.colors[0]), Id(t.colors[1]), Id(t.depth), depth_writes, mask, kept);
  for (uint32_t i = 0; i < t.color_count; ++i) t.colors[i]->bound_serial = g_binds;
  return ++g_binds % 97 != g_bind_fails;
}
static bool BindTargets(const Targets &t) { return BindTargets(t, true); }
static void EdramStencilNoteClearLocked(const Targets &t, u32 flags) { if (EsOn()) Log(1009, Id(t.colors[0]), Id(t.depth), flags); }
static void ClearTrace(...) {} static bool ClearShadowDirtyUnused;
namespace fsr3 { static bool g_live; static void NoteClearedLocked(const HostSurface *d) { Log(1010, Id(d)); } }
'''

PASS_WORD = r'''
static uint64_t PassWord() {
  uint64_t w = PwBit(kPwMade);
  const auto bit = [&w](PassBit b, bool v) { w |= v ? PwBit(b) : 0u; };
  bit(kPwClearRepeat, k_repeat); bit(kPwClearRepeatZcull, k_zcull); bit(kPwClearOverlap, k_overlap); bit(kPwStencilOrder, k_order); bit(kPwDepthRestore, k_restore); bit(kPwClearSplits, k_splits);
  return w;
}
'''

MAIN = r'''
static std::vector<std::unique_ptr<HostSurface>> g_surfaces;
static void State(std::vector<uint64_t> &out) {
  out.insert(out.end(), {g_surface_write_seq, g_blur_color_write_last, g_clear_repeats, g_clears_whole, g_zcull_clears_kept, uint64_t(g_bound.framebuffer != nullptr)});
  for (const auto &p : g_surfaces) {
    const HostSurface &s = *p;
    out.insert(out.end(), {uint64_t(Id(&s)), s.generation, s.writes, s.write_seq, s.depth_kept_writes, uint64_t(s.clear_known), s.clear_generation, s.clear_writes, uint64_t(s.stencil_used),
                           s.rect_clears, uint64_t(s.sibling_known), uint64_t(s.ms_sibling.dest_va), uint64_t(s.ms_sibling.cleared_count), uint64_t(s.edram_wiped), s.blur_wiped_seq,
                           s.edram_wiped_generation, s.edram_wiped_writes, uint64_t(s.clear_depth_known), uint64_t(s.clear_stencil_known), Bits(s.clear_depth), uint64_t(s.clear_stencil),
                           uint64_t(s.handed), uint64_t(s.restore_held != nullptr), s.bound_serial, uint64_t(g_zcull_kept.Stands(&s, s.generation))});
    for (int i = 0; i < 4; ++i) { out.push_back(Bits(s.clear_color[i])); out.push_back(Bits(s.edram_wiped_color[i])); for (int k = 0; k < 4; ++k) out.push_back(uint64_t(s.ms_sibling.cleared[i][k])); }
  }
}
static void MakeSurface(std::mt19937_64 &r, HostSurface &s) {
  static const uint32_t w[] = {1280, 640, 320, 1280, 512}, h[] = {720, 360, 256, 736, 1024};
  const int k = r() % 5;
  s.width = w[k]; s.height = h[k]; s.size_word = s.width | s.height << 16; s.depth = r() % 3 == 0; s.scale.code = r() % 6 == 0;
  s.format = s.depth ? (r() % 4 ? plume::RenderFormat::D32_FLOAT_S8_UINT : plume::RenderFormat::D32_FLOAT) : plume::RenderFormat::A;
  // TargetKey: base 0-11, pitch 12-25, guest MSAA 26-27, depth 28, host format from 32
  s.table_key = r() % 13 == 0 ? HostSurface::kNoTableKey : (r() % 3 ? 0 : 1024) | uint64_t(s.width) << 12 | uint64_t(r() % 3) << 26 | uint64_t(s.depth) << 28 | uint64_t(1 + r() % 3) << 32;
  s.texture = std::make_unique<plume::RenderTexture>(); s.generation = ++g_generation; s.clear_known = false; s.stencil_used = false; s.handed = 0;
  s.clear_depth_known = s.clear_stencil_known = false; ++g_sasrt_table_epoch;
}
static void MakeList() { g_list.clear(); for (auto &s : g_surfaces) if (s->texture && s->table_key != HostSurface::kNoTableKey) g_list.push_back({s->table_key, s.get()}); }

using Step = std::vector<uint64_t>;
static uint64_t g_seen[8];  // repeats, other views, wiped, many wiped, depth rows, clears the usual way, colour and depth apart without the whole way, strips that wipe
static bool g_strips_wiped;
static std::vector<Step> Run(uint64_t seed, bool usual) {
  std::mt19937_64 r(seed);
  k_repeat = r() % 4; k_overlap = r() % 4; k_order = r() % 2; k_zcull = r() % 2; k_restore = r() % 2; k_splits = r() % 8; fsr3::g_live = r() % 2; g_bind_fails = r() % 97;
  g_surface_write_seq = g_blur_color_write_last = g_clear_repeats = g_clears_whole = g_zcull_clears_kept = g_generation = g_binds = 0; g_sasrt_table_epoch = 1;
  g_zcull_kept = {}; g_clear_from = {}; g_bound.framebuffer = nullptr; g_surfaces.clear(); g_counts[0] = g_counts[1] = 0;
  const int n = 3 + r() % 12;
  for (int i = 0; i < n; ++i) { g_surfaces.push_back(std::make_unique<HostSurface>()); g_surfaces[i]->guest_va = 100 + i; MakeSurface(r, *g_surfaces[i]); }
  MakeList();
  static plume::RenderFramebuffer fb;
  std::vector<Step> steps;
  float colour[4] = {};
  float depth = 1.0f; u32 stencil = 0;
  for (int step = 0; step < 160; ++step) {
    g_log.clear(); g_bound.framebuffer = &fb;
    HostSurface &s = *g_surfaces[r() % n];
    switch (r() % 12) {
    case 0: ++s.writes; s.write_seq = ++g_surface_write_seq; break;                                // a draw into it
    case 1: s.handed = 1 + r() % 2; break;                                                         // a resolve left in it
    case 2: MakeSurface(r, s); MakeList(); break;                                                  // built again
    case 3: if (r() % 4 == 0) { s.texture.reset(); ++g_sasrt_table_epoch; MakeList(); } break;       // retired
    case 4: if (!s.depth) { s.sibling_known = true; s.ms_sibling.dest_va = 7; s.ms_sibling.cleared_count = 0; } break;
    case 5: if (s.depth) s.restore_held = k_restore ? &s : nullptr; break;
    default: {
      if (r() % 3 == 0) for (float &c : colour) c = float(r() % 3) * 0.5f;
      if (r() % 5 == 0) depth = float(r() % 2);
      if (r() % 5 == 0) stencil = r() % 3 * 0x81;
      Targets t; std::vector<HostSurface *> c, d;
      for (auto &p : g_surfaces) if (p->texture) (p->depth ? d : c).push_back(p.get());
      const uint32_t colours = c.empty() ? 0 : r() % 3;
      for (uint32_t i = 0; i < colours; ++i) { HostSurface *x = c[r() % c.size()]; if (std::find(t.colors, t.colors + t.color_count, x) == t.colors + t.color_count && (!t.color_count || x->scale == t.colors[0]->scale)) t.colors[t.color_count++] = x; }
      if (!d.empty() && (r() % 2 || !t.color_count)) t.depth = d[r() % d.size()];
      const HostSurface *first = t.color_count ? t.colors[0] : t.depth;
      if (!first) break;
      t.width = first->width; t.height = first->height; t.scale = first->scale;
      static const u32 kFlags[] = {0x3F, 0x3F, 0x0F, 0x01, 0x30, 0x30, 0x10, 0x20, 0x31, 0x02, 0x00};
      const u32 flags = kFlags[r() % 11];
      plume::RenderRect rect(0, 0, t.width, t.height);
      if (r() % 4 == 0) rect = plume::RenderRect(r() % 200, r() % 100, r() % (t.width + 1), r() % (t.height + 1));
      ClearRect strips[6] = {{0, 0, int32_t(t.width), int32_t(t.height) / 2}, {0, int32_t(t.height) / 2, int32_t(t.width), int32_t(t.height)}};
      u32 strip_count = 2;
      if (r() % 2) {  // of any sizes, some past the clear or outside it
        strip_count = 2 + r() % 5;
        for (u32 i = 0; i < strip_count; ++i) {
          const int32_t x = int32_t(r() % (t.width + 1)) - 40, y = int32_t(r() % (t.height + 1)) - 40;
          strips[i] = {x, y, x + int32_t(r() % (t.width + 80)), y + int32_t(r() % (t.height + 80))};
        }
      }
      if (r() % 6 == 0) { g_clear_from.strips = strips; g_clear_from.strip_count = strip_count; }
      if (usual) g_strips_wiped = [&] {
        for (uint32_t i = 0; i < t.color_count; ++i) if (g_clear_from.strip_count && flags >> i & 1) { static std::vector<HostSurface *> out; ClearWipedLocked(t.colors[i], rect, out); if (!out.empty()) return true; }
        return false; }();
      {
        const ClearD3DExtent extent(r() % 5 ? 0 : rect.right + 160, r() % 5 ? 0 : rect.bottom + 32);
        if (usual) { const uint64_t whole_before = g_counts[1]; ClearTargets(t, flags, rect, colour, depth, stencil);
          g_seen[7] += g_strips_wiped && g_counts[1] == whole_before;
          g_seen[6] += t.depth && t.color_count && (t.depth->scale != t.scale || t.depth->width < t.width || t.depth->height < t.height) && g_counts[1] == whole_before;
          for (uint32_t i = 0; i < t.color_count; ++i) if (flags >> i & 1) { g_seen[1] += t.colors[i]->met_others; g_seen[2] += t.colors[i]->met_wiped_count != 0; g_seen[3] += t.colors[i]->met_wiped_count == HostSurface::kMetMany; }
          if (t.depth && flags & 0x30) g_seen[4] += t.depth->met_others;
        } else ClearTargetsWhole(t, flags, rect, colour, depth, stencil);
      }
      g_clear_from = {};
      break;
    }
    }
    Step now = g_log; State(now); steps.push_back(std::move(now));
  }
  if (usual) { g_seen[0] += g_clear_repeats; g_seen[5] += g_counts[0]; }
  return steps;
}
int main() {
  for (uint64_t seed = 1; seed <= 3000; ++seed) {
    const auto a = Run(seed, false), b = Run(seed, true);
    for (size_t i = 0; i < a.size(); ++i)
      if (a[i] != b[i]) { size_t k = 0; while (k < a[i].size() && k < b[i].size() && a[i][k] == b[i][k]) ++k;
        std::printf("run %llu, step %zu: the two ways differ at word %zu of %zu / %zu\n", (unsigned long long)seed, i, k, a[i].size(), b[i].size()); return 1; }
  }
  std::printf("%llu clears by the usual way as by the whole one: %llu repeats left out, %llu with other views, %llu that wipe, %llu more than five, %llu with depth rows, %llu of colour and depth apart, %llu joined from strips that wipe\n",
              (unsigned long long)g_seen[5], (unsigned long long)g_seen[0], (unsigned long long)g_seen[1], (unsigned long long)g_seen[2], (unsigned long long)g_seen[3], (unsigned long long)g_seen[4], (unsigned long long)g_seen[6], (unsigned long long)g_seen[7]);
  for (uint64_t s : g_seen) if (s < 100) { std::puts("a case was hardly met"); return 1; }
  return 0;
}
'''

USUAL = '[[gnu::noinline]] void ClearLargestStrip('  # (and ClearTargets behind it)
MUTANTS = [  # (in ClearTargets, the usual way)
    ('      ClearLargestStrip(c, rect, met_width, met_height);\n', '      ;\n'),
    ('tiles > most)', '!most)'),
    ('    if (w <= 0 || h <= 0)\n', '    if (false)\n'),
    ('std::min(right, s->x2)', 's->x2'),
    ('std::max(rect.top, s->y1)', 's->y1'),
    ('std::max(rect.bottom, g_clear_from.d3d_bottom);\n  uint32_t most', 'rect.bottom;\n  uint32_t most'),
    ('    others |= c->met_others;\n', ''),
    ('          MarkWiped(c->met_wiped[w], color);\n', '          ;\n'),
    ('        ClearWipesMany(c, rect, color);\n', '        ;\n'),
    ('d->width < t.width ||', ''),
    ('(d->scale != t.scale || d->width', '(d->width'),
    ('  if (apart) [[unlikely]]\n    return ClearTargetsSplit(t, flags, rect, color, depth, stencil);\n', ''),
    ('std::max(rect.right, g_clear_from.d3d_right)', 'rect.right'),
    ('    if (!ClearMeetsKnown(c, met_width, met_height)) [[unlikely]]\n', '    if (c->met_epoch != g_sasrt_table_epoch) [[unlikely]]\n'),
    ('    if (!ClearMeetsKnown(d, 0, 0)) [[unlikely]]\n', '    if (!d->met_epoch) [[unlikely]]\n'),
    ('    if (d->met_others) [[unlikely]]\n', '    if (false)\n'),
    ('    if (!same)  // (a plane', '    if (!is_whole)  // (a plane'),
    ('c->clear_writes == c->writes && SameColour', 'SameColour'),
    ('    NoteSiblingClear(*c, host_rect);\n', ''),
    ('    g_zcull_clears_kept += held && !repeat;\n', ''),
    ('(!d->stencil_used || d->format == plume::RenderFormat::D32_FLOAT)', '!d->stencil_used'),
    ('    d->depth_kept_writes += ClearKeepsDepth(flags);  // port 1179\n', ''),
    ('    DepthHandOverBeforeBindLocked(d, &rect, flags);\n', '    DepthHandOverBeforeBindLocked(d, &rect, 0);\n'),
]


def run(draw, surfaces, header):
    with tempfile.TemporaryDirectory() as tmp:
        path, exe = os.path.join(tmp, 'clear.cpp'), os.path.join(tmp, 'clear.exe')
        open(path, 'w', encoding='utf-8').write(code(draw, surfaces, header, read('pass_counts.h')))
        env = dict(os.environ, PATH=os.path.dirname(CLANG) + os.pathsep + os.environ['PATH'])
        r = subprocess.run([CLANG, '-std=c++20', '-O1', '-static', '-w', '-I', os.path.join(ROOT, 'app', 'src'), path, '-o', exe], capture_output=True, text=True, env=env)
        if r.returncode:
            return 2, r.stderr[:4000]
        return run_bounded([exe], env=env)


draw, surfaces, header = read('draw.cpp'), read('surfaces.cpp'), read('surfaces.h')
status, out = run(draw, surfaces, header)
print(out.strip())
if status:
    sys.exit('clear_ways_test: failed')
if '--mutants' in sys.argv:
    unseen, at = 0, draw.index(USUAL)
    for i, (a, b) in enumerate(MUTANTS):
        if draw[at:].count(a) < 1:
            sys.exit('mutant %d: not there' % i)
        status, out = run(draw[:at] + draw[at:].replace(a, b, 1), surfaces, header)
        print('mutant %d: %s' % (i, 'does not compile: ' + out[:300] if status == 2 else 'seen' if status else 'NOT SEEN'))
        unseen += status in (0, 2)
    if unseen:
        sys.exit('clear_ways_test: %d mutants not seen' % unseen)
print('clear_ways_test: ok')
