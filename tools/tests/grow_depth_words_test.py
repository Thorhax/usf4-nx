#!/usr/bin/env python3
"""Port 2003 (scconv-nx, 2026-12-22; 2026-12-28): a depth target grown to the colour target over it is made from the words it was bound with, not from
what stands at its header's address now (a header on the game's stack is overwritten). GrowDepthToColourLocked's own text from
app/src/renut_engine/gpu/render/surfaces.cpp, with stand-ins.
    python tools/tests/grow_depth_words_test.py
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CXX = os.path.join(os.environ.get('LLVM_BIN', r'C:\devkitPro\msys2\clang64\bin'), 'clang++.exe')
text = open(os.path.join(ROOT, 'app/src/renut_engine/gpu/render/surfaces.cpp'), encoding='utf-8').read()
at = text.index('HostSurface *GrowDepthToColourLocked(')
body = text[at:text.index('\n}\n', at) + 3]

PROGRAM = r"""
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <memory>
using u32 = uint32_t;
namespace d3d {
struct Resource { char c[24]; };
struct SurfaceDesc { u32 SurfaceInfo, ColorInfo, HiControl, Size, Format, EdramSize; };
}
struct Texture {};
struct HostSurface {
  u32 size_word = 0, info_word = 0, format_word = 0, color_info_word = 0; uint32_t width = 0, height = 0; int scale = 0;
  std::unique_ptr<Texture> texture = std::make_unique<Texture>();
};
d3d::SurfaceDesc g_guest;  // what stands at the header's address
template <typename T> T *GuestPtr(u32) { return &g_guest; }
HostSurface *g_found = nullptr, *g_retired = nullptr;
HostSurface *FindHostSurfaceLocked(u32) { return g_found; }
#define RGPU_INFO(...) ((void)0)
void RetireTarget(HostSurface &s) { g_retired = &s; s.texture.reset(); }
void LookupsChangedLocked() {}
uint64_t g_sasrt_table_epoch = 0;
bool g_builds = true;
d3d::SurfaceDesc g_built; uint32_t g_w, g_h;
bool BuildTarget(HostSurface &s, const d3d::SurfaceDesc &d, uint32_t w, uint32_t h, int) {
  g_built = d; g_w = w; g_h = h;
  if (g_builds) s.texture = std::make_unique<Texture>();
  return g_builds;
}
int g_discards = 0;
namespace plume {
enum class RenderTextureLayout { DEPTH_WRITE };
struct RenderCommandList { void discardTexture(Texture *t) { g_discards += t != nullptr; } };
}
struct Video { static plume::RenderCommandList *CommandListLocked() { static plume::RenderCommandList c; return &c; } };
void TransitionSurfaceLocked(HostSurface *, plume::RenderTextureLayout) {}
@BODY@
int bad = 0;
void Check(bool ok, const char *what) { std::printf("%s  %s\n", ok ? "ok  " : "FAIL", what); bad += !ok; }
int main() {
  HostSurface depth;
  depth.size_word = 0x11112222; depth.info_word = 0x500; depth.format_word = 22; depth.color_info_word = 0x3C0;
  depth.width = 1280; depth.height = 512;
  g_guest = {0xFFFFFFFF, 0xFFFFFFFF, 0, 0x3EFC11F8, 0x28000086, 0};  // the stack, used again: a 4031 x 576 colour target
  g_found = &depth;
  Check(GrowDepthToColourLocked(0x70001000, &depth, 1024, 576) == &depth && g_retired == &depth, "grown");
  Check(g_built.Size == 0x11112222 && g_built.SurfaceInfo == 0x500 && g_built.Format == 22 && g_built.ColorInfo == 0x3C0, "from the words it was bound with");
  Check(g_w == 1280 && g_h == 576 && g_discards == 1, "each side the larger of the two");
  HostSurface other;
  g_found = &other; g_retired = nullptr;
  Check(GrowDepthToColourLocked(0x70001000, &depth, 1024, 720) == &depth && !g_retired, "another target there (the UI's stand-in): left as it is");
  g_found = &depth; g_builds = false;
  Check(GrowDepthToColourLocked(0x70001000, &depth, 1024, 720) == nullptr, "no memory: no depth target");
  return bad != 0;
}
"""

if not os.path.exists(CXX):
    print('SKIPPED: no %s' % CXX)
    sys.exit(0)
with tempfile.TemporaryDirectory() as d:
    src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
    open(src, 'w').write(PROGRAM.replace('@BODY@', body))
    subprocess.run([CXX, '-std=c++20', '-O1', '-static', src, '-o', exe], check=True,
                   env=dict(os.environ, PATH=os.path.dirname(CXX) + os.pathsep + os.environ['PATH']))
    code = subprocess.run([exe]).returncode
print('FAILED' if code else 'PASS')
sys.exit(code)
