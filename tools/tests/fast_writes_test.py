"""Port 1742: what a fast draw notes of its targets (render/draw.cpp NoteFastWrites) from the pipeline key's notes, against the form before it
(NoteFastWritesBefore, A/B 1250's off half), both compiled from the source: random draws, clears, other writes and targets made again. Every
number of every target is the same after each draw but the order of the EDRAM's writes, of which only what is asked of it must be: whether
the colour over a depth target's EDRAM was written after its stencil (StencilFromColourDue)."""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RENDER = ROOT + '/app/src/renut_engine/gpu/render/'

HEAD = r'''
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>
#include "edram_stencil_rule.h"
#include "depth_keep_rule.h"
using u32 = uint32_t; using u8 = uint8_t;
using namespace renut::gpu;
namespace d3d { constexpr u32 kMaxRenderTargets = 4; }
namespace plume { struct RenderRect { int left, top, right, bottom; }; enum class RenderFormat { OTHER, D32_FLOAT, D24 }; }
struct PipelineKey { u32 point_sprite = 0, color_count = 0, color_mask = 0, depth_control = 0, stencil_ref_mask = 0; };
enum Fwb { kFwVerify, kFwViewSync, kFwShadowDirtyRect, kFwAliasedColour };
enum Ftb { kFtNotesQuick, kFtEdramStencil, kFtRrCovered, kFtDepthDiags };
static bool Fw(uint64_t w, Fwb b) { return (w >> b) & 1; }
static bool Ft(uint64_t w, Ftb b) { return (w >> b) & 1; }
struct HostSurface {
  bool depth = false, stencil_used = false;
  plume::RenderFormat format{};
  uint64_t generation = 1, writes = 0, write_seq = 0, depth_kept_writes = 0, blur_draw_seq = 0, rr_notes = 0;
  uint64_t es_stencil_generation = 0, es_stencil_order = 0;
  uint8_t es_slot = 0;
  const HostSurface *synced_view = nullptr;
  u32 color_info_word = 0, guest_va = 0;
};
struct Targets { HostSurface *colors[4] = {}; u32 color_count = 0; HostSurface *depth = nullptr; };
#define REXCVAR_GET(x) false
namespace banjo::renut_gpu { static int g_ab_off_plain = 0; }
'''
WORLD_HEAD = r'''
static std::vector<uint64_t> log_;
static uint64_t g_surface_write_seq = 0, g_blur_color_write_last = 0;
static const HostSurface *g_ui_depth_diag = nullptr;
static struct { const HostSurface *src = nullptr; } g_cdiag;
static uint64_t slow_ = 0;
static void Note(uint64_t what, const HostSurface *s, uint64_t more) { log_.push_back(what << 56 | uint64_t(s->guest_va) << 40 | (more & 0xFFFFFFFFFFull)); }
static void UiDepthDiagNoteDraw(HostSurface *d) { Note(1, d, 0); }
static void CascadeDiagDraw(u32 dc, u32 srm) { log_.push_back(uint64_t(dc) << 32 | srm); }
static void RrNoteDraw(HostSurface *c, bool, bool) { ++c->rr_notes; Note(2, c, c->writes); }
static void NoteDepthDirtyRect(HostSurface *d, const plume::RenderRect &r) { Note(3, d, r.left); }
static void SsasrAliasedColorWinsLocked(const Targets &t, u32 n, u32 mask) {
  Note(4, t.depth, mask ^ n);
  if (t.color_count && n && (mask & 0xF)) t.colors[0]->write_seq = ++g_surface_write_seq;
}
static void SasrtWarnStencilOnD32f(const HostSurface *d, bool, bool first) {
  if (first || d->format == plume::RenderFormat::D32_FLOAT) Note(5, d, first);
}
'''
MAIN = r'''
constexpr int kSurfaces = 9;
struct Set { HostSurface s[kSurfaces]; };
static void Make(Set &a) {
  for (int i = 0; i < kSurfaces; ++i) {
    a.s[i].guest_va = 0x100 + i; a.s[i].depth = i >= 5;
    a.s[i].format = i == 8 ? plume::RenderFormat::D32_FLOAT : i >= 5 ? plume::RenderFormat::D24 : plume::RenderFormat::OTHER;
    a.s[i].color_info_word = i >= 5 ? i - 5 : i;  // a depth target lies over a colour one's EDRAM
  }
}
template <typename EsColourT> static bool Due(const EsColourT *es, const uint16_t *slots, const HostSurface &d) {
  return StencilFromColourDue(es[slots[d.color_info_word & 0xFFF]].order(), d.es_stencil_generation == d.generation ? d.es_stencil_order : 0);
}
int main() {
  static Set A, B;
  Make(A), Make(B);
  std::mt19937 rng(7);
  uint64_t stands = 0, draws = 0;
  Targets ta, tb;
  PipelineKey key;
  for (int n = 0; n < 2000000; ++n) {
    const u32 what = rng() % 100;
    if (what < 2) {  // a target made again
      const int i = rng() % kSurfaces;
      const uint64_t g = 1000 + n;
      A.s[i].generation = B.s[i].generation = g;
      A.s[i].stencil_used = B.s[i].stencil_used = false;
      continue;
    }
    if (what < 6 && ta.color_count + (ta.depth != nullptr)) {  // a clear
      const u32 flags = rng() % 64;
      before::EdramStencilNoteClearLocked(ta, flags), after::EdramStencilNoteClearLocked(tb, flags);
      const uint64_t w = rng() % 2;
      before::g_surface_write_seq += w, after::g_surface_write_seq += w;
      continue;
    }
    if (what < 8 && ta.depth && Due(before::g_es_colour, before::g_es_slot, *ta.depth)) {  // the stencil taken from the colour
      if (!Due(after::g_es_colour, after::g_es_slot, *tb.depth)) { std::puts("not due"); return 1; }
      before::EsNoteStencil(ta.depth), after::EsNoteStencil(tb.depth);
      continue;
    }
    if (what < 20) {  // other targets
      ta = {}, tb = {};
      ta.color_count = tb.color_count = rng() % 8 ? (rng() % 4 != 0) : rng() % 5;
      for (u32 i = 0; i < ta.color_count; ++i) {
        const int s = rng() % 40 ? rng() % 5 : rng() % kSurfaces;
        ta.colors[i] = &A.s[s], tb.colors[i] = &B.s[s];
      }
      if (rng() % 4) {
        const int s = 5 + rng() % 4;
        ta.depth = &A.s[s], tb.depth = &B.s[s];
      }
    }
    if (what < 45) {  // another key
      key.color_count = rng() % 6 ? ta.color_count : rng() % 5;
      key.color_mask = rng() % 3 ? 0xFFFF : rng() & 0xFFFF & (rng() % 2 ? 0x0F0F : 0xFFFF);
      key.depth_control = rng() % 2 ? 0x16 : rng() % 3 ? (rng() & 0xFF) | (rng() % 2 ? 0x800 : 0) : rng();
      key.stencil_ref_mask = rng() % 2 ? 0xFFFF00 : rng();
    }
    const u32 dc = key.depth_control;
    const bool depth_writes = ((dc & 6) == 6) || DrawWritesStencil(dc, key.stencil_ref_mask);
    const bool es = (n >> 14) % 8 != 7;
    const uint64_t fw = (n >> 12) % 4 == 3 ? rng() & 15 : 0;
    const uint64_t ft = uint64_t(es) << kFtEdramStencil | ((n >> 13) % 4 == 3 ? uint64_t(rng() & 1) << kFtDepthDiags : 0);
    const plume::RenderRect r{int(rng() % 100), 0, 0, 0};
    before::g_ui_depth_diag = &A.s[5], after::g_ui_depth_diag = &B.s[5];
    before::g_cdiag.src = &A.s[6], after::g_cdiag.src = &B.s[6];
    const uint64_t was = after::slow_;
    before::NoteFastWritesBefore(ta, before::KeyHot::Of(key), depth_writes, r, fw, ft);
    after::NoteFastWrites(tb, after::KeyHot::Of(key), depth_writes, r, fw, ft | 1u << kFtNotesQuick);
    draws += es, stands += es && was == after::slow_;
    if (before::g_surface_write_seq != after::g_surface_write_seq || before::g_blur_color_write_last != after::g_blur_color_write_last ||
        before::log_ != after::log_) { std::printf("draw %d: the writes' number or a call differs\n", n); return 1; }
    before::log_.clear(), after::log_.clear();
    for (int i = 0; i < kSurfaces; ++i) {
      const HostSurface &a = A.s[i], &b = B.s[i];
      if (a.writes != b.writes || a.write_seq != b.write_seq || a.depth_kept_writes != b.depth_kept_writes || a.rr_notes != b.rr_notes ||
          a.blur_draw_seq != b.blur_draw_seq || a.stencil_used != b.stencil_used || (a.synced_view == nullptr) != (b.synced_view == nullptr)) {
        std::printf("draw %d: target %d differs\n", n, i);
        return 1;
      }
      if (a.depth && Due(before::g_es_colour, before::g_es_slot, a) != Due(after::g_es_colour, after::g_es_slot, b)) {
        std::printf("draw %d: depth target %d: another answer whether its stencil is the colour's\n", n, i);
        return 1;
      }
      if (a.depth && Due(before::g_es_colour, before::g_es_slot, a) && before::g_es_colour[a.color_info_word].generation != after::g_es_colour[b.color_info_word].generation) {
        std::printf("draw %d: depth target %d: another colour\n", n, i);
        return 1;
      }
    }
  }
  std::printf("%.1f %% of %llu draws noted nothing\n", 100.0 * double(stands) / double(draws), (unsigned long long)draws);
  return stands * 3 < draws;
}
'''


def piece(text, start, end='\n}\n'):
    a = text.index(start)
    return text[a:text.index(end, a) + len(end)]


def main():
    src = open(RENDER + 'draw.cpp', encoding='utf-8').read()
    es = src[src.index('struct EsLast {'):]
    old_stands = piece(es, '[[gnu::always_inline]] inline bool EsNoteStands(const Targets &t, u32 color_count')
    new_stands = piece(es, '[[gnu::always_inline]] inline bool EsNoteStands(const Targets &t, u32 notes')
    slow = piece(src, 'void EdramStencilNoteDrawSlow(const Targets &t, u32 color_count, u32 color_mask, u32 depth_control,\n'
                      '                              u32 stencil_ref_mask) {')
    slow = slow.replace('{', '{ ++slow_;', 1)
    clear = piece(src, 'void EdramStencilNoteClearLocked(const Targets &t, u32 flags) {')
    entries = src[src.index('EsColour *g_es_last_entry = nullptr;'):src.index('void EsNoteStencil(HostSurface *d)')]  # EsEntryOf, EsNoteColour
    common = [WORLD_HEAD, piece(src, 'struct KeyHot {', '\n};\n'), piece(es, 'struct EsLast {', '\n};\n'),
              'static EsLast g_es_last;\nstatic bool EsOn() { return true; }\n',
              src[src.index('struct EsColour {'):src.index('uint64_t g_es_done = 0')],
              'static u32 EsBase(const HostSurface *s) { return s->color_info_word & 0xFFFu; }\n', entries, piece(src, 'void EsNoteStencil(HostSurface *d) {'), slow, clear]
    before = common + [old_stands, piece(src, '[[gnu::cold, gnu::noinline]] void NoteFastWritesBefore(')]
    after = common + [old_stands, new_stands, piece(src, '[[gnu::cold, gnu::noinline]] void NoteStencilUsed('),
                      piece(src, '[[gnu::cold, gnu::noinline]] void NoteFastWritesBefore('),
                      piece(src, '[[gnu::always_inline]] inline void NoteColourWritten('),
                      piece(src, '[[gnu::noinline]] uint64_t NoteColoursLeft('),
                      piece(src, '[[gnu::always_inline]] inline void NoteFastWrites(')]
    program = HEAD + 'namespace before {\n' + '\n'.join(before) + '}\nnamespace after {\n' + '\n'.join(after) + '}\n' + MAIN
    program = re.sub(r'\[\[gnu::cold, gnu::noinline\]\] ', 'static ', program)
    with tempfile.TemporaryDirectory() as d:
        open(d + '/t.cpp', 'w', encoding='utf-8').write(program)
        subprocess.check_call(['clang++', '-std=c++20', '-O1', '-w', '-I', RENDER, '-o', d + '/t.exe', d + '/t.cpp'])
        bad = subprocess.call([d + '/t.exe'])
    print('FAILED' if bad else 'ALL OK')
    return bad


if __name__ == '__main__':
    sys.exit(main())
