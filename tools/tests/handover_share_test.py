#!/usr/bin/env python3
"""Port 1534 (renut_handover_share): textures resolved from the same content of a target keep its one image together; and port 1535
(renut_copy_shared_image): a copy over a whole target exchanges the images, a multisampled target resolves into one that can be exchanged. The
renderer's own functions (render/draw.cpp: the hand-over from the resolve to the take, the drawing out, the exchange, the forgetting;
render/surfaces.cpp SwapDepthImageLocked; render/surfaces.h struct DepthImage) against plain memory: random draws, clears, resolves,
exchanges, reads and textures made anew over targets of two sizes. Every read must see what the resolve saw; an image a texture
still shows must never be a target's; no image may go but through the deferred release; and in a steady frame none is made.
  python tools/tests/handover_share_test.py [--mutants [--from N] [--to M]]"""
import os
import subprocess
import sys
import tempfile

from run_bounded import run_bounded

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
RENDER = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'render')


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


def code(draw, surfaces, header, main=None, more=()):
    parts = [between(header, 'struct DepthImage {', 'struct HostSurface {'), '#include "mock.h"\n',
             between(header, 'struct SwapAliases {', 'extern SwapAliases'), 'SwapAliases g_swap_aliases;\n',  # port 1546 (swap_target_test.py)
             function(surfaces, '[[gnu::cold, gnu::noinline]] static void SwapAliasMovedLocked('),
             function(surfaces, '[[gnu::cold, gnu::noinline]] void SwapAliasLeaveLocked('),
             between(draw, 'uint64_t g_swap_presents', '// Port 1622 (host code round, 2026-12-27): out of'),
             function(draw, 'inline uint64_t HandedStamp('), function(surfaces, 'void SwapDepthImageLocked('),
             'enum PassBit : unsigned {' + between(draw, '\n  kPwMade,', '[[gnu::cold, gnu::noinline]] uint64_t PassWordMake();'), PASS_WORD,
             between(draw, 'struct HandedRef {', '[[gnu::always_inline]] inline void CountHanded('), between(draw, 'REXCVAR_DEFINE_BOOL(renut_handover_share,', '// Port 1174 (mf2_nx, MasaGratoR'),
             MIDDLE, between(draw, 'constexpr uint64_t kExchangeFrames', '[[gnu::noinline]] bool ResolveIntoImageLocked(')]
    for name in ('bool ColourLeavesLocked(', '[[gnu::noinline]] bool ResolveIntoImageLocked(', '[[gnu::noinline]] void UnhandQuietLocked(', 'void UnhandLocked(', 'bool MaterialiseLocked(', '[[gnu::noinline]] bool HeldBackLocked(', '[[gnu::always_inline]] inline void LeaveInTargetLocked(', 'bool HandOverResolveLocked(', '[[gnu::noinline]] bool HeldForTakeLocked(', 'bool TakeImageLocked(', 'void StaysHandedLocked(', 'bool ShareableLocked(',
                 'void ShareImageLocked(', 'bool RestorePossibleLocked(', 'void RestoreImageLocked(', 'void DepthHandOverBeforeBindLocked(', 'void HandOverManyLocked(',
                 '[[gnu::noinline]] bool RestoreExchangeLocked(',
                 'void DepthHandOverForgetLocked(', 'void DepthHandOverBeforeRetireLocked('):
        parts.append(function(draw, name))
    parts += more
    return PRELUDE + '\n'.join(parts) + (main or MAIN)


PRELUDE = r'''
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <random>
#include <string>
#include <utility>
#include <vector>
using u32 = uint32_t; using i32 = int32_t; using u8 = uint8_t;
static int failures = 0;
#define CHECK(c, ...) do { if (!(c)) { if (++failures <= 5) { std::printf("line %d: %s: ", __LINE__, #c); std::printf(__VA_ARGS__); std::printf("\n"); } } } while (0)
namespace plume { struct RenderTexture; }
static bool (*g_may_write)(const plume::RenderTexture *) = nullptr;
namespace plume {
enum class RenderTextureLayout { UNKNOWN, PRESENT, SHADER_READ, COPY_SOURCE, COPY_DEST, RESOLVE_SOURCE, RESOLVE_DEST };
enum class RenderFormat { UNKNOWN, A, B, R8G8B8A8_UNORM = A };
struct RenderSampleCount { enum { COUNT_0 = 0, COUNT_1 = 1, COUNT_4 = 4, COUNT_8 = 8 }; };
using RenderSampleCounts = uint32_t;
enum class RenderSwizzle : uint8_t { IDENTITY, ZERO, ONE, R, G, B, A };
struct RenderComponentMapping { RenderSwizzle r = RenderSwizzle::R, g = RenderSwizzle::G, b = RenderSwizzle::B, a = RenderSwizzle::A; };
struct RenderTextureView {};
struct RenderRect { int32_t left = 0, top = 0, right = 0, bottom = 0; RenderRect() = default; RenderRect(int32_t l, int32_t t, int32_t r, int32_t b) : left(l), top(t), right(r), bottom(b) {} };
struct RenderBox { int32_t left, top, right, bottom; RenderBox(int32_t l, int32_t t, int32_t r, int32_t b) : left(l), top(t), right(r), bottom(b) {} };
struct RenderTexture {
  static inline int made = 0, live = 0;
  void setName(const char *) {}
  int swap = -1;  // the swap chain's image it lies in (swap_target_test.py)
  uint64_t content = ~0ull; bool released = false; uint32_t width = 0; RenderFormat format = RenderFormat::UNKNOWN; RenderSampleCounts samples = 1;
  RenderTexture() { ++made; ++live; }
  ~RenderTexture() { --live; CHECK(released, "an image went while the GPU may use it"); }
};
struct RenderTextureCopyLocation { static RenderTexture *Subresource(RenderTexture *t) { return t; } };

struct RenderFramebuffer {};
struct RenderCommandList {
  void copyTextureRegion(RenderTexture *to, RenderTexture *from, uint32_t, uint32_t, uint32_t, const RenderBox *b) {
    if (!g_may_write) return;
    CHECK(g_may_write(to), "a copy into an image that is with the display"); CHECK(b->right == int32_t(to->width) && b->bottom == 64 && to->width == from->width && to->format == from->format, "not the whole image copied");
    to->content = from->content;
  }
  void resolveTextureRegion(RenderTexture *to, uint32_t x, uint32_t y, const RenderTexture *from, const RenderRect *r) {
    CHECK(to->samples == 1 && from->samples == 4 && to->width == from->width && to->format == from->format && !x && !y && r->right == int32_t(to->width) && r->bottom == 64, "a resolve of another kind");
    CHECK(!g_may_write || g_may_write(to), "a resolve into an image that is with the display");
    to->content = from->content;
  }
};
}
namespace rex::cvar { struct Lifecycle { static constexpr int kInitOnly = 0; }; }
struct Reg { Reg lifecycle(int) const { return {}; } };
#define REXCVAR_DEFINE_BOOL(n, d, ...) static bool FLAGS_##n = d; [[maybe_unused]] static const Reg reg_##n = Reg{}
#define REXCVAR_GET(n) FLAGS_##n
#define RGPU_INFO(...) ((void)0)
#define RGPU_WARN(...) ((void)0)
namespace fmt { template <class... A> std::string format(A &&...) { return {}; } }
static bool FLAGS_renut_handover_retry_failed = false, FLAGS_renut_handover_quarantine = true, FLAGS_renut_handover_seed_dest = true;
static int64_t FLAGS_renut_handover_min_texels = 0, FLAGS_renut_handover_test_lose = 0;
'''

MOCK = r'''
enum class TextureDimension { Tex2D, Tex3D };
struct Scale { uint32_t Size(uint32_t v) const { return v; } bool operator==(const Scale &) const = default; };
struct ClearRect { int32_t x1, y1, x2, y2; };
enum PassCount { kPassHandOvers, kPassHandOversWhole }; static uint64_t g_counts[2]; static void CountPass(PassCount c) { ++g_counts[c]; }
struct HostSurface {
  u32 guest_va = 0, format_word = 0, color_info_word = 0, info_word = 0;
  uint32_t width = 0, height = 0; Scale scale; bool depth = false, stencil_used = false;
  plume::RenderFormat format = plume::RenderFormat::A;
  plume::RenderSampleCounts samples = 1;
  std::unique_ptr<plume::RenderTexture> texture;
  plume::RenderTextureLayout layout = plume::RenderTextureLayout::UNKNOWN;
  uint64_t generation = 0, writes = 0, depth_kept_writes = 0, pp_strip = 0, pp_strip_writes = 0;
  plume::RenderRect pp_strip_rect{};
  std::unique_ptr<plume::RenderTextureView> sample_view, stencil_view;
  uint32_t sample_slot = 0, stencil_slot = 0, handed = 0, handover_lost = 0;
  std::vector<DepthImage::View> handover_views, handover_row_views;
  int8_t swap_index = -1; uint32_t swap_images = 0; uint64_t swap_frame = 0, swap_writes = 0;
  bool depth_dirty_tracked = false; uint64_t write_seq = 0, blur_draw_seq = 0;
  void DropSibling() {}  // (port 1621)
};
struct HostTexture {
  u32 guest_va = 0, base_page = 0; uint32_t width = 0, height = 0, alloc_width = 0, alloc_height = 0, mip_levels = 1, extra_levels = 0;
  Scale scale; TextureDimension dimension = TextureDimension::Tex2D; bool stacked = false;
  uint64_t own = ~0ull;  // the content of its own image
  std::unique_ptr<plume::RenderTexture> texture;
  uint64_t resolve_signature = 0; bool words_wanted = false, words_current = true; int32_t last_src[4] = {}; int32_t last_dest_x = 0, last_dest_y = 0;
  bool depth_resolved_clean = false;
  HostSurface *handed_from = nullptr; uint64_t handed_generation = 0, handed_writes = 0; bool handed_bound = false;
  std::shared_ptr<DepthImage> held; bool held_current = false, handed_color = false, handed_late = false;
  uint32_t handed_width = 0, handed_height = 0; struct { plume::RenderComponentMapping componentMapping; } view_desc;
  mutable uint64_t bumps = 0;
  bool handover_seeded = false, resolve_lost = false, cond_copy_seeded = false, cond_copy_open = false; uint64_t exchange_frame = 0;
};
void SwapDepthImageLocked(HostSurface &surface, DepthImage &image, bool lent = false);
namespace banjo::renut_gpu {
static int g_ab_off_plain = 0;
static bool DepthHandOverOn() { return true; } static bool ColorHandOverOn() { return true; } static bool SmaaOn() { return false; } static bool FxaaOn() { return false; } static bool TaaChosen() { return false; }
static bool Fixed16ClampOn() { return false; } static void CountColorNotLeft(int) {} static void CountHandOver(int) {}
}
namespace sasrt::gpu_round { constexpr int kHandoverSmaa = 0; static bool On(int) { return true; } }
namespace detail { static bool ReadbackDestination(HostTexture *) { return false; } static bool AliasPageFollowed(u32) { return false; } static bool LutAliasPage(u32) { return false; } }
static bool g_whole = false, g_stencil = false;  // (this step's: port 1622's off half; port 1179's key)
static bool DepthStencilOkKey() { return true; } static uint64_t DepthStamp(uint64_t a, uint64_t b) { return a - b; }
struct Pgr3Pending { HostTexture *from = nullptr; bool draw_ok = false; };
static HostSurface *g_pgr3_pending_surface = nullptr; static Pgr3Pending g_pgr3_pending; static uint64_t g_pgr3_post[8];
static void Pgr3PendingFillLocked(const plume::RenderRect *) {} static void Pgr3PendingDropLocked() {}
static plume::RenderRect ScaleRect(plume::RenderRect r, Scale) { return r; }
static bool HandOverSizeEnough(uint32_t, uint32_t, int64_t) { return true; }
static bool ResolveCopyPossible(const HostSurface *, const HostTexture *) { return true; }
static bool IsFixed16Surface(const HostSurface *) { return false; } static bool S4ep2ResolveClamp7e3On() { return false; } static bool S4ep2Is7e3Surface(const HostSurface *) { return false; }
struct Safety { uint64_t quarantined_targets = 0, drawn_quarantined = 0, drawn_seeding = 0, test_lost = 0; }; static Safety g_hos;
static void HandOverSafetyReport() {}
static bool IsDeko3DSw() { return true; }
static bool g_into_swap = false; static bool IntoSwapImageOn() { return g_into_swap; }  // port 1546
static bool RowHandOverLocked(HostSurface *, HostTexture *, const ClearRect &, i32, i32, bool) { return false; }
static bool SampleGridResolveWantedLocked(const HostSurface *, const HostTexture *) { return false; }
static bool DepthResolveLateOn() { return true; } static bool DepthResolveMayWaitLocked(HostSurface *, const HostTexture *, const ClearRect &, i32, i32) { return true; }
static bool g_all_late = false, g_room_given = false; static int g_room_asked = 0, g_room_refused = 0;  // (every depth resolve a late one, port 1281; no room for every third image)
static bool LateImageRoomLocked(const HostSurface &) { if (g_all_late && ++g_room_asked % 3 == 0) { ++g_room_refused; return false; } return g_room_given = true; }
static bool LogLimited(u32 &n, u32 most) { return n++ < most; }
static bool AsuraShadowDirtyRectOn() { return false; }
// Port 1342: FSR notes which image the scene's depth left with; the note must come before the images are swapped.
namespace fsr3 { static bool g_live = true; static void NoteTakenLocked(const HostSurface *, const std::shared_ptr<DepthImage> &image, uint32_t) { if (!image) { std::puts("FSR was told of no image"); std::exit(1); } } }
static void CondCopyOverwrittenLocked(HostTexture &) {}
static uint64_t g_texture_epoch = 0, g_handed_gen = 0, g_surface_epoch = 0, g_lookup_epoch = 0, g_frame = 0, g_generation = 1; static int g_materialise_cause = 0; static int g_images = 0;
static void TargetsStateChangedLocked() { ++g_surface_epoch; }  // port 1620
static bool g_quiet = false; static bool LentQuietLocked() { return g_quiet; }  // port 1884
static uint64_t TextureFrameLocked() { return g_frame; }
static void BumpTextureBindings(const HostTexture &t) { ++t.bumps; }
static void CountHanded(const HostTexture &, int) {}
static bool UiRedirectedLocked() { return false; }
struct Bound { plume::RenderFramebuffer *framebuffer = nullptr; }; static Bound g_bound;
struct Stats { plume::RenderCommandList list, *command_list = &list; u32 last_front_buffer = 0; std::unique_ptr<int> swap_chain; }; static Stats &State() { static Stats s; return s; }
namespace Video { static bool EnsureCommandListLocked() { return true; } }
void SwapAliasLeaveLocked(DepthImage &image);  // port 1546
static void RetireDepthImageLocked(DepthImage &image) { if (image.swap_index >= 0) SwapAliasLeaveLocked(image); if (image.texture) image.texture->released = true; image.texture.reset(); }
static bool g_poor = false;  // (no memory for every fourth image)
static bool MakeDepthImageLocked(const HostSurface &s, DepthImage &image) {
  CHECK(!g_all_late || !s.depth || g_room_given, "an image for a late resolve without asking for its room"); g_room_given = false;
  static int asked = 0;
  if (g_poor && ++asked % 4 == 0) return false;
  image.texture = std::make_unique<plume::RenderTexture>(); image.texture->width = s.width; image.texture->format = s.format; image.texture->samples = s.samples; image.generation = g_generation++; ++g_images;
  image.host_width = s.width; image.host_height = s.height; image.format = s.format; image.samples = s.samples; return true;
}
static void TransitionDepthImageLocked(DepthImage &, plume::RenderTextureLayout) {} static void TransitionSurfaceLocked(HostSurface *, plume::RenderTextureLayout) {}
constexpr u32 kPingPongCoverFlag = 0x100, kDepthKeptFlag = 0x200;
static bool DepthStencilOkOn() { return g_stencil; } static bool ClearKeepsDepth(u32 f) { return (f & 0x31) == 0x20; }
static uint64_t g_pingpong[8], g_pingpong_strips_same;
static bool PingPongWithin(const plume::RenderRect &, const plume::RenderRect &) { return false; }
static int DrawTakenEdgesLocked(HostSurface *, DepthImage &, const plume::RenderRect &, const plume::RenderRect &) { return 4; }
static bool CopySharedOn() { return banjo::renut_gpu::g_ab_off_plain == 0; } static bool RestoreExchangeWanted() { return false; } static bool MsResolveDrawOn() { return false; }
struct GuestDevice { struct Dev { struct { u32 DepthControl = 0; } m_ControlPacket; } d; const Dev &dev() const { return d; } };
struct DrawCall {}; struct ShaderRecord { uint64_t hash = 0; }; struct VertexDeclarationRecord {}; struct FloatConstants {}; struct Targets { HostSurface *colors[4] = {}; };
struct CoverVertex {}; struct CoverValue {}; constexpr int kCoverMost = 32; enum { kCopyExchanged, kCopyTexture, kCopyRefusals = 8 }; static HostTexture *g_copied = nullptr;
static struct { struct { void Left(const HostSurface *, const HostTexture *, uint64_t) {} } chain; } g_unseen; static bool UnseenOn() { return banjo::renut_gpu::g_ab_off_plain == 634; } static void UnseenBeforeReadLocked(DepthImage &) {}  // port 1538
static uint64_t g_noted[kCopyRefusals + 1]; static void NoteCopyLocked(const GuestDevice &, const DrawCall &, const ShaderRecord &, const ShaderRecord &, const Targets &, const HostTexture *, int why, int, const CoverVertex *, const CoverValue (*)[4]) { ++g_noted[why]; }  // port 1539
static int CopyExchangeTestLocked(const GuestDevice &, const DrawCall &, const ShaderRecord &, const ShaderRecord *, const VertexDeclarationRecord *, const u32 *, const Targets &t, const FloatConstants &, bool, HostTexture *&d, int &, CoverVertex *, CoverValue (*)[4]) {
  d = g_copied; return d->handed_from || d->width != t.colors[0]->width ? kCopyTexture : kCopyExchanged; }
static uint64_t g_restore_exchanges = 0, g_surface_write_seq = 0, g_blur_color_write_last = 0; static void EdramStencilNoteDrawLocked(const Targets &, int, u32, u32, int) {}
#define rexq(n) false
#define REXCVAR_QUERY(t, n) t(false)
namespace rex { template <class F> bool LatchedFlag(std::atomic<int8_t> &, F) { return false; } }
'''

PASS_WORD = r'''
static uint64_t PassWord() { return PwBit(kPwMade) | uint64_t(4097) << 32 | (g_into_swap ? PwBit(kPwIntoSwap) : 0u) | (g_whole ? PwBit(kPwHandOverWhole) : 0u); }
'''

MIDDLE = r'''
[[gnu::noinline]] void HandOverManyLocked(HostSurface *surface, const plume::RenderRect *clear_rect, u32 clear_flags, bool take);
static void LogDepthNotLeft(const HostSurface *, const HostTexture *, const ClearRect &, i32, i32, bool, bool) {}
static int g_drawn = 0;
static bool DrawHandedResolveLocked(HostSurface *source, HostTexture &d, const ClearRect &, bool) { ++g_drawn; d.texture->content = source->texture->content; return true; }
bool MaterialiseLocked(HostTexture &d, bool words); void UnhandLocked(HostTexture &d);
bool RestorePossibleLocked(const HostTexture &d, const HostSurface &s); void RestoreImageLocked(HostTexture &d, HostSurface &s);
'''

MAIN = r'''
static void (*g_before_clear)(HostSurface *, const plume::RenderRect &) = nullptr;  // swap_target_test.py
static void written(const HostSurface &s) { CHECK(!g_may_write || g_may_write(s.texture.get()), "a target is written whose image is with the display"); }
struct World {
  HostSurface s[5]; HostTexture t[12]; uint64_t is[5], it[12], next = 1;  // what each must hold
  bool lost[12] = {};  // its target was written behind the hand-over's back: it is to show its own image from the next time on
  World() {
    for (int i = 0; i < 5; ++i) {
      HostSurface &x = s[i]; x.samples = i == 4 ? 4 : 1; x.width = i == 3 ? 64 : 128; x.height = 64; x.depth = i == 2; x.format = i == 2 ? plume::RenderFormat::B : plume::RenderFormat::A;
      x.texture = std::make_unique<plume::RenderTexture>(); x.texture->width = x.width; x.texture->format = x.format; x.texture->samples = x.samples; x.generation = g_generation++; put(i);
    }
    for (int i = 0; i < 12; ++i) { t[i].texture = std::make_unique<plume::RenderTexture>(); it[i] = t[i].texture->content = next++; t[i].handover_seeded = true; size(i, 128); }
  }
  ~World() {
    for (HostTexture &x : t) { DepthHandOverForgetLocked(x); x.texture->released = true; }
    for (HostSurface &x : s) { CHECK(x.handed == 0, "a target still counts holders"); x.texture->released = true; }
  }
  void size(int i, uint32_t w) { t[i].width = t[i].alloc_width = w; t[i].height = t[i].alloc_height = 64; }
  void put(int i) { is[i] = s[i].texture->content = next++; }
  void draw(int i) { DepthHandOverBeforeBindLocked(&s[i], nullptr, 0); written(s[i]); is[i] = s[i].texture->content = next++; ++s[i].writes; }
  void whole(int i) { const plume::RenderRect r(0, 0, int32_t(s[i].width), 64); DepthHandOverBeforeBindLocked(&s[i], &r, 0x31); if (g_before_clear) g_before_clear(&s[i], r); written(s[i]); is[i] = s[i].texture->content = next++; ++s[i].writes; }
  void resolve(int i, int k) {
    if (t[k].width != s[i].width) { DepthHandOverForgetLocked(t[k]); size(k, s[i].width); shown[k] = nullptr; }  // (another texture)
    const ClearRect r{0, 0, int32_t(s[i].width), 64}; t[k].mip_levels = i == 2 && g_all_late ? 2 : 1;  // (not one the image can stand for)
    if (HandOverResolveLocked(&s[i], &t[k], r, 0, 0, false)) CHECK(i != 4, "a multisampled colour target was handed over");
    else if (t[k].exchange_frame && ResolveIntoImageLocked(&s[i], &t[k], r, 0, 0)) CHECK(i == 4 && t[k].held_current, "a resolve into an image of another kind");
    else { t[k].texture->content = s[i].texture->content; t[k].handover_seeded = true; ++g_drawn; }  // (drawn into its own image: port 1625)
    t[k].last_src[2] = int32_t(s[i].width); t[k].last_src[3] = 64;
    it[k] = is[i]; lost[k] = false;
  }
  void stencil(int i, bool clear) {  // a clear or a draw that writes the depth target's stencil alone
    const plume::RenderRect r(0, 0, int32_t(s[i].width), 64);
    if (clear) DepthHandOverBeforeBindLocked(&s[i], &r, 0x20); else DepthHandOverBeforeBindLocked(&s[i], nullptr, kDepthKeptFlag);
    for (const HostTexture &x : t) CHECK(x.handed_from != &s[i] || AsLeftLocked(x, &s[i]), "a lost resolve stays in its target's image");
    ++s[i].writes; ++s[i].depth_kept_writes;
  }
  void unseen(int i) { for (int k = 0; k < 12; ++k) lost[k] |= t[k].handed_from == &s[i]; is[i] = s[i].texture->content = next++; ++s[i].writes; }
  // Port 1884: what the epoch of the targets promises (another image only with another epoch), and that a drawing out from a taken image
  // leaves it alone, whichever way.
  uint64_t told = 0, looks = 0; const plume::RenderTexture *had[5] = {}; uint64_t gen[5] = {};
  void epochs(const char *what, bool lent) {
    if (told == g_surface_epoch && had[0]) for (int i = 0; i < 5; ++i) CHECK(had[i] == s[i].texture.get() && gen[i] == s[i].generation, "after %s target %d has another image and nobody was told", what, i);
    if (lent && g_quiet) { ++g_lent; CHECK(told == g_surface_epoch && looks == g_lookup_epoch, "after %s every surface is looked up again", what); }
    told = g_surface_epoch; looks = g_lookup_epoch;
    for (int i = 0; i < 5; ++i) had[i] = s[i].texture.get(), gen[i] = s[i].generation;
  }
  static inline int g_lent = 0;
  uint64_t sees(int k) { return t[k].handed_from ? t[k].handed_from->texture->content : t[k].held_current ? t[k].held->texture->content : t[k].texture->content; }
  void exchange(int i, int k) {  // the target is drawn over whole with the texture
    if (lost[k] || s[i].depth || s[i].samples != 1) return;
    g_copied = &t[k]; Targets to; to.colors[0] = &s[i]; ShaderRecord shader;
    const auto noted = [] { uint64_t n = 0; for (const uint64_t v : g_noted) n += v; return n; };
    const uint64_t before = noted(), exchanged = g_noted[kCopyExchanged]; const bool on = CopySharedOn();
    const bool done = RestoreExchangeLocked({}, {}, shader, &shader, nullptr, nullptr, to, {});
    CHECK(noted() == before + on && (g_noted[kCopyExchanged] == exchanged + 1) == done, "a copy's answer is not told once");  // port 1539
    if (done) { is[i] = it[k]; return; }
    whole(i); is[i] = s[i].texture->content = sees(k); ++copied;  // drawn
  }
  int copied = 0;
  const plume::RenderTexture *shown[12] = {}; const void *within[12] = {}; uint64_t bumps[12] = {};  // (null: made anew)
  void forget(int k) { shown[k] = nullptr; DepthHandOverForgetLocked(t[k]); it[k] = t[k].texture->content = next++; lost[k] = false; }
  void bindings(const char *what) {  // a texture that shows another image has had its kept answers dropped; the list is the textures' own
    size_t listed = 0;
    for (int k = 0; k < 12; ++k) {
      const plume::RenderTexture *now = t[k].handed_from ? t[k].handed_from->texture.get() : t[k].held_current ? t[k].held->texture.get() : t[k].texture.get();
      const void *in = t[k].handed_from ? static_cast<const void *>(t[k].handed_from) : t[k].held_current ? static_cast<const void *>(t[k].held.get()) : &t[k];
      const bool same = (now == shown[k] && in == within[k]) || !shown[k];  // (the image itself, and whose it is: its layout is kept there)
      CHECK(same || t[k].bumps != bumps[k], "after %s texture %d shows another image behind its bindings' back", what, k);
      shown[k] = now; within[k] = in; bumps[k] = t[k].bumps; listed += t[k].handed_from != nullptr;
    }
    CHECK(g_handed.size() == listed, "after %s %zu on the list, %zu left", what, g_handed.size(), listed);
    for (const auto &[d, target] : g_handed) CHECK(d->handed_from == target, "after %s the list names another target", what);
  }
  void check(const char *what) {
    bindings(what);
    for (int k = 0; k < 12; ++k)
      if (lost[k] && !t[k].handed_from) { CHECK(!t[k].held_current, "after %s a lost resolve took an image", what); it[k] = t[k].texture->content; lost[k] = false; }
    for (int k = 0; k < 12; ++k) if (!lost[k]) CHECK(sees(k) == it[k], "after %s texture %d shows %llu, not %llu", what, k, (unsigned long long)sees(k), (unsigned long long)it[k]);
    for (int i = 0; i < 5; ++i) CHECK(s[i].texture->content == is[i], "after %s target %d holds another picture", what, i);
    for (int i = 0; i < 5; ++i) CHECK(s[i].texture->width == s[i].width && s[i].texture->format == s[i].format && s[i].texture->samples == s[i].samples, "after %s target %d has another's image", what, i);
    for (int k = 0; k < 12; ++k) {
      if (!t[k].held) continue;
      uint32_t with = 0; for (int j = 0; j < 12; ++j) with += t[j].held == t[k].held;
      CHECK(t[k].held->sharers == with - 1, "after %s an image of %u textures counts %u", what, with, t[k].held->sharers + 1);
      for (int j = 0; j < 12; ++j) CHECK(j == k || t[j].held != t[k].held || (t[j].held_current && t[k].held_current), "after %s a shared image is somebody's spare", what);
    }
  }
};
int main() {
  std::mt19937 rng(1534);
  for (int run = 0; run < 4000; ++run) {
    banjo::renut_gpu::g_ab_off_plain = 0;
    World w; g_poor = run % 4 == 1; g_all_late = run % 4 == 3;
    const bool unseen = run % 4 == 2;
    for (int n = 0; n < 200; ++n) {
      const int i = int(rng() % 5), k = int(rng() % 12), op = int(rng() % 16); const char *what = "a draw";
      const bool lent = op == 12 && w.t[k].held_current; w.epochs(what, false); g_quiet = rng() % 4 != 0;
      if (rng() % 40 == 0) { static const int off[3] = {0, 633, 634}; banjo::renut_gpu::g_ab_off_plain = off[rng() % 3]; }
      if (rng() % 30 == 0) g_frame += rng() % 900;
      g_whole = rng() % 2; g_stencil = rng() % 4 != 0;
      if (op < 3) w.draw(i);
      else if (op < 7) { if (i == 2 && rng() % 3 == 0) w.stencil(i, rng() % 2), what = "a write of the stencil"; else w.whole(i), what = "a whole clear"; }
      else if (op < 12) w.resolve(i, k), what = "a resolve";
      else if (op < 13) { if (w.t[k].handed_from || w.t[k].held_current) MaterialiseLocked(w.t[k], false); what = "a drawing out"; }
      else if (op < 15) w.exchange(i, k), what = "an exchange";
      else if (unseen && rng() % 4 == 0) w.unseen(i), what = "a write nobody told of";
      else w.forget(k), what = "a texture made anew";
      w.check(what); w.epochs(what, lent);
    }
  }
  CHECK(World::g_lent > 3000, "only %d drawn out from an image lent", World::g_lent);
  CHECK(g_room_asked > 1000 && g_room_refused > 300, "room asked for %d images, refused for %d", g_room_asked, g_room_refused); g_all_late = false;
  const int random_draws = g_drawn; g_poor = g_whole = false; g_stencil = true;
  CHECK(g_counts[0] > 30000 && g_counts[1] > 30000, "%llu hand-overs the short way, %llu whole", (unsigned long long)g_counts[0], (unsigned long long)g_counts[1]);
  // Steady frames: a shadow target resolved into two textures and cleared (one drawn out a frame before), and a scene whose last pass
  // copies it into another target, resolved and cleared (the copy's source stays with the front buffer).
  int made[2], drawn[2], copied[2];
  for (int on = 0; on < 2; ++on) {
    banjo::renut_gpu::g_ab_off_plain = on ? 0 : 633;
    World w; int made0 = 0, drawn0 = 0;
    for (int f = 0; f < 700; ++f, ++g_frame) {
      if (f == 100) made0 = g_images, drawn0 = g_drawn;
      w.draw(2); w.resolve(2, 0); w.resolve(2, 1); w.whole(2);
      w.draw(0); w.resolve(0, 2); w.whole(0); w.whole(1); w.exchange(1, 2); w.resolve(1, 3); w.whole(1); w.check("a steady frame");
    }
    made[on] = g_images - made0, drawn[on] = g_drawn - drawn0, copied[on] = w.copied;
  }
  // The same scene multisampled, its target used twice a frame (the scene, then the interface over a copy of it), and frames without the copy.
  int msmade = 0, mscopied = 0, msdrawn = 0; uint64_t into = 0;
  banjo::renut_gpu::g_ab_off_plain = 0;
  {
    World w; int made0 = 0, drawn0 = 0, copied0 = 0;
    for (int f = 0; f < 700; ++f, ++g_frame) {
      if (f == 100) made0 = g_images, drawn0 = g_drawn, copied0 = w.copied, into = g_resolves_into_image;
      w.draw(4); w.resolve(4, 2); w.whole(4); w.whole(1); w.draw(4); w.resolve(4, 2); w.whole(4); w.exchange(1, 2); w.resolve(1, 3); w.whole(1); w.check("a steady multisampled frame");
    }
    msmade = g_images - made0, msdrawn = g_drawn - drawn0, mscopied = w.copied - copied0, into = g_resolves_into_image - into;
    const uint64_t before = g_resolves_into_image;
    for (int f = 0; f < 50; ++f, ++g_frame) { w.draw(4); w.resolve(4, 2); w.whole(4); w.check("a frame without the copy"); }
    CHECK(g_resolves_into_image - before == kExchangeFrames, "%d resolves into an image after the last copy", int(g_resolves_into_image - before));
  }
  {  // eight textures with an image each, then all resolved from one picture: seven images put aside, four kept
    World w;
    for (int k = 0; k < 8; ++k) w.draw(0), w.resolve(0, k), w.whole(0);
    for (int k = 0; k < 8; ++k) w.resolve(0, k);
    w.whole(0); w.check("eight resolves of one picture");
    CHECK(g_put_aside.size() == kPutAsideMost, "%d images put aside", int(g_put_aside.size()));
  }
  while (!g_put_aside.empty()) DropAsideLocked();
  CHECK(plume::RenderTexture::live == 0, "%d images left", plume::RenderTexture::live);
  CHECK(made[1] == 0 && made[0] == 0, "%d and %d images made in 600 steady frames", made[0], made[1]);
  CHECK(drawn[0] == 600 && drawn[1] == 0, "%d and %d resolves drawn out in 600 steady frames", drawn[0], drawn[1]);
  CHECK(copied[0] == 700 && copied[1] == 0, "%d and %d copies drawn in 700 steady frames", copied[0], copied[1]);
  CHECK(msmade == 0 && msdrawn == 0 && mscopied == 0 && into == 1200, "multisampled: %d images made, %d resolves and %d copies drawn, %d resolves into an image", msmade, msdrawn, mscopied, int(into));
  CHECK(g_images_shared > 5000 && random_draws > 20000, "%llu shared, %d drawn", (unsigned long long)g_images_shared, random_draws);
  std::printf("%llu images shared, copies in 600 steady frames: %d before, %d now; %d wrong\n", (unsigned long long)g_images_shared, drawn[0], drawn[1], failures);
  return failures != 0;
}
'''

MUTANTS = [
    ('    if (d.handed_late && !LateImageRoomLocked(s))\n      return false;  // drawn before the clear (DepthHandOverBeforeBindLocked)\n', ''),
    ('  --d.held->sharers;\n  d.held.reset();\n', '  --d.held->sharers;\n'),
    ('  ++d.held->sharers;\n', ''),
    ('d.held->texture && !d.held->sharers &&', 'd.held->texture &&'),
    ('AsLeftLocked(d, &s) && d.handed_color', 'd.handed_color'),
    ('image.host_width == s.scale.Size(s.width) && ', ''),
    ('image.format == s.format &&', 'true &&'),
    ('  PutAsideLocked(std::move(d.held));\n', '  d.held.reset();\n'),
    ('  if (g_put_aside.size() >= kPutAsideMost)\n    DropAsideLocked();\n', '  if (g_put_aside.size() >= kPutAsideMost)\n    g_put_aside.erase(g_put_aside.begin());\n'),
    ('    if (taken)\n      ShareImageLocked(*d, *taker);\n', '    if (true)\n      ShareImageLocked(*d, *taker);\n'),
    ('    LeaveSharedLocked(d);  // port 1534\n    d.words_current', '    d.words_current'),
    ('  d.held_current = false;\n  LeaveSharedLocked(d);  // port 1534\n', '  d.held_current = false;\n'),
    ('  d->held_current = false;\n  LeaveSharedLocked(*d);  // port 1534\n', '  d->held_current = false;\n'),
    ('  if (!d.held)\n    d.held = TakeAsideLocked(s);  // port 1534\n', ''),
    ('  if (d->held && !ImageFitsLocked(*d->held, single)) {\n    RetireDepthImageLocked(*d->held);\n    d->held.reset();\n  }\n', ''),
    ('  if (!d->held)\n    d->held = TakeAsideLocked(single);\n', ''),
    ('  d->held->unseen = false;  // port 1538\n  d->held_current = true;\n', '  d->held->unseen = false;  // port 1538\n'),
    ('      s->samples == plume::RenderSampleCount::COUNT_1 || src.x1 != 0 ||', '      src.x1 != 0 ||'),
    ('d->handed_color = true;\n  d->handed_late = false;\n  d->handed_width', 'd->handed_width'),
    ('      d->exchange_frame = TextureFrameLocked() + 1;  // port 1535: its next', '      ;  // port 1535: its next'),
    ('  RestoreImageLocked(*d, c);\n  d->exchange_frame = TextureFrameLocked() + 1;  // port 1535\n', '  RestoreImageLocked(*d, c);\n'),
    ('  if (c.handed) {  // what the target holds now goes to its holders', '  if (false) {  // what the target holds now goes to its holders'),
    ('  g_blur_color_write_last = g_surface_write_seq;\n  d->handed_writes = HandedStamp(&c);\n', '  g_blur_color_write_last = g_surface_write_seq;\n'),
    # port 1622
    ('    if (g_handed[i].texture == &d) {\n', '    if (g_handed[i].target == d.handed_from) {\n'),
    ('  g_handed.push_back({&d, s});\n', '  g_handed.push_back({&d, nullptr});\n'),
    ('  if (surface->handed == 1 && !cover_draw', '  if (surface->handed && !cover_draw'),
    ('      if (!take || same) [[likely]] {\n', '      if (true) {\n'),
    ('        if (!take && same && surface->depth', '        if (!take && surface->depth'),
    ('!d->words_wanted && DepthStencilOkOn() &&\n            (clear_rect ?', '!d->words_wanted && DepthStencilOkOn() ||\n            (clear_rect ?'),
    ('        else if (!take || !TakeImageLocked(*d, *surface))\n', '        else if (!take)\n'),
    (' || !ImageFitsLocked(*d.held, s)) &&  // (port 1546)', ') &&  // (port 1546)'),
    ('  return s->generation == d.handed_generation && HandedStamp(s) == d.handed_writes;\n', '  return s->generation == d.handed_generation;\n'),
    ('  d.held_current = true;\n  ++g_texture_epoch;\n  BumpTextureBindings(d);  // banjo-nx (2026-10-27)\n  CountHanded(d, 2);\n  return true;', '  d.held_current = true;\n  ++g_texture_epoch;\n  CountHanded(d, 2);\n  return true;'),
    # port 1884
    ('  SwapDepthImageLocked(s, *d.held);\n  d.held->pp_strip = leaving;', '  SwapDepthImageLocked(s, *d.held, true);\n  d.held->pp_strip = leaving;'),
    ('  const bool ok = DrawHandedResolveLocked(&image, d, src, words);\n  SwapDepthImageLocked(image, *d.held, true);', '  const bool ok = DrawHandedResolveLocked(&image, d, src, words);\n  SwapDepthImageLocked(image, *d.held);'),
    # port 1625: as it was (a drawn resolve into a texture that had taken an image told no bindings)
    ('        ++g_texture_epoch;\n        BumpTextureBindings(*d);\n      } else {\n        MaterialiseLocked(*d, false);', '      } else {\n        MaterialiseLocked(*d, false);'),
]


def program(source, headers):
    """Compiles and runs it: (0: it says all is well, 1: not, 2: it does not compile), what it printed."""
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in headers.items():
            open(os.path.join(tmp, name), 'w', encoding='utf-8').write(text)
        path, exe = os.path.join(tmp, 'share.cpp'), os.path.join(tmp, 'share.exe')
        open(path, 'w', encoding='utf-8').write(source)
        env = dict(os.environ, PATH=os.path.dirname(CLANG) + os.pathsep + os.environ['PATH'])
        r = subprocess.run([CLANG, '-std=c++20', '-O1', '-static', '-w', path, '-o', exe], capture_output=True, text=True, env=env)
        if r.returncode:
            return 2, r.stderr[:3000]
        return run_bounded([exe], env=env)


def run(draw, surfaces, header, **how):
    return program(code(draw, surfaces, header, **how), {'mock.h': MOCK})


def main():
    draw, surfaces, header = read('draw.cpp'), read('surfaces.cpp'), read('surfaces.h')
    status, out = run(draw, surfaces, header)
    print(out.strip())
    if status:
        sys.exit('handover_share_test: failed')
    if '--mutants' in sys.argv:
        unseen = 0
        first = int(sys.argv[sys.argv.index('--from') + 1]) if '--from' in sys.argv else 0
        last = int(sys.argv[sys.argv.index('--to') + 1]) if '--to' in sys.argv else len(MUTANTS)
        for i, (a, b) in list(enumerate(MUTANTS))[first:last]:
            if draw.count(a) != 1:  # (the mutants' places are the ones the program has)
                sys.exit('mutant %d: %d places' % (i, draw.count(a)))
            status, out = run(draw.replace(a, b), surfaces, header)
            print('mutant %d: %s' % (i, 'does not compile: ' + out[:300] if status == 2 else 'seen' if status else 'NOT SEEN'), flush=True)
            unseen += status in (0, 2)
        if unseen:
            sys.exit('%d mutants not seen' % unseen)
    print('handover_share_test: ok')


if __name__ == '__main__':
    main()
