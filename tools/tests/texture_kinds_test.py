#!/usr/bin/env python3
"""Port 1803: a texture slot kept from the draw before holds what a fill for this draw's shaders would put there.

A slot whose device bytes are the last fill's is not filled again (renut_texture_slots_kept). But the words of a slot depend on the shaders too: one
that is read through tfetch3D has its 2D texture in the 3D table (banjo_renut_fetch3d_on_2d), one that is read as a cube has a cube twin beside it
(renut_cube_twin). A slot the draw before read the one way and this draw reads the other was kept with the words of the first. Here the
program's own RefillTexturesLocked, KeepTextureBytes and SlotsOfAnotherKind (render/draw.cpp) go through random draws; the fill itself is a stand-in
that puts words of the texture and the kind there. Behind every draw each of its slots must hold what a new fill puts there. The rule as it was, and each of
its parts left out, must be noticed.

tabletennis-nx: some of the textures go through a depth resolve or a target's image. Their words change with every move of the
texture or the depth epoch; one whose image is a target of the draw is drawn out first, and no draw may be left without that; a fill may move the texture epoch itself, behind slots it has answered. They are
filled at every draw. The slots kept stand in the layout the sampling needs, with the fill's effects and counts.

    python tools/tests/texture_kinds_test.py        (needs a host C++ compiler; skipped without)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DRAW = ROOT + '/app/src/renut_engine/gpu/render/draw.cpp'

TEST = r'''
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
using u8 = uint8_t; using u32 = uint32_t;
namespace d3d {
constexpr u32 kTextureFetchSlots = 26, kDeviceOffsetTextures = 1024;
struct Device { u8 bytes[2048]; };
struct BaseTexture { u32 Format[6]; };
}
constexpr u32 kTextureFetchDeviceOffset = 128;
template <size_t N> bool SameBytes(const void *a, const void *b) { return std::memcmp(a, b, N) == 0; }
struct GuestDevice {
  const u8 *p;
  explicit GuestDevice(const u8 *b) : p(b) {}
  const d3d::Device &dev() const { return *reinterpret_cast<const d3d::Device *>(p); }
};
struct TextureFetch { u32 dword[6] = {}; };
struct Targets { const void *target = nullptr; };
namespace plume { enum class RenderTextureLayout { UNKNOWN, SHADER_READ }; }
struct HostTexture { plume::RenderTextureLayout layout = plume::RenderTextureLayout::SHADER_READ; };
void TransitionTextureLocked(HostTexture *t, plume::RenderTextureLayout l) { t->layout = l; }
struct HostSurface { plume::RenderTextureLayout layout = plume::RenderTextureLayout::UNKNOWN; };
struct DepthImage { plume::RenderTextureLayout layout = plume::RenderTextureLayout::UNKNOWN; };
void TransitionSurfaceLocked(HostSurface *s, plume::RenderTextureLayout l) { s->layout = l; }
void TransitionDepthImageLocked(DepthImage &d, plume::RenderTextureLayout l) { d.layout = l; }
struct BindEffects { HostTexture *transition[2] = {}; HostSurface *handover_surface = nullptr; DepthImage *handover_image = nullptr; bool float_sampled = false, words_viewed = false, depth_source = false; };
struct TextureObject {};
struct DrawResources { const TextureObject *slot[32] = {}; };
DrawResources *g_draw_resources = nullptr;
struct SharedConstants { u32 texture_indices[3][32] = {}, sampler_indices[32] = {}; };
enum { kFwVerify, kFwEarlyPrefetch, kFwTexSlotsKept };
constexpr uint64_t kFwUsualOn = 1u << kFwTexSlotsKept, kFwUsualOff = 0;
bool Fw(uint64_t w, int b) { return (w >> b) & 1; }
uint32_t g_float_counted = 0, g_words_counted = 0;
namespace banjo::renut_gpu { void CountDepthFloatSampled() { ++g_float_counted; } void CountDepthWords(bool) { ++g_words_counted; } }
struct FastState {
  bool textures_valid = false, tex_bytes_valid = false;
  uint64_t texture_frame = 0, texture_epoch = 0, depth_epoch = 0, texture_bind_gen = 0, layout_epoch = 0;
  u32 texture_mask = 0, tex_bytes_mask = 0, tex_3d_mask = 0, tex_cube_mask = 0, fx_float_sampled = 0, fx_words_viewed = 0;
  u8 tex_fetch_bytes[26][24] = {};
  u32 tex_word_bytes[26] = {}, texture_va[32] = {}, texture_header[32][6] = {};
  const TextureObject *texture_obj[32] = {};
  BindEffects fx[32];
} g_fast;
FastState &Fast() { return g_fast; }
uint64_t g_texture_epoch = 1, g_depth_epoch = 1, g_texture_bind_gen = 1, g_layout_epoch = 1, g_frame = 1;
uint64_t TextureFrameLocked() { return g_frame; }
uint64_t g_tex_slots_kept = 0, g_tex_slots_kept_draws = 0, g_tex_last = 0, g_tex_memo = 0, g_tex_bind = 0, g_fill_t[32] = {};
bool g_fill_timing = false, g_fill_prefetched = false;
struct { uint64_t fill_parts[4][6], fill_paths[12]; } g_steady_census;
uint64_t SteadyTicks() { return 0; }
void SteadyCase(u32, uint64_t, u32) {}
const Targets *g_handover_targets = nullptr;
HostSurface g_surface;
DepthImage g_image;
HostTexture g_textures[8];
bool HandOverSourceIsDrawTarget(const HostSurface *s) { return g_handover_targets && g_handover_targets->target == s; }
u32 g_fetch_3d_mask = 0, g_draw_cube_mask = 0;
d3d::BaseTexture g_headers[8];
u32 SlotTextureVa(const GuestDevice &d, u32 r) { u32 v; std::memcpy(&v, d.p + d3d::kDeviceOffsetTextures + 4 * r, 4); return v; }
const d3d::BaseTexture *SlotHeader(u32 va) { return &g_headers[va & 7]; }
TextureFetch DeviceTextureFetch(const d3d::Device &d, u32 r) { TextureFetch f; std::memcpy(f.dword, d.bytes + kTextureFetchDeviceOffset + 24 * r, 24); return f; }
void FdlVerifyTextures(const GuestDevice &, const Targets &, SharedConstants &, u32, const TextureFetch *, uint64_t, bool) {}
// The fill's words for a slot: a 2D texture in the 2D table, in the 3D one when it is read through tfetch3D, with its twin when read as a cube.
// (Texture 1 of the game is a real volume: it stands in the 3D table however it is read.)
// Texture 5 goes through a depth resolve, 6 through a target's image, 7 through one that was taken: another word at each move of an epoch.
bool g_drawn_out = false;  // (texture 6: until it is resolved to again)
void Words(const u8 *device, u32 r, u32 (&w)[4]) {
  const TextureFetch f = DeviceTextureFetch(*reinterpret_cast<const d3d::Device *>(device), r);
  const u32 id = f.dword[0];
  const bool volume = id == 1, stacked = !volume && ((g_fetch_3d_mask >> r) & 1), cube = !volume && !stacked && ((g_draw_cube_mask >> r) & 1);
  w[0] = volume || stacked ? 0 : id + 100, w[1] = volume || stacked ? id + 200 : 0, w[2] = cube ? id + 300 : 0, w[3] = f.dword[3];
  if (id >= 5 && !(id == 6 && g_drawn_out))
    w[0] = w[0] * 7 + u32(g_texture_epoch * 1000) + (id == 5 ? u32(g_depth_epoch * 777777) : 0);
}
uint64_t g_filled = 0;
std::mt19937 g_moves(7);
void FillTextures(const GuestDevice &device, u32 mask, SharedConstants &sc, BindEffects *fx, bool *all_memo, const TextureFetch *, const void *, const void *, u32) {
  for (u32 b = mask; b; b &= b - 1) {
    const u32 r = u32(std::countr_zero(b)), id = DeviceTextureFetch(device.dev(), r).dword[0];
    u32 w[4];
    if (id == 6 && !g_drawn_out && HandOverSourceIsDrawTarget(&g_surface)) g_drawn_out = true, ++g_texture_epoch;
    Words(device.p, r, w);
    fx[r] = {};
    fx[r].transition[0] = &g_textures[id];
    fx[r].depth_source = id == 5, fx[r].handover_surface = id == 6 && !g_drawn_out ? &g_surface : nullptr, fx[r].handover_image = id == 7 ? &g_image : nullptr;
    fx[r].float_sampled = id == 5 || id == 3, fx[r].words_viewed = id == 7;
    g_float_counted += fx[r].float_sampled, g_words_counted += fx[r].words_viewed;
    g_textures[id].layout = plume::RenderTextureLayout::SHADER_READ;
    if (id == 6) g_surface.layout = plume::RenderTextureLayout::SHADER_READ;
    if (id == 7) g_image.layout = plume::RenderTextureLayout::SHADER_READ;
    for (u32 d = 0; d < 3; ++d) sc.texture_indices[d][r] = w[d];
    sc.sampler_indices[r] = w[3];
    ++g_filled;
    if (g_moves() % 200 == 0) ++g_texture_epoch;  // (a view made: the slots before this one hold answers of the epoch before)
  }
  *all_memo = true;
}
@CODE@
int main() {
  std::mt19937 rng(1803);
  alignas(16) static u8 device[2048] = {};
  static SharedConstants sc;
  Targets targets;
  u32 differ = 0;
  uint64_t slots = 0, layouts = 0, counts = 0, stale = 0;
  u32 entry_3d = 0, entry_cube = 0, mask = 0;
  for (u32 n = 0; n < 400000; ++n) {
    if (rng() % 3) {  // other shaders: other slots, read another way
      mask = rng() & rng() & 0xFF;
      entry_3d = rng() % 3 ? 0 : rng() & rng() & mask;
      entry_cube = rng() % 3 ? 0 : rng() & rng() & mask & ~entry_3d;
    }
    for (u32 k = rng() % 3; k; --k) {
      const u32 r = rng() % 8, id = rng() % 8, sampler = rng() % 2;
      std::memcpy(device + kTextureFetchDeviceOffset + 24 * r, &id, 4);
      std::memcpy(device + kTextureFetchDeviceOffset + 24 * r + 12, &sampler, 4);
      std::memcpy(device + d3d::kDeviceOffsetTextures + 4 * r, &id, 4);
    }
    g_fetch_3d_mask = entry_3d, g_draw_cube_mask = entry_cube;
    if (rng() % 64 == 0) ++g_texture_epoch;
    if (rng() % 64 == 0) ++g_depth_epoch;
    if (rng() % 32 == 0) g_drawn_out = false, ++g_texture_epoch;
    if (rng() % 16 == 0) ++g_layout_epoch, (rng() & 1 ? g_surface.layout : rng() & 1 ? g_image.layout : g_textures[rng() % 8].layout) = plume::RenderTextureLayout::UNKNOWN;
    if (rng() % 8 == 0) targets.target = rng() & 1 ? &g_surface : nullptr;
    FastState &f = g_fast;
    const bool known = f.tex_bytes_valid && (rng() & 1);  // (SteadyRetextureLocked and the usual form say which bytes are the same; else each is asked)
    const uint64_t epoch_before = g_texture_epoch;
    RefillTexturesLocked<true>(device, sc, targets, mask, known ? SlotsWithBytesSame(f, device, mask & f.tex_bytes_mask) : ~0u, known, kFwUsualOn, false, nullptr, nullptr, 0);
    u32 floats = 0, words = 0;
    const bool epoch = g_texture_epoch != epoch_before;  // (a fill that moved the epoch itself: the through slots' words are of before or behind it)
    for (u32 b = mask; b; b &= b - 1) {
      const u32 r = u32(std::countr_zero(b));
      u32 w[4];
      Words(device, r, w);
      ++slots;
      const u32 id = DeviceTextureFetch(*reinterpret_cast<const d3d::Device *>(device), r).dword[0];
      layouts += g_textures[id].layout != plume::RenderTextureLayout::SHADER_READ || (id == 6 && !g_drawn_out && g_surface.layout != plume::RenderTextureLayout::SHADER_READ) ||
                 (id == 7 && g_image.layout != plume::RenderTextureLayout::SHADER_READ);
      floats += id == 5 || id == 3, words += id == 7;
      const BindEffects &fx = f.fx[r];
      counts += fx.transition[0] != &g_textures[id] || fx.depth_source != (id == 5) || fx.handover_surface != (id == 6 && !g_drawn_out ? &g_surface : nullptr) ||
                (id == 6 && !g_drawn_out && targets.target) ||
                std::memcmp(f.tex_fetch_bytes[r], device + kTextureFetchDeviceOffset + 24 * r, 24) || f.texture_va[r] != id ||
                std::memcmp(f.texture_header[r], g_headers[id].Format, 24);
      if (epoch && id >= 5 && !(id == 6 && g_drawn_out)) { ++stale; continue; }
      differ += sc.texture_indices[0][r] != w[0] || sc.texture_indices[1][r] != w[1] || sc.texture_indices[2][r] != w[2] || sc.sampler_indices[r] != w[3];
    }
    counts += f.fx_float_sampled != floats || f.fx_words_viewed != words || g_float_counted != floats || g_words_counted != words;
    g_float_counted = g_words_counted = 0;
  }
  differ += u32(layouts + counts);
  std::printf("%llu slots of 400000 draws, %llu filled: %u hold other words than a fill's\n", (unsigned long long)slots, (unsigned long long)g_filled, differ);
  std::fprintf(stderr, "%llu slots through a resolve or an image not compared; %llu layouts, %llu effects or counts differ\n",
               (unsigned long long)stale, (unsigned long long)layouts, (unsigned long long)counts);
  return differ ? 1 : g_filled * 10 > slots * 9 ? 2 : 0;  // (2: nothing is kept any more)
}
'''


def piece(text, start, end='\n}\n'):
    at = text.index(start)
    return text[at:text.index(end, at) + len(end)]


WAS = 'return g_fetch_3d_mask | f.tex_3d_mask | (g_draw_cube_mask ^ f.tex_cube_mask);'
BROKEN = [('the rule as it was', 'return g_fetch_3d_mask;'),
          ('the last fill\'s tfetch3D slots left out', 'return g_fetch_3d_mask | (g_draw_cube_mask ^ f.tex_cube_mask);'),
          ('this draw\'s tfetch3D slots left out', 'return f.tex_3d_mask | (g_draw_cube_mask ^ f.tex_cube_mask);'),
          ('the cubes left out', 'return g_fetch_3d_mask | f.tex_3d_mask;'),
          ('nothing kept', 'return ~0u;')]
THROUGH = [('a slot through a depth resolve kept', 'if (fx.depth_source || fx.handover_surface || fx.handover_image)\n', 'if (fx.handover_surface || fx.handover_image)\n'),
           ('a slot through a target\'s image kept', 'if (fx.depth_source || fx.handover_surface || fx.handover_image)\n', 'if (fx.depth_source || fx.handover_image)\n'),
           ('a slot through a taken image kept', 'if (fx.depth_source || fx.handover_surface || fx.handover_image)\n', 'if (fx.depth_source || fx.handover_surface)\n'),
           ('a texture left in its layout', '        if (layouts_moved)\n', '        if (false)\n'),
           ('the kept slots not counted', '          ++float_sampled;\n', '')]


def main():
    text = open(DRAW, encoding='utf-8').read()
    bad = 0
    # Only a fill keeps the bytes, and every state that ends without one says so (else 'the last fill' would be another one's).
    kept = [m.start() for m in re.finditer(r'KeepTextureBytes\(f, slots', text)]
    if len(kept) != 1 or text.count('KeepSlotBytes(f, device_state, ') != 1 or text.count('f.tex_bytes_mask = ') != 1 or text.count('SlotsOfAnotherKind(f)') != 1 or text.count(WAS) != 1:
        print('WRONG the bytes of a fill are kept elsewhere too, or the rule is not asked')
        bad = 1
    cxx = os.environ.get('CXX') or shutil.which('clang++') or \
        next((p for p in ('C:/devkitPro/msys2/clang64/bin/clang++.exe',) if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return bad
    code = (piece(text, '[[gnu::always_inline]] inline void KeepSlotBytes(') + piece(text, '[[gnu::always_inline]] inline void KeepTextureBytes(') + piece(text, '[[gnu::always_inline]] inline u32 SlotsOfAnotherKind(') +
            piece(text, '[[gnu::always_inline]] inline bool SlotBytesSame(') + piece(text, 'inline u32 SlotsWithBytesSame(') +
            piece(text, 'union FetchStorage {', '\n};\n') + 'template <bool kUsual>\n' + piece(text, '[[gnu::noinline]] void RefillTexturesLocked('))
    for what, was, now in THROUGH:
        if code.count(was) != 1:
            print('WRONG the text to break is gone:', what)
            bad = 1
    work = tempfile.mkdtemp(prefix='texture_kinds_')
    try:
        for i, (what, was, now) in enumerate([(None, WAS, WAS)] + [(w, WAS, n) for w, n in BROKEN] + THROUGH):
            path, exe = '%s/t%d.cpp' % (work, i), '%s/t%d.exe' % (work, i)
            with open(path, 'w', encoding='utf-8') as out:
                out.write(TEST.replace('@CODE@', code.replace(was, now)))
            done = subprocess.run([cxx, '-std=c++2b', '-O1', '-w', path, '-o', exe, *(['-static'] if os.name == 'nt' else [])], capture_output=True, text=True)
            if done.returncode:
                print(done.stderr[:4000])
                print('WRONG does not compile')
                return 1
            done = subprocess.run([exe], capture_output=True, text=True, timeout=120)
            if not what:
                print(done.stdout.strip() + '\n' + done.stderr.strip())
                bad |= done.returncode != 0
            elif not done.returncode:
                print('WRONG not noticed:', what)
                bad = 1
            else:
                print('noticed: %s (%s)' % (what, done.stdout.strip().split(': ')[-1]))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print('FAILED' if bad else 'ok')
    return bad


if __name__ == '__main__':
    sys.exit(main())
