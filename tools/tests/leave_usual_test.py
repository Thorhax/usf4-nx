#!/usr/bin/env python3
"""Port 1629: a usual resolve left in its target's image at once (render/draw.cpp LeaveUsualLocked) against the way it stands before
(ResolveColourPartLocked up to the hand-over, with ResolveFitLocked, SampleGridSourceLocked, ColourLeavesLocked, HandOverResolveLocked and
the rest it calls). The renderer's own text of all of them, over targets, textures, rects and switches at random: a run where the short
way is asked first and a run where it is not must leave the same behind after every resolve, and the short way must be the usual one.

    python tools/tests/leave_usual_test.py [--mutants [--from N] [--to M]]"""
import re
import sys

import handover_share_test as h

CALLED = ('static bool ResolveCopyFormatExact(', 'bool ResolveCopyPossible(', 'HostSurface *SampleGridSourceLocked(', 'bool SampleGridResolveWantedLocked(',
          'bool ColourLeavesLocked(', '[[gnu::noinline]] void UnhandQuietLocked(', '[[gnu::noinline]] bool HeldBackLocked(',
          '[[gnu::always_inline]] inline void LeaveInTargetLocked(', 'bool HandOverResolveLocked(',
          '[[gnu::noinline]] static void ResolveTrimCheckLocked(', '[[gnu::noinline]] static bool ResolveFitLocked(',
          '[[gnu::always_inline]] static inline uint64_t ResolveSignature(', '[[gnu::always_inline]] inline bool NothingToCarryLocked(', '[[gnu::always_inline]] inline bool LeaveUsualLocked(')


def code(draw, header, cache, rule):
    part = h.function(draw, '[[gnu::noinline]] static bool ResolveColourPartLocked(')
    end = '  } else if (dest->exchange_frame && fits'
    assert part.count(end) == 1
    part = 'template <bool kUsual>\n' + part[:part.index(end)] + '    return true;\n  }\n  return false;\n}\n'
    carry = 'if (kUsual && NothingToCarryLocked('
    assert part.count(carry) == 1
    part = part.replace(carry, 'if (kUsual && g_ask && NothingToCarryLocked(')  # (without the short way the views are looked at each time)
    word = re.search(r'bit\(kPwLeaveUsual, (.*?)\);\n', draw, re.S)[1]
    fixed = h.function(draw, 'inline bool IsFixed16Surface(')
    detail = '\n'.join(h.function(draw, f) for f in ('bool AliasPageFollowed(', 'bool ReadbackDestination(', 'bool AliasDestination(', 'void NoteAliasResolveLocked(')) \
        if '\nbool AliasPageFollowed(u32 base_page) {\n' in draw else \
        re.search(r'\nbool AliasPageFollowed\(.*\n', draw)[0] + '\n'.join(h.function(draw, f) for f in ('bool ReadbackDestination(', 'bool AliasDestination(', 'void NoteAliasResolveLocked('))
    return '\n'.join([
        PRELUDE, h.between(rule, 'constexpr uint64_t kAliasMostBytes', '// The part of a destination'), WORLD, h.function(cache, 'inline bool HandOverSizeEnough('),
        h.function(header, 'inline void SurfaceD3DSizeLocked('),
        'enum PassBit : unsigned {' + h.between(draw, '\n  kPwMade,', '[[gnu::cold, gnu::noinline]] uint64_t PassWordMake();'),
        'static uint64_t PassWord() { using namespace banjo::renut_gpu; return PwBit(kPwMade) | uint64_t(g_sw.min_texels) << 32 | (g_sw.test_lose ? PwBit(kPwLeaveTestLose) : 0u) | (g_sw.by_writes ? PwBit(kPwViewSyncWrites) : 0u) | ((%s) ? PwBit(kPwLeaveUsual) : 0u); }' % word,
        h.between(draw, 'struct HandedRef {', '[[gnu::always_inline]] inline void CountHanded('), fixed, LATER,
        'namespace detail {\n' + detail + '\n}\n', h.between(h.read('sample_grid_rule.h'), 'constexpr bool SampleGridIsNewer(', '}  // namespace renut::gpu'), *[h.function(draw, f) for f in CALLED[:6]], MATERIALISE, *[h.function(draw, f) for f in CALLED[6:]],
        h.between(draw, 'struct ResolveCall {', '// The resolve of a depth target.'), part, MAIN])


PRELUDE = r'''
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <new>
#include <random>
#include <string>
#include <unordered_set>
#include <vector>
using u32 = uint32_t; using i32 = int32_t; using u8 = uint8_t;
#define RGPU_INFO(...) ((void)0)
#define RGPU_WARN(...) ((void)0)
#define REXCVAR_GET(n) FLAGS_##n
namespace fmt { template <class... A> std::string format(A &&...) { return {}; } }
struct Switches { bool handover = true, smaa = true, round = true, keeps = true, skip = true, clamp16 = true, grid = true, readback = true, reinterpreted = true, stencil_ok = true, trims = false, by_writes = false; int64_t min_texels = 4097; int test_lose = 0, off = 0; };
static Switches g_sw;
#define FLAGS_renut_handover_test_lose g_sw.test_lose
static bool FLAGS_renut_handover_quarantine = true, FLAGS_renut_handover_seed_dest = true, FLAGS_renut_surface_trim_save = true;
namespace plume {
enum class RenderFormat { UNKNOWN, R8G8B8A8_UNORM, B8G8R8A8_UNORM, R16G16B16A16_UNORM, R10G10B10A2_UNORM, R11G11B10_FLOAT, R16G16B16A16_FLOAT, R16G16_UNORM, R16G16_SNORM, R16G16_FLOAT, R16G16B16A16_SNORM, R8_UNORM, R8G8_UNORM, R16_UNORM, R16_FLOAT, R32_FLOAT, R32G32_FLOAT, R32G32B32A32_FLOAT, R16_SNORM, R8G8B8A8_SNORM, R8G8_SNORM, R8_SNORM, BC1_UNORM };
struct RenderSampleCount { enum { COUNT_1 = 1, COUNT_2 = 2, COUNT_4 = 4 }; };
struct RenderRect { int32_t left = 0, top = 0, right = 0, bottom = 0; RenderRect() = default; RenderRect(int32_t l, int32_t t, int32_t r, int32_t b) : left(l), top(t), right(r), bottom(b) {} };
struct RenderTexture {}; struct RenderFramebuffer {}; struct RenderCommandList {};
}
enum class TextureDimension { Tex2D, Tex3D };
enum class GpuTextureFormat { Fmt8_8_8_8 = 0, Other = 1 };
struct RenderScale { u32 code = 0; bool operator==(const RenderScale &) const = default; uint32_t Size(uint32_t g) const { return code ? (g * 3 + 1) / 2 : g; } };
struct ClearRect { i32 x1, y1, x2, y2; };
namespace d3d { struct TextureFetchConstant { u32 page = 1; }; inline u32 SurfaceWidth(u32 size) { return (size & 0x3FFF) + 1; } inline u32 SurfaceHeight(u32 size) { return ((size >> 14) & 0x3FFF) + 1; } }
'''

WORLD = r'''
struct Area { u32 x1 = 0, y1 = 0, x2 = 0, y2 = 0, n = 0; void Add(u32 a, u32 b, u32 c, u32 d) { x1 = a, y1 = b, x2 = c, y2 = d; ++n; } };
struct HostSurface {
  u32 guest_va = 0, size_word = 0, info_word = 0, format_word = 0, color_info_word = 0; bool sasrt_fixed16 = false;
  uint32_t width = 1280, height = 720; RenderScale scale; bool depth = false, stencil_used = false;
  plume::RenderFormat format = plume::RenderFormat::R8G8B8A8_UNORM; int samples = 1;
  std::unique_ptr<plume::RenderTexture> texture = std::make_unique<plume::RenderTexture>();
  uint64_t generation = 1, writes = 0, depth_kept_writes = 0, blur_draw_seq = 0, met_epoch = 1, bound_serial = 0, write_seq = 0, clear_generation = 0, clear_writes = 0; bool met_others = false, clear_known = false;
  bool view = false; uint64_t view_bound = 0, view_seq = 0;  // another target over its EDRAM, when that was bound and written last
  uint32_t handed = 0, handover_lost = 0;
};
struct Image { u32 sharers = 0; };
struct HostTexture {
  u32 guest_va = 0, base_page = 1; uint32_t width = 1280, height = 720, alloc_width = 1280, alloc_height = 720; RenderScale scale;
  plume::RenderFormat host_format = plume::RenderFormat::R8G8B8A8_UNORM; TextureDimension dimension = TextureDimension::Tex2D; GpuTextureFormat guest_format = GpuTextureFormat::Fmt8_8_8_8;
  std::unique_ptr<plume::RenderTexture> texture = std::make_unique<plume::RenderTexture>(), words;
  uint32_t mip_levels = 1, extra_levels = 0; bool stacked = false, render_target = true, has_stacked_alias = false, copied_back = false, handover_seeded = true;
  int8_t mua2_exp_offset = 0; uint64_t exchange_frame = 0;
  HostSurface *handed_from = nullptr; uint64_t handed_generation = 0, handed_writes = 0, resolve_signature = 0; bool held_current = false, handed_bound = false, handed_color = false, handed_late = false, resolve_lost = false;
  uint32_t handed_width = 0, handed_height = 0; Area resolved_area; uint64_t resolve_interval = 0, bumps = 0; int shared = 0;
};
struct TextureFetch { u32 page; static TextureFetch FromHeader(const d3d::TextureFetchConstant &f) { return {f.page}; } u32 BasePage() const { return page; } };
struct Seen { uint64_t texture_epoch, handed_gen, refused, refused_right, refused_bottom, cleaned, not_left, counted, chain, materialised, held_back, row, dropped, synced, skipped, framebuffer; };
static Seen g_seen;
#define g_texture_epoch g_seen.texture_epoch
#define g_handed_gen g_seen.handed_gen
static uint64_t g_sasrt_table_epoch = 1; static uint64_t g_count_leaves, g_count_asked; static bool g_ask;
static struct { std::atomic<bool> pages_read_back{false}; uint64_t bind_serial = 0; } g_pass_state;
static std::unordered_set<u32> g_alias_pages, g_lut_pages;
static HostSurface g_grid; static bool g_grid_there;
static HostSurface *SampleGridAliasLocked(const HostSurface *) { return g_grid_there ? &g_grid : nullptr; }
static bool SampleGridCheckedOn() { return true; }  // (port 2020)
static bool SurfaceFixedOn() { return false; } static bool AsuraFixed16BiasOn() { return false; }  // (a rare key: the whole instance's)
static bool IsDeko3DSw() { return true; }
static bool LogLimited(u32 &, u32) { return false; }
enum PassCount { kPassLeavesUsual }; static void CountPass(PassCount) { ++g_count_leaves; }
static bool S4CaptureActive() { return false; } static void S4CaptureNote(const char *) {} static void S4CaptureResolveSourceLocked(HostSurface *, HostTexture *) {}
static HostSurface *FusedEncodeSourceLocked(HostSurface *, HostTexture *, u32, u32) { return nullptr; } static void SyncColorViewLocked(HostSurface *s) { if (s->view && (g_sw.by_writes ? s->view_seq > s->write_seq : s->view_bound > s->bound_serial)) ++g_seen.synced, ++s->writes; }
static struct { HostTexture *from = nullptr; bool read_ok = false; } g_pgr3_pending; static HostSurface *g_pgr3_pending_surface; static void Pgr3PendingFillLocked(const plume::RenderRect *) {}
static plume::RenderRect ScaleRect(plume::RenderRect r, RenderScale) { return r; }
static int SasrtOrderEvery() { return 0; } static struct { bool on = false; } g_sasrt_order; static void SasrtOrderToken(const std::string &) {}
static bool Mua2ScaledFixed16(const HostSurface *) { return false; } static bool S4ep2ResolveClamp7e3On() { return false; } static bool S4ep2Is7e3Surface(const HostSurface *) { return false; }
static struct { plume::RenderFramebuffer *framebuffer = nullptr; } g_bound;
static struct Stats { plume::RenderCommandList *command_list = nullptr; bool resolve_copy_ps = true; } g_state; static Stats &State() { return g_state; }
namespace banjo::renut_gpu {
#define g_ab_off_plain g_sw.off
static bool ColorHandOverOn() { return g_sw.handover; } static bool DepthHandOverOn() { return true; } static bool SmaaOn() { return g_sw.smaa; } static bool FxaaOn() { return false; } static bool TaaChosen() { return false; }
static bool Fixed16ClampOn() { return g_sw.clamp16; } static bool SampleGridResolveOn() { return g_sw.grid; } static bool ResolveSkipOn() { return g_sw.skip; } static bool ResolveKeepsTargetOn() { return g_sw.keeps; }
static bool ResolveReadbackOn() { return g_sw.readback; } static bool ResolveExpBiasOn() { return false; } static bool DiagFormatsOn() { return false; }
static void CountColorNotLeft(int why) { g_seen.not_left = g_seen.not_left * 5 + why; } static void CountSkippedResolve(bool) { ++g_seen.skipped; }
}
namespace sasrt::gpu_round { constexpr int kHandoverSmaa = 0; static bool On(int) { return g_sw.round; } }
static bool ReinterpretedResolvesOn() { return g_sw.reinterpreted; }
static void SurfaceTrimRefuseLocked(const HostSurface *, int32_t right, int32_t bottom) { ++g_seen.refused; g_seen.refused_right += right; g_seen.refused_bottom += bottom; }
struct TextureLevelLayout {}; struct ReadbackPlace { u32 guest_pa = 0, guest_bytes = 0; };
static ReadbackPlace AliasPlace(const TextureFetch &f, u32, TextureLevelLayout &) { return {f.page, f.page % 7 ? 64u : 0u}; }
template <class T> static T *GuestPhysicalPtr(u32) { return nullptr; } static bool PagesClean(const u8 *, u32 bytes, uint64_t) { g_seen.cleaned += bytes; return true; } static uint32_t CardsInterval() { return uint32_t(g_seen.cleaned / 64); }
static uint64_t HandedStamp(const HostSurface *s) { return g_sw.stencil_ok ? s->writes - s->depth_kept_writes : s->writes; }
struct { uint64_t drawn_quarantined = 0, drawn_seeding = 0, test_lost = 0; } g_hos; static void HandOverSafetyReport() { ++g_seen.held_back; }
'''

LATER = r'''
static void BumpTextureBindings(HostTexture &t) { ++t.bumps; } static void CountHanded(const HostTexture &d, int what) { g_seen.counted = g_seen.counted * 3 + what + d.handed_color; }
static void CondCopyOverwrittenLocked(HostTexture &) { ++g_seen.dropped; } static void LeaveSharedLocked(HostTexture &d) { d.shared = 0; }
static struct { struct { void Left(const HostSurface *s, const HostTexture *d, uint64_t writes) { g_seen.chain = g_seen.chain * 31 + s->guest_va * 7 + d->guest_va + writes * 11; } } chain; } g_unseen;
static bool RowHandOverLocked(HostSurface *, HostTexture *, const ClearRect &, i32, i32, bool) { ++g_seen.row; return false; }
static bool DepthResolveLateOn() { return true; } static bool DepthResolveMayWaitLocked(HostSurface *, const HostTexture *, const ClearRect &, i32, i32) { return false; }
static void LogDepthNotLeft(const HostSurface *, const HostTexture *, const ClearRect &, i32, i32, bool, bool) {}
namespace detail { static bool LutAliasPage(u32 page) { return g_lut_pages.contains(page); } }
'''

MATERIALISE = r'''
static bool MaterialiseLocked(HostTexture &d, bool) { ++g_seen.materialised; if (d.handed_from) UnhandQuietLocked(d); d.held_current = false; return true; }
'''

MAIN = r'''
constexpr int kTargets = 5, kTextures = 10;
struct World { HostSurface s[kTargets]; HostTexture t[kTextures]; };
alignas(64) static unsigned char g_room[sizeof(World)];  // (the same addresses in both runs: a signature holds the target's)
static uint64_t mix(uint64_t h, uint64_t v) { h ^= v + 0x9e3779b97f4a7c15ull + (h << 6) + (h >> 2); return h * 0x100000001b3ull; }
static uint64_t Digest(const World &w) {
  uint64_t h = 1;
  for (const HostSurface &s : w.s) h = mix(mix(h, s.handed), s.handover_lost);
  for (const HostTexture &t : w.t)
    for (const uint64_t v : {uint64_t(t.handed_from ? t.handed_from - w.s + 1 : 0), t.handed_generation, t.handed_writes, t.resolve_signature, uint64_t(t.held_current), uint64_t(t.handed_bound), uint64_t(t.handed_color),
                             uint64_t(t.handed_late), uint64_t(t.resolve_lost), uint64_t(t.handed_width), uint64_t(t.handed_height), uint64_t(t.resolved_area.x1), uint64_t(t.resolved_area.y1), uint64_t(t.resolved_area.x2),
                             uint64_t(t.resolved_area.y2), uint64_t(t.resolved_area.n), uint64_t(t.copied_back), t.resolve_interval, t.bumps, uint64_t(t.shared), uint64_t(t.mua2_exp_offset), uint64_t(t.handover_seeded)})
      h = mix(h, v);
  g_seen.framebuffer = g_bound.framebuffer != nullptr;
  uint64_t seen[sizeof(Seen) / 8]; std::memcpy(seen, &g_seen, sizeof(Seen));
  for (const uint64_t v : seen) h = mix(h, v);
  h = mix(h, g_hos.drawn_quarantined * 3 + g_hos.drawn_seeding * 5 + g_hos.test_lost * 7);
  for (const HandedRef &r : g_handed) h = mix(mix(h, r.texture - w.t), r.target - w.s);
  return h;
}
static bool Resolve(HostSurface &s, HostTexture &d, const ClearRect *rect, const d3d::TextureFetchConstant *format, i32 x, i32 y, bool ask) {
  ++g_count_asked; g_ask = ask;
  if (ask && LeaveUsualLocked(&s, &d, rect, format, x, y)) return true;
  return ResolveColourPartLocked<true>({&s, &d, rect, format, nullptr, 0x1000, 0, 0, 0, 0, x, y});
}
template <class T> static T often(std::mt19937 &r, T usual, T other, unsigned in = 60) { return r() % in ? usual : other; }
static std::vector<uint64_t> Random(uint32_t seed, bool ask) {
  std::mt19937 r(seed); std::vector<uint64_t> out;
  g_seen = {}; g_seen.texture_epoch = 1; g_hos = {}; g_handed.clear(); g_alias_pages.clear(); g_lut_pages.clear(); g_pass_state.pages_read_back = false; g_pass_state.bind_serial = 0; g_sasrt_table_epoch = 1; g_sw = {}; g_sw.by_writes = seed % 6 == 0; g_bound.framebuffer = nullptr; uint64_t seq = 0;
  World &w = *new (g_room) World;
  static plume::RenderFramebuffer fb;
  g_sw.handover = often(r, true, false); g_sw.round = often(r, true, false, 4); g_sw.smaa = r() % 2; g_sw.keeps = often(r, true, false); g_sw.skip = often(r, true, false, 6); g_sw.clamp16 = r() % 2; g_sw.grid = often(r, true, false, 4);
  g_sw.readback = often(r, true, false, 4); g_sw.reinterpreted = often(r, true, false, 4); g_sw.stencil_ok = r() % 2; g_sw.test_lose = often(r, 0, 1, 12); g_sw.min_texels = r() % 3 ? 4097 : r() % 2 ? 0 : 1;
  for (int i = 0; i < kTargets; ++i) w.s[i].guest_va = 100 + i;
  for (int i = 0; i < kTextures; ++i) w.t[i].guest_va = 200 + i, w.t[i].base_page = i % 9;
  static const uint32_t sizes[6][2] = {{1280, 720}, {640, 360}, {320, 180}, {64, 64}, {1, 1}, {512, 0}};
  for (int n = 0; n < 120; ++n) {
    HostSurface &s = w.s[r() % kTargets]; HostTexture &d = w.t[r() % kTextures];
    if (r() % 3 == 0) {  // another kind of pass
      const uint32_t *size = sizes[r() % (r() % 3 ? 4 : 6)];
      s.width = size[0], s.height = size[1]; s.scale.code = r() % 2; s.format = plume::RenderFormat(1 + r() % (r() % 4 ? 5 : 22));
      if (s.width == 1) s.format = plume::RenderFormat::R32_FLOAT;  // (what the CPU reads back)
      s.size_word = s.width - 1 | (s.height - 1) << 14; if (r() % 10 == 0) s.size_word = s.width + 7 | (s.height + r() % 2) << 14;
      s.info_word = often(r, 0u, (1u + r() % 2) << 16, 12); s.samples = often(r, 1, 4); s.sasrt_fixed16 = r() % 40 == 0; s.color_info_word = r();
      s.view = r() % 3 == 0; s.met_epoch = often(r, g_sasrt_table_epoch, uint64_t(0), 4); s.met_others = s.view || r() % 40 == 0; s.handover_lost = r() % 40 == 0; s.texture = r() % 40 ? std::make_unique<plume::RenderTexture>() : nullptr;
    }
    if (r() % 3) {  // a texture as such a resolve has one, but for a field or two
      d.width = often(r, s.width, s.width / 2 + 1); d.height = often(r, s.height, s.height / 2 + 1); d.scale = s.scale; if (r() % 30 == 0) d.scale.code ^= 1; d.host_format = often(r, s.format, plume::RenderFormat::B8G8R8A8_UNORM);
      d.alloc_width = d.scale.Size(r() % 2 ? d.width : s.width), d.alloc_height = d.scale.Size(r() % 2 ? d.height : s.height); if (r() % 60 == 0) d.alloc_width += 5; if (r() % 60 == 0) d.alloc_height += 5; d.dimension = often(r, TextureDimension::Tex2D, TextureDimension::Tex3D); d.stacked = r() % 60 == 0;
      d.guest_format = often(r, GpuTextureFormat::Fmt8_8_8_8, GpuTextureFormat::Other, 3); d.mip_levels = often(r, 1u, 3u); d.extra_levels = often(r, 0u, 1u); d.render_target = often(r, true, false); d.has_stacked_alias = r() % 60 == 0;
      d.handover_seeded = often(r, true, false); if (r() % 30 == 0) d.texture = nullptr; else if (!d.texture) d.texture = std::make_unique<plume::RenderTexture>();
      if (r() % 60 == 0) d.words = std::make_unique<plume::RenderTexture>(); else d.words = nullptr;
    }
    if (r() % 40 == 0) { (r() % 2 ? g_alias_pages : g_lut_pages).insert(r() % 9); g_pass_state.pages_read_back = true; }
    if (r() % 90 == 0) { ++g_sasrt_table_epoch; for (HostSurface &x : w.s) x.view |= r() % 4 == 0; }
    if (r() % 3) s.bound_serial = ++g_pass_state.bind_serial, s.write_seq = ++seq;                    // the pass that draws it
    if (s.view && r() % 3 == 0) s.view_bound = ++g_pass_state.bind_serial; if (s.view && r() % 3 == 0) s.view_seq = ++seq;  // and its other view's
    if (r() % 6) ++s.writes; if (r() % 5 == 0) ++s.depth_kept_writes; if (r() % 5 == 0) ++s.generation;
    if (r() % 6 == 0 && d.handed_from) { UnhandQuietLocked(d); d.held_current = true; d.shared = r() % 2; }  // (its image taken at a clear)
    if (r() % 8 == 0) d.handed_bound = true; if (r() % 8 == 0) d.resolve_lost = true;
    g_grid_there = r() % 2; g_grid.blur_draw_seq = r() % 3; g_grid.writes = r() % 3; s.blur_draw_seq = r() % 3; s.clear_known = r() % 2; s.clear_generation = r() % 2; s.clear_writes = r() % 2;
    g_bound.framebuffer = &fb;
    ClearRect rect{0, 0, int32_t(s.width), int32_t(s.height)}; d3d::TextureFetchConstant format{d.base_page};
    if (r() % 12 == 0) (&rect.x1)[r() % 4] += int32_t(r() % 9) - 4;
    const i32 x = often(r, 0, int32_t(r() % 5) - 2), y = often(r, 0, int32_t(r() % 5) - 2);
    const bool with_rect = r() % 2, with_format = r() % 12 != 0;
    const bool left = Resolve(s, d, with_rect ? &rect : nullptr, with_format ? &format : nullptr, x, y, ask);
    out.push_back(mix(Digest(w), left));
  }
  g_handed.clear(); w.~World();
  return out;
}
int main() {
  int wrong = 0; uint64_t steps = 0;
  for (uint32_t seed = 1; seed <= 3000; ++seed) {
    const std::vector<uint64_t> whole = Random(seed, false), asked = Random(seed, true);
    for (size_t i = 0; i < whole.size(); ++i, ++steps)
      if (whole[i] != asked[i]) { if (++wrong <= 5) std::printf("run %u: another state after resolve %zu\n", seed, i); break; }
  }
  const uint64_t random_left = g_count_leaves;
  // Steady frames: a scene, a half and a quarter of it and an interface, each resolved, taken and drawn again.
  g_sw = {}; g_count_leaves = g_count_asked = 0; g_handed.clear(); g_alias_pages.clear(); g_lut_pages.clear(); g_pass_state.pages_read_back = false; g_sasrt_table_epoch = 7;
  World &w = *new (g_room) World;
  for (int i = 0; i < 4; ++i) { HostSurface &s = w.s[i]; HostTexture &t = w.t[i]; s.width = t.width = t.alloc_width = i == 1 ? 640 : i == 2 ? 320 : 1280; s.height = t.height = t.alloc_height = i == 1 ? 360 : i == 2 ? 180 : 720; s.size_word = s.width - 1 | (s.height - 1) << 14; s.met_epoch = 7; }
  for (int f = 0; f < 100; ++f)
    for (int i = 0; i < 4; ++i) {
      if (w.t[i].handed_from) { UnhandQuietLocked(w.t[i]); w.t[i].held_current = true; ++w.s[i].generation; }
      ++w.s[i].writes; const d3d::TextureFetchConstant format{2};
      if (!Resolve(w.s[i], w.t[i], nullptr, &format, 0, 0, true)) ++wrong;
    }
  if (g_count_leaves != 400) std::printf("%llu of 400 steady resolves the short way\n", (unsigned long long)g_count_leaves), ++wrong;
  if (random_left < steps / 8) std::printf("only %llu of %llu random ones\n", (unsigned long long)random_left, (unsigned long long)steps), ++wrong;
  std::printf("%llu resolves by both ways, %llu of them left at once, %d wrong; steady: %llu of 400\n", (unsigned long long)steps, (unsigned long long)random_left, wrong, (unsigned long long)g_count_leaves);
  g_handed.clear(); w.~World();
  return wrong != 0;
}
'''

# Each test LeaveUsualLocked makes, left out (but the surface's own size: only a line of the log hangs on it here); and what it writes.
MUTANTS = [
    ('d->width != w || d->height != h || (dest_x | dest_y) != 0 || texels <= 1', 'd->height != h || (dest_x | dest_y) != 0 || texels <= 1'),
    ('d->height != h || (dest_x | dest_y) != 0 || texels <= 1', '(dest_x | dest_y) != 0 || texels <= 1'),
    ('(dest_x | dest_y) != 0 || texels <= 1 ||', 'texels <= 1 ||'),
    (' || texels <= 1 ||\n', ' ||\n'),
    ('      int64_t(texels) < PwMinTexels(pw) || d3d', '      d3d'),
    ('(source_rect->x1 | source_rect->y1) != 0 || ', ''),
    ('source_rect->x2 != int32_t(w) || ', ''),
    (' || source_rect->y2 != int32_t(h))))\n    return false;', ')))\n    return false;'),
    ('  if (!NothingToCarryLocked(s, pw) || !s->texture ||', '  if (!s->texture ||'),
    ('surface->bound_serial == g_pass_state.bind_serial && !Pw(pw, kPwViewSyncWrites)', '!Pw(pw, kPwViewSyncWrites)'),
    ('(surface->bound_serial == g_pass_state.bind_serial && !Pw(pw, kPwViewSyncWrites))', '(surface->bound_serial == g_pass_state.bind_serial)'),
    ('(surface->met_epoch == g_sasrt_table_epoch && !surface->met_others)', '(!surface->met_others)'),
    ('(surface->met_epoch == g_sasrt_table_epoch && !surface->met_others)', '(surface->met_epoch == g_sasrt_table_epoch)'),
    ('pw) || !s->texture || s->samples != plume::RenderSampleCount::COUNT_1 ||', 'pw) || s->samples != plume::RenderSampleCount::COUNT_1 ||'),
    ('s->samples != plume::RenderSampleCount::COUNT_1 ||\n      (u32(s->info_word) >> 16 & 3) != 0', '\n      (u32(s->info_word) >> 16 & 3) != 0'),
    ('(u32(s->info_word) >> 16 & 3) != 0 || ', ''),
    ('s->handover_lost || s->sasrt_fixed16)', 's->sasrt_fixed16)'),
    ('s->handover_lost || s->sasrt_fixed16)', 's->handover_lost)'),
    ('if (!d->texture || !d->render_target || d->host_format', 'if (!d->render_target || d->host_format'),
    ('if (!d->texture || !d->render_target || d->host_format', 'if (!d->texture || d->host_format'),
    ('d->host_format != s->format || d->dimension != TextureDimension::Tex2D || d->stacked ||\n      d->extra', 'd->dimension != TextureDimension::Tex2D || d->stacked ||\n      d->extra'),
    ('d->dimension != TextureDimension::Tex2D || d->stacked ||\n      d->extra', 'd->stacked ||\n      d->extra'),
    ('d->dimension != TextureDimension::Tex2D || d->stacked ||\n      d->extra', 'd->dimension != TextureDimension::Tex2D ||\n      d->extra'),
    ('      d->extra_levels != 0 || d->mip_levels != 1 || d->has', '      d->mip_levels != 1 || d->has'),
    ('d->mip_levels != 1 || d->has_stacked_alias ||', 'd->has_stacked_alias ||'),
    ('d->has_stacked_alias || !d->handover_seeded ||', '!d->handover_seeded ||'),
    ('!d->handover_seeded || !(d->scale == s->scale) ||', '!(d->scale == s->scale) ||'),
    ('d->alloc_width != s->scale.Size(w) || d->alloc_height != s->scale.Size(h) || !Res', 'd->alloc_height != s->scale.Size(h) || !Res'),
    ('d->alloc_height != s->scale.Size(h) || !Res', '!Res'),
    (' || !ResolveCopyFormatExact(s->format))\n    return false;\n  if (g_pass', ')\n    return false;\n  if (g_pass'),
    ('(detail::AliasPageFollowed(d->base_page) || (d->base_page && detail::LutAliasPage(d->base_page)))) [[unlikely]]', '(d->base_page && detail::LutAliasPage(d->base_page))) [[unlikely]]'),
    ('(detail::AliasPageFollowed(d->base_page) || (d->base_page && detail::LutAliasPage(d->base_page)))) [[unlikely]]', 'detail::AliasPageFollowed(d->base_page)) [[unlikely]]'),
    ('  if (d->resolve_signature == sig) [[unlikely]]', '  if (false)'),
    ('  if (dest_format && d->guest_format == GpuTextureFormat::Fmt8_8_8_8 && AliasSizeTaken(w, h))', '  if (false)'),
    ('  d->resolve_signature = sig;\n  d->resolve_lost = false;  // port 1067\n  CountPass', '  d->resolve_signature = sig;\n  CountPass'),
    ('  d->resolve_signature = sig;\n  d->resolve_lost = false;  // port 1067\n  CountPass', '  d->resolve_lost = false;  // port 1067\n  CountPass'),
    ('sasrt::gpu_round::On(sasrt::gpu_round::kHandoverSmaa) && ResolveKeepsTargetOn()', 'ResolveKeepsTargetOn()'),
    ('kHandoverSmaa) && ResolveKeepsTargetOn() &&', 'kHandoverSmaa) &&'),
    ('bit(kPwLeaveUsual, IsDeko3DSw() && ColorHandOverOn() &&', 'bit(kPwLeaveUsual, IsDeko3DSw() &&'),
    (' && REXCVAR_GET(renut_handover_test_lose) == 0 && g_ab', ' && g_ab'),
]


def main():
    draw, header, cache, rule = h.read('draw.cpp'), h.read('surfaces.h'), h.read('stream_cache_math.h'), h.read('resolve_alias_rule.h')
    status, out = h.program(code(draw, header, cache, rule), {})
    print(out.strip()[:3000])
    if status:
        sys.exit('leave_usual_test: failed')
    if '--mutants' in sys.argv:
        unseen = 0
        first = int(sys.argv[sys.argv.index('--from') + 1]) if '--from' in sys.argv else 0
        last = int(sys.argv[sys.argv.index('--to') + 1]) if '--to' in sys.argv else len(MUTANTS)
        for i, (a, b) in list(enumerate(MUTANTS))[first:last]:
            if draw.count(a) != 1:
                sys.exit('mutant %d: %d places' % (i, draw.count(a)))
            status, out = h.program(code(draw.replace(a, b), header, cache, rule), {})
            print('mutant %d: %s' % (i, 'does not compile: ' + out[:300] if status == 2 else 'seen' if status else 'NOT SEEN'), flush=True)
            unseen += status in (0, 2)
        if unseen:
            sys.exit('%d mutants not seen' % unseen)
    print('leave_usual_test: ok')


if __name__ == '__main__':
    main()
