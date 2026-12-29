#!/usr/bin/env python3
"""Port 2008 (splatterhouse-nx, 2026-12-28): BeginZPass makes the clear that BeginTiling left to it, once and with BeginTiling's values, and none
when BeginTiling has made it, was told to make none, or no one-pass Z pass runs. The functions' own texts from d3d/hooks/draw.cpp and the
device's offsets from d3d_native.h, compiled with stand-ins.
    python tools/tests/begin_zpass_test.py
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CXX = os.path.join(os.environ.get('LLVM_BIN', r'C:\devkitPro\msys2\clang64\bin'), 'clang++.exe')
D3D = os.path.join(ROOT, 'app/src/renut_engine/gpu/d3d')
draw = open(os.path.join(D3D, 'hooks/draw.cpp'), encoding='utf-8').read()
native = open(os.path.join(D3D, 'd3d_native.h'), encoding='utf-8').read()


def function(head):
    at = draw.index(head)
    return draw[at:draw.index('\n}\n', at) + 3]


names = ['TileCount', 'TileRects', 'TileOrigins', 'TilingFlags', 'TilingClearColor', 'TilingClearZ', 'TilingClearStencil', 'ScissorRect', 'Flags3']
offsets = ''.join('constexpr u32 %s = %s;\n' % (n, re.search(r'constexpr u32 %s = (0x[0-9A-F]+);' % n, native).group(1)) for n in names)
tiling = function('static void BeginTilingImpl(u32 device, u32 count, u32 rects_va, u32 color_va, u32 flags, float clear_z,\n'
                  '                            u32 clear_stencil) {')
one_condition = tiling.count("if (!(flags & 1) && !(d.B(native::off::Flags3) & 0x20)) {") == 1 and tiling.count('ClearTile(d, device, width, height, color, clear_z, clear_stencil);') == 1
tiles = re.search(r'constexpr u32 kDeviceTiles = [^\n]*\n', draw).group(0)

PROGRAM = r"""
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
using u8 = uint8_t; using u32 = uint32_t; using i32 = int32_t;
u8 memory[0x6000];
struct ClearRect { i32 x1, y1, x2, y2; };
constexpr u32 kFullViewport = 0x1234;
namespace d3d { constexpr u32 kDeviceOffsetViewport = 0x3160; }
struct Made { ClearRect rect; float color[4]; float z; u32 stencil; bool full; } made;
int clears = 0;
namespace native {
namespace off {
@OFFSETS@}
struct Device {
  u8* bytes;
  explicit operator bool() const { return bytes; }
  u32 W(u32 at) const { u32 v; std::memcpy(&v, bytes + at, 4); return v; }
  float F(u32 at) const { float v; std::memcpy(&v, bytes + at, 4); return v; }
  u8 B(u32 at) const { return bytes[at]; }
  void SetW(u32 at, u32 v) const { std::memcpy(bytes + at, &v, 4); }
  void SetF(u32 at, float v) const { std::memcpy(bytes + at, &v, 4); }
};
Device DeviceAt(u32 va) { return {va ? memory : nullptr}; }
void SetViewport(Device d, u32) { for (u32 i = 0; i < 6; ++i) d.SetF(d3d::kDeviceOffsetViewport + i * 4, i == 5 ? 1.0f : i == 2 || i == 3 ? 8192.0f : 0.0f); }
void SetViewport(Device d, float a, float b, float c, float e, float f, float g) { const float v[6] = {a, b, c, e, f, g}; for (u32 i = 0; i < 6; ++i) d.SetF(d3d::kDeviceOffsetViewport + i * 4, v[i]); }
void SetScissorRect(Device d, i32 a, i32 b, i32 c, i32 e) { const i32 v[4] = {a, b, c, e}; for (u32 i = 0; i < 4; ++i) d.SetW(off::ScissorRect + i * 4, u32(v[i])); }
}  // namespace native
void Clear(u32 device, u32 what, const ClearRect* rect, const float (&color)[4], float z, u32 stencil, bool tiling) {
  ++clears; made.rect = *rect; std::memcpy(made.color, color, 16); made.z = z; made.stencil = stencil;
  made.full = device == 1 && what == 0x3F && tiling && native::DeviceAt(1).F(d3d::kDeviceOffsetViewport + 8) == 8192.0f && native::DeviceAt(1).W(native::off::ScissorRect + 8) == 0xFFFF;
}
@CODE@
int bad = 0;
void Check(bool ok, const char* what) { std::printf("%s  %s\n", ok ? "ok  " : "FAIL", what); bad += !ok; }
void Set(u32 flags, u8 flags3, u32 count) {  // what BeginTiling leaves in the device
  auto d = native::DeviceAt(1); std::memset(memory, 0, sizeof memory); clears = 0;
  d.SetW(native::off::TilingFlags, flags); memory[native::off::Flags3] = flags3; d.SetW(native::off::TileCount, count);
  for (u32 i = 0; i < std::min(count, 15u); ++i) {  // tiles of 1280 x 256, the last one 208 high
    const u32 y = i * 256, r[4] = {0, y, 1280, y + (i + 1 == count ? 208 : 256)};
    for (u32 k = 0; k < 4; ++k) d.SetW(native::off::TileRects + i * 16 + k * 4, r[k]);
    d.SetW(native::off::TileOrigins + i * 8 + 4, y);
  }
  for (u32 i = 0; i < 4; ++i) d.SetF(native::off::TilingClearColor + i * 4, 0.25f * i);
  d.SetF(native::off::TilingClearZ, 1.0f); d.SetW(native::off::TilingClearStencil, 7);
  native::SetViewport(d, 1, 2, 3, 4, 0.5f, 0.75f); native::SetScissorRect(d, 5, 6, 7, 8);
}
int main() {
  auto d = native::DeviceAt(1);
  Set(2, 0x20, 3); D3DDevice_BeginZPass_hook(1, 0);
  Check(clears == 1 && made.full && !made.rect.x1 && !made.rect.y1 && made.rect.x2 == 1280 && made.rect.y2 == 256, "a one-pass Z pass: the largest tile is cleared, from the corner, viewport and scissor open");
  Check(made.color[0] == 0 && made.color[3] == 0.75f && made.z == 1.0f && made.stencil == 7, "with BeginTiling's colour, depth and stencil");
  Check(d.F(d3d::kDeviceOffsetViewport) == 1 && d.F(d3d::kDeviceOffsetViewport + 20) == 0.75f && d.W(native::off::ScissorRect) == 5 && d.W(native::off::ScissorRect + 12) == 8, "the viewport and the scissor rect are the game's again");
  Set(0, 0, 3); D3DDevice_BeginZPass_hook(1, 0); Check(!clears, "no one-pass Z pass: BeginTiling has cleared");
  Set(3, 0x20, 3); D3DDevice_BeginZPass_hook(1, 0); Check(!clears, "Flags bit 0: no clear asked for");
  Set(2, 0x20, 0); D3DDevice_BeginZPass_hook(1, 0); Check(!clears, "no tiles: nothing");
  Set(2, 0x20, 0x7FFFFFFF); D3DDevice_BeginZPass_hook(1, 0); Check(clears == 1 && made.rect.x2 == 1280, "a count that is none: the tiles a device has room for");
  D3DDevice_BeginZPass_hook(0, 0); Check(clears == 1, "no device: nothing");
  Check(D3DDevice_EndZPass_hook(1) == 0, "EndZPass: S_OK");
  return bad != 0;
}
"""
bad = not one_condition
print('%s  BeginTiling clears under the opposite condition, through the same function' % ('ok  ' if one_condition else 'FAIL'))
code = function('static void ClearTile(') + tiles + function('void D3DDevice_BeginZPass_hook(') + re.search(r'u32 D3DDevice_EndZPass_hook\([^\n]*\n', draw).group(0)
with tempfile.TemporaryDirectory() as tmp:
    src, exe = os.path.join(tmp, 't.cpp'), os.path.join(tmp, 't.exe')
    open(src, 'w', encoding='utf-8').write(PROGRAM.replace('@OFFSETS@', offsets).replace('@CODE@', code))
    subprocess.run([CXX, '-std=c++20', '-O1', src, '-o', exe, '-static'], check=True)
    bad |= subprocess.run([exe]).returncode != 0
sys.exit(1 if bad else 0)
