#!/usr/bin/env python3
"""Ports 1877 (renut_spec_sizes_kept: the kept spec answers outlive another size of a texture slot) and 1878 (renut_spec_short_compare: their
scalars compared by a number, their texel step words by the sizes' bits).

What decides it is cut out of render/draw.cpp and render/state_objects.inl as it is: the draws' block and its marks (SharedConstants, SharedMarks,
SetShared, SlotWordsChanged), the words read of the sizes (SpecSizeWords, SsasrTexelStepWords), a keep's inputs and their compare (SpecKeepInputs,
SpecInputsCompare, StepWordsHold, SpecScalarsNumber), the new look (SpecSizesStand, SpecSizesRenew) and the place in RestateSettleLocked. Around it
a model of FastDrawLocked's spec section and of a draw found by its state's object, over random textures: plain, scaled and stacked ones, whose
slots change their size at any time, a reciprocal table and model that come in late, the heights, and the scalars of a few passes; the halves of
A/B 1286 change on the way, and the scalars' numbers begin again after 3 or 12. A state is drawn with two textures' slots in turn, in its pass.

1. Every draw's answers are the ones that would be made for its words, sizes and tables.
2. With the key far fewer are made than without it, and an object's number stands.
3. Forms broken on purpose are noticed.
4. The words that SpecSizeWords sets are all in kSpecSizeWords, and nothing else of the spec words reads a size.

Run: python tools/tests/spec_sizes_test.py
"""
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RENDER = ROOT / 'app/src/renut_engine/gpu/render'

CPP = r'''
#define PLUME_DEKO3D 1
#include <atomic>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <iterator>
#include <random>
#include <vector>
#include "spec_fetch_words.h"
#include "spec_word7_rule.h"
using namespace renut::gpu;  // (spec_word7)
using u8 = uint8_t; using u32 = uint32_t;
#define REXCVAR_DEFINE_BOOL(...) struct Unused
#define REXCVAR_GET(x) true
namespace rex { template <typename F> bool LatchedFlag(std::atomic<signed char> &, F ask) { return ask(); } }
namespace banjo::renut_gpu { int g_ab_off_plain = 0; bool TtAbOn(int n) { return g_ab_off_plain < 100000 || (g_ab_off_plain != 100000 && g_ab_off_plain != n && g_ab_off_plain != n / 100 * 100); } }
constexpr u32 kNullTextureSlot = 0, kNullTexture3DSlot = 1, kNullTextureCubeSlot = 2, kSlots = 64;
u32 g_dims[kSlots][3];
uint64_t g_ok = 0, g_dims_epoch = 1;
u32 g_table = 0;
bool g_model = false;
struct Video {
  static const u32 *TextureSlotDimsLocked(u32 s) { return g_dims[s]; }
  static uint64_t TextureSlotDimsEpochLocked() { return g_dims_epoch; }
};
namespace plume {
u32 Deko3DRcpTableCount() { return g_table; }
bool Deko3DRcpModelReady() { return g_model; }
bool Deko3DTexelStepSize(u32 w, u32 h, u32 code, u32 heights, u32 n[2]) {  // (some sizes certain at some codes and heights, others not)
  n[0] = w * code, n[1] = h * code;
  return ((w * 7 + h * 3 + code * 5 + heights) & 3) != 0;
}
}
void SetDims(u32 slot, u32 w, u32 h, u32 layers) {
  if (g_dims[slot][0] == w && g_dims[slot][1] == h && g_dims[slot][2] == layers) return;
  g_dims[slot][0] = w, g_dims[slot][1] = h, g_dims[slot][2] = layers;
  const uint64_t ok = w && h && w <= 16384 && h <= 16384;
  g_ok = (g_ok & ~(uint64_t(1) << slot)) | ok << slot;
  ++g_dims_epoch;
}
struct { const uint64_t *ok; u32 count; } g_slot_sizes_ok = {&g_ok, kSlots};
bool SlotSizeOk(u32 slot) { return slot < kSlots && ((g_ok >> slot) & 1); }
bool DrawSmallKeepsOn() { return true; }
bool FastDrawVerifyOn() { return false; }
bool StepMemoOn() { return false; }
template <size_t n> bool SameBytes(const void *a, const void *b) { return !std::memcmp(a, b, n); }
bool StateKindsOn() { return true; }  // (port 1930: state_kinds_test.py has it)
namespace spec_fetch = renut::gpu::spec_fetch;
//BLOCK
struct ShaderCacheEntry { u32 textureFetchMask; };
struct SasrtSpecWords { u32 w[36]; };
struct FetchSpec { u32 bound[16], types_hi[12]; };
constexpr u32 kDefaultTextureWords[3] = {kNullTextureSlot, kNullTexture3DSlot, kNullTextureCubeSlot};
constexpr u32 kSpecTextureBits = 0x3FF00000u, kSpecSamplerBits = 0x000FFFE0u;
namespace spec_fetch = renut::gpu::spec_fetch;
//KEEP
bool SpecBoundSame(const SpecKeep &, const SharedConstants &) { return true; }  // (spec_bound_test.py has it)
u32 BoundEntriesOf(const SharedConstants &) { return 0; }
SpecKeep g_spec_pool[1], *g_spec_table = nullptr;
constexpr u32 kSpecTable = 6;
struct SpecAsk { const ShaderCacheEntry *vs_entry, *ps_entry; uint64_t dims; };
bool SpecKeepHolds(const SpecKeep &k, const SpecAsk &a) { return k.valid && k.vs_entry == a.vs_entry && k.ps_entry == a.ps_entry && k.dims_epoch == a.dims; }
struct TexelStepMemo { uint64_t key = ~0ull; u32 heights = 0; bool known = false; };
TexelStepMemo g_texel_step_memo[256];
uint64_t g_step_kept = 0;
void StepKeptDiffers(u32, u32, u32, u32) {}
enum : u32 { kSpecDiffer = 0, kSpecSame = 1, kSpecBoundOnly = 2 };
enum : uint64_t { kSsDeko3D = 1, kSsStackLayers = 2, kSsTexelStepSize = 4, kSsTexelStepRcp = 8, kSsPreshaderRcp = 16 };
uint64_t g_switches = 0;
u32 g_known3d_mask = 0xFFFFu, g_marks = 0;  // port 2005: the older marks of [7], in runs with their keys on
uint64_t SpecSwitches() { return g_switches; }
//PIECES
// The answers of a draw, made: the words of the fetch constants and what is read of the sizes.
SasrtSpecWords Make(const SharedConstants &sc, const ShaderCacheEntry &ps) {
  SasrtSpecWords s{};
  spec_fetch::Words(s.w, {.tex2d = sc.texture_indices[0], .tex3d = sc.texture_indices[1], .cube = sc.texture_indices[2], .samplers = sc.sampler_indices,
                          .mask = ps.textureFetchMask, .footprint = 0, .conversion = true, .exponent = true, .high = true, .scale = true});
  u32 scalars[kSpecScalars];
  SpecScalarsOf(sc, scalars);
  scalars[19] = sc.tessellation[3] != 0;  // (what the answers read of it)
  for (u32 j = 0; j < kSpecScalars; ++j) s.w[j % 7] = s.w[j % 7] * 31 + scalars[j];
  u32 any = 0, stacked = 0;  // (SasrtSpecWordsOf's 'any' of the 3D words)
  for (u32 bits = ps.textureFetchMask; bits; bits &= bits - 1) {
    const u32 k = u32(std::countr_zero(bits)), word = sc.texture_indices[1][k];
    any |= u32(word != kNullTexture3DSlot), stacked |= ((word >> 31) & 1u) << k;
  }
  if (any) s.w[1] = s.w[1] * 31 + (0x80000000u | stacked);
  SpecSizeWords(s, sc, ps, SpecSwitches());
  if (ps.textureFetchMask & 2u) s.w[7] |= g_marks;  // (a target's mark: nothing of the block, and of these states alone)
  return s;
}
struct Counts { u32 spec_words = 0; } g_steady_counts;
uint64_t g_spec_gen = 1;
struct Fast { const void *spec_held_keep; uint64_t spec_held_dims; };
// RestateSettleLocked, as far as the spec answers go.
enum { kWwWords };
bool WordsRefused(int, const SpecKeep *, const SharedConstants &) { return false; }
bool Settle(Fast &f, SpecKeep &keep, SharedConstants &sc) {
//SETTLE
  g_sc_spec_exempt = 0;
  if (!held) { ++g_spec_gen; f.spec_held_keep = &keep; }
  return true;
}
void Push() { g_spec_lines_seen |= g_sc_dirty & ~g_sc_spec_exempt; g_sc_dirty = 0; g_sc_spec_exempt = 0; }
int main(int argc, char **argv) {
  const int runs = argc > 1 ? std::atoi(argv[1]) : 300;
  int bad = 0;
  uint64_t made[2] = {}, renewed[2] = {}, refused[2] = {}, settled[2] = {}, wrong = 0, moves = 0;
  for (int off = 0; off < 2; ++off) {
    banjo::renut_gpu::g_ab_off_plain = off ? 1285 : 0;
    std::mt19937 r(1877);
    for (int run = 0; run < runs; ++run) {
      std::memset(&g_draw_sc, 0, sizeof(g_draw_sc));
      g_sc_dirty = g_sc_spec_exempt = 0, g_spec_lines_seen = ~0u, g_shared_marks.scalars_seen = true, g_spec_scalars = {}, kSpecScalarsMost = run % 2 ? 3 : 12;
      g_table = r() % 3 ? 16384 : 0, g_model = r() % 2;
      const spec_word7::Marks marks{run % 3 == 1, run % 3 == 2};
      g_known3d_mask = spec_word7::Known3dMask(marks), g_marks = (marks.fixed16 ? spec_word7::kFixed16 : 0u) | (marks.wide_alpha ? 5u << spec_word7::kWideAlphaShift : 0u);
      g_switches = kSsDeko3D | (r() % 4 ? kSsStackLayers : 0) | (r() % 3 ? 0 : kSsTexelStepSize) | (r() % 4 ? kSsTexelStepRcp : 0) | (r() % 2 ? kSsPreshaderRcp : 0);
      for (u32 s = 0; s < kSlots; ++s) SetDims(s, 1 + r() % 512, 1 + r() % 512, 1u << (r() % 4));
      constexpr u32 kStates = 6;
      ShaderCacheEntry ps[kStates]; SpecKeep keep[kStates], first; SpecKeep *cur = &first;
      static_assert(kStates == kSpecTable);
      g_spec_table = keep;
      uint64_t number[kStates] = {};
      // Each state's textures, by its fetch constants: the words' bits stay, the slot is another now and then.
      struct Tex { u32 dim, bits, slot[2], sampler; } tex[kStates][16];
      for (u32 s = 0; s < kStates; ++s) {
        ps[s].textureFetchMask = (r() & r() & 0xFFFFu) | 1u;
        for (Tex &t : tex[s]) {
          const u32 kind = r() % 10;
          t = {kind == 0 ? 1u : kind == 1 ? 2u : 0u, kind == 2 ? (r() % 8) << 26 : kind == 0 ? (r() % 3 ? 0x80000000u : 0u) | (r() % 4 == 0 ? (r() % 8) << 26 : 0u) : 0u, {3 + u32(r() % (kSlots - 3)), 3 + u32(r() % (kSlots - 3))}, (r() % 4) << 5};
          if (t.dim == 1 && !t.bits && r() % 2) t.slot[r() % 2] = kNullTexture3DSlot;
          else if (t.dim == 1 ? r() % 4 == 0 : t.dim || t.bits) t.slot[1] = t.slot[0];
        }
      }
      Fast f{nullptr, 0};
      // The passes, of two states each: their scales, corner, tessellation and whether they draw to the whole screen.
      constexpr u32 kPasses = 3;
      struct Pass { float scale, corner; u32 heights, screen; } pass[kPasses];
      const auto pass_new = [&](Pass &p) { p = {1.0f + float(r() % 9), float(r() % 2) * 320.0f, u32(r() % 3), u32(r() % 8 == 0)}; };
      for (Pass &p : pass) pass_new(p);
      u32 in = 0;
      for (u32 n = 0; n < 600; ++n) {
        // Between two draws: textures come and go, a state gets another texture, the tables come in, the heights move.
        if (r() % 25 == 0) { ++moves; const u32 s = 3 + r() % (kSlots - 3); r() % 24 ? SetDims(s, 1 + r() % 512, 1 + r() % 512, 1u << (r() % 4)) : SetDims(s, 0, 0, 0); }
        if (r() % 40 == 0) tex[r() % kStates][r() % 16].slot[r() % 2] = 3 + r() % (kSlots - 3);
        if (r() % 40 == 0) { Tex &t = tex[r() % kStates][r() % 16]; if (r() % 2) t.sampler = (r() % 4) << 5; else t.bits = (t.dim == 1 ? t.bits & 0x80000000u : 0u) | (r() % 8) << 26; }
        // A pass begins, now and then with other scalars than before; a draw's words on the same lines that no answer reads.
        if (n == 0 || r() % 10 == 0) {
          in = r() % kPasses;
          if (r() % 8 == 0) pass_new(pass[in]);
          const Pass &p = pass[in];
          const float o[2] = {p.corner, 0.0f};
          const u32 t[4] = {0, 0, 0, p.heights};
          SetShared(g_draw_sc, g_draw_sc.resolution_scale, p.scale), SetShared(g_draw_sc, g_draw_sc.pixel_origin, o);
          SetShared(g_draw_sc, g_draw_sc.tessellation, t), SetShared(g_draw_sc, g_draw_sc.screen_space, p.screen);
        }
        if (r() % 8 == 0) { const float size[2] = {float(r() % 5), 1.0f}; SetShared(g_draw_sc, g_draw_sc.viewport_size, size); }
        if (!off && r() % 100 == 0) { constexpr int kHalves[] = {0, 0, 0, 0, 1286, 1286, 100212, 100200}; banjo::renut_gpu::g_ab_off_plain = kHalves[r() % 8]; }
        if (r() % 2000 == 0) g_table = 16384;
        if (r() % 2000 == 0) g_model = true;
        if (r() % 300 == 0) { const u32 h = r() % 4; std::memcpy(&g_draw_sc.pad_1352[1], &h, 4); g_sc_dirty |= kSpecHeightsLine; }
        const u32 s = in * 2 + r() % 2, turn = r() % 2;
        for (u32 bits = ps[s].textureFetchMask; bits; bits &= bits - 1) {
          const u32 k = u32(std::countr_zero(bits));
          const Tex &t = tex[s][k];
          SetSlotWords(g_draw_sc, k, t.dim, t.bits | t.slot[turn], t.sampler);
        }
        // A draw found by its state's object: only when the epochs are those of the draw before.
        const bool object = number[s] && keep[s].valid && number[s] == keep[s].answers_gen && f.spec_held_dims == g_dims_epoch;
        bool drawn = false;
        if (object && r() % 4) {
          if (keep[s].dims_epoch != g_dims_epoch && !SpecSizesKeptOn()) ++refused[off];
          else {
            const u32 seen_before = g_spec_lines_seen, exempt_before = g_sc_spec_exempt;
            if (f.spec_held_keep != &keep[s]) f.spec_held_keep = nullptr;
            drawn = Settle(f, keep[s], g_draw_sc);
            if (drawn) { cur = &keep[s]; ++settled[off]; Push(); }
            else g_spec_lines_seen = seen_before, g_sc_spec_exempt = exempt_before;
          }
        }
        if (!drawn) {  // FastDrawLocked's
          Push();
          const SpecAsk ask{&ps[s], &ps[s], g_dims_epoch};
          bool hit = SpecKeepHolds(*cur, ask);
          if (hit && (g_spec_lines_seen & kSpecLines) != 0) { hit = SpecInputsCompare(*cur, g_draw_sc, g_spec_lines_seen) == kSpecSame; if (hit) g_spec_lines_seen = 0; }
          if (!hit && SpecSizesRenew(*cur, ask, g_draw_sc)) { hit = true; g_spec_lines_seen = 0; ++renewed[off]; }
          if (!hit) {
            SpecKeep *const o = &keep[s];
            const bool found = o != cur && (SpecKeepHolds(*o, ask) ? SpecInputsSame(*o, g_draw_sc) : SpecSizesRenew(*o, ask, g_draw_sc));
            cur = o;
            if (found) g_spec_lines_seen = 0;
            else {
              static uint64_t seq = 0;
              o->words = Make(g_draw_sc, ps[s]), o->answers_gen = ++seq, o->dims_epoch = g_dims_epoch, o->valid = true;
              o->vs_entry = o->ps_entry = &ps[s], o->fetches = ps[s].textureFetchMask;
              SpecKeepInputs(*o, g_draw_sc);
//TAKEN
              g_spec_lines_seen = 0;
              ++made[off];
            }
          }
          f = {cur, g_dims_epoch};
          number[s] = cur->answers_gen;
        }
        const SasrtSpecWords now = Make(g_draw_sc, ps[s]);
        u32 steps[2][2];  // the usual words' loop and the way for any words
        SsasrTexelStepWords(g_draw_sc, ps[s].textureFetchMask, steps[0]), SsasrTexelStepWordsAny(g_draw_sc, ps[s].textureFetchMask, steps[1]);
        wrong += std::memcmp(steps[0], steps[1], sizeof(steps[0])) != 0;
        // (A table that has come in is seen when the answers are next looked at for another reason, as before.)
        SasrtSpecWords kept = cur->words;
        if (cur->ps_entry != &ps[s]) { std::printf("another state's answers\n"); return 9; }
        bool same = true;
        for (u32 w = 0; w < 36; ++w) {
          const u32 late = w == 35 ? 0xFFFF0000u | 64u | 8u : w == 7 ? 0xFFFFu << 11 : 0u;
          if ((now.w[w] ^ kept.w[w]) & ((g_table && g_model) || !late ? ~0u : ~late)) same = false;
        }
        wrong += !same && (((g_table != 0) == ((kept.w[35] & 8u) != 0 || !(g_switches & kSsTexelStepRcp))) &&
                           (g_model == ((kept.w[35] & 64u) != 0) || !(g_switches & kSsPreshaderRcp)));
      }
    }
  }
  std::printf("made %llu (without the key %llu), renewed %llu, by their object %llu (%llu), objects refused %llu (%llu), sizes moved %llu times, wrong %llu\n",
              (unsigned long long)made[0], (unsigned long long)made[1], (unsigned long long)renewed[0], (unsigned long long)settled[0],
              (unsigned long long)settled[1], (unsigned long long)refused[0], (unsigned long long)refused[1], (unsigned long long)moves, (unsigned long long)wrong);
  if (wrong) ++bad, std::printf("FAIL: answers that are not the draw's\n");
  if (made[0] * 3 >= made[1] * 2 || refused[0] || settled[0] <= settled[1]) ++bad, std::printf("FAIL: not fewer\n");
  return bad;
}
'''


def cut(text, start, end, more=''):
    i = text.index(start)
    return text[i:text.index(end, i)] + more


def main():
    draw = (RENDER / 'draw.cpp').read_text(encoding='utf-8', errors='replace').replace('\r\n', '\n')
    objects = (RENDER / 'state_objects.inl').read_text(encoding='utf-8', errors='replace').replace('\r\n', '\n')
    clang = shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
    body = lambda start: cut(draw, start, '\n}\n', '\n}\n')
    pieces = [body('[[gnu::noinline]] void SlotWordsChanged('),
              body('[[gnu::always_inline]] inline void SetSlotWords(').replace('static_assert(', 'static_assert(true || ').replace('offsetof(SharedConstants, sampler_indices)', '0').replace('SharedLinesOf(128, 4)', '4u'),
              body('[[gnu::always_inline]] inline u32 StepHeightsWord('), body('[[gnu::always_inline]] inline void StepInputsKeep('),
              body('[[gnu::always_inline]] inline bool StepInputsSame('), 'void SsasrTexelStepWords(const SharedConstants &sc, u32 ps_fetches, u32 out[2]);\n',
              body('[[gnu::always_inline]] inline bool StepBitsSame(') + body('[[gnu::always_inline]] inline bool StepWordsHold('),
              cut(draw, '[[gnu::always_inline]] inline bool Spec3dSlotsOn() {', '// (\'sc\': the draws\' block, whose marks say what was written.') +
              body('\ninline bool SpecShortCompareOn(') + body('[[gnu::noinline]] void SpecKeepInputs('),
              body('[[gnu::noinline]] bool TexelStepKnownScaled('), body('[[gnu::noinline]] void SsasrTexelStepWordsAny(') +
              body('void SsasrTexelStepWords(const SharedConstants &sc, u32 ps_fetches, u32 out[2]) {'),
              cut(draw, 'struct SpecScalarsNames {', '\n[[gnu::noinline]] void SpecScalarsNumber(', '\n') + body('[[gnu::cold, gnu::noinline]] void SpecScalarsNumbersForget() {') +
              body('[[gnu::noinline]] void SpecScalarsNumber(') + body('[[gnu::noinline]] u32 SpecScalarsDiffer(') +
              body('[[gnu::noinline]] u32 SpecInputsCompare('), body('[[gnu::always_inline]] inline bool SpecInputsSame('),
              cut(draw, 'struct SpecSizeWord {', '\n// Port 1428 (host code round, 2026-12-27): one copy, called: 6 KB'),
              cut(draw, 'u32 g_spec_sizes_kept = 0;', '\n// Port 1805 (2026-12-27): what banjo_renut_fast_draw_verify')]
    marks = cut(draw, 'constexpr u32 kSharedLines = ', 'struct alignas(64) FillMarks {')
    mark = cut(draw, 'constexpr u32 &g_sc_dirty = ', '// halo3-nx (2026-11-02): the device\'s loop constants, byte-swapped')
    block = (cut(draw, 'struct SharedConstants {', '\n};\n', '\n};\n') + marks + 'SharedConstants g_draw_sc;\n' + mark +
             cut(draw, 'constexpr u32 kSpecLines =', '// When one of those lines was written, the words') +
             cut(draw, 'constexpr u32 kSpecScalars = 20;', 'REXCVAR_DEFINE_BOOL(renut_spec_lines_narrow') +
             body('[[gnu::always_inline]] inline u32 SpecBaseWord(') + body('[[gnu::always_inline]] inline void SpecScalarsOf('))
    keep = cut(draw, 'struct alignas(64) SpecKeep {', '// pgr4-nx (2026-12-07, A/B 491): the keeps, the current one')
    taken = '    if (g_spec_lines_seen & kSpecScalarLines)\n      g_shared_marks.scalars_seen = true;  // port 1878\n'
    if draw.count(taken + '    g_spec_lines_seen = 0;\n') != 1:
        print('FAIL: the answers made take the written lines away and say it to nobody')
        return 1
    settle = cut(objects, '  const bool held = f.spec_held_keep == &keep;', '  g_sc_spec_exempt = 0;\n')
    bad = 0
    # 4. In the source: a size is read by these alone, and SpecSizeWords sets no bit outside its list.
    spec_words = body('[[gnu::noinline]] SasrtSpecWords SasrtSpecWordsOf(')
    if re.search(r'TextureSlotDims|SlotSizeOk|SsasrTexelStepWords|Deko3DRcp', spec_words) or spec_words.count('SpecSizeWords(') != 1:
        print('FAIL: SasrtSpecWordsOf reads a size or a table itself'); bad += 1
    for name in ('FetchSpec FetchSpecWords(', 'u32 SasrtPlainFetchMask(', 'u32 SasrtClipBit('):
        for m in re.finditer(re.escape(name), draw):
            end = draw.index('\n}\n', m.start())
            if draw.find(';', m.start()) > draw.find('{', m.start()) and re.search(r'TextureSlotDims|SlotSizeOk', draw[m.start():end]):
                print('FAIL:', name, 'reads a size'); bad += 1
    sets = set(re.findall(r's\.w\[(\d+)\] \|=', pieces[12]))
    listed = set(re.findall(r'\{(\d+), ', pieces[12].split('kSpecSizeWords[]')[1].split(';')[0]))
    if sets != listed:
        print('FAIL: SpecSizeWords sets', sets, 'and the list has', listed); bad += 1
    # (Port 1895 asks for the three places beside the slot what is asked for the slot.)
    if len(re.findall(r'SpecSizesRenew\(', draw)) != 4 or 'k != current && (SpecKeepHolds(*k, a) ? SpecInputsSame(*k, sc) : SpecSizesRenew(*k, a, sc))' not in draw or \
            len(re.findall(r'SpecSizesStand\(', draw)) != 2 or objects.count('SpecSizesStand(') != 1:
        print('FAIL: asked somewhere this test does not know'); bad += 1
    text = '\n'.join(pieces)
    if draw.count('g_spec_lines_seen = 0;') != 6 or objects.count('g_spec_lines_seen = 0;') != 2:
        print('FAIL: the written lines are taken away at a place this test does not know'); bad += 1
    broken = {
        'real': (lambda p, s: (p, s)),
        'a volume texture\'s step taken for the null one\'s': (lambda p, s: (p.replace(' | (sc.texture_indices[1][r] ^ kNone)', ''), s)),
        'a scaled texture\'s step by its size alone': (lambda p, s: (p.replace('other |= (word & 7u << 26) | ', 'other |= '), s)),
        'the lines written not asked for the scalars': (lambda p, s: (p.replace('((m.spec_seen | (m.dirty & ~m.spec_exempt)) & kSpecScalarLines) != 0', 'false'), s)),
        'the answers made say nothing of the lines': (lambda p, s: (p + '\n#define NOT_SAID\n', s)),
        'the numbers begin again unnoticed': (lambda p, s: (p.replace('    SpecScalarsNumbersForget();\n', ''), s)),
        'the number of other answers': (lambda p, s: (p.replace('  k.scalars_no = 0;  // port 1878\n', '').replace('if (!d && on)', 'if (on)'), s)),
        'scaled textures by their bits': (lambda p, s: (p.replace('return fits == k.step_bits && (words & (7u << 26)) == 0;', 'return fits == k.step_bits;'), s)),
        'other sizes not asked': (lambda p, s: (p.replace('return fits == k.step_bits && (words', 'return (words'), s)),
        'words noted under other sizes': (lambda p, s: (p.replace('  StepInputsKeep(k, sc);  // (the words the step words are of', '  // (the words the step words are of'), s)),
        'sizes not looked at': (lambda p, s: (p.replace('if ((now.w[w.at] ^ k.words.w[w.at]) & (w.at == 7 ? w.bits & g_known3d_mask << spec_word7::kKnown3dShift : w.bits))', 'if (false)'), s)),
        'the words not compared': (lambda p, s: (p.replace('if (SpecInputsCompare(k, sc, ~0u) != kSpecSame)\n    return false;\n  StepInputsKeep', 'StepInputsKeep'), s)),
        'the layers left out': (lambda p, s: (p.replace('{34, ~0xFFu}, ', ''), s)),
        'the 2D steps left out': (lambda p, s: (p.replace('0xFFFFu << 16 | 64u', '64u'), s)),
        'the 3D steps left out': (lambda p, s: (p.replace('{7, 0xFFFFu << 11}, ', ''), s)),
        'another volume texture whatever its size': (lambda p, s: (p.replace('  if (!SpecSizesSame(k, sc))\n    return false;\n  for', '  for'), s)),
        'another volume texture whatever its flags': (lambda p, s: (p.replace('((a ^ b) >> 20 == 0 && ', '('), s)),
        'the null texture for a volume one': (lambda p, s: (p.replace(' && a != kDefaultTextureWords[1] && b != kDefaultTextureWords[1]', ''), s)),
        'another 2D word let through with it': (lambda p, s: (p.replace('((sc.sampler_indices[r] ^ q.samplers[i]) & kSpecSamplerBits)) != 0 || ', '0u) != 0 && false || '), s)),
        'an object asks nothing': (lambda p, s: (p, s.replace('if (!SpecSizesStand(keep, sc))\n      return WordsRefused(kWwWords, &keep, sc);', 'keep.dims_epoch = g_dims_epoch;'))),
    }
    with tempfile.TemporaryDirectory() as d:
        for i, (name, change) in enumerate(broken.items()):
            p, s = change(text, settle)
            if name != 'real' and (p, s) == (text, settle):
                print('FAIL: the text to break is gone:', name); bad += 1
                continue
            c, exe = pathlib.Path(d) / ('t%d.cpp' % i), pathlib.Path(d) / ('t%d.exe' % i)
            most = 'constexpr u32 kSpecScalarsMost = 0xFFFF;'
            assert p.count(most) == 1
            p = p.replace(most, 'u32 kSpecScalarsMost = 12;')
            c.write_text(CPP.replace('//BLOCK', block).replace('//KEEP', keep).replace('//TAKEN', '' if 'NOT_SAID' in p else taken)
                         .replace('//PIECES', p).replace('//SETTLE', s), encoding='utf-8')
            r = subprocess.run([clang, '-std=c++20', '-O2', '-static', '-w', '-I', str(RENDER), str(c), '-o', str(exe)], capture_output=True, text=True)
            if r.returncode:
                print(name, 'does not compile:\n', r.stderr[:3000]); return 1
            r = subprocess.run([str(exe), '300'], capture_output=True, text=True, timeout=100)
            print(name + ':', r.stdout.strip().replace('\n', '; '))
            if name == 'real':
                bad += r.returncode != 0
            elif "not the draw's" not in r.stdout and "another state's" not in r.stdout:
                print('FAIL: not noticed'); bad += 1
    print('ok' if not bad else '%d faults' % bad)
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
