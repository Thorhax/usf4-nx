#!/usr/bin/env python3
"""Port 1879 (renut_fill_binds_short): a texture slot that no kept answer holds for is bound from the draws' short way of filling the slots.
And tabletennis-nx's tt_fill_handover_short: one whose kept answer goes through a depth resolve or a target's image is answered there too.

The program's own FillTextures, FillSlotMissed, FillTexturesLong, FillSlotBind, the slots' last answers and the memo's epochs (render/draw.cpp) and
RefreshBindingLocked (render/textures.cpp) go through one row of random draws twice, with the key and without it: textures of every kind (guest
bytes, a resolve's destination, depth words, a hand-over, two images), whose bytes, headers, kinds, epochs and layouts change between the draws
and the frames, and some fills by the long way. What a texture is (the bind, the content check) is a stand-in that writes down each call.

1. Behind every fill the block's words, the slots' effects, the answer 'all by the memo', the memo's entries and every call made (binds, content
   checks that find other bytes, transitions, counters, in their order) are the same in both. In every fourth run the textures crowd in a few of the memo's sets: which
   one is let go there follows from their order in the set, which the two ways leave differently, so only the words and the effects are compared.
2. With the key hardly a fill goes the long way.
3. Forms broken on purpose are noticed.

Run: python tools/tests/fill_binds_test.py
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RENDER = ROOT / 'app/src/renut_engine/gpu/render'

CPP = r'''
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <utility>
#include <vector>
#include "draw_hash.h"
#include "texture_epoch_filter.h"
using u8 = uint8_t; using u32 = uint32_t; using i32 = int32_t;
using namespace renut::gpu;
std::vector<uint64_t> g_log;  // every call that does something
void Log(uint64_t a, uint64_t b = 0, uint64_t c = 0) { g_log.push_back(a << 56 ^ b << 28 ^ c); }
namespace d3d {
constexpr u32 kTextureFetchSlots = 26;
struct BaseTexture { u32 Common = 0; u32 Format[6] = {}; };
struct Device {};
}
namespace plume { enum class RenderTextureLayout { UNKNOWN, SHADER_READ, COLOR_WRITE }; }
namespace renut::gpu::census { enum { kFillTextures, kRefreshBinding }; struct Scope { explicit Scope(int) {} }; }
namespace renut::gpu::host_batch { enum { kTextureSetCalls, kTextureSetSame, kTextureSetSeen }; bool CensusOn() { return false; } void Add(int) {} }
namespace banjo::renut_gpu {
int g_ab_off_plain = 0;
void CountDepthFloatSampled() { Log(1); }
void CountDepthWords(bool) { Log(2); }
bool TextureMemoFetchOnlyVerifyOn() { return false; }
bool TextureMemoFetchOnlyOn() { return true; }
}
namespace ask_ahead {
constexpr u32 kMemoSetBits = 12;
bool g_crowded = false;
u32 TextureMemoHash(u32 va, u32 a, u32 b) { return g_crowded ? va / 64 % 6 : draw_hash::Step(draw_hash::Step(draw_hash::kSeed, uint64_t(va) << 32 | b), a); }
}
template <size_t n> bool SameBytes(const void *a, const void *b) { return !std::memcmp(a, b, n); }
struct TextureFetch { u32 dword[6] = {}; u32 BasePage() const { return dword[1] >> 12; } bool IsTexture() const { return true; } };
struct HostTexture {
  u32 id = 0;
  plume::RenderTextureLayout layout = plume::RenderTextureLayout::UNKNOWN;
  bool gpu_written = false;
  uint64_t used_frame = 0, checked_frame = 0;
  u32 version = 0, binds = 0;
};
struct HostSurface { u32 id; plume::RenderTextureLayout layout = plume::RenderTextureLayout::UNKNOWN; };
struct DepthImage { u32 id; plume::RenderTextureLayout layout = plume::RenderTextureLayout::UNKNOWN; };
//EFFECTS
constexpr u32 kTextureEpochBuckets = 4096;
u32 g_texture_page_epochs[kTextureEpochBuckets], g_texture_va_epochs[kTextureEpochBuckets];
uint64_t g_texture_bind_gen = 1, g_texture_epoch = 1, g_layout_epoch = 1, g_depth_epoch = 1, g_texture_frame = 5;
TextureEpochFilter g_texture_epoch_filter;
//EPOCHS
uint64_t TextureFrameLocked() { return g_texture_frame; }
#define g_frame g_texture_frame
// The world: some textures, each with two fetch constants. What one is changes, and its epochs with it.
constexpr u32 kTextures = 24;
enum Kind { kPlain, kAliased, kDepth, kHanded, kPair, kKinds };
struct World { u32 kind = 0, bytes = 1, seen_words = 0, dim = 0; bool refuse = false; } g_world[kTextures];
d3d::BaseTexture g_headers[kTextures];
HostTexture g_host[kTextures][2];
HostSurface g_surfaces[kTextures];
DepthImage g_images[kTextures];
u32 IndexOf(u32 va) { return va / 64 - 1; }
template <class T> T *GuestPtr(u32 va) { return reinterpret_cast<T *>(&g_headers[IndexOf(va)]); }
constexpr u32 kNullTextureSlot = 0, kNullTexture3DSlot = 1, kNullTextureCubeSlot = 2, kLinearClampSamplerSlot = 3;
struct SharedConstants { u32 texture_indices[3][32]; u32 sampler_indices[32]; };
SharedConstants g_draw_sc;
u32 SamplerWord(u32 slot) { return slot; }
void SetSlotWords(SharedConstants &sc, u32 r, u32 dim, u32 index, u32 sampler) {
  sc.texture_indices[0][r] = dim == 0 ? index : kNullTextureSlot, sc.texture_indices[1][r] = dim == 1 ? index : kNullTexture3DSlot,
  sc.texture_indices[2][r] = dim == 2 ? index : kNullTextureCubeSlot, sc.sampler_indices[r] = sampler;
}
void SetDrawSlotWords(u32 r, u32 dim, u32 index, u32 sampler) { SetSlotWords(g_draw_sc, r, dim, index, sampler); }
void SetSlotDefaults(SharedConstants &sc, u32 r) { SetSlotWords(sc, r, 3, 0, SamplerWord(kLinearClampSamplerSlot)); }
void SetShared(SharedConstants &, u32 &w, u32 v) { w = v; }
u32 last_dim(const SharedConstants &sc, u32 r) { return sc.texture_indices[1][r] != kNullTexture3DSlot ? 1u : sc.texture_indices[2][r] != kNullTextureCubeSlot ? 2u : 0u; }
struct GuestDevice { u32 va[26]; TextureFetch fetch[26]; d3d::Device d; const d3d::Device &dev() const { return d; } };
u32 SlotTextureVa(const GuestDevice &d, u32 r) { return d.va[r]; }
const HostSurface *g_draw_target = nullptr;
bool HandOverSourceIsDrawTarget(const HostSurface *s) { return s == g_draw_target; }
void TransitionTextureLocked(HostTexture *t, plume::RenderTextureLayout l) { Log(3, t->id, u32(l)); t->layout = l; ++g_layout_epoch; }
// (Nothing for one in the layout already, as the program's: the slot's last answer leaves the call out while no layout moved, the memo's makes it.)
void TransitionSurfaceLocked(HostSurface *s, plume::RenderTextureLayout l) { if (s->layout != l) Log(4, s->id), s->layout = l, ++g_layout_epoch; }
void TransitionDepthImageLocked(DepthImage &d, plume::RenderTextureLayout l) { if (d.layout != l) Log(5, d.id), d.layout = l, ++g_layout_epoch; }
u32 g_refresh_kind = 0;
bool RefreshContentLocked(HostTexture &t, u32 va, const TextureFetch &) {
  World &w = g_world[IndexOf(va)];
  if (w.refuse) return false;  // (another extent: the bind's to make; nothing written, and asked again by the long way)
  if (t.version != w.bytes) Log(6, t.id, w.bytes);  // (bytes found standing: port 1613 finds the same without the call)
  t.checked_frame = g_texture_frame;
  g_refresh_kind = t.version == w.bytes ? 1 : 3;
  t.version = w.bytes;
  return true;
}
//REFRESH
RefreshKind RefreshKindOf(u32, const TextureFetch &, const BindEffects &fx) {
  if (!fx.transition[0] || fx.depth_source || fx.words_viewed || fx.handover_surface || fx.handover_image || fx.transition[1]) return RefreshKind::kWhole;
  return !fx.slot_texture ? RefreshKind::kAlias : fx.transition[0]->id % 3 ? RefreshKind::kCards : RefreshKind::kWhole;
}
struct TextureBinding { u32 dim, index, sampler; };
TextureBinding BindTextureLocked(u32 va, const TextureFetch &fetch, BindEffects *fx) {
  const u32 i = IndexOf(va), v = fetch.dword[0] & 1u;
  World &w = g_world[i];
  HostTexture &t = g_host[i][v];
  Log(7, t.id, w.kind << 8 | w.bytes);
  ++t.binds;
  *fx = {};
  t.used_frame = g_texture_frame;
  const auto read = [](HostTexture &h) { if (h.layout != plume::RenderTextureLayout::SHADER_READ) TransitionTextureLocked(&h, plume::RenderTextureLayout::SHADER_READ); };
  switch (w.kind) {
  case kPlain: fx->transition[0] = &t; fx->slot_texture = true; t.version = w.bytes; t.checked_frame = g_texture_frame; w.refuse = false; read(t); break;
  case kAliased: fx->transition[0] = &t; fx->float_sampled = i % 4 == 1; read(t); break;
  case kDepth: fx->transition[0] = &t; fx->depth_source = true; fx->words_viewed = i % 2; fx->float_sampled = i % 3 == 0; read(t); break;
  case kHanded: (i % 2 ? (void)(fx->handover_surface = &g_surfaces[i]) : (void)(fx->handover_image = &g_images[i])); fx->words_viewed = i % 3 == 0;
    if (i % 2) TransitionSurfaceLocked(&g_surfaces[i], plume::RenderTextureLayout::SHADER_READ); else TransitionDepthImageLocked(g_images[i], plume::RenderTextureLayout::SHADER_READ);
    break;
  case kPair: fx->transition[0] = &t; fx->transition[1] = &g_host[i][v ^ 1]; fx->words_viewed = i % 2; read(t), read(g_host[i][v ^ 1]); break;
  }
  if (t.binds % 7 == 3) BumpTexturePage(fetch.BasePage());  // (its own: a view made)
  if (t.binds % 11 == 4) ++g_texture_epoch;
  return {w.dim, 16 + i * 8 + v * 2 + w.kind * 512 + (w.seen_words << 16), 32 * (fetch.dword[3] & 7u)};
}
void BindingWords(const TextureBinding &b, const TextureFetch &, u32 &dim, u32 &index, u32 &sampler) { dim = b.dim, index = b.index, sampler = b.sampler; }
struct TextureObject { u32 va, dim, index, sampler; u32 header[6]; BindEffects fx; uint64_t layout_epoch; };
struct DrawResources { TextureObject *slot[26]; u32 mask; };
const DrawResources *g_draw_resources = nullptr;
bool TextureObjectHolds(TextureObject &, const TextureFetch &, u32, bool &) { return false; }
void StoreTextureObject(TextureObject &, const TextureFetch &, u32, u32, u32, u32, const BindEffects &, uint64_t) {}
void VerifyTextureObject(...) {}
void VerifySlotSkip(...) {}
void VerifySlotLast(...) {}
void VerifyFetchOnlyAnswer(const TextureFetch &, u32, u32, u32) {}
struct FetchFilterOverrides { u32 slots; u32 Apply(u32, u32 w) const { return w; } };
bool FineTextureEpochs() { return true; }
bool TextureMemo4WayOn() { return true; }
bool TextureMemo16kOn() { return true; }
bool MemoMatchFirstOn() { return true; }
bool FastDrawVerifyOn() { return false; }
bool BindCensusOn() { return false; }
void BindCensusNote(u32, const TextureFetch &) {}
bool FetchByBaseCandidate(u32, u32, u32) { return false; }
u32 FetchByBaseHeader(const TextureFetch &) { return 0; }
u32 FetchAsTextureWord0(u32 w) { return w; }
void FetchByBaseCount(u32, u32) {}
struct HeaderByBase { void Note(u32, u32) {} } g_header_by_base;
void ReuseCensusTextures(const GuestDevice &, u32, const TextureFetch *) {}
bool DrawLogFrame() { return false; }
void DrawLogSampledSlot(u32, u32, const TextureFetch &) {}
u32 CubeTwinSlotLocked(u32 i, const TextureFetch &) { return i; }
void TextureDefaultWords(SharedConstants &) {}
BindEffects *FastSlotFx() { return nullptr; }
BindEffects *g_skip_fx = nullptr;
uint64_t FillTicks() { return 0; }
uint64_t g_fill_t[32];
const bool g_fill_timing = false, g_by_base_seen = false;
bool g_fill_prefetched = false;
void FillFirstPass(...) {}
constexpr u32 g_fetch_3d_mask = 0, g_draw_cube_mask = 0;
struct { u32 texture_slots = 0; } g_draw_sc_track;
struct { u32 fill_left = 0, fill_bound = 0, fill_moved = 0, fill_differ = 0, fill_through = 0; } g_seldom;
struct { u32 slot_last_stale = 0, whole = 0, slots = 0, of_frame = 0, held = 0, stood = 0, stood_bytes = 0; } g_fill_marks;
u32 &g_slot_last_stale = g_fill_marks.slot_last_stale;
uint64_t g_texture_fills = 0;
u32 g_fill_last_mask = ~0u, g_fill_last_words[26][4];
uint64_t g_tex_last, g_tex_memo, g_tex_bind, g_tex_refresh, g_tex_obj, g_tex_obj_refresh, g_tex_slot_skips, g_tex_miss_other, g_tex_miss_frame, g_tex_miss_epoch, g_tex_miss_depth, g_tex_miss_words;
constexpr u32 kTextureMemoEntries = 1u << 14;
//SLOTS
TextureSlotMemo g_texture_slot_memo[kTextureMemoEntries];
SlotLast g_slot_last[26];
uint64_t g_switches = 0;
uint64_t FillSwitches() { return g_switches; }
// Port 1613's quick answer, by this world's bytes.
bool TextureStands(const TextureSlotMemo &m, uint64_t frame, bool keep, u32 (&stood)[2]) {
  if (m.refresh != RefreshKind::kCards && m.refresh != RefreshKind::kAlias) return false;
  HostTexture &t = *m.fx.transition[0];
  if (m.refresh == RefreshKind::kCards && !t.gpu_written && t.checked_frame != frame) {
    const World &w = g_world[IndexOf(m.va)];
    if (w.refuse || t.version != w.bytes) return false;
    if (keep) t.checked_frame = frame, ++stood[0];
  }
  if (keep) t.used_frame = frame;
  return true;
}
//PIECES
struct Step { std::vector<uint64_t> log; SharedConstants sc; u32 va[26]; u32 effects[26]; bool all_memo; uint64_t memo, fills; u32 last_mask; };
u32 Hash(const BindEffects &f) {
  u32 h = f.float_sampled | f.words_viewed << 1 | f.depth_source << 2 | f.slot_texture << 3;
  for (const HostTexture *t : f.transition) h = h * 131 + (t ? t->id + 1 : 0);
  return h * 131 + (f.handover_surface ? f.handover_surface->id + 1 : 0) * 7 + (f.handover_image ? f.handover_image->id + 1 : 0);
}
u32 g_left = 0, g_bound = 0, g_through = 0;
std::vector<Step> Run(bool key, u32 seed) {
  std::mt19937 r(seed);
  g_log.clear();
  for (u32 i = 0; i < kTextures; ++i) {
    g_world[i] = {u32(r() % 3 ? 0 : r() % kKinds), 1, 0, u32(r() % 8 == 0)};
    g_headers[i] = {};
    for (u32 &w : g_headers[i].Format) w = r();
    for (u32 v = 0; v < 2; ++v) g_host[i][v] = {.id = i * 2 + v};
    g_surfaces[i] = {.id = i}, g_images[i] = {.id = i};
  }
  for (TextureSlotMemo &m : g_texture_slot_memo) m = {};
  for (SlotLast &l : g_slot_last) l = {};
  std::memset(g_texture_page_epochs, 0, sizeof(g_texture_page_epochs)), std::memset(g_texture_va_epochs, 0, sizeof(g_texture_va_epochs));
  g_texture_bind_gen = g_texture_epoch = g_layout_epoch = g_depth_epoch = 1, g_texture_frame = 5, g_texture_epoch_filter = {};
  g_fill_marks = {}, g_seldom = {}, g_draw_sc_track = {}, g_texture_fills = 0, g_fill_last_mask = ~0u;
  std::memset(g_fill_last_words, 0, sizeof(g_fill_last_words));
  for (u32 s = 0; s < 32; ++s) SetSlotDefaults(g_draw_sc, s);
  ask_ahead::g_crowded = seed % 4 == 3;
  g_switches = kFsMade | kFsMemos | kFsRefresh | kFsLastSkip | kFsQuick | kFsPassSkip | (seed % 8 ? kFsFilter : 0) | (seed % 4 ? kFsCards : 0) | (key ? kFsBinds | kFsThrough : 0);
  std::vector<Step> out;
  BindEffects fx[26] = {};
  for (u32 n = 0; n < 700; ++n) {
    const auto page = [](u32 i) { return 0x40u + i * 3; };
    if (r() % 12 == 0) {  // a frame's end
      ++g_texture_frame, g_texture_epoch_filter.NextFrame(), ++g_depth_epoch, g_draw_target = nullptr;
      for (u32 i = 0; i < kTextures; ++i) if (g_world[i].kind == kAliased && r() % 2) BumpTexturePage(page(i));  // resolved to
    }
    for (u32 c = r() % 3; c; --c) {
      const u32 i = r() % kTextures;
      switch (r() % 9) {
      case 0: ++g_world[i].bytes; break;
      case 1: g_headers[i].Format[r() % 6] ^= 1u << r() % 32; ++g_world[i].seen_words; break;
      case 2: g_world[i].kind = r() % kKinds; ++g_texture_epoch; BumpTexturePage(page(i)); break;
      case 3: BumpTextureVa((i + 1) * 64); break;
      case 4: {
        const u32 what = r() % 4;
        (what < 2 ? g_host[i][what].layout : what == 2 ? g_surfaces[i].layout : g_images[i].layout) = plume::RenderTextureLayout::COLOR_WRITE;
        ++g_layout_epoch;
        break;
      }
      case 5: ++g_depth_epoch; if (g_world[i].kind == kDepth) ++g_world[i].seen_words; break;
      case 6: g_draw_target = r() % 2 ? &g_surfaces[i] : nullptr; break;
      case 7: g_world[i].refuse = g_world[i].kind == kPlain; ++g_world[i].bytes; break;
      case 8: ++g_texture_epoch; break;
      }
    }
    GuestDevice d{};
    u32 mask = 0;
    for (u32 c = 1 + r() % 6; c; --c) mask |= 1u << r() % 10;
    for (u32 bits = mask; bits; bits &= bits - 1) {
      const u32 s = u32(std::countr_zero(bits)), i = r() % 4 ? (s * 5 + n / 40) % kTextures : r() % kTextures, v = r() % 5 == 0;
      d.va[s] = (i + 1) * 64;
      d.fetch[s].dword[0] = 2 | v, d.fetch[s].dword[1] = page(i) << 12, d.fetch[s].dword[3] = v * 3;
    }
    const u32 keep = n && r() % 3 == 0 ? g_draw_sc_track.texture_slots & ~mask & r() : 0u;
    Step s{};
    if (r() % 6 == 0) {
      bool same = false;
      FillTexturesLong(d, mask, g_draw_sc, fx, &s.all_memo, d.fetch, r() % 2 ? &same : nullptr, nullptr, keep);
      Log(8, same);
    } else {
      FillTextures(d, mask, g_draw_sc, fx, &s.all_memo, d.fetch, nullptr, nullptr, keep);
    }
    s.log = std::move(g_log), g_log.clear();
    s.sc = g_draw_sc;
    std::memcpy(s.va, d.va, sizeof(s.va));
    for (u32 k = 0; k < 26; ++k) s.effects[k] = Hash(fx[k]);
    for (u32 i = 0; i < kTextures; ++i)
      for (u32 v = 0; v < 2; ++v) {
        TextureFetch f{};
        f.dword[0] = 2 | v, f.dword[1] = page(i) << 12;
        const TextureSlotMemo *const set = TextureMemoSet4((i + 1) * 64, f);
        for (u32 w = 0; w < 4; ++w) {
          const TextureSlotMemo &m = set[w];
          for (const uint64_t x : {uint64_t(m.va), uint64_t(m.dim) << 32 | m.index, uint64_t(m.sampler), m.frame, m.epoch, m.depth_epoch, uint64_t(Hash(m.fx)),
                                   uint64_t(m.header[0]) << 32 | m.header[5], uint64_t(m.header[2]) << 32 | m.header[3], uint64_t(m.device[0]) << 32 | m.device[3]})
            s.memo = (s.memo ^ x) * 0x100000001B3ull;
        }
        s.memo = (s.memo ^ g_host[i][v].used_frame ^ g_host[i][v].checked_frame << 20 ^ uint64_t(g_host[i][v].version) << 40) * 0x100000001B3ull;
      }
    s.fills = g_texture_fills, s.last_mask = g_fill_last_mask;
    out.push_back(std::move(s));
  }
  if (key) g_left += g_seldom.fill_left, g_bound += g_seldom.fill_bound, g_through += g_seldom.fill_through;
  return out;
}
int main() {
  u32 left_before = 0, fills = 0;
  uint64_t calls = 0;
  for (u32 seed = 1; seed <= 400; ++seed) {
    const std::vector<Step> with = Run(true, seed);
    const std::vector<Step> without = Run(false, seed);
    left_before += g_seldom.fill_left;
    for (size_t i = 0; i < with.size(); ++i) {
      const Step &a = with[i], &b = without[i];
      const bool crowded = seed % 4 == 3;
      const char *const what = !crowded && a.log != b.log ? "the calls" : std::memcmp(&a.sc, &b.sc, sizeof(a.sc)) ? "the block's words"
                               : std::memcmp(a.effects, b.effects, sizeof(a.effects)) ? "the effects" : a.all_memo != b.all_memo ? "the answer"
                               : !crowded && a.memo != b.memo ? "the memo or the textures" : a.fills != b.fills || a.last_mask != b.last_mask ? "the fills' count" : nullptr;
      if (what) { std::printf("run %u, fill %zu: %s differ (%zu calls, not %zu)\n", seed, i, what, a.log.size(), b.log.size());
        for (const std::vector<uint64_t> *l : {&a.log, &b.log}) { for (size_t k = 0; k < l->size() && k < 12; ++k) std::printf(" %llX", (unsigned long long)(*l)[k]); std::printf(";"); }
        return 1; }
      calls += a.log.size(), ++fills;
    }
  }
  std::printf("%u fills with %llu calls the same; the long way behind the short one %u times (without the key %u), %u slots bound in the short way, %u answered there "
              "through a depth resolve or an image", fills, (unsigned long long)calls, g_left, left_before, g_bound, g_through);
  return g_bound > 1000 && g_through > 1000 && !g_left ? 0 : 2;
}
'''


def cut(text, start, end, more=''):
    i = text.index(start)
    return text[i:text.index(end, i)] + more


def main():
    draw = (RENDER / 'draw.cpp').read_text(encoding='utf-8', errors='replace').replace('\r\n', '\n')
    textures = (RENDER / 'textures.cpp').read_text(encoding='utf-8', errors='replace').replace('\r\n', '\n')
    header = (RENDER / 'textures.h').read_text(encoding='utf-8', errors='replace').replace('\r\n', '\n')
    clang = shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
    body = lambda start, text=draw: cut(text, start, '\n}\n', '\n}\n')
    effects = cut(header, 'struct BindEffects {', '\n};\n', '\n};\n') + cut(header, 'enum class RefreshKind', '\n', '\n')
    epochs = (cut(header, 'inline u32 TextureEpochBucket(', '\n', '\n') + body('inline void BumpTexturePage(', header) + body('inline void BumpTextureVa(', header) +
              body('inline uint64_t TextureBindingEpoch(', header))
    slots = cut(draw, 'struct alignas(64) TextureSlotMemo {', '\n};\n', '\n};\n') + cut(draw, 'struct SlotLast {', '\n};\n', '\n};\n') + cut(draw, 'enum FillSwitch : uint64_t {', '\n};\n', '\n};\n')
    pieces = '\n'.join([
        body('[[gnu::always_inline]] inline const d3d::BaseTexture *SlotHeader('), body('[[gnu::always_inline]] inline TextureSlotMemo *TextureMemoWay0('),
        body('inline TextureSlotMemo *TextureMemoSet4('), body('[[gnu::noinline]] TextureSlotMemo &TextureMemoVictim4('),
        'TextureSlotMemo &TextureMemoSlot(u32, const TextureFetch &) { return g_texture_slot_memo[0]; }\n',
        body('[[gnu::always_inline]] inline TextureSlotMemo &TextureMemoSlotHot('), body('inline uint64_t BindingEpoch('), body('inline bool SlotLastEpochHolds('),
        'bool MemoEpochHolds(TextureSlotMemo &, const TextureFetch &, u32) { return false; }\n', body('inline bool SlotLastHolds('),
        body('[[gnu::always_inline]] inline const DrawResources *memo_on_objects(').replace('banjo::renut_gpu::CpuMemosOn()', 'true'),
        body('[[gnu::noinline]] bool TextureWordsSame('), body('[[gnu::always_inline]] inline void KeepSlotLast('), body('[[gnu::noinline]] void FillSlotBind('),
        body('[[gnu::noinline]] void SlotLastDropStale('), body('[[gnu::noinline]] bool TextureMemoToFront('), body('[[gnu::noinline]] void SlotsBackToDefaults('),
        body('[[gnu::noclone, gnu::noinline]] void FillTexturesLong('), cut(draw, 'enum class FillMissed', '\n', '\n'), body('[[gnu::noinline]] FillMissed FillSlotMissed('), body('[[gnu::noinline, gnu::noclone]] void FillTextures(')])
    refresh = body('bool RefreshBindingLocked(', textures)
    broken = {
        'real': None,
        'an entry of this frame that holds bound again': ('  } else if (m->frame == TextureFrameLocked() &&', '  } else if (false &&'),
        'bound without its place in the memo': ('    m = &TextureMemoVictim4(set);\n  } else if', '    return FillMissed::kNothing;\n  } else if'),
        'an image of the draw\'s own target sampled': ('    if (!(fx.handover_surface && HandOverSourceIsDrawTarget(fx.handover_surface))) [[likely]] {', '    {'),
        'depth words of before a resolve': ('             !(m->fx.depth_source && m->depth_epoch != g_depth_epoch)) {', '             true) {'),
        'a target\'s image left in its layout': ('      if (fx.handover_surface)\n        TransitionSurfaceLocked(fx.handover_surface, plume::RenderTextureLayout::SHADER_READ);\n      if (fx.handover_image)', '      if (fx.handover_image)'),
        'the answered slot\'s last answer said to stand': ('u32(missed == FillMissed::kBound) << r;', '1u << r;'),
        'the slots answered not said to be': ('g_slot_last_stale |= done & ~bound;', ''),
        'the frame not asked again': ('m.frame = frame;', 'm.frame = frame - 1;'),
    }
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        for i, (name, change) in enumerate(broken.items()):
            p = pieces
            if change:
                if p.count(change[0]) != 1:
                    print('FAIL: the text to break is gone:', name); bad += 1
                    continue
                p = p.replace(*change)
            c, exe = pathlib.Path(d) / ('t%d.cpp' % i), pathlib.Path(d) / ('t%d.exe' % i)
            c.write_text(CPP.replace('//EFFECTS', effects).replace('//EPOCHS', epochs).replace('//REFRESH', refresh).replace('//SLOTS', slots).replace('//PIECES', p), encoding='utf-8')
            r = subprocess.run([clang, '-std=c++20', '-O1', '-static', '-w', '-I', str(RENDER), str(c), '-o', str(exe)], capture_output=True, text=True)
            if r.returncode:
                print(name, 'does not compile:\n', r.stderr[:4000]); return 1
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=200)
            print(name + ':', r.stdout.strip() or 'code %d' % r.returncode)
            if (r.returncode == 0) != (name == 'real'):
                print('FAIL' if name == 'real' else 'FAIL: not noticed'); bad += 1
    print('ok' if not bad else '%d faults' % bad)
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
