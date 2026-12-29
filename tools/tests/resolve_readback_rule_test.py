"""Port 1721 (speed round, 2026-12-27): ResolveReadbackNever (gpu/render/resolve_readback_rule.h) against the text of ClaimResolveReadback in
render/draw.cpp (its questions up to the layout, taken out of the file and compiled as they stand): where the rule says "never", that
function makes no claim, whether the page is a LUT's or not.

    python tools/tests/resolve_readback_rule_test.py
"""
import os, re, subprocess, sys, tempfile

here = os.path.dirname(os.path.abspath(__file__)); app = os.path.join(here, '../../app/src')
draw = open(os.path.join(app, 'renut_engine/gpu/render/draw.cpp'), encoding='utf-8').read()
found = re.search(r'^ReadbackClaim ClaimResolveReadback\(.*?\) \{\n(.*?)^  const TextureLevelLayout layout', draw, re.M | re.S)
limit = re.search(r'kLevelReadbackGuestBytes = ([0-9 *]+)[;,]', draw)
if not found or not limit:
    sys.exit('ClaimResolveReadback or its limit is not where this test looks for it')
body = found[1].replace('return {};', 'return false;')
assert body.count('return false;') >= 5, 'the function asks less than it did'
program = '''#include <cstdio>
#include <random>
#include "renut_engine/gpu/render/resolve_readback_rule.h"
using namespace renut::gpu;
using u32 = uint32_t;
using i32 = int32_t;
constexpr u32 kLevelReadbackGuestBytes = ''' + limit[1] + ''';
enum class GpuTextureFormat : u32 { Fmt8_8_8_8 = 6 };
enum class TextureDimension : u32 { Tex1D, Tex2D, Tex3D, Cube };
namespace d3d { struct TextureFetchConstant { u32 dword[6]; }; }
struct ClearRect { i32 x1, y1, x2, y2; };
struct TextureFetch {
  u32 dword[6];
  static TextureFetch FromHeader(const d3d::TextureFetchConstant &h) { TextureFetch f; for (int i = 0; i < 6; ++i) f.dword[i] = h.dword[i]; return f; }
  GpuTextureFormat Format() const { return GpuTextureFormat(dword[1] & 0x3F); }
  bool Stacked() const { return (dword[1] >> 10) & 1; }
  u32 BasePage() const { return dword[1] >> 12; }
  TextureDimension Dimension() const { return TextureDimension((dword[5] >> 9) & 3); }
  void Size(u32 &width, u32 &height, u32 &depth) const {  // (texture_layout.cpp, the 2D case: the function has left for the others)
    const u32 add = (dword[3] >> 31 ? 2u : 0u) + 1;
    width = (dword[2] & 0x1FFF) + add; height = ((dword[2] >> 13) & 0x1FFF) + add; depth = (dword[2] >> 26) + 1;
  }
};
static bool g_lut, g_32_bits;
static bool ReadbackChecksOwnerOn() { return true; }
static u32 FormatBitsPerPixel(GpuTextureFormat f) { return f == GpuTextureFormat::Fmt8_8_8_8 || g_32_bits ? 32 : 16; }
static bool LutAliasPage(u32) { return g_lut; }
static bool Asks(const d3d::TextureFetchConstant &format, const ClearRect *rect, i32 dest_x, i32 dest_y, u32 level, u32 slice) {
''' + body + '''  return true;
}
int main() {
  std::mt19937 r(1721);
  auto pick = [&](std::initializer_list<u32> v) { return v.begin()[r() % v.size()]; };
  unsigned long long never = 0, asks = 0, both = 0, bad = 0, whole = 0;
  const unsigned count = 20000000;
  for (unsigned k = 0; k < count; ++k) {
    d3d::TextureFetchConstant f{};
    for (u32 &w : f.dword) w = r();
    if (r() % 8) f.dword[5] = (f.dword[5] & ~0x600u) | 0x200u;
    if (r() % 8) f.dword[1] &= ~0x400u;
    if (r() % 4) f.dword[1] = (f.dword[1] & ~0x3Fu) | 6;
    if (r() % 8) f.dword[3] &= 0x7FFFFFFFu;
    const u32 w = r() % 2 ? pick({1, 2, 16, 32, 63, 64, 65, 128, 256, 1023, 1024, 1025, 1280, 8192}) : 1 + r() % 8192;
    const u32 h = r() % 2 ? pick({1, 2, 16, 32, 63, 64, 65, 128, 256, 720, 1023, 1024, 1025, 8192}) : 1 + r() % 8192;
    f.dword[2] = (f.dword[2] & 0xFC000000u) | (h - 1) << 13 | (w - 1);
    const u32 level = r() % 4 ? 0 : r() % 16, slice = r() % 8 ? 0 : 1;
    ClearRect c{i32(r() % 1500) - 20, i32(r() % 1500) - 20, 0, 0};
    c.x2 = c.x1 + i32(r() % (r() % 2 ? 100 : 1500)) - 5; c.y2 = c.y1 + i32(r() % (r() % 2 ? 100 : 1500)) - 5;
    if (r() % 64 == 0) c = {i32(r()), i32(r()), i32(r()), i32(r())};
    if (int64_t(c.x2) - c.x1 > INT32_MAX || int64_t(c.y2) - c.y1 > INT32_MAX) continue;  // (the function's own difference has no value there)
    const bool has = r() % 4; const i32 dx = r() % 3 ? 0 : i32(r() % 1500) - 10, dy = r() % 3 ? 0 : i32(r() % 1500) - 10;
    const bool rule = ResolveReadbackNever(f.dword[1], f.dword[2], f.dword[3], f.dword[5], level, has, c.x1, c.y1, c.x2, c.y2, dx, dy);
    bool any = false;
    for (int j = 0; j < 4; ++j) { g_lut = j & 1; g_32_bits = j & 2; any |= Asks(f, has ? &c : nullptr, dx, dy, level, slice); }
    never += rule; asks += any; both += !rule && !any; bad += rule && any;
  }
  // the usual one: a 1280 x 720 picture, whole or in strips
  d3d::TextureFetchConstant f{{0, 6, 719u << 13 | 1279, 0, 0, 0x200}};
  for (i32 y = 0; y < 720; y += 256) whole += ResolveReadbackNever(f.dword[1], f.dword[2], 0, 0x200, 0, true, 0, y, 1280, y + 256 > 720 ? 720 : y + 256, 0, y);
  std::printf("resolve_readback_rule_test: %u resolves: %llu never, %llu may, %llu undecided without need, %llu WRONG; a picture's strips never: %llu of 3\\n", count, never, asks, both, bad, whole);
  return bad || whole != 3 || !asks || !never;
}
'''
with tempfile.TemporaryDirectory() as t:
    c = os.path.join(t, 't.cpp'); x = os.path.join(t, 't.exe')
    open(c, 'w', encoding='utf-8').write(program)
    p = subprocess.run(['clang++', '-std=c++20', '-O2', '-static', '-I', app, c, '-o', x], capture_output=True, text=True)
    if p.returncode:
        sys.exit(p.stderr[:3000])
    p = subprocess.run([x], capture_output=True, text=True)
    print(p.stdout.strip()); sys.exit(p.returncode)
