#!/usr/bin/env python3
"""Port 1801, its second part (renut_state_objects): the draws of a scene in tiles, held in a row or with a copy of the whole device, find their
state's object, and never another's.

The first form found none on the console: a scene in tiles was refused whole, and a draw with a copy of the whole device (Begin*Vertices) marks
every field, one of which no name held. The PC has no fast draws, so neither showed. Here the program's own code runs on a made-up game:
the device's fields (render/draw.h, d3d.h), the row's delta taken into the renderer's copy (backend/queued.cpp TakeDelta, as DrawUsualDelta and
port 1823's rows do) and the whole copy (WholeForDraw), the tiles (render/draw.cpp SetTilesLocked, TilesMovedLocked, PredicatedTile), the draw's
way (DrawStateLocked) and all of render/state_objects.inl that asks, names, finds and makes; only the draw itself, the renderer's records and what is
bound are stand-ins. Frames of the same draws come back in and out of tiles, in one tile, in two and in all; the tiles' rects move (also to as many
others, with no draw in between), replays cut the predication, records go. At every draw from an object its answers must be what the model says
for the device as the game had it at the call; most of the draws with other fields must be found, those of a whole copy too; and what is refused
is counted by its reason. Then the program broken in seven ways must be noticed.

Port 1892 (renut_state_passes): the same game with passes between its draws, once with the switch off and once on: clears, resolves (which leave a
target for sampling, or a resolve in its image), new lists, a surface built again behind the same words, a depth restore due, fills that bind
buffers of their own, geometry that ends the list, composites with and without passes of their hook's, and pixel shaders of a game's effects
(port 1896), of which a mix's covering passes are counted down to the next one the full path looks at, whoever draws them. RestateTargetsLocked, RestateBehindPassLocked,
StateTakenUpLocked and SteadyPassedLocked are the program's; at every draw what is bound, which epochs its textures are of and how often its
hook ran must be what the model says; with the switch on nearly all the draws behind a pass must be found. And it broken in thirteen ways.

Port 1894 (renut_fast_after_hook): the same once more, the kept state staying behind the passes of a composite's hook (HookPassedLocked), which leave
other targets, a pipeline and a layout of their own bound, images in other layouts without a word, and at times other targets behind the same words
(the redirect), before or behind the kept state's being stored (the fast way's and the whole way's order). Broken in three ways.

Port 1897 (renut_state_before_hook): a game with a composite whose hook runs passes behind every draw. Its object is made in front of the hook (the
program's own lines of HookedDrawnLocked); made behind it, as before, there is none.

    python tools/tests/state_object_row_test.py        (needs a host C++ compiler; skipped without)
"""
import concurrent.futures as futures
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu/'

TEST = r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <deque>
#include <format>
#include <map>
#include <memory>
#include <numeric>
#include <random>
#include <string>
#include <utility>
#include <vector>
#include "renut_engine/gpu/d3d/d3d.h"
#include "renut_engine/gpu/line_compare.h"
#include "renut_engine/gpu/render/draw_epochs.h"
#include "renut_engine/gpu/render/state_object.h"
#include "renut_engine/gpu/render/steady_draw_rule.h"
namespace fmt { using std::format; }
#define RGPU_INFO(...) ((void)0)
#include <atomic>
#include <string_view>
#include "rex/latched_switch.h"
bool g_rebinds = false;       // tt_steady_rebinds: in the runs 2 to 4
#define REXCVAR_GET(x) (g_rebinds && std::string_view(#x) == "tt_steady_rebinds")
namespace rex::cvar { enum class Lifecycle { kInitOnly }; struct Defined { int lifecycle(Lifecycle) const { return 0; } }; }
#define REXCVAR_DEFINE_BOOL(name, ...) static const int name##_defined = rex::cvar::Defined()
int g_fail = 0;
void Check(bool ok, const char *what) {
  if (!ok && g_fail++ < 8)
    std::printf("WRONG %s\n", what);
}
namespace banjo::renut_gpu { extern int g_ab_off_plain; inline bool TtAbOn(int n) { return g_ab_off_plain < 100000 || (g_ab_off_plain != 100000 && g_ab_off_plain != n && g_ab_off_plain != n / 100 * 100); } }
inline int AbOfKept() { return banjo::renut_gpu::g_ab_off_plain < 100000 ? banjo::renut_gpu::g_ab_off_plain : 0; }
namespace banjo::renut_gpu::record { inline bool InlineOps(const void *) { return true; } }
namespace banjo::renut_gpu {
enum : unsigned { kDwFastDraw, kDwFastDrawTail, kDwEntry, kDwCount };
struct { uint64_t w[kDwCount] = {}; } g_draw_switches;
int g_ab_off_plain = 0;
std::atomic<int> g_ab_off{0};
}  // namespace banjo::renut_gpu
namespace plume {
struct RenderShader {};
struct RenderPipeline {};
struct RenderFramebuffer {};
struct RenderCommandList {};
enum class RenderTextureLayout { SHADER_READ, COLOR_WRITE, DEPTH_WRITE };
void Deko3DPrefetchPipeline(const RenderPipeline *) {}
}  // namespace plume
namespace renut::gpu {
namespace native { bool g_occlusion_query_open = false; }
namespace fsr3 { bool g_live = false; }
DrawEpochs g_draw_epochs;
@FIELDS@
struct DrawCall { u32 primitive = 0, own_declaration = 0; bool tessellation = false; const u8 *up_vertices = nullptr; };
struct ReplayConstants { int replay = 1; };
struct ClearRect { i32 x1, y1, x2, y2; };
struct GuestDevice {
  const u8 *p;
  explicit GuestDevice(const u8 *device) : p(device) {}
  bool valid() const { return p != nullptr; }
  const d3d::Device &dev() const { return *reinterpret_cast<const d3d::Device *>(p); }
  u32 U32(u32 at) const { u32 w; std::memcpy(&w, p + at, 4); return __builtin_bswap32(w); }
};
// ---- the renderer's side of the queue (backend/queued.cpp)
constexpr u32 kDeltaVertexF = u32(offsetof(d3d::Device, m_Constants) + offsetof(d3d::Constants, VertexShaderF));
constexpr u32 kDeltaPixelF = u32(offsetof(d3d::Device, m_Constants) + offsetof(d3d::Constants, PixelShaderF)), kDeltaTailBegin = kDeltaPixelF + 256 * 16;
constexpr u32 kDeltaUnitBytes = 64, kDeltaHeadChunks = kDeltaVertexF / kDeltaUnitBytes;
constexpr u32 kDeltaTailBytes = d3d::kDeviceSnapshotSize - kDeltaTailBegin;
constexpr u32 kDeltaChunks = kDeltaHeadChunks + (kDeltaTailBytes + kDeltaUnitBytes - 1) / kDeltaUnitBytes;
@OFFSETS@
@PARTS@
@DIFFER@
@MASKFIELDS@
@SHORTCOPY@
@HEADER@
struct { bool valid = false; uint64_t last_seq = 0, chunks[2] = {}; u32 fields = 0; } g_chain_resume;
uint64_t g_chain_seq = 0, g_chain_vs_dirty = 0, g_chain_ps_dirty = 0;
std::atomic<uint64_t> g_word_fields_deltas{0}, g_resume_wholes{0};
alignas(64) u8 g_delta_device[16384];
bool g_resume_verify_have = false;
void ClearChainHint() { g_chain_hint.seq = 0, g_chain_hint.fields = kFieldsAll; }
bool ChainResumeOn() { return false; }
bool DeltasVerifyOn() { return false; }
void WholeAgainstChain(const u8 *, const u8 *, uint64_t *, u32 &) {}
void ResumeVerifyWhole(const u8 *, bool) {}
@TAKE@
@WHOLE@
// ---- the renderer
struct ViewportState { u64 number = 0; };
struct KeyHot { static constexpr u32 kNotePointSprite = 1; u32 notes = 0, color_mask = 15, depth_control = 6; };
struct Scale { u32 code = 1; float Factor() const { return float(code); } bool operator==(const Scale &) const = default; };
struct ShaderRecord { u64 hash = 0; int copies_fetch = -1; bool unseen = false; u32 unread_ask = 0, draw_summary = 0; };
struct VertexDeclarationRecord { u64 layout_hash = 0; };
struct HostSurface { u32 color_info_word = 0, handed = 0; plume::RenderTextureLayout layout = plume::RenderTextureLayout::COLOR_WRITE; Scale scale; u64 write_seq = 0; };
struct HostTexture { plume::RenderTextureLayout layout = plume::RenderTextureLayout::SHADER_READ; };
struct DepthImage { plume::RenderTextureLayout layout = plume::RenderTextureLayout::SHADER_READ; };
struct BindEffects { HostTexture *transition[2] = {}; HostSurface *handover_surface = nullptr; DepthImage *handover_image = nullptr; };
struct Targets {
  u32 width = 0, height = 0, guest_width = 0, guest_height = 0, color_count = 0;
  Scale scale;
  HostSurface *colors[4] = {}, *depth = nullptr;
  bool depth_dropped = false, depth_kept_smaller = false, depth_larger = false;
};
struct SpecKeep { bool valid = true, bound_fetches = false; mutable uint16_t used_frame = 0; u64 answers_gen = 1; u32 dims_epoch = 0; const void *vs_entry = nullptr, *ps_entry = nullptr; u32 fetches = 0, scalars[4] = {}, quads[4] = {}; };
struct PipelineKey { const u32 *blend_control = nullptr; };
struct FastPipeline {
  PipelineKey key;
  plume::RenderPipeline *pipeline = nullptr;
  uint64_t rs_epoch = 0, layout_hash = 0, spec_gen = 0;
  u32 misc = 0, generation = 1;
  const void *vs = nullptr, *ps = nullptr;
  const SpecKeep *spec_keep = nullptr;
  bool provisional = false;
  u8 stamp = 0;
};
FastPipeline g_fast_pipelines[1];
u32 g_fast_pipeline_generation = 1;
struct FastState {
  uint64_t surface_epoch = 0, framebuffer_epoch = 0, texture_epoch = 0, depth_epoch = 0, layout_epoch = 0, handed_none_gen = 0, texture_frame = 0, spec_held_dims = 0;
  uint64_t steady_seq = 0, seq = 0, steady_armed = 0, steady_ft = 0, steady_packet_key = 0, steady_bound[4] = {}, sasrt_write_seq = 0;
  uint64_t rs_epoch = 0, viewport_made = 0, steady_chunks[2] = {}, steady_vs_groups = 0, steady_ps_groups = 0, key_spec_answers = 0;
  size_t viewport_tiles = 0;
  uint64_t bind_layout_epoch = 0;
  ShaderRecord *vs = nullptr, *ps = nullptr, *steady_ps = nullptr;
  u32 steady_vertex = 0;
  bool steady_alpha = false;
  const VertexDeclarationRecord *declaration = nullptr;
  const u32 *shader_strides = nullptr;
  plume::RenderShader *host_vs = nullptr, *host_ps = nullptr;
  plume::RenderPipeline *pipeline = nullptr;
  const plume::RenderFramebuffer *bound_framebuffer = nullptr;
  const void *spec_held_keep = nullptr, *key_spec_keep = nullptr;
  const PipelineKey *kp = nullptr, *key_spec_kp = nullptr;
  BindEffects fx[32];
  KeyHot kp_hot;
  ViewportState viewport;
  Targets targets;
  u32 targets_name = 0, viewport_predication = 0, texture_mask = 0, draw_texture_mask = 0, vp_serial = 0, profile_label = 0, alpha_test_func = 7, key_misc = 0, rs_sig[8] = {},
      target_words[5] = {};
  u8 steady_primitive = 0, steady_headers = 0, steady_restate = 0, steady_base = 0;
  bool valid = false, hooked = false, target_words_valid = false, rs_sig_valid = true, steady_split = false, steady_timed = false, depth_only = false,
       steady_depth_writes = true, steady_depth_restore = true, vs_texture_fetch = false, steady_fetch = false, fetch_kept = false, declaration_from_va = false, blend_used = false,
       export_none = false, textures_valid = true, tex_bytes_valid = true;
};
FastState g_fast_single;
constexpr u8 kSteadyNotMade = 0xFE, kRestateAsk = 0, kRestateYes = 1, kRestateNo = 2, kRestatePassed = 3;
struct { uint64_t seq = 0; } g_viewport_reuse;
struct Shared { u32 tessellation[4] = {}; u32 alpha_threshold = 0; float resolution_scale = 0, pad_1352[2] = {}; u64 memexport_address = 0; } g_draw_sc;
using SharedConstants = Shared;
template <class A, class B> void SetShared(Shared &, A &a, const B &b) { a = b; }
auto &DrawSharedLocked() { return g_draw_sc; }
struct { bool AnyLeft() const { return left; } bool left = false; } g_draw_sc_track;
struct Bound {
  uint64_t generation = 1; const plume::RenderFramebuffer *framebuffer = nullptr; const plume::RenderPipeline *pipeline = nullptr;
  bool layout = false, pushed_ubos = false, shared_words_set = false, pushed_shared_valid = false; u32 viewport_serial = 1;
  bool viewport_set = true;
  const void *memexport = nullptr; u64 memexport_address = 0;
} g_bound;
struct VideoState { bool list_open = true; u32 list_generation = 1; plume::RenderCommandList *command_list = nullptr; } g_state;
VideoState &State() { return g_state; }
struct { bool active = false; } g_uip;
struct { u32 target_va = 0; } g_cube_half;
struct { const void *target = nullptr; } g_smaa_strips;
bool AnotherStripLocked(const u8 *) { return false; }  // (no strips here)
bool StripsKeepStateOn() { return true; }
bool StatePrimitiveOn() { return true; }
namespace Video {
struct Ring { size_t CurrentChunk() const { return 0; } } ring;
Ring &UploadsLocked() { return ring; }
u32 TextureSlotDimsEpochLocked() { return u32(g_texture_slot_dims_epoch); }
bool EnsureCommandListLocked() { g_state.list_open = true, ++g_state.list_generation; return true; }
u32 GuestDevice() { return 0x40000000; }
}  // namespace Video
namespace gpu_profile { bool Timed() { return false; } }
constexpr u32 kPointList = 1, kDeviceDeclarationOffset = 0x100;
int g_early_depth_listed = -1;
bool g_kinds = true;
bool StateKindsOn() { return g_kinds; }  // port 1930 (state_kinds_test.py has the plane and the slots)
bool g_draw_sc_clip_plane = false, g_split_draws = false, g_handover_depth_readonly = false;
u32 g_fetch_3d_mask = 0, g_draw_cube_mask = 0, g_restated_fills = 0, g_viewport_numbers_again = 0;
size_t g_split_chunks = 12;
uint8_t g_fast_pipeline_stamp = 0;
enum { kFwOn, kFwVerify, kFwDropUnusedDepth, kFwPredicationFull, kFwDepthRestore, kFwHandOverSampled, kFwMemexportKept, kFwUnread };
enum { kFtOn, kFtStateObjects, kFtSteadyFetch, kFtSteadyUp, kFtPipelineAsks, kFtStateAhead, kFtStatePasses, kFtStatePassShaders, kFtStateBeforeHook };
constexpr bool Fw(uint64_t w, u32 b) { return (w >> b) & 1; }
constexpr bool Ft(uint64_t w, u32 b) { return (w >> b) & 1; }
constexpr uint64_t kEwMade = 1, kEwBeforeSteady = 6, kEwStrips = 8, kEwSplit = 16;
template <size_t N> bool SameBytes(const void *a, const void *b) { return std::memcmp(a, b, N) == 0; }
void FdlVerifyEntriesStand(int, int, bool, void *, void *) {}
bool g_armed = false;  // (the draw is one the verify compares)
bool SteadyVerifyArmed() { return g_armed; }
@STEADYFIELDS@
// The tiles.
@TILES@
@STATEHEAD@
// Port 1427's log is not wanted here.
void PredicatedTileLog(const GuestDevice &, u32) {}
@PREDICATED@
@PASSED@
@MOVED@
static void ForgetStateNamesLocked() { StateNamesMove(); }
@SETTILES@

// ---- the model: what the kept answers are made from, every word of it, and the number of each such content
struct Model { std::map<std::vector<u32>, uint64_t> of; uint64_t Number(std::vector<u32> &&k) { return of.try_emplace(std::move(k), of.size() + 1).first->second; } };
Model g_answers, g_viewports;
struct Wanted { uint64_t answer = 0, viewport = 0; std::vector<u8> device; u32 primitive = 0; bool whole = false; };
std::vector<ClearRect> g_model_tiles;     // as the game's BeginTiling had them
u32 g_model_replay = ~0u;
ShaderRecord g_shader;
// Port 1896: the shaders of a game's effects: a blur's, a mix's (whose covering passes the full path looks at now and then), a copy's.
ShaderRecord g_effects[3] = {{.unseen = true}, {.unseen = true, .unread_ask = 1}, {.copies_fetch = 2}};
u64 g_looks = 0, g_look_draws = 0, g_effect_draws = 0;
ShaderRecord g_always;  // port 1897: a composite whose hook runs passes behind every draw
bool g_always_on = false;
u64 g_always_draws = 0, g_always_found = 0;
extern bool g_composites;
ShaderRecord &ShaderOf(u32 word) { const u32 k = (word >> 4) % 8; return g_always_on && k == 5 ? g_always : g_composites && k >= 1 && k <= 3 ? g_effects[k - 1] : g_shader; }
int CoverShapeOf(const DrawCall &call, bool) { return call.primitive != 6 ? 0 : -1; }
VertexDeclarationRecord g_declaration;
plume::RenderPipeline g_pipelines[4096];
plume::RenderFramebuffer g_framebuffer;
HostSurface g_surfaces[8];
SpecKeep g_keep;
bool SpecSizesKeptOn() { return true; }   // (port 1877: no size moves here; spec_sizes_test.py has it)
uint64_t g_world_model = 0;               // raised when the records go
void Words(std::vector<u32> &k, const std::vector<u8> &d, u32 at, u32 bytes) {
  for (u32 i = 0; i < bytes; i += 4) { u32 w; std::memcpy(&w, &d[at + i], 4); k.push_back(w); }
}
constexpr u32 kControl = offsetof(d3d::Device, m_ControlPacket), kWindow = offsetof(d3d::Device, m_WindowPacket), kValues = offsetof(d3d::Device, m_ValuesPacket),
              kViewValues = offsetof(d3d::ValuesPacket, VportXScale), kTargetsAt = d3d::kDeviceOffsetRenderTargets,
              kBools = offsetof(d3d::Device, m_Constants) + offsetof(d3d::Constants, VertexShaderB);
Wanted Want(const std::vector<u8> &d, u32 primitive, bool whole) {
  // The tile: tile by tile, as it was before port 1427.
  u32 word; std::memcpy(&word, &d[d3d::kDeviceOffsetPredication], 4); word = __builtin_bswap32(word);
  const u32 mask = (word ? word : ~0u) & g_model_replay;
  int tile = -1, tiles = 0;
  for (u32 i = 0; i < std::min<size_t>(g_model_tiles.size(), 16); ++i)
    if ((mask >> (2 * i)) & 3u) tile = int(i), ++tiles;
  std::vector<u32> view{0, 0, 0, 0, 0};
  if (tiles == 1 && g_model_tiles.size() >= 2) { const ClearRect &r = g_model_tiles[size_t(tile)]; view = {1, u32(r.x1), u32(r.y1), u32(r.x2), u32(r.y2)}; }
  Words(view, d, kWindow, 12), Words(view, d, kValues + kViewValues, 24), Words(view, d, 0x29C0, 4), Words(view, d, kControl, 48), Words(view, d, kTargetsAt, 20);
  Wanted w;
  w.viewport = g_viewports.Number(std::vector<u32>(view));
  std::vector<u32> k = std::move(view);
  k.push_back(primitive), k.push_back(u32(g_world_model));
  Words(k, d, kValues, u32(sizeof(d3d::ValuesPacket))), Words(k, d, d3d::kDeviceOffsetVertexShader, 4), Words(k, d, d3d::kDeviceOffsetPixelShader, 4);
  Words(k, d, d3d::kDeviceOffsetVertexDeclaration, 4), Words(k, d, kBools, 32);
  w.answer = g_answers.Number(std::move(k));
  w.device = d, w.primitive = primitive, w.whole = whole;
  return w;
}
Wanted g_want;      // the draw being made
u64 g_from_object = 0, g_whole_found = 0, g_fast = 0, g_others = 0, g_others_whole = 0, g_steady = 0, g_stale_view = 0;
@PASSMODEL@
bool SteadyMakeLocked(FastState &f, uint64_t, bool object = false) { if (f.hooked && !object) return false; f.steady_headers = 0; return true; }
@OBJECT@
struct Restate { const StateObject *object; u32 stages; bool behind_pass = false, targets = false, hooked = false, other_fetches = false; SpecKeep *keep = nullptr; };
void RestateBindsLocked(plume::RenderCommandList *, FastState &f, const u8 *, u32, u32, uint64_t) {
  g_bound.pipeline = f.pipeline;
  std::memcpy(f.steady_bound, &g_bound, sizeof(f.steady_bound));
}
void SteadyRunCount() { g_fast_single.steady_armed = g_fast_single.seq; }
u32 g_steady_rebinds = 0, g_steady_vertices = 0;
constexpr u32 kStBound = 1, kStEpochs = 2, kStTargets = 3, kStWords = 4, kStWhyCount = 9;
@PASSWAY@
void StateObjectTake(FastState &f, StateObject &o, const u8 *, u32, uint64_t) {
  f.rs_epoch = o.rs_epoch, f.viewport_made = o.viewport_made, f.viewport = o.viewport;
  f.ps = o.ps, f.steady_primitive = u8(o.name.primitive), f.pipeline = o.pipeline, f.kp = &o.entry->key, f.hooked = o.hooked, f.draw_texture_mask = 1;
}
// (As the program's own: what is bound, the epochs and the targets asked; the textures filled and the block's words settled once all of it stands, and
// all asked again; behind a pass, or behind a geometry or a fill that ended the one the draw was to be in, all of it made good first.)
int SteadyDrawLocked(const u8 *device_state, const DrawCall &call, const ReplayConstants *, const struct MadeGeometry *&, const Restate *restate) {
  FastState &f = g_fast_single;
  const u8 *const device = device_state;
  const ChainHint &chain = g_chain_hint;
  Check(!g_ended, "behind an end of the kept state the fast way draws");
  GeometryDraw();
  const uint64_t fw = banjo::renut_gpu::g_draw_switches.w[banjo::renut_gpu::kDwFastDraw], ft = f.steady_ft;
  const bool whole = true, base_draw = false, refill = restate || g_other_textures;
  const struct { u32 whole_base, first_vertex; } geometry{VertexOf(device), 0};
  const u32 same_bytes = 0;
  const SteadyFetch fetch;
  bool filled = !refill, rebound = false;
  u32 why = kStWhyCount;
  if (!restate) {  // (the draw before's own state: its targets' words are compared there)
    if ((g_chain_hint.fields & kFieldTargets) && std::memcmp(device + kTargetsAt, f.target_words, 20) != 0) return 0;
    if (call.primitive != f.steady_primitive) return 0;
  } else {
    f.steady_vertex = geometry.whole_base, SetBaseVertex(g_draw_sc, f.steady_vertex);
    if (restate->behind_pass && !Fw(fw, kFwVerify)) {
      filled = true;
      if (RestateBehindPassLocked(f, *restate, device, 1, 0, true, {}) != kStWhyCount) return 0;
    }
  }
again:
  if (!g_state.list_open || g_bound.generation != g_state.list_generation || std::memcmp(f.steady_bound, &g_bound, sizeof(f.steady_bound)) != 0 ||
      geometry.whole_base != f.steady_vertex)
    why = kStBound;
  else if (!SteadyStands(f))
    why = kStEpochs;
  if (!filled && why == kStWhyCount && !Fw(fw, kFwVerify)) {
    filled = true;
    if (restate ? RestateSettleLocked(f, *restate->keep, device, 1, 0, true, false, {}) : RestateSettleLocked(f, g_keep, device, 1, 0, true, false, {})) goto again;
    why = kStWords;
  }
  if (why != kStWhyCount) {
@REBIND@
    if (!(restate && restate->behind_pass && Fw(fw, kFwVerify))) return 0;
  }
  if (restate) {
    ++g_from_object, g_whole_found += g_want.whole;
    g_armed = Fw(fw, kFwVerify);
    if (g_armed) return 0;  // (banjo_renut_fast_draw_verify: the fast way draws it, to be compared)
  } else {
    if (f.hooked) Check(false, "a steady draw of a composite runs no hook");
    ++g_steady;
  }
  Check(f.rs_epoch == g_want.answer, restate ? "an object's answers are this draw's" : "a steady draw's answers are this draw's");
  Check(f.viewport_made == g_want.viewport && f.viewport.number == g_want.viewport, "the viewport is this draw's");
  if (restate) {
    g_bound.pipeline = f.pipeline;
    std::memcpy(f.steady_bound, &g_bound, sizeof(f.steady_bound));
  }
  DrawnModel(device, f);
  g_behind_found += std::exchange(g_behind_draw, false);
  g_hook_found += std::exchange(g_behind_hook, false);
  if (f.steady_seq) f.steady_seq = g_chain_hint.seq;
  f.seq = g_chain_hint.seq;
  f.sasrt_write_seq = g_surface_write_seq;
  if (restate && restate->hooked) {
    f.steady_headers = kSteadyNotMade, f.steady_restate = kRestateAsk;
    HookedDrawn(f);
  }
  return 1;
}
struct MadeGeometry {};
struct { ShaderRecord a; } g_unused;
@REFUSE@
// FastDrawLocked, as far as it keeps answers: the targets by their words, the viewport by the fields, the tiles and the predication.
bool DrawAnyLocked(const u8 *device, const DrawCall &call, const ReplayConstants *, const MadeGeometry *) {
  FastState &f = g_fast_single;
  const u32 fields = g_chain_hint.fields;
  ++g_fast, g_behind_hook = false;
  g_ended = false;
  f.steady_vertex = VertexOf(device), SetBaseVertex(g_draw_sc, f.steady_vertex);
  const bool follows = f.valid && f.seq && g_chain_hint.seq == f.seq + 1;
  const bool targets = !follows || std::memcmp(f.target_words, device + kTargetsAt, 20) != 0 || f.surface_epoch != SurfaceEpochLocked();
  f.steady_seq = 0, f.steady_restate = kRestateAsk;  // (DrawOneLocked)
  GeometryDraw();
  if (!g_state.list_open) Video::EnsureCommandListLocked();
  SyncBound(g_state);
  if (targets) {
    std::memcpy(f.target_words, device + kTargetsAt, 20);
    f.target_words_valid = true;
    const GuestDevice d(device);
    f.targets = {};
    GatherTargets(d, f.targets);
    f.rs_sig_valid = RenderStateSig(f.targets, f.rs_sig);
    f.targets_name = 0;
    f.surface_epoch = SurfaceEpochLocked();
  }
  if (targets || (fields & (kFieldViewPackets | kField29C0 | kFieldPredication)) || f.viewport_tiles != g_tiles.size() || f.viewport_predication != g_replay_predication) {
    f.viewport_tiles = g_tiles.size(), f.viewport_predication = g_replay_predication;
    ClearRect rect{};
    const GuestDevice d(device);
    const bool one = PredicatedTile(d, rect);
    std::vector<u32> view{u32(one), u32(rect.x1), u32(rect.y1), u32(rect.x2), u32(rect.y2)};
    if (!one) view = {0, 0, 0, 0, 0};
    const std::vector<u8> now(device, device + 16384);
    Words(view, now, kWindow, 12), Words(view, now, kValues + kViewValues, 24), Words(view, now, 0x29C0, 4), Words(view, now, kControl, 48), Words(view, now, kTargetsAt, 20);
    f.viewport_made = f.viewport.number = g_viewports.Number(std::move(view));
  }
  if (f.viewport_made != g_want.viewport) ++g_stale_view;
  f.valid = true;
  f.vs = &g_shader, f.ps = &ShaderOf(GuestDevice(device).U32(d3d::kDeviceOffsetPixelShader)), f.declaration = &g_declaration;
  if (f.ps->unread_ask && CoverShapeOf(call, true) >= 0) f.ps->unread_ask = f.ps->unread_ask == 1 ? ++g_looks, 5 : f.ps->unread_ask - 1;
  f.spec_held_keep = f.key_spec_keep = &g_keep, f.key_spec_answers = g_keep.answers_gen;
  f.rs_epoch = g_want.answer;
  f.pipeline = &g_pipelines[g_want.answer % 4096];
  FastPipeline &e = g_fast_pipelines[0];  // (one entry for all: made for this draw, so no object looks at it again until one is made)
  e.pipeline = f.pipeline, e.rs_epoch = f.rs_epoch;
  f.kp = f.key_spec_kp = &e.key;
  f.hooked = Hooked(GuestDevice(device).U32(d3d::kDeviceOffsetPixelShader));
  if (g_restore_due) DepthRestoreGatherLocked(f.targets.depth, true);
  for (u32 i = 0; i < f.targets.color_count; ++i) HandOut(f.targets.colors[i]);
  HandOut(f.targets.depth);
  f.handed_none_gen = g_handed_gen;
  f.draw_texture_mask = 1;
  FillModel(f);
  if (!g_bound.memexport) DrawMemExportLocked(g_state, nullptr, g_draw_sc, true);
  PushSharedConstants(nullptr, g_draw_sc);
  BindTargets(f.targets, true, 15, false);
  f.bound_framebuffer = g_bound.framebuffer, f.bind_layout_epoch = g_layout_epoch, f.framebuffer_epoch = FramebufferEpochLocked();
  BindDrawLayoutLocked(nullptr, g_state, true), BindPushedLocked(nullptr);
  g_bound.pipeline = f.pipeline;
  f.layout_epoch = g_layout_epoch, f.spec_held_dims = g_texture_slot_dims_epoch, f.sasrt_write_seq = g_surface_write_seq;
  std::memcpy(f.steady_bound, &g_bound, sizeof(f.steady_bound));
  DrawnModel(device, f);
  f.steady_ft = banjo::renut_gpu::g_draw_switches.w[banjo::renut_gpu::kDwFastDrawTail];
  f.steady_primitive = u8(call.primitive), f.steady_headers = kSteadyNotMade, f.steady_restate = kRestateAsk;
  f.seq = f.steady_seq = g_chain_hint.seq;
  if (f.hooked) HookedDrawn(f);
  return true;
}
void AskDrawShaders(const u8 *) {}
void RecheckUnlockedLocked() {}
u32 g_last_own_declaration = 0;
void NoteOwnDeclaration(u32, u32, u32, u32, uint64_t) {}
bool SteadyFieldsLocked(FastState &f, u32 fields) { if (!(fields & ~kFieldsSteady)) return true; f.steady_seq = 0; return false; }
}  // namespace renut::gpu
namespace renut::gpu::census { enum { kDrawState }; struct Scope { explicit Scope(int) {} }; }
namespace renut::gpu {
@DRAWSTATE@

// ---- the game
struct Held { std::vector<u8> delta; DrawCall call; Wanted want; };
std::deque<Held> g_row;
std::vector<u8> g_device(16384), g_shadow(16384);
void Count(u32 fields, bool whole) {
  if (steady::Follows(g_fast_single.steady_seq, g_chain_hint.seq) && (fields & ~kFieldsSteady)) ++g_others, g_others_whole += whole;
  g_behind += g_behind_draw = std::exchange(g_passed_now, false);
}
// A draw, and what the count of its shader's passes says behind it (port 1896).
void DrawAsked(const u8 *device, const DrawCall &call, const ReplayConstants *constants) {
  ShaderRecord &ps = ShaderOf(GuestDevice(device).U32(d3d::kDeviceOffsetPixelShader));
  const u64 steady = g_steady, looks = g_looks, object = g_from_object;
  const u32 ask = ps.unread_ask;
  DrawStateLocked(device, call, constants);
  const bool verify = (banjo::renut_gpu::g_draw_switches.w[banjo::renut_gpu::kDwFastDraw] >> kFwVerify) & 1;
  g_always_draws += !verify && &ps == &g_always, g_always_found += !verify && &ps == &g_always && g_from_object != object;
  g_effect_draws += !verify && g_from_object != object && (ps.unseen || ps.unread_ask || ps.copies_fetch >= 0);
  if (!ask || CoverShapeOf(call, true) < 0 || g_steady != steady) return Check(ps.unread_ask == ask, "no other draw is counted");
  ++g_look_draws;
  if (ask == 1) Check(g_looks == looks + 1, "a pass whose turn it is is looked at");
  else Check(ps.unread_ask < ask || g_looks != looks, "the passes are counted down");
  if (ask > 1 && verify) Check(ps.unread_ask == ask - 1, "once under the verify");
}
void RunRow() {  // DrawUsualDelta, for each of them in turn
  for (Held &h : g_row) {
    const uint64_t seq = NextChainSeq();
    if (seq == g_chain_seq + 1) TakeDelta<true>(h.delta.data(), seq); else TakeDelta<false>(h.delta.data(), seq);
    Check(std::memcmp(g_delta_device, h.want.device.data(), d3d::kDeviceSnapshotSize) == 0, "the renderer's copy is the device at the call");
    g_want = std::move(h.want);
    static const ReplayConstants constants;
    Count(g_chain_hint.fields, false);
    DrawAsked(g_delta_device, h.call, &constants);
  }
  g_row.clear();
}
void HoldDraw(const DrawCall &call) {
  DeltaHeader h{};
  std::vector<u8> delta(sizeof(h));
  for (u32 i = 0; i < kDeltaChunks; ++i)
    if (std::memcmp(&g_device[DeltaChunkOffset(i)], &g_shadow[DeltaChunkOffset(i)], DeltaChunkSize(i))) {
      h.chunks[i / 64] |= uint64_t(1) << (i % 64);
      delta.insert(delta.end(), g_device.begin() + DeltaChunkOffset(i), g_device.begin() + DeltaChunkOffset(i) + DeltaChunkSize(i));
    }
  std::memcpy(delta.data(), &h, sizeof(h));
  g_shadow = g_device;
  g_row.push_back({std::move(delta), call, Want(g_device, call.primitive, false)});
}
void ImageDraw(const DrawCall &call) {  // RunImageDraw: behind the row
  RunRow();
  alignas(64) static u8 image[16384];
  std::memcpy(image, g_device.data(), sizeof(image));
  WholeForDraw(image);
  g_want = Want(g_device, call.primitive, true);
  Count(g_chain_hint.fields, true);
  DrawAsked(image, call, nullptr);
  std::memset(image, 0xEE, sizeof(image));  // (given back)
  ClearChainHint();
}
void Tiles(const std::vector<ClearRect> &t) {  // BeginTiling, EndTiling: the renderer hears of them in the draws' order
  RunRow();
  g_model_tiles = t;
  SetTilesLocked(t.empty() ? nullptr : t.data(), u32(t.size()));
}
// Between two draws, in their order (the program's row is run first).
void Pass(u32 kind) {
  RunRow();
  g_passed_now = true;
  const auto unbind = [] { g_bound.framebuffer = nullptr, g_bound.pipeline = nullptr, g_bound.layout = false, ++g_bound.viewport_serial; };
  HostSurface &s = g_surfaces[g_rng() % 8];
  if (!g_state.list_open) Video::EnsureCommandListLocked();
  SyncBound(g_state);
  switch (kind) {
  case 0: unbind(); ++g_surface_write_seq; break;                                                           // a clear with a pass of its own
  case 1: unbind(); s.layout = plume::RenderTextureLayout::SHADER_READ; ++g_layout_epoch; ++g_texture_epoch; break;   // a resolve that samples the target
  case 2: s.handed = 1; ++g_handed_gen; ++g_texture_epoch; break;                                           // one left in the target's image
  case 3: g_state.list_open = false; ++g_texture_frame; break;                                              // a kick, and a new frame
  case 4: ++g_surface_epoch; s.scale.code = 1 + u32(g_rng() % 3); break;                                    // a surface built again
  case 5: g_restore_due = true; ++g_surface_write_seq; break;                                               // a colour written over the depth's EDRAM
  case 6: ++g_framebuffer_epoch; break;
  case 7: g_texture.layout = plume::RenderTextureLayout::COLOR_WRITE; ++g_layout_epoch; ++g_depth_epoch; break;       // into the texture that is sampled
  case 8: g_fill_unbinds = true; ++g_texture_epoch; break;
  case 10: SteadyOffLocked(), g_ended = true; break;                                                         // what no name holds and no test asks
  case 9: g_geometry_ends = true; ++g_surface_write_seq, unbind(); break;
  }
}
void Put(u32 at, u32 word) { word = __builtin_bswap32(word); std::memcpy(&g_device[at], &word, 4); }
}  // namespace renut::gpu
using namespace renut::gpu;
int main(int argc, char **argv) {
  std::mt19937_64 rng(1801);
  const int passes = argc > 1 ? std::atoi(argv[1]) : 0;  // 0: a game with none; 1: with the switch off; 2: on
  auto &sw = banjo::renut_gpu::g_draw_switches.w;
  g_composites = passes != 0, g_hook_kept = passes >= 3, g_always_on = passes == 4, g_rebinds = passes >= 2;
  g_tail = 1 | 1 << kFtStateObjects | 1 << kFtSteadyUp | 1 << kFtStateAhead | u32(passes >= 2) << kFtStatePasses | u32(passes >= 2) << kFtStatePassShaders | u32(passes >= 2) << kFtStateBeforeHook;
  sw[banjo::renut_gpu::kDwFastDraw] = kFwPlain, sw[banjo::renut_gpu::kDwFastDrawTail] = g_tail, sw[banjo::renut_gpu::kDwEntry] = kEwMade;
  g_keep.vs_entry = g_keep.ps_entry = nullptr;
  for (u32 i = 0; i < 8; ++i) g_surfaces[i].color_info_word = i;
  const auto strips = [](int n, int w, int h, int x) { std::vector<ClearRect> t; for (int i = 0; i < n; ++i) t.push_back({x + i * w, 0, x + (i + 1) * w, h}); return t; };
  // The states of the game: the words that make one another. Those of a pair differ in one bit of one word.
  struct State { std::vector<std::pair<u32, u32>> words; u32 primitive; };
  std::vector<State> states;
  const u32 places[] = {kControl, kControl + 4, kControl + 24, kControl + 44, kWindow + 4, kValues + 16, kValues + 48, kValues + 56, kValues + 60, kValues + 80, 0x29C0,
                        d3d::kDeviceOffsetVertexShader, d3d::kDeviceOffsetPixelShader, d3d::kDeviceOffsetVertexDeclaration, kBools, kBools + 28};
  for (u32 s = 0; s < 40; ++s) {
    State st{{}, 4 + u32(rng() % 3)};
    if (s % 2 && s > 1) {
      st = states.back();
      st.words[rng() % st.words.size()].second ^= 1u << rng() % 31;
    } else {
      for (const u32 at : places) st.words.push_back({at, 0x1000u + u32(rng() % 6) * 0x10});
    }
    states.push_back(st);
  }
  // A frame's draws, as a game repeats them: a state, a predication, the way, the targets.
  struct Step { u32 state, predication, targets; bool image; };
  std::vector<Step> frame;
  for (int i = 0; i < 90; ++i) {
    const u32 way = u32(rng() % 6);
    frame.push_back({u32(rng() % states.size()), way < 3 ? 0u : way == 3 ? 3u << 2 * (rng() % 4) : way == 4 ? 0xFu << 2 * (rng() % 3) : 3u << 2 * (rng() % 2),
                     u32(i / 30), rng() % 5 < 2});
  }
  frame[49].predication = 3u << 2, frame[49].image = false, frame[50] = frame[49];  // (the tiles move between the two, below)
  const int kFrames = passes ? 600 : 2000;
  u32 drawn = 0, drawn_predication = 0;
  for (int n = 0; n < kFrames; ++n) {
    const bool tiled = n / 100 % 4 != 3;
    if (passes >= 2 && n == kFrames - 40) sw[banjo::renut_gpu::kDwFastDraw] |= 1u << kFwVerify;  // (its last frames under banjo_renut_fast_draw_verify)
    const int rects = n / 7 % 3;
    if (tiled) Tiles(strips(rects == 2 ? 2 : 4, rects == 2 ? 640 : 320, 720, rects == 1 ? 8 : 0));
    if (n % 500 == 499)  // (many others: the rects' numbers begin again)
      for (int k = 0; k < 40; ++k) Tiles(strips(4, 100 + k, 50, int(rng() % 9))), Tiles(tiled ? strips(4, 320, 720, 0) : std::vector<ClearRect>());
    for (size_t i = 0; i < frame.size(); ++i) {
      Step s = frame[i];
      if (rng() % 40 == 0) s.state = u32(rng() % states.size());
      if (rng() % 60 == 0) s.predication = u32(rng() % 256);
      const bool same = passes && i && rng() % 25 == 0;  // the draw before's state but for a shader, into targets no object is of
      if (same)
        s.state = drawn, s.predication = drawn_predication, s.targets = 3 + u32(rng() % 4000), s.image = false;
      drawn = s.state, drawn_predication = s.predication;
      const State &st = states[s.state];
      for (const auto &[at, word] : st.words) Put(at, word);
      if (same) Put(d3d::kDeviceOffsetVertexShader, 0x2000 + u32(rng() % 4000) * 16);
      Put(d3d::kDeviceOffsetPredication, s.predication);
      Put(kTargetsAt, 0x100 + s.targets), Put(kTargetsAt + 16, 3 + s.targets % 2);
      // What no state is made of: a stream, a constant of the tail, the scissor.
      if (!same) Put(d3d::kDeviceOffsetStreamSources, u32(rng() % 5) * 16), Put(d3d::kDeviceOffsetScissorRect, u32(rng() % 9)), Put(0x700, u32(rng() % 3));
      if (tiled && i == 50 && rng() % 4 == 0)  // as many tiles, other rects, no draw in between
        Tiles(strips(int(g_model_tiles.size()), 160 + 32 * int(rng() % 2), 720, 4));
      if (rng() % 300 == 0) { RunRow(); g_model_replay = rng() % 2 ? ~0u : 0x33u; SetReplayPredicationLocked(g_model_replay); }
      if (rng() % 4000 == 0) { RunRow(); ++g_world_model, ++g_packet_epoch, SteadyOffLocked(); }  // a record went (ForgetSpecKeepLocked ends the kept state)
      if (passes && rng() % 12 == 0)
        for (u32 k = 1 + rng() % 2; k; --k) Pass(u32(rng() % 11));
      if (passes && rng() % 16 == 0) {  // tt_steady_rebinds: the next draw's own textures or geometry end the pass, and no draw or pass stands between
        RunRow();
        const u32 how = u32(rng() % 4);
        g_other_textures = how != 3, g_geometry_unbinds = how >= 2, g_fill_unbinds |= how == 1;
        if (how != 1 && how != 3) g_texture.layout = plume::RenderTextureLayout::COLOR_WRITE;
      }
      const DrawCall call{st.primitive, 0, false, s.image ? g_device.data() : nullptr};
      if (s.image) ImageDraw(call); else HoldDraw(call);
      if (g_row.size() >= 1 + rng() % 32) RunRow();
    }
    RunRow();
    Tiles({});
    if (passes >= 2 && n % 32 == 0) {  // (the halves of an A/B between frames: what one kept stands in the other)
      constexpr int kHalves[] = {0, 0, 0, 100200, 0, 0, 100213};
      banjo::renut_gpu::g_ab_off_plain = kHalves[n / 32 % 7];
    }
  }
  const std::string said = StateObjectsReport();
  const double share = 100.0 * double(g_from_object) / double(g_others), whole = 100.0 * double(g_whole_found) / double(g_others_whole);
  std::printf("%llu draws with other fields behind a kept one (%llu of them with a whole copy): %.1f %% from their state's object (%.1f %%), %llu steady, %llu the fast way\n%s\n",
              (unsigned long long)g_others, (unsigned long long)g_others_whole, share, whole, (unsigned long long)g_steady, (unsigned long long)g_fast, said.c_str());
  if (!passes) {
    Check(g_others > 100000 && g_others_whole > 40000 && share > 60 && whole > 60, "most of them are found");
  } else {
    const double behind = 100.0 * double(g_behind_found) / double(g_behind);
    std::printf("%llu draws behind a pass: %.1f %% from their state's object; %llu hooks run, %llu with passes of their own; %llu resolves drawn out\n",
                (unsigned long long)g_behind, behind, (unsigned long long)g_hooks, (unsigned long long)g_hooks_passes, (unsigned long long)g_handed_out);
    Check(g_behind > 3000 && g_hooks > 1000 && g_hooks_passes > 100 && g_handed_out > 100, "the passes are the game's");
    // (with port 1894's redirect every state is drawn into two sets of targets, and needs an object for each: fewer are found)
    Check(passes == 1 ? behind < 1 : behind > (g_always_on ? 8 : g_hook_kept ? 20 : 30), "the draws behind a pass are found with the switch on");
    Check((said.find("renut_state_passes") != std::string::npos) == (passes >= 2), "the 10 s line says so");
    std::printf("%llu draws ended their own pass; %u bound again, %u steady ones with another base vertex\n", (unsigned long long)g_own_ends, g_steady_rebinds, g_steady_vertices);
    Check(g_own_ends > 500 && (g_rebinds ? g_steady_rebinds > 200 && g_steady_vertices > 200 : !g_steady_rebinds && !g_steady_vertices), "they stay on the short way with the switch on");
    std::printf("%llu draws of an effect's shader by their state's object; %llu passes that mix textures, %llu looked at\n",
                (unsigned long long)g_effect_draws, (unsigned long long)g_look_draws, (unsigned long long)g_looks);
    Check(g_look_draws > 500 && g_looks > 100 && (passes >= 2 ? g_effect_draws > 2000 : !g_effect_draws), "an effect's draws are found with the switch on");
    std::printf("%llu of %llu composites whose hook always runs passes by their state's object\n", (unsigned long long)g_always_found, (unsigned long long)g_always_draws);
    Check(!g_always_on || (g_always_draws > 1000 && g_always_found * 8 > g_always_draws), "they are found with the switch on");
    Check(passes < 2 || said.find(fmt::format(", {} with a shader that copies", g_effect_draws)) != std::string::npos, "and counted");
    if (g_hook_kept) std::printf("%llu of %llu draws behind a hook's passes from their state's object\n", (unsigned long long)g_hook_found, (unsigned long long)g_hooks_passes);
    Check(g_hook_kept ? g_fast_behind_hooks == g_hooks_passes && g_hook_found * (g_always_on ? 15 : 5) > g_hooks_passes : !g_fast_behind_hooks, "the draws behind a hook's passes are found with the switch on");
  }
  Check(g_stale_view == 0, "the fast way's viewport is this draw's");
  // What sends a draw away is told by its name.
  if (passes) {
    std::printf(g_fail ? "%d WRONG\n" : "ALL OK\n", g_fail);
    return g_fail != 0;
  }
  const auto one = [&](const char *name, auto &&set, auto &&unset, bool to_be = true) {
    for (int round = 0; round < 6; ++round) {
      if (round == 3) set();
      for (int i = 0; i < 40; ++i) {
        for (const auto &[at, word] : states[size_t(i)].words) Put(at, word);
        const DrawCall call{states[size_t(i)].primitive};
        HoldDraw(call), RunRow();
      }
      if (round == 2) StateObjectsReport();
    }
    unset();
    const std::string line = StateObjectsReport();
    if ((line.find(name) != std::string::npos) != to_be) { std::printf("%s: %s\n", name, line.c_str()); Check(false, "the reason is told"); }
  };
  one("(tiles 1", [] { SteadyOffLocked(); banjo::renut_gpu::g_draw_switches.w[banjo::renut_gpu::kDwFastDraw] |= 1 << kFwPredicationFull; },
      [] { banjo::renut_gpu::g_draw_switches.w[banjo::renut_gpu::kDwFastDraw] = kFwPlain; });
  one("(a clip plane 1", [] { SteadyOffLocked(); g_kinds = false, g_draw_sc_clip_plane = true; }, [] { g_kinds = true, g_draw_sc_clip_plane = false; });
  one("something special", [] { SteadyOffLocked(); g_draw_sc_clip_plane = true, g_fetch_3d_mask = 2; }, [] { g_draw_sc_clip_plane = false, g_fetch_3d_mask = 0; }, false);
  one("(a cube or 3D texture 1", [] { SteadyOffLocked(); g_draw_cube_mask = 2; }, [] { g_draw_cube_mask = 0; });
  one(" (the first: tail bits 0, entry bits 2)", [] { banjo::renut_gpu::g_draw_switches.w[banjo::renut_gpu::kDwEntry] = kEwMade | 2; },
      [] { banjo::renut_gpu::g_draw_switches.w[banjo::renut_gpu::kDwEntry] = kEwMade; });
  one("something special", [] {}, [] {}, false);
  // Port 1805: under the verify a draw of an object is drawn the fast way, and is found all the same: the looking does not rest.
  const u64 before = g_from_object;
  banjo::renut_gpu::g_draw_switches.w[banjo::renut_gpu::kDwFastDraw] |= 1 << kFwVerify;
  StateObjectsReport();
  for (int i = 0; i < 6000; ++i) {
    for (const auto &[at, word] : states[size_t(i % 40)].words) Put(at, word);
    HoldDraw(DrawCall{states[size_t(i % 40)].primitive}), RunRow();
  }
  const std::string line = StateObjectsReport();
  Check(g_from_object - before >= 5000 && line.find("resting") == std::string::npos, "draws of a state's object under the verify");
  std::printf("under the verify: %llu of 6000 found\n", (unsigned long long)(g_from_object - before));
  banjo::renut_gpu::g_draw_switches.w[banjo::renut_gpu::kDwFastDraw] = kFwPlain;
  std::printf(g_fail ? "%d WRONG\n" : "ALL OK\n", g_fail);
  return g_fail != 0;
}
'''


# What a pass moves, and what every draw must find: the renderer's records and commands, as small as they can be.
PASSMODEL = r'''
constexpr uint64_t kFwPlain = 1 | 1 << kFwDepthRestore | 1 << kFwMemexportKept | 1 << kFwUnread;
uint64_t g_tail = 0;
std::mt19937_64 g_rng(1892);
HostTexture g_texture;                       // the one texture of every state
uint64_t g_filled[3] = {}, g_surface_write_seq = 1, g_restored_at = 0;
u32 g_depth_restores_held = 0, g_sc_dirty = 0, g_sc_spec_exempt = 0, g_spec_lines_seen = 0, g_pushed_generation = 0;
bool g_restore_due = false, g_fill_unbinds = false, g_geometry_ends = false, g_passed_now = false, g_behind_draw = false, g_ended = false;
u64 g_behind = 0, g_behind_found = 0, g_hooks = 0, g_hooks_passes = 0, g_hooks_wanted = 0, g_handed_out = 0;
struct { u64 address = 1; } g_pushed_buffers;
const HostSurface *g_model_bound[5] = {};    // what the framebuffer that is bound was made of
u64 g_model_bound_epoch = 0;
bool g_model_layout = false;                 // whether the draws' layout is bound
u32 g_redirect = 0;                          // the words answer other surfaces (port 1894)
bool g_other_textures = false, g_geometry_unbinds = false;  // of the next draw: its slots are others than the draw before's; its geometry copies
u64 g_own_ends = 0;                          // draws whose own fill or geometry ended the pass they were to be in
u32 VertexOf(const u8 *device) { return GuestDevice(device).U32(d3d::kDeviceOffsetStreamSources) / 16; }  // where its vertices begin
void SetBaseVertex(Shared &sc, u32 base) { if (sc.tessellation[3] != base) sc.tessellation[3] = base, g_sc_dirty |= 2; }
void PassEnds() { std::memset(g_model_bound, 0, sizeof(g_model_bound)), g_bound.framebuffer = nullptr, g_bound.pipeline = nullptr, ++g_own_ends; }
int g_export_buffer = 0;
u64 SurfaceEpochLocked() { return g_surface_epoch; }
u64 FramebufferEpochLocked() { return g_framebuffer_epoch; }
u64 TextureFrameLocked() { return g_texture_frame; }
bool EnsurePushedBuffers() { return true; }
bool UiRedirectedLocked() { return false; }
bool DrawUsesDepth(u32) { return true; }
bool DrawKeepsDepth(u32) { return true; }
u32 InternalHeightsWord() { return 0; }
enum class RecordKind { VertexShader, PixelShader };
const ShaderRecord *FindShaderLocked(u32, RecordKind) { return &g_shader; }
void UseTargets(const Targets &) {}
void SyncBound(VideoState &s) {
  if (g_bound.generation == s.list_generation) return;
  const u32 serial = g_bound.viewport_serial + 1;
  g_bound = {};
  g_bound.generation = s.list_generation, g_bound.viewport_serial = serial;
}
void TargetsOf(const GuestDevice &d, Targets &t) {
  t.color_count = 1 + (d.U32(kTargetsAt + 4) != 0);
  for (u32 i = 0; i < t.color_count; ++i) t.colors[i] = &g_surfaces[(d.U32(kTargetsAt + 4 * i) ^ g_redirect) & 7];
  t.depth = &g_surfaces[4 + (d.U32(kTargetsAt + 16) & 3)];
  t.width = t.guest_width = d.U32(kTargetsAt), t.height = d.U32(kTargetsAt + 4), t.guest_height = d.U32(kTargetsAt + 16);
  t.scale = t.colors[0]->scale;
}
void DropSmallerColours(const GuestDevice &, Targets &) {}
void DropSmallerDepth(const GuestDevice &, Targets &, u64, u64) {}
bool RenderStateSig(const Targets &t, u32 *sig) { sig[0] = t.width ^ 0x5000; return true; }
bool TargetHeadersMovedLocked(const u8 *, const Targets &) { return false; }
void DepthRestoreGatherLocked(HostSurface *depth, bool) {
  if (!g_restore_due) return;
  g_restore_due = false, depth->write_seq = ++g_surface_write_seq;
  g_bound.framebuffer = nullptr, g_bound.pipeline = nullptr;  // (drawn by a pass)
}
bool GatherTargets(const GuestDevice &d, Targets &t) {  // (as the program's: with the restore)
  TargetsOf(d, t);
  DepthRestoreGatherLocked(t.depth, true);
  return true;
}
void HandOut(HostSurface *s) { if (s->handed) s->handed = 0, ++g_handed_gen, ++g_handed_out; }
bool DrawMemExportLocked(VideoState &, plume::RenderCommandList *, Shared &sc, bool) {
  if (!sc.memexport_address) sc.memexport_address = 77, g_sc_dirty |= 1;
  g_bound.memexport = &g_export_buffer, g_bound.memexport_address = 77;
  return true;
}
void PushSharedDirty() { g_sc_dirty = 0; }
void PushSharedConstants(plume::RenderCommandList *, Shared &) { g_bound.pushed_shared_valid = true, g_sc_dirty = 0; }
void InheritEdramBeforeDrawLocked(const Targets &, u32, const u32 *) {}
void ZcullClearAtBindLocked(const Targets &, u32) {}
bool BindTargets(const Targets &t, bool, u32, bool) {
  const HostSurface *now[5] = {t.colors[0], t.color_count > 1 ? t.colors[1] : nullptr, nullptr, nullptr, t.depth};
  static std::map<std::vector<const HostSurface *>, plume::RenderFramebuffer> made;
  std::memcpy(g_model_bound, now, sizeof(now));
  g_model_bound_epoch = g_framebuffer_epoch;
  g_bound.framebuffer = &made[std::vector<const HostSurface *>(now, now + 5)];
  for (HostSurface *s : {t.colors[0], t.color_count > 1 ? t.colors[1] : nullptr})
    if (s && s != t.depth && s->layout != plume::RenderTextureLayout::COLOR_WRITE) s->layout = plume::RenderTextureLayout::COLOR_WRITE, ++g_layout_epoch;
  if (t.depth->layout != plume::RenderTextureLayout::DEPTH_WRITE) t.depth->layout = plume::RenderTextureLayout::DEPTH_WRITE, ++g_layout_epoch;
  return true;
}
void BindDrawLayoutLocked(plume::RenderCommandList *, VideoState &, bool) { g_bound.layout = g_model_layout = true; }
void BindPushedLocked(plume::RenderCommandList *) { g_bound.pushed_ubos = g_bound.shared_words_set = true; }
// The slots filled: the texture for sampling, of the epochs of now. Some fills copy, with buffers of their own.
void FillModel(FastState &f) {
  if (g_texture.layout != plume::RenderTextureLayout::SHADER_READ) {
    g_texture.layout = plume::RenderTextureLayout::SHADER_READ, ++g_layout_epoch;
    if (g_other_textures) PassEnds();  // (moved for sampling, outside a pass)
  }
  g_other_textures = false;
  if (std::exchange(g_fill_unbinds, false)) g_bound.memexport = nullptr, g_bound.framebuffer = nullptr, g_bound.layout = g_bound.pushed_ubos = false;
  f.fx[0].transition[0] = &g_texture;
  f.texture_epoch = g_filled[0] = g_texture_epoch, f.depth_epoch = g_filled[1] = g_depth_epoch, f.texture_frame = g_filled[2] = g_texture_frame;
  f.textures_valid = true, f.layout_epoch = g_layout_epoch;
}
void GeometryDraw() {
  if (std::exchange(g_geometry_ends, false)) g_state.list_open = false;
  if (std::exchange(g_geometry_unbinds, false)) PassEnds(), g_bound.layout = g_bound.pushed_ubos = g_model_layout = false;
}
struct StateObject;
struct SteadyFetch { const DrawCall *call = nullptr; u32 fields = 0; bool others = false; };  // (no shader of this game reads by address)
bool RestateSettleLocked(FastState &f, SpecKeep &, const u8 *, uint64_t, u32, bool refill, bool behind_pass, const SteadyFetch &) {
  if (refill) FillModel(f);
  if (!f.steady_seq || (f.bind_layout_epoch != g_layout_epoch && !behind_pass)) return false;
  if (!g_bound.pushed_shared_valid) {
    if (!behind_pass) return false;
    PushSharedConstants(nullptr, g_draw_sc);
  }
  PushSharedDirty();
  return true;
}
// What SteadyDrawLocked asks of every draw it makes: what is bound, and the epochs.
bool SteadyStands(const FastState &f) {
  return g_state.list_open && g_bound.generation == g_state.list_generation && std::memcmp(f.steady_bound, &g_bound, sizeof(f.steady_bound)) == 0 &&
         !banjo::renut_gpu::Line64Differs(reinterpret_cast<const u8 *>(&f), reinterpret_cast<const u8 *>(&g_draw_epochs), true) &&
         f.targets.depth->layout == plume::RenderTextureLayout::DEPTH_WRITE && g_surface_write_seq == f.sasrt_write_seq;
}
bool g_composites = false, g_hook_kept = false, g_behind_hook = false;
u64 g_hook_found = 0, g_fast_behind_hooks = 0;
struct Summary { bool composite = true; };
Summary DrawSummaryOf(const ShaderRecord &) { return {}; }
void SteadyPassedLocked();
@HOOKPASSED@
bool Hooked(u32 ps) { return g_composites && (ps == 0x1020 || (g_always_on && ps == 0x1050)); }
void StateObjectNoteLocked();
void HookedDrawn(FastState &f) {
@BEFOREHOOK@
  ++g_hooks;
  if (f.ps != &g_always && g_rng() % 8) return;
  ++g_hooks_passes;
  if (!g_hook_kept) {
    f.valid = false, g_bound.framebuffer = nullptr, g_bound.pipeline = nullptr;
    return;
  }
  // The passes: nothing of this in what the renderer notes as bound, nor in an epoch but the redirect's.
  std::memset(g_model_bound, 0, sizeof(g_model_bound));
  g_model_layout = false;
  f.targets.colors[0]->layout = plume::RenderTextureLayout::SHADER_READ;
  if (g_rng() % 2) g_texture.layout = plume::RenderTextureLayout::COLOR_WRITE;
  if (g_rng() % 2) g_redirect ^= 2, ++g_surface_epoch;
  if (g_rng() % 3 == 0) f.surface_epoch = g_surface_epoch, f.layout_epoch = 0, f.textures_valid = false, f.steady_seq = 0;  // (StoreFastStateLocked behind the hook)
  HookPassedLocked(f, true);
  g_behind_hook = true;
}
void DrawnModel(const u8 *device, const FastState &f) {
  const GuestDevice d(device);
  Targets t;
  TargetsOf(d, t);
  Check(g_model_bound[0] == t.colors[0] && g_model_bound[1] == t.colors[1] && g_model_bound[4] == t.depth && g_model_bound_epoch == g_framebuffer_epoch &&
        g_bound.framebuffer, "this draw's targets are bound");
  Check(g_model_layout, "the draws' layout is bound");
  Check(f.targets.colors[0] == t.colors[0] && f.targets.depth == t.depth && f.targets.scale == t.scale, "the kept targets are this draw's");
  Check(g_state.list_open && g_bound.generation == g_state.list_generation, "the list is open");
  Check(g_bound.layout && g_bound.pushed_ubos && g_bound.shared_words_set && g_bound.memexport && g_bound.pushed_shared_valid && !g_sc_dirty,
        "the layout, the constants and the export buffer are bound");
  Check(g_filled[0] == g_texture_epoch && g_filled[1] == g_depth_epoch && g_filled[2] == g_texture_frame, "the textures are of now");
  Check(g_texture.layout == plume::RenderTextureLayout::SHADER_READ && t.depth->layout == plume::RenderTextureLayout::DEPTH_WRITE &&
        t.colors[0]->layout == plume::RenderTextureLayout::COLOR_WRITE, "the layouts are a draw's");
  Check(!t.colors[0]->handed && !t.depth->handed && !(t.colors[1] && t.colors[1]->handed), "no resolve is left in a target");
  Check(!g_restore_due, "the depth is restored");
  Check(g_draw_sc.tessellation[3] == VertexOf(device) && f.steady_vertex == VertexOf(device), "the base vertex is this draw's");
  Check(g_bound.pipeline == f.pipeline, "the pipeline is bound");
  g_hooks_wanted += Hooked(d.U32(d3d::kDeviceOffsetPixelShader));
  Check(g_hooks_wanted == g_hooks + Hooked(d.U32(d3d::kDeviceOffsetPixelShader)), "every composite before this draw ran its hook once");
}
bool HookedFastLocked(const ShaderRecord &) { return true; }
'''


def between(text, start, end, more=0):
    assert text.count(start) == 1, (start, text.count(start))
    at = text.index(start)
    return text[at:text.index(end, at + len(start)) + more]


def program(text, draw, head, inl):
    fn = lambda t, start: between(t, start, '\n}\n', 3)
    parts = {
        # (with the hint itself and the draws' numbers)
        'FIELDS': between(head, 'enum DrawField : u32 {', '// banjo-nx (2026-10-26): the fields of each chain chunk'),
        'OFFSETS': between(text, 'constexpr u32 DeltaChunkOffset(u32 i) {', '\n// pgr4-nx (2026-12-07, the emulation'),
        'PARTS': between(text, 'constexpr u32 kChunkFieldParts = 6;', 'REXCVAR_DEFINE_BOOL(renut_chunk_field_one'),
        'DIFFER': between(text, '[[gnu::always_inline]] inline u32 ChunkWordsDiffer(u32 words', '// pgr4-nx (2026-12-08, the 16.5'),
        'MASKFIELDS': between(text, '[[gnu::always_inline]] inline u32 ChunkMaskFieldsParts(', '// The fields of chunk'),
        'SHORTCOPY': fn(text, 'inline void ShortChunkCopy('),
        'HEADER': between(text, 'struct DeltaHeader {', '};', 2),
        'TAKE': between(text, '[[gnu::always_inline]] inline u32 TakeWholeChunk(', '[[gnu::noinline]] void TakeLaterDelta(').replace('#if defined(__aarch64__)', '#if 0'),
        'WHOLE': fn(text, '[[gnu::noinline]] void WholeForDraw('),
        'STEADYFIELDS': between(draw, 'constexpr u32 kFieldsGeometry = ', 'uint64_t g_steady_why['),
        'TILES': between(draw, 'std::vector<ClearRect> g_tiles;', '\n\n'),
        'STATEHEAD': between(draw, 'struct StateObject;\nstruct alignas(64) StateHead {', 'uint64_t g_packet_hits'),
        'PREDICATED': fn(draw, 'bool PredicatedTile('),
        'MOVED': 'static void ForgetStateNamesLocked();\n' + fn(draw, 'static void TilesMovedLocked() {'),
        'SETTILES': fn(draw, 'void SetTilesLocked(') + fn(draw, 'u32 SetReplayPredicationLocked('),
        # Everything of the inl but what draws: the answers put in place, the textures, the settling, the binds.
        'OBJECT': between(inl, 'struct alignas(64) StateObject {', "// The object's answers put where the draw before's stand.").replace('static_assert(offsetof(StateObject, next) == 160', 'static_assert(true || offsetof(StateObject, next) == 160'),
        'REFUSE': inl[inl.index('[[gnu::always_inline]] inline int StateRefuse('):],
        # Port 1892: the kept state's ends, and the way behind a pass.
        'PASSED': between(draw, 'void SteadyOffLocked() {', '\n', 1) + fn(draw, 'void SteadyPassedLocked() {'),
        'PASSMODEL': PASSMODEL,
        'REBIND': between(draw, '    // tt_steady_rebinds: the geometry or the fill moved what is bound', '    const bool rebinds = why == kStBound'),
        'BEFOREHOOK': between(draw, '  if (g_state_head.want && ', '    StateObjectNoteLocked();\n', len('    StateObjectNoteLocked();\n')),
        'HOOKPASSED': fn(draw, 'void CompositeHookUnbind() {') + fn(draw, '[[gnu::noinline]] static void HookPassedLocked('),  # port 1894
        'PASSWAY': fn(draw, '[[gnu::always_inline]] inline bool SampledLayoutsHold(const FastState &f) {') + between(inl, "// Port 1892: the targets of a draw behind a pass, as FastDrawLocked finds them", "// The state's binds, as FastDrawLocked's"),
        'DRAWSTATE': (fn(draw, '[[gnu::noinline]] bool DrawAnyNotedLocked(') + fn(draw, '\nbool DrawStateLocked(const u8 *device_state')).replace('#if defined(PLUME_DEKO3D)', '#if 1'),
    }
    parts['OBJECT'] = re.sub(r'static_assert\(offsetof\(StateObject, next\)[^;]*;', '', parts['OBJECT'])
    source = TEST.replace('@PASSMODEL@', PASSMODEL)
    for name, piece in parts.items():
        source = source.replace('@%s@' % name, piece)
    return source


# Broken on purpose: (what, the file, was, now).
BROKEN = [
    ("the tile left out of the name", 'inl', 'state_object::TileNumber(__builtin_bswap32(predication), g_tile_head)', '0u * predication'),
    ("as many tiles of other rects not told", 'draw', 'if (g_tiles.size() == now && (!now || std::memcmp(g_tiles.data(), rects, now * sizeof(ClearRect)) == 0))',
     'if (g_tiles.size() == now)'),
    ("the last viewport kept behind other tiles", 'draw', 'g_fast_single.viewport_tiles = ~size_t(0);', ''),
    ("the rects' numbers begin again unnoticed", 'draw', 'ForgetStateNamesLocked();\n}', ';\n}'),
    ("a draw found under the verify not counted", 'inl', '++h.pays.found;\n      return 0;', 'return 0;'),
    ("a scene in tiles refused", 'inl', '  if (Fw(fw, kFwPredicationFull)) [[unlikely]]', '  if (g_tiles.size() >= 2 || Fw(fw, kFwPredicationFull)) [[unlikely]]'),
]
# ... and port 1892's, with the passes.
BROKEN_PASSES = [
    ("a kept state taken up whatever ended it", 'draw', 'g_fast_single.steady_seq = 0, g_fast_single.steady_restate = kRestateAsk; }',
     'g_fast_single.steady_seq = 0, g_fast_single.steady_restate = kRestatePassed; }'),
    ("a surface built again not seen", 'inl', ('others = !f.target_words_valid || f.surface_epoch != SurfaceEpochLocked() ||', 'if (f.surface_epoch != SurfaceEpochLocked() || '),
     ('f.surface_epoch = SurfaceEpochLocked(); others = !f.target_words_valid ||', 'if (')),
    ("a resolve left in a target not seen", 'inl', 'f.targets.colors[i]->handed)', 'false)'),
    ("the depth not restored", 'inl', '    DepthRestoreGatherLocked(t.depth, DrawUsesDepth(dc));\n', '    ;\n'),
    ("the targets not bound again", 'inl', 'if (!BindTargets(t, f.steady_depth_writes, f.kp_hot.color_mask, DrawKeepsDepth(dc) && Fw(fw, kFwHandOverSampled)))\n      return kStTargets;',
     'g_bound.framebuffer = f.bound_framebuffer;'),
    ("the layout not bound again", 'inl', '  if (!g_bound.layout)\n    BindDrawLayoutLocked(cmd, s, true);\n', ''),
    ("the export buffer not bound again", 'inl', 'if (!DrawMemExportLocked(s, cmd, sc, Fw(fw, kFwMemexportKept)))\n      return kStBound;', ''),
    ("a refused draw's targets taken for the fast way's", 'draw', '    if (g_state_objects.behind_pass) [[unlikely]]\n      f.surface_epoch = 0;', '    if (false)\n      f.surface_epoch = 0;'),
    ("the pipeline not bound again", 'inl', '  if (!restate)\n    RestateBindsLocked(s.command_list, f, device_state, call.primitive, fields, ft);\n', ''),
    ("another base vertex not in the block", 'inl', '    f.steady_vertex = vertex;\n    SetBaseVertex(sc, vertex);\n', '    f.steady_vertex = vertex;\n'),
    ("a composite's hook left out", 'inl', 'k.behind_pass, other_targets,\n                        o->hooked, ', 'k.behind_pass, other_targets,\n                        false, '),
]
# ... port 1896's, the effects' shaders.
BROKEN_PASSES += [
    ("a mix's pass not looked at when its turn comes", 'inl', 'if (o->ps->unread_ask == 1) {', 'if (false) {'),
    ("its passes not counted", 'inl', '    if (!Fw(fw, kFwVerify))  // (else FastDrawLocked, which draws it, counts it)\n      --o->ps->unread_ask;\n', ''),
    ("its passes counted twice under the verify", 'inl', 'if (!Fw(fw, kFwVerify))  // (else FastDrawLocked', 'if (true)  // (else FastDrawLocked'),
    ("an effect's object not told from others", 'inl', '  o.effect = effect;', '  o.effect = false;'),
]
# ... port 1897's: the object of a composite made in front of its hook, in a game where one's hook always runs passes.
BROKEN_ALWAYS = [
    ("the object made behind the hook's passes", 'draw', 'if (g_state_head.want && Ft(g_fast_single.steady_ft, kFtStateBeforeHook))', 'if (g_state_head.want && false)'),
]
# ... and port 1894's, with a hook's passes.
BROKEN_HOOKS = [
    ("what a hook's passes bound not taken back", 'draw', '    CompositeHookUnbind();\n    ++g_layout_epoch;\n', ''),
    ("the redirect's targets not asked for", 'draw', 'f.surface_epoch = f.layout_epoch = f.bind_layout_epoch = 0;', 'f.layout_epoch = f.bind_layout_epoch = 0;'),
    ("the kept state steady behind a hook's passes", 'draw', '  SteadyPassedLocked();\n  f.surface_epoch', '  SteadyOffLocked();\n  f.surface_epoch'),
]


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or \
        next((p for p in ('C:/devkitPro/msys2/clang64/bin/clang++.exe',) if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    read = lambda p: open(GPU + p, encoding='utf-8').read()
    text, head = read('backend/queued.cpp'), read('render/draw.h')
    files = {'draw': read('render/draw.cpp'), 'inl': read('render/state_objects.inl')}
    # The rows' draws are made by DrawUsualDelta (which takes the delta, then draws from the renderer's copy) and the images' from their own copy.
    usual, image = between(text, '[[gnu::always_inline]] inline void DrawUsualDelta(', '\n}\n'), between(text, 'void RunImageDraw(const ImageDraw &draw) {', '\n}\n')
    bad = 0
    if not 0 < usual.find('TakeDelta<true>(delta, seq);') < usual.find('DrawStateLocked(g_delta_device, call, &g_render_chain.constants);') or \
            not 0 < image.find('WholeForDraw(device);') < image.find('DrawStateLocked(device, draw.call, nullptr);'):
        print('WRONG a held draw or an image is drawn another way')
        bad = 1
    work = tempfile.mkdtemp(prefix='state_object_row_')
    try:
        def run(job):  # -> how many are wrong, and what is said of it
            i, (what, which, was, now, passes) = job
            f = dict(files)
            if what:
                for x, y in zip(was, now) if isinstance(was, tuple) else [(was, now)]:
                    assert f[which].count(x) == 1, (what, f[which].count(x))
                    f[which] = f[which].replace(x, y)
            path, exe = '%s/t%d.cpp' % (work, i), '%s/t%d.exe' % (work, i)
            with open(path, 'w', encoding='utf-8') as out:
                out.write(program(text, f['draw'], head, f['inl']))
            done = subprocess.run([cxx, '-std=c++2b', '-O1', '-w', '-I', ROOT + '/app/src', '-I', ROOT + '/sdk/include', path, '-o', exe,
                                   *(['-static'] if os.name == 'nt' else [])], capture_output=True, text=True)
            if done.returncode:
                return 1, done.stderr[:6000] + '\nWRONG does not compile (%s)' % (what or 'the program')
            done = [subprocess.run([exe, p], capture_output=True, text=True, timeout=160) for p in passes]
            if not what:
                return sum(d.returncode != 0 for d in done), '\n'.join(d.stdout.strip() for d in done)
            if done[0].returncode == 0:
                return 1, 'WRONG not noticed: ' + what
            return 0, 'noticed: %s (%s)' % (what, next((l for l in done[0].stdout.split('\n') if l.startswith('WRONG')), done[0].stdout[:200]).strip())

        wrong, said = run((0, (None, None, None, None, '01234')))
        print(said)
        bad += wrong
        if not wrong:
            with futures.ThreadPoolExecutor(2) as pool:
                for wrong, said in pool.map(run, enumerate([(*b, '0') for b in BROKEN] + [(*b, '2') for b in BROKEN_PASSES] + [(*b, '3') for b in BROKEN_HOOKS] + [(*b, '4') for b in BROKEN_ALWAYS], 1)):
                    print(said)
                    bad += wrong
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print('FAILED' if bad else 'ok')
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
