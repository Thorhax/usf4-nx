#!/usr/bin/env python3
"""Port 1538: shaders/host/unseen_range_ps.hlsl and unseen_tiles_vs.hlsl, the mask of renut_unseen_passes. The two shaders as the
deko3d build makes them (DXC, SPIRV-Cross, tools/deko3d_glsl.py: their GLSL) are compiled as C++ and run over random depth
pictures; for each tile the first must give the least and the greatest depth of the tile and its border, worked out texel by texel
(past an edge the texels at the other, and the edge's own are among them), and the second must cover exactly the pixels of the tiles
whose depths do not all lie in the interval, each once.

    python tools/tests/unseen_mask_test.py [--tools DIR of dxc.exe, spirv-cross.exe, uam.exe or their build folders] [--clang CLANG++]

Without --tools they are looked for in this tree; one missing: skipped, and said.
"""
import argparse
import glob
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import deko3d_host_shader  # noqa: E402

HOST = ROOT + '/app/src/renut_engine/gpu/shaders/host/'


def find(where, name):
    for d in where:
        for depth in ('', '*/', '*/*/', '*/*/*/', '*/*/*/*/', '*/*/*/*/*/'):
            hit = glob.glob(d.replace('\\', '/') + '/' + depth + name)
            if hit:
                return hit[0]
    return None


def glsl(a, stem, profile, tmp):
    out = os.path.join(tmp, stem + '.h')
    src = (a.shaders or HOST) + '/' + stem + '.hlsl'
    p = subprocess.run([sys.executable, ROOT + '/tools/deko3d_host_shader.py', '--dxc', a.dxc, '--spirv-cross', a.cross, '--uam', a.uam,
                        '--profile', profile, '--stem', stem, '--src', src, '--out', out], capture_output=True, text=True)
    if p.returncode:
        sys.exit(p.stdout + p.stderr)
    blob = deko3d_host_shader.plain_blob(out)  # (packed: port 1920)
    code = blob[16:16 + int.from_bytes(blob[8:12], 'little')].decode()
    body = code[code.index('void main()\n') + len('void main()\n'):]
    body = body[:body.rindex('}') + 1].replace('SPIRV_CROSS_LOOP', '')
    body = body.replace('gl_FragCoord.xy', 'vec2(gl_FragCoord.x, gl_FragCoord.y)')
    body = re.sub(r'sampler2D\(dkh\((\w+), (\w+)\)\)', r'\1', body)
    body = re.sub(r'texelFetch\(sampler2D\(uvec2\(uint\((\w+)\), 0u\)\), ivec3\((.*), 0\)\.xy, 0\)', r'texelFetch(\1, \2)', body)
    return body


CXX = r'''
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <random>
#include <vector>
typedef uint32_t uint;
struct vec2 { float x, y; vec2(float a = 0) : x(a), y(a) {} vec2(float a, float b) : x(a), y(b) {} };
struct vec4 { float x, y, z, w; vec4(float a = 0, float b = 0, float c = 0, float d = 0) : x(a), y(b), z(c), w(d) {} };
#define OP(o) static vec2 operator o(vec2 a, vec2 b) { return {a.x o b.x, a.y o b.y}; }
OP(+) OP(-) OP(*) OP(/)
static float floor(vec2) = delete;
static vec2 floor_(vec2 a) { return {std::floor(a.x), std::floor(a.y)}; }
#define floor floor_
using std::max; using std::min;
struct Picture { int w, h; std::vector<vec4> at; };
static Picture depth, range;  // textures 7 and 9
static struct { vec2 scale, translate; uint textureIndex, samplerIndex; float param0, param1; } g_Push;
static vec4 gl_FragCoord, gl_Position;
static vec2 out_var_SV_Target0, in_var_TEXCOORD0;
static int gl_VertexID, gl_InstanceID, fails = 0;
static void Fail(const char *what) { if (fails++ < 8) std::printf("FAILED: %s\n", what); }
// The four texels around a point, which must be a corner of theirs to a sixteenth of a texel, inside the picture.
static vec4 textureGather(uint t, vec2 at) {
  if (t != 7) Fail("another texture");
  const float x = at.x * depth.w, y = at.y * depth.h;
  const int i = int(std::lround(x)), j = int(std::lround(y));
  if (std::fabs(x - i) > 0.06f || std::fabs(y - j) > 0.06f || i < 0 || j < 0 || i > depth.w || j > depth.h) Fail("not a corner of four texels");
  const auto texel = [&](int a, int b) { return depth.at[size_t(std::clamp(b, 0, depth.h - 1) * depth.w + std::clamp(a, 0, depth.w - 1))].x; };
  return {texel(i - 1, j), texel(i, j), texel(i, j - 1), texel(i - 1, j - 1)};
}
static vec4 texelFetch(uint t, int x, int y) {
  if (t != 9 || x < 0 || y < 0 || x >= range.w || y >= range.h) { Fail("a tile outside"); return {}; }
  return range.at[size_t(y * range.w + x)];
}
static void Range() RANGE_BODY
static void Tiles() TILES_BODY

int main() {
  std::mt19937 rng(1538);
  uint64_t tiles_seen = 0, out = 0;
  for (int run = 0; run < 220; ++run) {
    const int w = 64 + 2 * int(rng() % 60), h = 64 + 2 * int(rng() % 40), tile = 16, border = 2 * int(rng() % 5);
    const int columns = (w + tile - 1) / tile, rows = (h + tile - 1) / tile;
    depth = {w, h, std::vector<vec4>(size_t(w * h))};
    const float base = float(rng() % 1000) / 1000.0f;
    for (vec4 &d : depth.at) d = {base, 0, 0, 0};
    for (int k = int(rng() % 40); k-- > 0;) depth.at[rng() % depth.at.size()].x = float(rng() % 4096) / 4095.0f;  // lone texels
    g_Push.scale = {float(tile), float(border)};
    g_Push.translate = {float(w), float(h)};
    g_Push.textureIndex = 7;
    range = {columns, rows, std::vector<vec4>(size_t(columns * rows))};
    for (int r = 0; r < rows; ++r)
      for (int c = 0; c < columns; ++c) {
        gl_FragCoord = {c + 0.5f, r + 0.5f, 0, 1};
        Range();
        float lo = 2, hi = -1;
        for (int y = r * tile - border; y < (r + 1) * tile + border; ++y)
          for (int x = c * tile - border; x < (c + 1) * tile + border; ++x) {
            const float d = depth.at[size_t((y + h) % h * w + (x + w) % w)].x;
            lo = std::min(lo, d), hi = std::max(hi, d);
          }
        if (out_var_SV_Target0.x != lo || out_var_SV_Target0.y != hi) Fail("a tile's depths");
        range.at[size_t(r * columns + c)] = {lo, hi, 0, 1};
      }
    in_var_TEXCOORD0 = run % 8 == 0 ? vec2(2, -1) : vec2(std::max(0.0f, base - float(rng() % 3 * 100) / 1000.0f), base + float(rng() % 3 * 100) / 1000.0f);
    const vec2 unseen = in_var_TEXCOORD0;
    g_Push.scale = {2.0f * float(tile) / float(w), 2.0f * float(tile) / float(h)};
    g_Push.textureIndex = 9;
    std::vector<int> covered(size_t(w * h));
    for (gl_InstanceID = 0; gl_InstanceID < rows; ++gl_InstanceID)
      for (int t = 0; t < 2 * columns; ++t) {
        float x[3], y[3];
        bool outside = false;
        for (int k = 0; k < 3; ++k) {
          gl_VertexID = 3 * t + k;
          Tiles();
          if (gl_Position.w != 1.0f || gl_Position.z != 1.0f) Fail("a vertex's depth");
          outside |= gl_Position.x == -2.0f;
          x[k] = (gl_Position.x * 0.5f + 0.5f) * float(w), y[k] = (0.5f - gl_Position.y * 0.5f) * float(h);
        }
        if (outside && (x[0] != x[1] || x[1] != x[2] || y[0] != y[1] || y[1] != y[2])) Fail("a tile left out is no point");
        if (outside) continue;
        const double area = double(x[1] - x[0]) * (y[2] - y[0]) - double(x[2] - x[0]) * (y[1] - y[0]);
        for (int py = 0; py < h; ++py)
          for (int px = 0; px < w; ++px) {
            bool in = area != 0;
            for (int k = 0; k < 3 && in; ++k) {
              const int n = (k + 1) % 3;
              const double s = area < 0 ? -1 : 1, dx = s * (x[n] - x[k]), dy = s * (y[n] - y[k]);
              const double e = s * ((x[n] - x[k]) * (py + 0.5 - y[k]) - (y[n] - y[k]) * (px + 0.5 - x[k]));
              in = std::fabs(e) < 1e-3 ? dy < 0 || (std::fabs(dy) < 1e-3 && dx > 0) : e > 0;  // (an edge through a centre: one side's)
            }
            covered[size_t(py * w + px)] += in;
          }
      }
    for (int py = 0; py < h; ++py)
      for (int px = 0; px < w; ++px) {
        const vec4 &r = range.at[size_t(py / tile * columns + px / tile)];
        const bool needed = !(r.x >= unseen.x && r.y <= unseen.y);
        if (covered[size_t(py * w + px)] != int(needed)) Fail(needed ? "a pixel of a needed tile" : "a pixel of a tile left out");
        ++tiles_seen, out += !needed;
      }
  }
  std::printf("%llu pixels, %llu of them left out\n", (unsigned long long)tiles_seen, (unsigned long long)out);
  if (out < tiles_seen / 20 || out > tiles_seen * 9 / 10) Fail("too little happened");
  std::printf(fails ? "unseen_mask_test: FAILED\n" : "unseen_mask_test: all passed\n");
  return fails != 0;
}
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tools', action='append', default=[])
    ap.add_argument('--clang', default='C:/devkitPro/msys2/clang64/bin/clang++.exe')
    ap.add_argument('--shaders', help='another folder of the two .hlsl files (and utility.hlsli)')
    a = ap.parse_args()
    # Port 1548: draw.cpp asks whether the depth is still the mask's before it says which depths are not looked at (the rule itself:
    # unseen_chain_test.cpp).
    draw = open(ROOT + '/app/src/renut_engine/gpu/render/draw.cpp', encoding='utf-8').read()
    after = draw[draw.index('void UnseenAfterLocked() {'):]
    after = after[:after.index('\n}\n')]
    if not 0 < after.find('!UnseenDepthHolds(u.depth->gpu_written, UnseenImageOf(*u.depth), u.depth_image)') < after.find('UnseenInterval(u.lo, u.hi)'):
        sys.exit('unseen_mask_test: UnseenAfterLocked does not ask UnseenDepthHolds before it writes the interval')
    where = a.tools + [ROOT + '/out/deko3d_tools', ROOT + '/app/thirdparty/reblue-XenosRecomp/thirdparty/dxc-bin/bin/x64']
    a.dxc, a.cross, a.uam = find(where, 'dxc.exe'), find(where, 'spirv-cross.exe'), find(where, 'uam.exe')
    missing = [n for n, p in (('dxc.exe', a.dxc), ('spirv-cross.exe', a.cross), ('uam.exe', a.uam)) if not p]
    if missing:
        print('unseen_mask_test: skipped: %s not found (--tools)' % ', '.join(missing))
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        cxx = CXX.replace('RANGE_BODY', glsl(a, 'unseen_range_ps', 'ps_6_0', tmp)).replace('TILES_BODY', glsl(a, 'unseen_tiles_vs', 'vs_6_0', tmp))
        open(tmp + '/t.cpp', 'w').write(cxx)
        p = subprocess.run([a.clang, '-std=c++20', '-O2', '-static', '-ffp-contract=off', tmp + '/t.cpp', '-o', tmp + '/t.exe'], capture_output=True, text=True)
        if p.returncode:
            sys.exit(p.stderr)
        return subprocess.run([tmp + '/t.exe'], timeout=120).returncode


if __name__ == '__main__':
    sys.exit(main())
