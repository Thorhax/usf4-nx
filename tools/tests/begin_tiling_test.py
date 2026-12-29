"""Port 1639 (d3d/hooks/draw.cpp): what BeginTiling sends to the render thread, its tiles and their extent in one block, against the vectors it
sent before: none, one, as many as the call's own array holds, one more, many, and a list that cannot be read to its end. Every block made is
given back once. The code is the program's own text. Needs a host C++ compiler (CXX, or clang++/g++); skipped without.
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOURCE = ROOT + '/app/src/renut_engine/gpu/d3d/hooks/draw.cpp'

TEST = r"""
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <new>
#include <random>
#include <type_traits>
#include <vector>
using u32 = uint32_t;
using i32 = int32_t;
int g_wrong = 0, g_blocks = 0, g_made = 0;
void Check(bool ok, const char *what) {
  if (!ok && ++g_wrong < 10)
    std::printf("WRONG %s\n", what);
}
void *operator new(size_t n) { ++g_blocks, ++g_made; void *p = std::malloc(n ? n : 1); std::memset(p, 0xCD, n); return p; }
void operator delete(void *p) noexcept { if (p) --g_blocks; std::free(p); }
void operator delete(void *p, size_t) noexcept { if (p) --g_blocks; std::free(p); }
struct ClearRect { i32 x1, y1, x2, y2; };
constexpr u32 kRects = 0x1000;
std::vector<ClearRect> g_guest;  // (the game's list; what is behind its end cannot be read)
bool ReadRect(u32 va, ClearRect &rect) {
  const u32 i = (va - kRects) / 16;
  if (i >= g_guest.size())
    return false;
  rect = g_guest[i];
  return true;
}
bool g_recording = false;
bool IsRecordingCommandBuffer(u32) { return g_recording; }
int g_flushed = 0;
void FlushDeferredVertices(u32) { ++g_flushed; }
struct { u32 width, height; std::vector<ClearRect> tiles; int extents, sets; } g_got;
void SetTilingExtentLocked(u32 w, u32 h) { g_got.width = w, g_got.height = h, ++g_got.extents; }
void SetTilesLocked(const ClearRect *rects, u32 count) { g_got.tiles.assign(rects, rects + (rects ? count : 0)), ++g_got.sets; }
namespace render_thread {
std::function<void()> g_queued;
template <typename F> void Queue(F work) {
  static_assert(sizeof(F) <= 16 && std::is_trivially_copyable_v<F>, "goes along in the ring's slot (render_thread.h FitsSlot)");
  g_queued = work;
}
}  // namespace render_thread
u32 g_count = 0;
std::vector<ClearRect> g_device_tiles;
void Begin(u32 device, u32 count, u32 rects_va) {
@BEGIN@
  g_count = count;
  g_device_tiles.assign(tiles, tiles + count);  // (what the hook writes into the device)
}
bool Same(const std::vector<ClearRect> &a, const std::vector<ClearRect> &b) {
  return a.size() == b.size() && (a.empty() || !std::memcmp(a.data(), b.data(), a.size() * sizeof(ClearRect)));
}
int main() {
  std::mt19937 rng(1639);
  int few_made = -1;
  for (int turn = 0; turn < 20000; ++turn) {
    static constexpr u32 kCounts[] = {0, 1, 2, 3, 15, 16, 17, 40};
    const u32 count = kCounts[rng() % 8], readable = rng() % 4 ? count : count ? u32(rng() % count) : 0;
    g_guest.resize(readable);
    for (ClearRect &r : g_guest)
      r = {i32(rng() % 1280), i32(rng() % 720), i32(rng() % 1281), i32(rng() % 721)};
    if (turn % 50 == 0 && readable)
      g_guest[rng() % readable] = {-8, -8, -1, -1};  // (as unsigned the largest there is, as before)
    std::vector<ClearRect> want(g_guest);
    u32 width = 0, height = 0;
    for (const ClearRect &r : want)
      width = std::max(width, u32(r.x2)), height = std::max(height, u32(r.y2));
    g_recording = rng() % 8 == 0;
    g_got = {};
    render_thread::g_queued = nullptr;
    const int blocks = g_blocks, made = g_made, flushed = g_flushed, had = int(g_device_tiles.capacity());
    Begin(1, count, kRects);
    if (count <= 16 && !g_recording && int(g_device_tiles.capacity()) == had)
      few_made = std::max(few_made, g_made - made);
    Check(g_count == readable, "the count is what could be read");
    Check(Same(g_device_tiles, want), "the device gets the game's tiles");
    if (g_recording) {
      Check(!render_thread::g_queued && g_flushed == flushed, "nothing is sent while a command buffer is recorded");
      continue;
    }
    Check(g_flushed == flushed + 1 && render_thread::g_queued, "the waiting draw goes first, then the tiles");
    g_guest.clear();  // (the game's list is gone when the render thread reads them)
    render_thread::g_queued();
    render_thread::g_queued = nullptr;
    Check(g_got.extents == 1 && g_got.sets == 1 && g_got.width == width && g_got.height == height, "the extent");
    Check(Same(g_got.tiles, want), "the render thread gets the game's tiles");
    for (std::vector<ClearRect> *v : {&g_got.tiles, &g_guest, &want})  // (= {} would keep their memory)
      std::vector<ClearRect>().swap(*v);
    if (int(g_device_tiles.capacity()) == had)
      Check(g_blocks <= blocks, "every block is given back");
  }
  std::printf("at most %d block%s made for a list of up to 16\n", few_made, few_made == 1 ? "" : "s");
  Check(few_made == 1, "one block for a list of up to 16");
  std::puts(g_wrong ? "FAILED" : "ALL OK");
  return g_wrong != 0;
}
"""


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe', r'C:\Program Files\LLVM\bin\clang++.exe') if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    text = open(SOURCE, encoding='utf-8').read()
    at = text.index('  // Port 1639 (host code round 2, 2026-12-27): the tiles read into an array')
    piece = text[at:text.index('  d.SetW(native::off::TileCount, count);', at)]
    work = tempfile.mkdtemp(prefix='begin_tiling_')
    try:
        path = os.path.join(work, 'test.cpp')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(TEST.replace('@BEGIN@', piece))
        exe = os.path.join(work, 'test.exe')
        done = subprocess.run([cxx, '-std=c++20', '-O1', '-w', path, '-o', exe, *(['-static'] if os.name == 'nt' else [])], capture_output=True, text=True)
        if done.returncode:
            print(done.stderr[:3000])
            print('WRONG does not compile')
            return 1
        ran = subprocess.run([exe], capture_output=True, text=True, timeout=120)
        print(ran.stdout, end='')
        return ran.returncode
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
