#!/usr/bin/env python3
"""Port 1867: render/fsr3_scene.cpp itself, with stand-ins for the renderer's headers, over made frames: a level, a portrait drawn over the finished
picture, the interface between them. What the scenes must not do to one another, which draws are shifted, when a history goes on, and that FSR 3.1's way (one
scene) is as it was.
  python tools/tests/fsr3_scene_test.py   (clang++ in the PATH)"""
import os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STUBS = {
    'rex/cvar.h': r'''#pragma once
#include <string>
namespace rex::cvar { enum class Lifecycle { kInitOnly }; struct Def { Def &lifecycle(Lifecycle) { return *this; } Def &range(double, double) { return *this; } }; }
#define REXCVAR_DEFINE_STRING(n, d, g, h) std::string cv_##n = d; static ::rex::cvar::Def def_##n = ::rex::cvar::Def()
#define REXCVAR_DEFINE_BOOL(n, d, g, h) bool cv_##n = d; static ::rex::cvar::Def def_##n = ::rex::cvar::Def()
#define REXCVAR_DEFINE_DOUBLE(n, d, g, h) double cv_##n = d; static ::rex::cvar::Def def_##n = ::rex::cvar::Def()
#define REXCVAR_GET(n) cv_##n
''',
    'plume_render_interface.h': r'''#pragma once
#include <cstdint>
namespace plume {
struct RenderViewport { float x = 0, y = 0, width = 0, height = 0, minDepth = 0, maxDepth = 1; };
enum class RenderSampleCount { COUNT_1 = 1, COUNT_4 = 4 };
}
''',
    'renut_engine/gpu/log.h': r'''#pragma once
#include <fmt/format.h>
#include <string>
#include <vector>
inline std::vector<std::string> g_log;
#define RGPU_INFO(...) g_log.push_back(fmt::format(__VA_ARGS__))
#define RGPU_WARN(...) g_log.push_back(fmt::format(__VA_ARGS__))
''',
    'renut_engine/gpu/render/pass_state.h': r'''#pragma once
namespace renut::gpu { struct PassState { bool fsr3_live = false; }; extern PassState g_pass_state; }
''',
    'renut_engine/gpu/render/fsr3_record.h': '#pragma once\nnamespace renut::gpu::fsr3 { inline bool AbOffLocked(int) { return false; } }\n',
    'renut_engine/gpu/render/surfaces.h': r'''#pragma once
#include <cstdint>
#include <plume_render_interface.h>
namespace renut::gpu {
struct Scale { uint32_t Size(uint32_t v) const { return v; } bool operator==(const Scale &) const = default; };
struct Texture {};
struct HostSurface {
  uint32_t guest_va = 0, width = 1280, height = 720;
  Scale scale; plume::RenderSampleCount samples = plume::RenderSampleCount::COUNT_1;
  uint64_t generation = 1; float clear_depth = 0; bool depth = true; Texture *texture = nullptr;
};
bool SurfaceAliveLocked(const HostSurface *);
}
''',
    'renut_engine/gpu/render/textures.h': r'''#pragma once
#include <cstdint>
#include "renut_engine/gpu/render/surfaces.h"
namespace renut::gpu {
struct DepthImage { Texture *texture = nullptr; uint64_t generation = 0; plume::RenderSampleCount samples = plume::RenderSampleCount::COUNT_1; uint32_t host_width = 1280, host_height = 720; };
uint64_t TextureFrameLocked();
void SteadyOffLocked();
}
''',
}
MAIN = r'''
#include <cmath>
#include <cstdio>
#include <cstring>
#include "renut_engine/gpu/log.h"
#include "renut_engine/gpu/render/fsr3_scene.h"
#include "renut_engine/gpu/render/surfaces.h"
#include "renut_engine/gpu/render/textures.h"
using namespace renut::gpu;
using namespace renut::gpu::fsr3;
static uint64_t g_frame = 100;
namespace renut::gpu {
PassState g_pass_state;
uint64_t TextureFrameLocked() { return g_frame; }
void SteadyOffLocked() {}
bool SurfaceAliveLocked(const HostSurface *) { return true; }
}
static int bad = 0;
static void Check(bool ok, const char *what, int line) { if (!ok) ++bad, std::printf("FAIL (line %d, frame %llu): %s\n", line, (unsigned long long)g_frame, what); }
#define CHECK(c, what) Check(c, what, __LINE__)

static Texture tex;
static HostSurface color, depth;
struct Thing { float x, y, z; float m[16]; };
// clip = the projection of a view from (cx, 0, 0), z forwards: depth from 0 at 1 to 1 at 1000, or turned round. As columns, big-endian.
static void Matrix(Thing &t, float cx, bool reversed) {
  const float n = 1, f = 1000, a = reversed ? -n / (f - n) : f / (f - n), b = reversed ? n * f / (f - n) : -n * f / (f - n);
  const float rows[4][4] = {{1, 0, 0, t.x - cx}, {0, 1.777f, 0, 1.777f * t.y}, {0, 0, a, a * t.z + b}, {0, 0, 1, t.z}};
  for (int i = 0; i < 4; ++i) for (int j = 0; j < 4; ++j) {
    uint32_t w; std::memcpy(&w, &rows[j][i], 4); w = __builtin_bswap32(w); std::memcpy(&t.m[i * 4 + j], &w, 4);
  }
}
static const uint8_t *Reg(const void *c, uint32_t r) { return r < 4 ? reinterpret_cast<const uint8_t *>(static_cast<const Thing *>(c)->m + r * 4) : nullptr; }
struct Out { bool jittered; bool moves; };
// Port 1976: MarkDrawLocked's and plume's part. A stencil of its own for the depth target, wiped with it; 'lose': the game looks at it in this pass.
struct Said { uint32_t track; uint32_t scenes; uint64_t frame; };
static std::vector<Said> g_said;
static bool g_lose = false, g_kept = false, g_counts = false;  // (g_counts: the game counts in its stencil: port 1978)
static uint32_t g_begun = 0, g_marked = 0, g_again = 0;  // passes begun; draws marked; draws made a second time
static uint32_t g_given = 0, g_most = 127;  // (numbers: port 1978)
static float g_given_jitter[1024] = {};     // (what is in a number's rows beside its motion)
static void MarkIt() {
  if (g_marks.now) {
    if (!g_marks.begun) {
      while (!g_said.empty() && g_said.front().frame + 2 <= g_frame) MarksSaidLocked(g_said.front().track, g_said.front().scenes), g_said.erase(g_said.begin());
      if (g_marks.way == MarksTrial::Way::kDraws) { g_marks.now = false; g_again += g_moves; return; }
      g_marks.begun = g_kept = true, ++g_begun, g_marked = g_given = 0;
      g_stencil_draws[g_marks.track] = {}, g_stencil_draws[g_marks.track].draws = g_counts ? 3 : 0;
      if (g_counts && !g_marks.shared) g_kept = false;
    }
    g_marked += g_moves;
    if (g_moves && !g_move_as) {
      g_given_jitter[++g_given] = g_jitter_x;
      if (g_move_shares) g_same.Add(g_move_clip, g_given);
    }
    if (g_move_as) CHECK(g_moves && g_given_jitter[g_move_as] == g_jitter_x, "a number's rows have the draw's own jitter");
    if (g_marks.way == MarksTrial::Way::kMarks) g_moves = false;
  }
  g_again += g_moves;
}
static void MarksEnd(const Scene &s) { if (s.marks != MarksTrial::Way::kDraws) MarksNumbersLocked(s.track, std::min(g_given, g_most), g_most, g_given > g_most), g_said.push_back({s.track, g_kept && !g_lose ? 1u : 0u, g_frame}); }
static plume::RenderViewport whole{0, 0, 1280, 720, 0, 1};
static Out Draw(Thing t, float cx, uint64_t id, const plume::RenderViewport &v = whole, bool writes = true, bool flat = false, bool reversed = false) {
  Matrix(t, cx, reversed);
  SceneDraw d;
  d.depth = &depth; d.vs_hash = flat ? 7 : 5; d.constants = &t; d.reg = flat ? [](const void *, uint32_t) -> const uint8_t * { return nullptr; } : Reg;
  d.range = id; d.mesh = id; d.viewport = &v; d.depth_test = true; d.depth_write = writes;
  NoteDrawLocked(d);
  MarkIt();
  return {g_jitter_x != 0 || g_jitter_y != 0, g_moves};
}
static void Clear(float to) { ++depth.generation; depth.clear_depth = to; NoteClearedLocked(&depth); }
struct Level { uint32_t jittered = 0, moves = 0; };
static Level DrawLevel(float cx, float mover = 0, bool reversed = false) {
  Level l;
  for (int i = 0; i < 24; ++i) {
    const Out o = Draw({float(i % 6) * 3 - 8, float(i / 6) - 1.5f, 12.0f + i, {}}, cx, 100 + i, whole, true, false, reversed);
    l.jittered += o.jittered, l.moves += o.moves;
  }
  const Out o = Draw({mover, 0, 9, {}}, cx, 200, whole, true, false, reversed);
  l.moves += o.moves; l.jittered += o.jittered;
  return l;
}
static Scene Take() { return TakeSceneLocked(&color, 1280, 720, 1280, 720, false); }
struct Portrait { uint32_t jittered = 0; bool interface_jittered = false; };
static Portrait DrawPortrait(float lean, const plume::RenderViewport &v = whole, bool clear = true, float to = 1.0f, bool reversed = false, int count = 13) {
  Portrait p;
  p.interface_jittered |= Draw({0, 0, 5, {}}, 0, 900, v, false, true).jittered;  // (the interface, before the portrait: no matrix, no depth written)
  if (clear) Clear(to);
  for (int i = 0; i < count; ++i)
    p.jittered += Draw({lean + float(i % 4) * 0.2f, float(i / 4) * 0.2f, 3.0f + 0.1f * i, {}}, 0, 300 + i, v, true, false, reversed).jittered;
  p.interface_jittered |= Draw({0, 0, 5, {}}, 0, 901, v, true, true).jittered;
  return p;
}
static void Every(bool on) { SetLiveLocked(false); SetUseLocked({"TAA", 1.0f, true, on}); SetLiveLocked(true); }

int main() {
  color.texture = depth.texture = &tex; color.depth = false;
  // One scene a frame, the camera walking: the history begins once and goes on, every draw is shifted, the camera's motion is right.
  Every(true);
  for (int i = 0; i < 12; ++i, ++g_frame) {
    Clear(1.0f);
    const Level l = DrawLevel(0.01f * i, 0.0f);
    const Scene s = Take();
    CHECK(!s.why && !s.over && s.track == 0, "the level is understood");
    CHECK(s.fresh == (i == 0), "a history from the second frame on");
    CHECK(l.jittered == (i ? 25u : 0u), "all of it is shifted once it runs");
    const auto m = MotionAt(s.rows, 0.5, 0.5, s.terms.x + s.terms.y / 20.0f);
    CHECK(i == 0 || std::fabs(m[0] * 1280 - 0.01 * 640 / 20) < 0.02, "the camera's motion at a distance of 20");
    if (i) CHECK(s.jitter[0] != 0 || s.jitter[1] != 0, "its jitter is told");
    RanLocked();
  }
  // A portrait over it: found in its first frame, looked at from the next on, with a history of its own; the level's goes on, as does its camera.
  for (int i = 0; i < 12; ++i, ++g_frame) {
    Clear(1.0f);
    const Level l = DrawLevel(0.12f + 0.01f * i, 0.0f);
    const Scene s = Take();
    CHECK(!s.why && !s.fresh && !s.over && l.jittered == 25, "the level goes on beside a portrait");
    RanLocked();
    const uint64_t level = s.serial;
    const Portrait p = DrawPortrait(0.02f * i);
    const Scene t = Take();
    CHECK(!p.interface_jittered, "the interface between is never shifted");
    if (i == 0) {
      CHECK(t.other && t.why && !p.jittered, "a scene met first is left to what stands in");
    } else {
      CHECK(!t.why && !t.other && t.over && t.track == 1 && t.far_depth == 1.0f && t.serial != level, "the portrait has a record of its own");
      CHECK(t.fresh == (i == 1), "and its history from the frame after on");
      CHECK(p.jittered == (i > 1 ? 13u : 0u), "it is shifted once it runs");
      RanLocked();
    }
    CHECK(!Draw({0, 0, 4, {}}, 0, 950).jittered, "what is drawn behind the last scene is not");
  }
  // It goes and comes again: the level does not notice.
  for (int i = 0; i < 12; ++i, ++g_frame) {
    Clear(1.0f);
    DrawLevel(0.24f + 0.01f * i);
    const Scene s = Take();
    CHECK(!s.why && !s.fresh, "the level goes on without the portrait");
    RanLocked();
    if (i >= 6) {
      DrawPortrait(0);
      const Scene t = Take();
      CHECK(i == 6 ? t.other : t.over && t.fresh == (i == 7), "the portrait is back");
      if (!t.why) RanLocked();
    }
  }
  // Its depth not cleared before it, or not to the far end: refused, and nothing is shaken for long.
  for (int i = 0; i < 6; ++i, ++g_frame) {
    Clear(1.0f);
    DrawLevel(0.36f + 0.01f * i);
    CHECK(!Take().why, "the level");
    RanLocked();
    const Portrait p = DrawPortrait(0, whole, i >= 3, 0.5f);
    const Scene t = Take();
    CHECK(t.other && t.why && std::strstr(t.why, "cleared"), "a portrait over depth that is not its own");
    CHECK(i < 5 || !p.jittered, "is not shifted");
  }
  // Cleared once, right behind the level's own depth pass and before its composite: nothing of the level is in it.
  Every(true);
  for (int i = 0; i < 6; ++i, ++g_frame) {
    Clear(1.0f);
    DrawLevel(0.01f * i);
    const auto image = std::make_shared<DepthImage>();
    image->texture = &tex, image->generation = depth.generation;
    NoteTakenLocked(&depth, image, 0x1000);
    Clear(1.0f);
    const Scene s = Take();
    CHECK(!s.why && s.taken == image, "the level's depth is where the texture took it");
    RanLocked();
    DrawPortrait(0, whole, false);
    const Scene t = Take();
    CHECK(i == 0 ? t.other : t.over && !t.why, "the portrait has a clean depth");
    if (!t.why) RanLocked();
  }
  // Port 1973: a portrait whose draws move, the last of them past the viewport of those before; then one that writes depth farther out and does not move.
  // What each asks to have cleared, and the scene's area at the end, lie in what was cleared; the level asks for all of it.
  for (int form = 0; form < 2; ++form) {
    Every(true);
    const plume::RenderViewport views[3] = {{100, 320, 300, 300, 0, 1}, {0, 320, 740, 400, 0, 1}, {0, 200, 740, 520, 0, 1}};
    uint32_t asked = 0, more = 0;
    for (int i = 0; i < 8; ++i, ++g_frame) {
      Clear(1.0f);
      CHECK(DrawLevel(0.01f * i, 0.3f * i).moves == 0 || g_move_in.Empty(), "the level: anywhere");
      CHECK(!Take().why, "the level");
      RanLocked();
      Clear(1.0f);
      Emptied emptied;
      Bounds::Rect parts[4];
      for (int k = 0; k < 6; ++k) {
        const plume::RenderViewport &v = views[k < 4 ? 0 : k - 3];
        const bool last = form && k == 5;
        const Out o = Draw({last ? 0.0f : 0.05f * i * (k + 1), 0, 4.0f + k, {}}, 0, last ? 700 + i : 300 + k, v);
        if (!o.moves)
          continue;
        ++asked;
        const Bounds::Rect own{int32_t(v.x) - 1 < 0 ? 0 : int32_t(v.x) - 1, int32_t(v.y) - 1, int32_t(v.x + v.width) + 1, 720 < v.y + v.height + 1 ? 720 : int32_t(v.y + v.height) + 1};
        CHECK(!g_move_in.Empty() && Holds(g_move_in, own) && Holds({0, 0, 1280, 720}, g_move_in), "a draw's place, and one around it");
        CHECK(k > 3 || g_move_in.Texels() == int64_t(302) * 302, "and no more than the draws so far have");
        emptied.Also(g_move_in, parts);
      }
      const Scene s = Take();
      if (s.why)
        continue;
      CHECK(s.over && s.area.top == 199 && s.area.bottom == 720 && s.area.right == 741, "the scene's area");
      if (!emptied.in.Empty())
        more += emptied.Also(s.area, parts) != 0;
      CHECK(emptied.in.Empty() || Holds(emptied.in, s.area), "all of it is cleared");
      RanLocked();
    }
    CHECK(asked > 10 && (form ? more > 2 : more == 0), "the last draw's place is asked for by itself, or by the pass");
  }
  // The portrait's own depth taken by a texture and its target cleared before the composite, as Beautiful Katamari does it: where it was drawn is known still.
  // Cleared alone it is gone, and what is drawn behind the clear is another scene, in its own place.
  for (int form = 0; form < 3; ++form) {
    Every(true);
    const plume::RenderViewport low{0, 320, 740, 400, 0, 1}, corner{900, 20, 200, 200, 0, 1};
    for (int i = 0; i < 6; ++i, ++g_frame) {
      Clear(1.0f);
      DrawLevel(0.01f * i);
      Take();
      RanLocked();
      const Portrait p = DrawPortrait(0.02f * i, low, true, 1.0f, false, 2);
      const auto image = std::make_shared<DepthImage>();
      image->texture = &tex, image->generation = depth.generation;
      if (form == 0)
        NoteTakenLocked(&depth, image, 0x1000), Clear(1.0f);
      else
        NoteClearedLocked(&depth);  // (its image stays its own)
      if (form == 2)
        DrawPortrait(0.02f * i, corner, false, 1.0f, false, 2);
      const Scene t = Take();
      if (form == 1) {
        CHECK(t.other && t.why, "a scene whose depth is gone");
        continue;
      }
      CHECK(i == 0 ? t.other : t.over && !t.why && t.taken == (form ? nullptr : image), "the portrait's depth is where it went");
      if (t.why)
        continue;
      CHECK(form == 0 ? t.area.left == 0 && t.area.top == 319 && t.area.right == 741 && t.area.bottom == 720
                      : t.area.left == 899 && t.area.top == 19 && t.area.right == 1101 && t.area.bottom == 221, "where it was drawn");
      CHECK(form || i < 3 || (p.jittered == 2 && !t.fresh), "shifted, with its history");
      RanLocked();
    }
  }
  // In a viewport of its own; too small a one; and of a few draws only.
  for (const auto &[v, count, ok] : {std::tuple{plume::RenderViewport{60, 500, 180, 180, 0, 1}, 13, true}, std::tuple{plume::RenderViewport{60, 500, 20, 20, 0, 1}, 13, false},
                                     std::tuple{whole, 4, true}, std::tuple{whole, 1, true}, std::tuple{whole, 0, false}}) {
    Every(true);
    for (int i = 0; i < 5; ++i, ++g_frame) {
      Clear(1.0f);
      DrawLevel(0.01f * i);
      Take();
      RanLocked();
      const Portrait p = DrawPortrait(0.02f * i, v, true, 1.0f, false, count);
      const Scene t = Take();
      CHECK(i == 0 || (ok ? t.over && !t.why : t.other), "a portrait's viewport and draws");
      CHECK(t.area.right <= 1280 && (v.width == 1280 || !t.area.right || t.area.right == int(v.x + v.width) + (t.why == nullptr)), "where it was drawn");
      CHECK(i == 0 || !ok || (t.area.left == std::max(0, int(v.x) - 1) && t.area.top == std::max(0, int(v.y) - 1)), "and one around");
      CHECK(i < 3 || p.jittered == (ok ? uint32_t(count) : 0u), "shifted or not");
      CHECK(i < 3 || !ok || !t.fresh, "its history goes on");
      if (!t.why) RanLocked();
    }
  }
  // A depth whose larger values are the nearer ones.
  Every(true);
  for (int i = 0; i < 5; ++i, ++g_frame) {
    Clear(0.0f);
    DrawLevel(0.01f * i, 0, true);
    const Scene s = Take();
    CHECK(!s.why && s.terms.y > 0.0f, "reversed");
    RanLocked();
    DrawPortrait(0, whole, true, 0.0f, true);
    const Scene t = Take();
    CHECK(i == 0 || (t.over && t.far_depth == 0.0f), "a portrait with it");
    if (!t.why) RanLocked();
  }
  // A thing that moves by itself: its vectors are its own scene's.
  Every(true);
  for (int i = 0; i < 8; ++i, ++g_frame) {
    Clear(1.0f);
    const Level l = DrawLevel(0, 0.05f * i);
    CHECK(l.moves == (i >= 2 ? 1u : 0u), "the mover is told, and it alone");
    const Scene s = Take();
    CHECK(s.motion == 0.0f, "the camera stands");
    RanLocked();
    DrawPortrait(0);
    const Scene t = Take();
    if (!t.why) RanLocked();
  }
  // A scene over it in several viewports, as Beautiful Katamari's levels have it: the portrait over the whole picture, a model in a corner, a thing with its
  // own projection. The portrait has the camera; every draw of the others is shifted and has its own motion, whether it moves or not.
  Every(true);
  for (int i = 0; i < 10; ++i, ++g_frame) {
    Clear(1.0f);
    DrawLevel(0.01f * i);
    CHECK(!Take().why, "the level");
    RanLocked();
    DrawPortrait(0);
    const plume::RenderViewport corner{104, 456, 144, 144, 0, 1}, thing{760, 230, 520, 480, 0, 0.5f};
    const auto there = [&](const plume::RenderViewport &v, float x, float z, uint64_t id) {
      const Out o = Draw({x, 0, z, {}}, 0, id, v);
      CHECK(i < 2 || o.jittered, "shifted in its own viewport");
      CHECK(o.moves == (i >= 3), "with its own motion");
      if (i >= 3) {  // (the thing's middle: x / z of now to that of the frame before, in its viewport)
        const float a = 1000.0f / 999.0f, b = -1000.0f / 999.0f, d = v.minDepth + (v.maxDepth - v.minDepth) * (a + b / z);
        const double u = (v.x + v.width * (0.5 + 0.5 * x / z)) / 1280, w = (v.y + v.height * 0.5) / 720;
        const auto m = MotionAt(g_move_rows, u, w, d);
        CHECK(std::fabs(m[0] * 1280 + v.width * 0.5 * 0.05 / z) < 0.02 && std::fabs(m[1]) < 1e-4, "which is right");
      }
    };
    there(corner, 0.05f * i, 4, 500);
    there(thing, 0.05f * i - 0.2f, 6, 501), there(thing, 0.05f * i + 0.3f, 7, 502);
    const Scene t = Take();
    CHECK(i == 0 ? t.other : !t.why && t.over && t.part_count == 1 && t.parts[0].right == 1280 && t.parts[0].bottom == 720, "one scene of one part");
    CHECK(i < 2 || !t.fresh, "with its history");
    if (!t.why) RanLocked();
  }
  // Split screen: each player a camera, a part of the picture and a history that goes on, whoever has more draws; a thing that moves by itself moves in both.
  Every(true);
  for (int i = 0; i < 14; ++i, ++g_frame) {
    Clear(1.0f);
    const plume::RenderViewport up{0, 0, 1280, 360, 0, 1}, down{0, 360, 1280, 360, 0, 1};
    uint32_t moves = 0, jittered = 0;
    for (int player = 0; player < 2; ++player)
      for (int k = 0; k < 20 + (i % 3 == player ? 4 : 0) + 1; ++k) {
        const bool mover = k == 20;
        const Out o = Draw({mover ? 0.05f * i : float(k % 6) * 3 - 8, float(k % 4) - 1.5f, 12.0f + k, {}}, player ? -0.03f * i : 0.01f * i, 700 + k, player ? down : up);
        moves += o.moves, jittered += o.jittered;
      }
    const Scene s = Take();
    CHECK(!s.why && s.part_count == 2, "two parts");
    CHECK(s.parts[0].top == 0 && s.parts[0].bottom == 360 && s.parts[1].top == 360 && s.parts[1].bottom == 720, "the upper one first");
    CHECK(s.fresh == (i == 0) && s.parts[0].fresh == (i == 0) && s.parts[1].fresh == (i == 0), "their histories");
    for (int player = 0; i && player < 2; ++player) {
      const auto &q = s.parts[player];
      const auto m = MotionAt(q.rows, 0.5, player ? 0.75 : 0.25, q.terms.x + q.terms.y / 20.0f);
      CHECK(std::fabs(m[0] * 1280 - (player ? -0.03 : 0.01) * 640 / 20) < 0.02 && std::fabs(m[1]) < 1e-4, "each its own camera");
    }
    CHECK(i < 1 || jittered == 42 + (i % 3 < 2 ? 4 : 0), "all of both is shifted");
    CHECK(i < 2 || moves == 2, "the mover in both");
    RanLocked();
  }
  // From two players to one: the picture is another one.
  Clear(1.0f), DrawLevel(0);
  { const Scene s = Take(); CHECK(!s.why && s.fresh && s.part_count == 1 && s.jitter[0] == 0.0f, "one player again"); RanLocked(); ++g_frame; }
  // FSR 3.1 has one history and one camera: not a split screen.
  // More scenes than there are records, and one before the main one.
  Every(true);
  for (int i = 0; i < 16; ++i, ++g_frame) {
    DrawPortrait(0);
    Scene a = Take();
    if (!a.why) RanLocked();
    Clear(1.0f);
    DrawLevel(0.01f * i);
    Scene b = Take();
    if (!b.why) RanLocked();
    CHECK(i < 10 || (a.over && !b.over && !b.fresh && b.track == 1), "the main one is found by its draws, whatever its place");
    for (uint32_t k = 2; k < kTracks + 3; ++k) {
      DrawPortrait(0);
      const Scene t = Take();
      CHECK(k < kTracks || (t.other && t.why), "past the records: what stands in");
      if (!t.why) CHECK(t.track == k, "each its own"), RanLocked();
    }
  }
  // FSR 3.1's way, one scene a frame, as before: the second is another one's, and the first keeps its history.
  Every(false);
  for (int i = 0; i < 12; ++i, ++g_frame) {
    Clear(1.0f);
    const Level l = DrawLevel(0.01f * i);
    CHECK(LikelyLocked() == (i > 0), "expected to run");
    const Scene s = Take();
    CHECK(!s.why && !s.over && s.track == 0 && s.fresh == (i == 0) && l.jittered == (i ? 25u : 0u), "one scene");
    RanLocked();
    const Portrait p = DrawPortrait(0);
    const Scene t = Take();
    CHECK(t.other && !p.jittered && std::strstr(t.why, "main scene"), "the other is another one's");
  }
  // Port 1976: the things' marks. A level with one that moves; the picture is made of its second pass (behind a pass before it into the same target); a
  // portrait over it, and the interface's draws into the same target after each.
  const auto marks = [](bool on, bool both = false) { SetLiveLocked(false); SetUseLocked({"TAA", 1.0f, true, true, on, both}); SetLiveLocked(true); g_said.clear(); };
  const auto frame = [](int i, bool before, bool portrait, bool interface) {
    struct Did { MarksTrial::Way way[2]; uint32_t again[2], marked[2], begun; } did{};
    const uint32_t begun = g_begun;
    // (another pass, with things that move too, and then the same image cleared as a whole)
    if (before) Clear(1.0f), Draw({0.2f * i, 0, 9, {}}, 0, 60), Draw({0.1f * i, 0, 8, {}}, 0, 61), NoteClearedLocked(&depth);
    else Clear(1.0f);
    for (int k = 0; k < 2; ++k) {
      if (k) { if (!portrait) break; Clear(1.0f); }
      g_again = g_marked = 0;
      if (!k) DrawLevel(0.01f * i, 0.05f * i); else for (int n = 0; n < 6; ++n) Draw({0.03f * i * (n + 1), 0, 3.0f + n, {}}, 0, 300 + n);
      did.again[k] = g_again, did.marked[k] = g_marked;
      const Scene s = Take();
      did.way[k] = s.marks;
      CHECK(s.marks == MarksTrial::Way::kDraws || g_marks.cleared_to == 1.0f, "what no mark is of");
      if (!s.why) MarksEnd(s), RanLocked();
      if (interface) { Draw({0, 0, 5, {}}, 0, 901, whole, true, true); CHECK(!g_marks.now, "a draw behind the scene is not of it"); }
    }
    did.begun = g_begun - begun;
    ++g_frame;
    return did;
  };
  using Way = MarksTrial::Way;
  for (int form = 0; form < 3; ++form) {
    marks(true);
    g_lose = false;
    int alone[2] = {-1, -1};
    for (int i = 0; i < 40; ++i) {
      const auto d = frame(i, form == 1, form == 2, true);
      if (form == 1 && i == 1) { CHECK(d.way[0] == Way::kDraws, "the pass before was taken for it"); }
      for (int k = 0; k < (form == 2 ? 2 : 1); ++k) {
        if (d.way[k] == Way::kMarks && alone[k] < 0) alone[k] = i;
        CHECK(alone[k] < 0 || d.way[k] == Way::kMarks, "the marks alone from then on");
        CHECK(d.way[k] != Way::kMarks || d.again[k] == 0, "and nothing is drawn again");
        CHECK(d.way[k] == Way::kDraws || i < 4 || d.marked[k] == (k ? 6u : 1u), "what moves is marked");
        CHECK(d.way[k] == Way::kMarks || i < 4 || d.again[k] == (k ? 6u : 1u), "drawn again until then");
        CHECK(i < 4 || d.way[k] != Way::kDraws, "each pass the picture is made of");
      }
    }
    CHECK(alone[0] >= 8 && alone[0] <= 16 && (form != 2 || (alone[1] >= 8 && alone[1] <= 16)), "after eight scenes that kept them, told two frames later");
  }
  // The game looks at its stencil from some frame on: the second draws again, for a while; and then the marks once more.
  {
    marks(true);
    int lost_at = -1, back = -1;
    for (int i = 0; i < 420; ++i) {
      g_lose = i >= 30 && i < 60;
      const auto d = frame(i, false, false, false);
      if (i > 30 && d.way[0] == Way::kDraws && lost_at < 0) lost_at = i;
      if (lost_at >= 0 && d.way[0] == Way::kMarks && back < 0) back = i;
      CHECK(lost_at < 0 || back >= 0 || i < 5 || d.again[0] == 1, "the second draws meanwhile");
    }
    CHECK(lost_at == 33, "lost: known two frames later, and of use in the one after");
    CHECK(back >= lost_at + int(MarksTrial::kWait) && back < lost_at + int(MarksTrial::kWait) + 20, "and tried again");
    g_lose = false;
  }
  // Port 1978: the game counts in its stencil from some frame on: lost once, tried again soon beside its counts, and kept from then on. Its key off: the
  // second draws at once; and where nobody counts nothing is shared.
  {
    const auto use = [](bool counts, bool out = false) { SetUseLocked({"TAA", 1.0f, true, true, true, false, counts, out}); };
    marks(true), use(true);
    int lost_at = -1, back = -1;
    for (int i = 0; i < 90; ++i) {
      g_counts = i >= 30;
      const auto d = frame(i, false, false, false);
      if (i > 30 && d.way[0] == Way::kDraws && lost_at < 0) lost_at = i;
      if (lost_at >= 0 && d.way[0] == Way::kMarks && back < 0) back = i;
      CHECK(lost_at >= 0 || !g_marks.shared, "shared before anybody counted");
      CHECK(back < 0 || (d.way[0] == Way::kMarks && d.again[0] == 0 && g_marks.shared), "beside the counts from then on");
    }
    CHECK(lost_at == 33 && back > lost_at + 16 && back < lost_at + 40, "lost once, and tried again soon");
    use(false);
    CHECK(frame(90, false, false, false).way[0] == Way::kDraws, "the key off: the second draws");
    use(true);
    CHECK(frame(91, false, false, false).way[0] == Way::kMarks && g_marks.shared, "and on again");
    use(true, true);
    CHECK(frame(92, false, false, false).way[0] == Way::kBoth && g_marks_out, "the diagnostic that takes them out has both");
    marks(true);  // (no 'counts': a loss is a loss)
    for (int i = 0; i < 60; ++i) { g_counts = i >= 30; const auto d = frame(i, false, false, false); CHECK(!g_marks.shared && (i < 34 || d.way[0] == Way::kDraws), "without the key as before"); }
    g_counts = false;
  }
  // Port 1978: a ball with many things stuck to it, and others that go their own way: one number for the ball's; with the key off one each, and then more
  // than there are: the second draws of all of them for a short while, tried again, and no loss. A few less than all of them are too many for a start.
  {
    const auto use = [](bool together) { SetUseLocked({"TAA", 1.0f, true, true, true, false, true, false, together}); };
    const auto level = [](int i, int others, bool last = true) {
      Clear(1.0f);
      g_again = g_marked = g_begun = 0;
      DrawLevel(0.01f * i, 0);
      for (int n = 0; n < 130; ++n) Draw({0.05f * i + 0.02f * (n % 13), 0.03f * (n / 13), 9.0f, {}}, 0.01f * i, 1000 + n);
      for (int n = 0; n < others; ++n) Draw({(0.02f + 0.013f * n) * i, 0.0f, 12.0f, {}}, 0.01f * i, 2000 + n);
      const Scene s = Take();
      MarksEnd(s), RanLocked(), g_frame += last;
      return s.marks;
    };
    marks(true), use(true);
    for (int i = 0; i < 40; ++i) {
      const Way way = level(i, 3);
      CHECK(i < 6 || (g_given == 4 && g_marked == 133), "four motions, and all marked");
      CHECK(i < 16 || (way == Way::kMarks && g_again == 0), "alone");
    }
    // A scene laid over it, of things that move together, some of which write no depth: those are not shifted, and have their own.
    uint32_t apart = 0;
    for (int i = 40; i < 80; ++i) {
      level(i, 3, false);
      Clear(1.0f), g_marked = 0;
      for (int n = 0; n < 12; ++n) Draw({0.03f * i, 0.1f * n, 6.0f, {}}, 0, 300 + n, whole, n % 3 != 1);
      const Scene s = Take();
      CHECK(i < 46 || (s.over && s.marks != Way::kDraws && g_marked == 12), "the scene over it");
      if (i >= 46) apart = g_given;
      MarksEnd(s), RanLocked(), ++g_frame;
    }
    CHECK(apart == 5, "one for the eight that write, and one for each of the others");
    marks(true), use(true);
    for (int i = 0; i < 40; ++i) level(i, 3);
    use(false);
    int full = -1, tried = 0, alone = 0;
    for (int i = 40; i < 200; ++i) {
      const Way way = level(i, 3);
      if (i == 40) CHECK(way == Way::kMarks && g_given == 133, "a number each: more than there are");
      if (way == Way::kDraws) { CHECK(g_again == 133, "drawn once more"); full = full < 0 ? i : full; }
      tried += way == Way::kBoth, alone += way == Way::kMarks;
    }
    CHECK(full == 41 && tried == 2 && alone == 1, "for a short while, tried again, and never alone");
    use(true);
    int back = -1;
    for (int i = 200; i < 300; ++i) if (level(i, 3) == Way::kMarks && back < 0) back = i;
    CHECK(back > 200 && back < 200 + int(MarksTrial::kWait) + 16, "no loss: it did not grow longer");
    marks(true), use(true), g_most = 8;
    for (int i = 0; i < 60; ++i) CHECK(level(i, 7) != Way::kMarks && (i < 6 || g_given == 8 || g_begun == 0), "nearly as many as there are: not trusted");
    for (int i = 60; i < 160; ++i) if (level(i, 6) == Way::kMarks) back = i;
    CHECK(back == 159, "one less: trusted");
    g_most = 127;
  }
  // The scene's pass becomes another one of the frame (a pass more before it): that frame's marks are of the wrong pass, and nothing of them is used.
  {
    marks(true);
    for (int i = 0; i < 30; ++i) frame(i, false, false, false);
    const auto d = frame(30, true, false, false);
    CHECK(d.way[0] == Way::kDraws && d.begun == 1 && d.again[0] == 1, "another pass: the second draws");
    CHECK(frame(31, true, false, false).way[0] == Way::kDraws, "and for a while");
  }
  // Its key off, or the A/B's off half, and on again: at once. And the diagnostic: both, always.
  {
    marks(true);
    for (int i = 0; i < 30; ++i) frame(i, false, false, false);
    SetUseLocked({"TAA", 1.0f, true, true, false});
    const uint32_t begun = g_begun;
    CHECK(frame(30, false, false, false).way[0] == Way::kDraws && g_begun == begun, "off: none are made");
    SetUseLocked({"TAA", 1.0f, true, true, true});
    CHECK(frame(31, false, false, false).way[0] == Way::kMarks, "on again");
    marks(true, true);
    for (int i = 0; i < 30; ++i) { const auto d = frame(i, false, false, false); CHECK(i < 4 || (d.way[0] == Way::kBoth && d.again[0] == 1 && d.marked[0] == 1), "both"); }
  }
  // A depth that was not cleared as a whole has pixels whose depth nobody knows: no marks.
  {
    marks(true);
    for (int i = 0; i < 20; ++i) {
      if (i < 3 || i > 12) Clear(1.0f); else ++depth.generation;
      g_begun = 0;
      DrawLevel(0.01f * i, 0.05f * i);
      const Scene s = Take();
      CHECK(!s.why && (i < 3 || (s.marks == Way::kDraws) == (i < 13)) && g_begun == uint32_t(i > 1 && (i < 3 || i > 12)), "not cleared: the second draws");
      RanLocked();
      ++g_frame;
    }
  }
  marks(false);
  // From one way to the other, and off.
  SetUseLocked({"TAA", 1.0f, true, true});
  Clear(1.0f), DrawLevel(0.5f);
  CHECK(Take().fresh, "the records are not another way's");
  SetLiveLocked(false);
  CHECK(!g_live && g_jitter_x == 0.0f && g_jitter_y == 0.0f && !g_moves, "off");
  std::printf("fsr3_scene_test: %s\n", bad ? "FAIL" : "ok");
  return bad != 0;
}
'''
with tempfile.TemporaryDirectory() as d:
    for name, text in STUBS.items():
        p = os.path.join(d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'w', encoding='utf-8').write(text)
    open(os.path.join(d, 'main.cpp'), 'w', encoding='utf-8').write(MAIN)
    exe = os.path.join(d, 't.exe')
    # (the stand-ins first; the scene's own headers, beside its source, by their full names from the tree)
    subprocess.run(['clang++', '-std=c++20', '-O1', '-Wall', '-Wno-unused-variable', '-DFMT_HEADER_ONLY', '-I', d, '-I', os.path.join(ROOT, 'app', 'src'), '-I',
                    os.path.join(ROOT, 'sdk', 'thirdparty', 'fmt', 'include'), '-I', os.path.join(ROOT, 'sdk', 'include'), os.path.join(d, 'main.cpp'),
                    os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'render', 'fsr3_scene.cpp'), '-o', exe], check=True)
    r = subprocess.run([exe], capture_output=True, text=True)
    print(r.stdout.strip()[-3000:])
sys.exit(r.returncode)
