#!/usr/bin/env python3
"""Port 1930 (renut_state_clip_volume, A/B 1320): draws with a user clip plane and draws whose shaders sample volume textures, drawn from their
state's object.

What decides it is cut out of the renderer as it is: the clip plane put in the draws' block (render/draw.cpp SetUserClipPlane), whether it is
set (render/spec_fetch_words.h PlaneSet, SpecScalarsOf, SasrtClipBit), the lines of StateObjectTake that give an object's draw its plane and its
shaders' tfetch3D slots, and RestateTexturesLocked with the slots' bytes and kinds (KeepTextureBytes, SlotsOfAnotherKind). Around it a model of
a frame's draws: states with a plane, with one that is switched off, with other planes than the first, with none; planes that move at any draw;
shaders that read the same slots as another kind; textures that change. Draws of an object and of the fast way follow each other in any order.

1. Every draw has its own device's plane in the block (zeros without one), its shaders' slots, and in every slot the words of its texture as the
   kind it is read as.
2. The spec answers' scalars are the same for two planes that are set, others for none, and with the key off they are the plane's numbers.
3. A plane that lies in a tiny number is a plane; a negative zero is none.
4. The same broken on purpose is noticed.
   Likewise the draw's base vertex: the same scalars for any two that are not 0, and nothing but SasrtSpecWordsOf's
   "is it 0" reads it for an answer.
5. In the source: the plane and the 3D slots are put in place before the textures and the spec answers are compared, an object is made with the
   mask it is taken with, and nothing but SasrtClipBit reads the plane for an answer.

    python tools/tests/state_kinds_test.py        (needs a host C++ compiler; skipped without)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu/'

CPP = r'''
#include <algorithm>
#include <atomic>
#include <bit>
#include <cstdio>
#include <cstring>
#include <iterator>
#include <random>
#include <vector>
#include "renut_engine/gpu/d3d/d3d.h"
#include "renut_engine/gpu/render/steady_draw_rule.h"
#include "renut_engine/gpu/render/spec_fetch_words.h"
#define RGPU_INFO(...) ((void)0)
#define REXCVAR_DEFINE_BOOL(...) struct Unused
#define REXCVAR_GET(x) true
namespace rex { template <typename F> bool LatchedFlag(std::atomic<signed char> &, F ask) { return ask(); } }
int g_fail = 0;
void Check(bool ok, const char *what) { if (!ok && g_fail++ < 4) std::printf("WRONG %s\n", what); }
namespace banjo::renut_gpu { int g_ab_off_plain = 0; bool TtAbOn(int n) { return g_ab_off_plain < 100000 || (g_ab_off_plain != 100000 && g_ab_off_plain != n && g_ab_off_plain != n / 100 * 100); } bool UserClipPlaneOn() { return true; } }
namespace plume { struct RenderShader; }
namespace sasrt::gpu_round { enum { kClipSpec }; bool g_spec = true; bool On(int) { return g_spec; } }
namespace renut::gpu {
@FIELDS@
bool g_kinds = true, g_skip = true;
bool StateKindsOn() { return g_kinds; }
bool ClipPlaneSkipOn() { return g_skip; }
template <size_t n> bool SameBytes(const void *a, const void *b) { return !std::memcmp(a, b, n); }
@BLOCK@
@PLANE@
@SCALARS@
constexpr u32 kTextureFetchDeviceOffset = @FETCHES@;
u32 g_fetch_3d_mask = 0, g_draw_cube_mask = 0, g_layout_epoch = 1, g_texture_epoch = 1, g_depth_epoch = 1;
uint64_t TextureFrameLocked() { return 1; }
struct HostSurface {} g_surfaces[2];
struct BindEffects { bool depth_source = false; const HostSurface *handover_surface = nullptr; bool handover_image = false; };
struct FastState {
  u32 draw_texture_mask = 0, texture_mask = 0, tex_bytes_mask = 0, tex_3d_mask = 0, tex_cube_mask = 0, texture_epoch = 0, depth_epoch = 0, fx_float_sampled = 0,
      fx_words_viewed = 0, bind_layout_epoch = 1, layout_epoch = 1;
  uint64_t texture_frame = 0, steady_chunks[2] = {~0ull, ~0ull};
  bool textures_valid = false, tex_bytes_valid = false;
  u8 tex_fetch_bytes[32][24] = {};
  u32 tex_word_bytes[32] = {};
  BindEffects fx[32];
};
SharedConstants &DrawSharedLocked() { return g_draw_sc; }
@TEXTURES@
struct { bool behind_pass = false; } g_state_objects;  // (port 1892: state_object_row_test.py has the draws behind a pass)
@RESTATE@
struct Shader { uint64_t hash = 1; };
struct StateObject { Shader *vs; u32 fetch_3d; };
enum { kFtClipPlaneSkip };
bool Ft(uint64_t w, u32 b) { return (w >> b) & 1; }
void Take(StateObject &o, const u8 *device_state, uint64_t ft) {  // StateObjectTake's lines
  SharedConstants &sc = DrawSharedLocked();
  const d3d::Device &dev = *reinterpret_cast<const d3d::Device *>(device_state);
@TAKE@
}
}  // namespace renut::gpu
using namespace renut::gpu;
int main() {
  std::mt19937 r(1930);
  alignas(64) static u8 device[16384];
  auto &dev = *reinterpret_cast<d3d::Device *>(device);
  Shader shader;
  FastState f;
  uint64_t block[32] = {};            // what the last fill put in each slot: its texture's bytes and the kind it was read as
  const auto words = [&](u32 slot) {  // a fill's words for the draw made now
    uint64_t h = (g_fetch_3d_mask >> slot & 1) + 1;
    for (u32 i = 0; i < 24; ++i) h = h * 1099511628211ull + device[kTextureFetchDeviceOffset + 24 * slot + i];
    u32 w; std::memcpy(&w, device + d3d::kDeviceOffsetTextures + 4 * slot, 4);
    return h * 31 + w;
  };
  u32 refills = 0, kept = 0, planes = 0, volumes = 0;
  constexpr u32 kClips[] = {0, 1, 1, 0x10001, 2, 3, 0x10003, 0};
  for (int n = 0; n < 400000; ++n) {
    if (n % 1000 == 0) {
      g_skip = r() % 4 != 0;
      InitBlock();
      f.textures_valid = false;
    }
    // The game: a state (its clip control, its shaders' slots and kinds), sometimes another plane, another texture.
    const u32 state = r() % 8, mask = state < 5 ? 0x7u : state == 7 ? 0u : 0x13u, fetch_3d = (state % 3 == 1 ? 0x2u : state == 5 ? 0x11u : 0u) & mask;
    dev.m_ControlPacket.ClipControl = kClips[state];
    if (r() % 5 == 0)
      for (u32 i = 0; i < 4; ++i) dev.m_ClipPlanes[0][i] = r() % 3 ? float(int(r() % 9) - 4) * 0.5f : 0.0f;
    if (r() % 3 == 0) device[kTextureFetchDeviceOffset + 24 * (r() % 5) + r() % 24] = u8(r() % 2);
    if (r() % 9 == 0) device[d3d::kDeviceOffsetTextures + 4 * (r() % 5) + 3] = u8(r() % 2);
    g_sc_dirty = 0;
    float before[4]; std::memcpy(before, g_draw_sc.user_clip_planes[0], 16);
    f.draw_texture_mask = mask;
    u32 same = 0;
    bool refill = true;
    if (r() % 4) {  // from its state's object
      StateObject o{&shader, fetch_3d};
      Take(o, device, uint64_t(g_skip) << kFtClipPlaneSkip);
      ChainHint chain{};
      chain.fields = ~0u;
      for (auto &m : chain.changed) m = ~0ull;
      // tabletennis-nx: slots through a depth resolve or a target's image are asked for again.
      bool asked = false;
      for (u32 i = 0; i < 32; ++i) {
        f.fx[i] = {};
        if (r() % 4 == 0) f.fx[i] = {r() % 2 == 0, r() % 2 ? &g_surfaces[r() % 2] : nullptr, r() % 2 == 0};
        asked |= (mask >> i & 1) && (f.fx[i].depth_source || f.fx[i].handover_surface || f.fx[i].handover_image);
      }
      refill = RestateTexturesLocked(f, device, chain, same);
      Check(refill || !asked, "a slot through a resolve or an image is asked for");
      if (!refill && mask) ++kept;
    } else {        // the fast way: every slot whose bytes or kind are not the last fill's
      SetUserClipPlane(g_draw_sc, dev, shader.hash, g_skip);
      g_fetch_3d_mask = fetch_3d;
      same = f.tex_bytes_valid && mask ? SlotsWithBytesSame(f, device, mask & f.tex_bytes_mask) : 0;
    }
    if (refill && mask) {  // RefillTexturesLocked
      ++refills;
      const u32 stand = f.textures_valid && f.tex_bytes_valid ? mask & f.tex_bytes_mask & ~SlotsOfAnotherKind(f) & same : 0u;
      for (u32 i = 0; i < 32; ++i)
        if (mask & ~stand & (1u << i)) block[i] = words(i);
      f.textures_valid = true, f.texture_mask = mask;
      for (u32 i = 0; i < 32; ++i)
        if (mask & (1u << i)) KeepSlotBytes(f, device, i);
      KeepTextureBytes(f, mask);
    }
    // The draw's own, whatever was drawn before.
    const u32 clip = kClips[state];
    const bool plane = (clip & 1) && !(clip & 0x10000);
    float want[4] = {};
    if (plane) for (u32 i = 0; i < 4; ++i) want[i] = float(dev.m_ClipPlanes[0][i]);
    Check(!std::memcmp(want, g_draw_sc.user_clip_planes[0], 16), "the block's plane is the draw's");
    if (std::memcmp(before, want, 16)) Check(g_sc_dirty != 0, "a plane that moved is sent");
    if (g_skip) Check(g_draw_sc_clip_plane == plane, "whether the block has a plane");
    Check(g_fetch_3d_mask == fetch_3d, "the shaders' tfetch3D slots");
    for (u32 i = 0; i < 32; ++i)
      if (mask >> i & 1) Check(block[i] == words(i), "a slot's words are its texture's, read as the draw's kind");
    planes += plane, volumes += fetch_3d != 0;
    // The spec answers' scalars.
    const bool set = want[0] != 0 || want[1] != 0 || want[2] != 0 || want[3] != 0;
    u32 a[kSpecScalars], other[kSpecScalars];
    SpecScalarsOf(g_draw_sc, a);
    Check(SasrtClipBit(g_draw_sc) == (set ? 8u : 0u) && a[10] == u32(set) && !(a[11] | a[12] | a[13]), "whether a plane is set");
    static SharedConstants sc;
    sc = g_draw_sc;
    sc.user_clip_planes[0][r() % 4] += 7.25f;
    SpecScalarsOf(sc, other);
    Check((std::memcmp(a, other, sizeof(a)) == 0) == (set == (SasrtClipBit(sc) == 8u)), "another plane: the same answers; none: others");
    // The base vertex put in: its line is pushed, and left out of the answers' when it alone was written and their word of it is the same.
    {
      sc = g_draw_sc;
      const u32 was = r() % 3 ? r() % 3 : 0, base = r() % 3 ? r() % 3 : 0, line = SharedLinesOf(offsetof(SharedConstants, tessellation) + 12, 4);
      const u32 dirty = g_sc_dirty, exempt = g_sc_spec_exempt;
      g_draw_sc.tessellation[3] = was;
      g_sc_dirty = r() % 2 ? line : r() % 2 ? 1u : 0u, g_sc_spec_exempt = r() % 2 ? g_sc_dirty & line : 0u;
      const u32 dirty_was = g_sc_dirty, exempt_was = g_sc_spec_exempt;
      SetBaseVertex(g_draw_sc, base);
      Check(g_draw_sc.tessellation[3] == base && g_sc_dirty == (dirty_was | (was != base ? line : 0u)), "the base is in the block, its line sent when it moved");
      const u32 left = was == base ? exempt_was : !dirty_was || dirty_was == 1u ? ((was == 0) == (base == 0) ? line : 0u) : 0u;
      Check(g_sc_spec_exempt == left, "the answers' lines are told of it when it became 0 or was, or the line was written before");
      g_draw_sc = sc, g_sc_dirty = dirty, g_sc_spec_exempt = exempt;
    }
    // Compared: 0 or not, whatever it is.
    sc = g_draw_sc;
    sc.tessellation[3] = u32(r() % 3 ? r() : 0), g_draw_sc.tessellation[3] = u32(r() % 3 ? r() % 5000 : 0);
    SpecScalarsOf(g_draw_sc, a), SpecScalarsOf(sc, other);
    Check((std::memcmp(a, other, sizeof(a)) == 0) == ((g_draw_sc.tessellation[3] == 0) == (sc.tessellation[3] == 0)), "another base: the same answers; none: others");
    sc.tessellation[3] = g_draw_sc.tessellation[3] = 0;
    sc.user_clip_planes[0][r() % 4] += 7.25f;
    g_kinds = false;
    SpecScalarsOf(g_draw_sc, a), SpecScalarsOf(sc, other);
    Check(std::memcmp(a, other, sizeof(a)) != 0 && !std::memcmp(a + 10, want, 16), "with the key off the numbers are compared");
    g_kinds = true;
  }
  const float tiny[4] = {0, 0, 1e-42f, 0}, minus[4] = {-0.0f, 0, -0.0f, 0};
  Check(renut::gpu::spec_fetch::PlaneSet(tiny) == 1 && renut::gpu::spec_fetch::PlaneSet(minus) == 0, "a tiny plane, a negative zero");
  sasrt::gpu_round::g_spec = false;
  Check(SasrtClipBit(g_draw_sc) == 8u, "without sasrt_gpu_clip_spec the distance is always written");
  Check(refills > 50000 && kept > 5000 && planes > 100000 && volumes > 100000, "all of it was met");
  std::printf("%u fills, %u draws whose slots stood, %u with a plane, %u with a volume texture\n", refills, kept, planes, volumes);
  std::printf(g_fail ? "%d WRONG\n" : "ALL OK\n", g_fail);
  return g_fail != 0;
}
'''


def cut(text, start, end, more=''):
    assert text.count(start) == 1, (start, text.count(start))
    i = text.index(start)
    return text[i:text.index(end, i)] + more


def pieces(head, draw, inl):
    body = lambda t, start: cut(t, start, '\n}\n', '\n}\n')
    marks = cut(draw, 'constexpr u32 kSharedLines = ', 'struct alignas(64) FillMarks {')
    mark = cut(draw, 'constexpr u32 &g_sc_dirty = ', '// halo3-nx (2026-11-02): the device\'s loop constants, byte-swapped')
    slow = 'void SetUserClipPlaneSlow(SharedConstants &sc, const d3d::Device &dev, uint64_t vs_hash, bool active, u32 bits) {'
    return {
        # (with the hint itself)
        'FIELDS': cut(head, 'enum DrawField : u32 {', '// banjo-nx (2026-10-26): the fields of each chain chunk'),
        'BLOCK': cut(draw, 'struct SharedConstants {', '\n};\n', '\n};\n') + marks + 'SharedConstants g_draw_sc;\n' + mark,
        'PLANE': 'bool g_draw_sc_clip_plane = false;\nvoid InitBlock() { std::memset(&g_draw_sc, 0, sizeof(g_draw_sc)); g_draw_sc_clip_plane = false; }\n' +
                 cut(draw, '[[gnu::noinline]] void SetUserClipPlaneSlow(', ';\n', ';\n') +
                 body(draw, '[[gnu::always_inline]] inline void SetUserClipPlane(') + body(draw, slow),
        'SCALARS': 'constexpr u32 kSpecScalars = 20;\n' + body(draw, '[[gnu::always_inline]] inline u32 SasrtClipBit(') +
                   body(draw, '[[gnu::always_inline]] inline u32 SpecBaseWord(') + body(draw, '[[gnu::always_inline]] inline void SetBaseVertex(') + body(draw, '[[gnu::always_inline]] inline void SpecScalarsOf('),
        'FETCHES': re.search(r'constexpr \w+ kTextureFetchDeviceOffset =\s*([^;]+);', draw).group(1),
        'TEXTURES': body(draw, '[[gnu::always_inline]] inline void KeepSlotBytes(') + body(draw, '[[gnu::always_inline]] inline void KeepTextureBytes(') + body(draw, '[[gnu::always_inline]] inline u32 SlotsOfAnotherKind(') +
                    body(draw, '[[gnu::always_inline]] inline bool SlotBytesSame(') + body(draw, 'inline u32 SlotsWithBytesSame('),
        'RESTATE': body(inl, '[[gnu::noinline]] bool RestateTexturesLocked('),
        'TAKE': cut(inl, '  // Port 1930: the clip plane is no part of the name', '  f.alpha_test_func = o.alpha_func;'),
    }


def source_checks(draw, inl):
    bad = []
    take = cut(inl, '[[gnu::always_inline]] inline void StateObjectTake(', '\n}\n')
    note = cut(inl, '[[gnu::noinline]] void StateObjectNoteLocked(', '\n}\n')
    special = cut(inl, '[[gnu::always_inline]] inline StateSpecial StateSpecialLocked(', '\n}\n')
    if take.count('SetUserClipPlane(sc, dev,') != 1 or 'g_fetch_3d_mask = o.fetch_3d;' not in take:
        bad.append('an object\'s draw does not get its plane or its tfetch3D slots')
    if 'o.fetch_3d = g_fetch_3d_mask;' not in note or '(kinds && !StateKindsOn())' not in note:
        bad.append('an object is made without its tfetch3D slots, or with the key off')
    if 'g_draw_sc_clip_plane && !StateKindsOn()' not in special or '(g_draw_cube_mask != 0 || !StateKindsOn())' not in special:
        bad.append('the key off does not keep these draws from the objects')
    # Nothing but the clip bit reads the plane for an answer: the block's plane is named by its set-up, the clip bit, the scalars, the lines
    # they are on and the verify.
    code = re.sub(r'//[^\n]*', '', draw)
    readers = [code[code.rfind('\n', 0, m.start()) + 1:code.index('\n', m.start())].strip() for m in re.finditer(r'\buser_clip_planes\b', code)]
    known = ('float user_clip_planes[1][4];', 'offsetof(SharedConstants, user_clip_planes)', 'SetShared(sc, sc.user_clip_planes[0], plane);',
             'return spec_fetch::PlaneSet(sc.user_clip_planes[0]) ? 8u : 0u;', 'out[10] = spec_fetch::PlaneSet(sc.user_clip_planes[0]);',
             'std::memcpy(out + 10, sc.user_clip_planes[0], 16);', 'if (std::memcmp(plane, sc.user_clip_planes[0], sizeof(plane)) == 0)')
    bad += ['another reader of the plane: ' + line for line in readers if not any(k in line for k in known)]
    # And the base vertex: written by the draws, read by the scalars and by the word that says it is 0.
    readers = [code[code.rfind('\n', 0, m.start()) + 1:code.index('\n', m.start())].strip() for m in re.finditer(r'\bsc\.tessellation\b(?!\[[012]\])', code)]
    known = ('zero(&sc.tessellation[3], sizeof(u32));', 'zero(sc.tessellation, sizeof(u32) * 3);', 'const u32 was = sc.tessellation[3];', 'out[19] = SpecBaseWord(sc.tessellation[3]);', '&& sc.tessellation[3] == 0)',
             'SetShared(sc, sc.tessellation[3], base);', 'SetShared(sc, sc.tessellation, tessellation);')
    bad += ['another reader of the base vertex: ' + line for line in readers if not any(k in line for k in known)]
    return bad


# Broken on purpose: (what, the piece, was, now).
BROKEN = [
    ('the plane not put in place', 'TAKE', '  SetUserClipPlane(sc, dev, o.vs->hash, Ft(ft, kFtClipPlaneSkip));', ''),
    ('the shaders\' slots not put in place', 'TAKE', '  g_fetch_3d_mask = o.fetch_3d;', ''),
    ('a slot read as another kind not filled', 'RESTATE', 'if (((g_fetch_3d_mask ^ f.tex_3d_mask) & mask) != 0)', 'if (false)'),
    ('a plane not told from none', 'SCALARS', 'out[10] = spec_fetch::PlaneSet(sc.user_clip_planes[0]);', 'out[10] = 1;'),
    ('a base that became 0 told to nobody', 'SCALARS', 'if (SpecBaseWord(was) == SpecBaseWord(base))', ''),
    ('a line written before left out with it', 'SCALARS', ' & ~g_sc_dirty;', ';'),
    ('a base not told from none', 'SCALARS', 'return u32(base != 0);', 'return 1u;'),
    ('zeros not put back behind a plane', 'PLANE', '&& !g_draw_sc_clip_plane', ''),
]


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or \
        next((p for p in ('C:/devkitPro/msys2/clang64/bin/clang++.exe',) if os.path.exists(p)), None)
    read = lambda p: open(GPU + p, encoding='utf-8').read()
    head, draw, inl = read('render/draw.h'), read('render/draw.cpp'), read('render/state_objects.inl')
    faults = source_checks(draw, inl)
    for b in faults:
        print('WRONG', b)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return bool(faults)
    bad = len(faults)
    work = tempfile.mkdtemp(prefix='state_kinds_')
    try:
        for i, (what, piece, was, now) in enumerate([(None,) * 4] + BROKEN):
            parts = pieces(head, draw, inl)
            if what:
                assert parts[piece].count(was) == 1, (what, parts[piece].count(was))
                parts[piece] = parts[piece].replace(was, now)
            source = CPP
            for name, text in parts.items():
                source = source.replace('@%s@' % name, text)
            path, exe = '%s/t%d.cpp' % (work, i), '%s/t%d.exe' % (work, i)
            with open(path, 'w', encoding='utf-8') as out:
                out.write(source)
            done = subprocess.run([cxx, '-std=c++2b', '-O1', '-w', '-I', ROOT + '/app/src', '-I', ROOT + '/sdk/include', path, '-o', exe,
                                   *(['-static'] if os.name == 'nt' else [])], capture_output=True, text=True)
            if done.returncode:
                print(done.stderr[:5000])
                print('WRONG does not compile (%s)' % (what or 'the program'))
                return 1
            done = subprocess.run([exe], capture_output=True, text=True, timeout=100)
            if not what:
                print(done.stdout.strip())
                bad += done.returncode != 0
                if bad:
                    break
            elif done.returncode == 0:
                print('WRONG not noticed:', what)
                bad += 1
            else:
                print('noticed: %s (%s)' % (what, done.stdout.split('\n')[0].strip()))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print('FAILED' if bad else 'ok')
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
