#!/usr/bin/env python3
"""Port 2023 (juiced2-nx, EN07Z): a CPU lock through another header of a resolve's memory (renut_resolve_lock_by_memory).

ReadBackResolvedForLock, ReadBackResolvedMemoryForLock (d3d/hooks/resource.cpp), ReadResolvedMemoryLocked (render/draw.cpp) and the
notes (render/textures.cpp) are taken out of the sources and run over a small model: headers, guest memory, and destinations whose
resolved pixels only the host has. After every lock the memory must hold what the 360's would: the resolve in the layout of the header
it went through, or what the CPU wrote since. Text checks for the rest.

    python tools/tests/resolve_lock_by_memory_test.py
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
GPU = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu')


def read(*p):
    return open(os.path.join(GPU, *p), encoding='utf-8').read().replace('\r\n', '\n')


resource, draw, textures = read('d3d', 'hooks', 'resource.cpp'), read('render', 'draw.cpp'), read('render', 'textures.cpp')


def body(text, head):
    b = text[text.index(head):]
    return b[:b.index('\n}\n') + 3]


parts = [body(draw, 'bool LastResolvedThereLocked(u32 texture_va) {'), body(draw, 'bool ReadResolvedMemoryLocked(u32 base_page, ResolvedMemory &out) {'),
         body(resource, '[[gnu::noinline]] bool ReadBackResolvedMemoryForLock(u32 texture) {'),
         body(resource, 'void ReadBackResolvedForLock(u32 texture) {')]
parts.insert(0, 'namespace detail {\n' + body(draw, 'void NoteAliasResolveLocked(HostTexture &dest,') + '}\n')
notes = textures[textures.index('bool ResolveLockByMemoryOn() {'):]
notes = notes[:notes.index('\n', notes.index('void ForgetResolvedMemory('))]
struct = read('render', 'draw.h')
struct = struct[struct.index('struct ResolvedMemory {'):]
struct = struct[:struct.index('};') + 2]
bad = 0
lock = body(resource, 'void LockSurface(u32 texture, u32 slice, u32 level, u32 flags, u32 &address, u32 &row_pitch,')
if 'if (level == 0 && slice == 0)\n    ReadBackResolvedForLock(texture);' not in lock:
    print('  FAIL  a lock of level 0 asks')
    bad += 1
if 'REXCVAR_DEFINE_BOOL(f3_resolve_lock_readback, false,' not in textures:
    print('  FAIL  f3_resolve_lock_readback is off by default')
    bad += 1

SRC = r"""
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <functional>
#include <memory>
#include <random>
#include <unordered_map>
#include <vector>
#include "renut_engine/gpu/render/resolved_va_table.h"
#include "renut_engine/gpu/render/resolve_alias_rule.h"
using u8 = uint8_t; using u32 = uint32_t; using i32 = int32_t;
using namespace renut::gpu;
#define RGPU_INFO(...) ((void)0)
#define REXCVAR_GET(x) x
static bool renut_resolve_lock_by_memory = true, g_readback_on = true;
constexpr u32 kPageBytes = 4096, kPagesInAll = 512;
static std::vector<u8> g_memory(kPageBytes * kPagesInAll);
static uint64_t g_serial[kPagesInAll], g_interval = 1;
static bool g_card[kPagesInAll];  // written since it was last looked at
static uint64_t CardsInterval() { return g_interval; }
enum class TextureDimension { Tex2D, Tex3D };
namespace d3d { struct Constant { u32 dword[6]; }; struct BaseTexture { u32 Common; Constant Format; }; }
// a header: [0] type 2, pitch in texels << 8, bit 31 tiled; [1] page << 12, endian << 6, format (6: 8_8_8_8, 20: DXT5); [2] size
struct TextureFetch {
  u32 dword[6];
  static TextureFetch FromHeader(const d3d::Constant &c) { TextureFetch f; std::memcpy(f.dword, c.dword, 24); return f; }
  bool IsTexture() const { return (dword[0] & 3) == 2; }
  bool Tiled() const { return dword[0] >> 31; }
  u32 Pitch() const { return dword[0] >> 8 & 0xFFF; }
  u32 BasePage() const { return dword[1] >> 12; }
  u32 Endian() const { return dword[1] >> 6 & 3; }
  u32 Format() const { return dword[1] & 0x3F; }
  TextureDimension Dimension() const { return TextureDimension::Tex2D; }
  void Size(u32 &w, u32 &h, u32 &d) const { w = (dword[2] & 0x1FFF) + 1; h = (dword[2] >> 13 & 0x1FFF) + 1; d = 1; }
};
static std::unordered_map<u32, d3d::BaseTexture> g_headers;
template <class T> static T *GuestPtr(u32 va) { auto it = g_headers.find(va); return it == g_headers.end() ? nullptr : &it->second; }
static u32 LoadU32(u32 at) { auto it = g_headers.find(at - 0x20); return it == g_headers.end() ? 0 : it->second.Format.dword[1]; }
static u32 FormatBitsPerPixel(u32 word) { return (word & 0x3F) == 6 ? 32 : 8; }
struct TextureLevelLayout { u32 page = 0, offset = 0, pitch_texels = 0, height = 0; bool in_tail = false; };
static TextureLevelLayout GetTextureLevelLayout(const TextureFetch &f, u32) {
  u32 w, h, d; f.Size(w, h, d); return {f.BasePage(), 0, f.Pitch(), (h + 31) & ~31u, false};
}
static void GetTextureDataSizes(const TextureFetch &f, u32 &base, u32 &mips) {
  const TextureLevelLayout l = GetTextureLevelLayout(f, 0); base = l.pitch_texels * l.height * (f.Format() == 6 ? 4 : 1); mips = 0;
}
static u32 TiledOffset2D(u32 x, u32 y, u32 pitch, u32) { return ((y ^ 1) * pitch + (x ^ 3)) * 4; }  // (another order than the rows')
template <class T> static T *GuestPhysicalPtr(u32 pa) { return reinterpret_cast<T *>(g_memory.data() + pa); }
static void Write(u32 page, u32 pages, u32 with) {  // the CPU
  for (u32 p = page; p < page + pages; ++p) {
    for (u32 i = 0; i < kPageBytes; i += 4) std::memcpy(&g_memory[p * kPageBytes + i], &with, 4);
    g_card[p] = true;
  }
}
static bool PagesClean(const u8 *data, size_t bytes, uint64_t proven) {
  const size_t at = size_t(data - g_memory.data());
  bool clean = true;
  for (size_t p = at / kPageBytes; p <= (at + bytes - 1) / kPageBytes; ++p) {
    if (g_card[p]) g_card[p] = false, g_serial[p] = g_interval;
    clean &= g_serial[p] < proven;
  }
  return clean;
}
namespace rex::kernel::xboxkrnl { static void WaitAsyncReadsOver(u32, u32, int) {} }
struct FakeMemory { u8 *virtual_membase() { return nullptr; } };
static FakeMemory *REX_KERNEL_MEMORY() { static FakeMemory m; return &m; }
namespace rex::memory { static void MarkStoreCardsAt(u8 *, u32 va, u32 bytes) {
  for (u32 p = (va - 0xA0000000u) / kPageBytes; p <= (va - 0xA0000000u + bytes - 1) / kPageBytes; ++p) g_card[p] = true; } }
struct HostTexture {
  u32 guest_va = 0, base_page = 0, desc[6] = {}, width = 0, height = 0;
  bool copied_back = false;
  ResolvedArea resolved_area; uint64_t resolve_interval = UINT64_MAX;
  std::vector<u32> pixels;  // the host's image, as read-back words
};
static std::unordered_map<u32, std::unique_ptr<HostTexture>> g_textures;
static std::unordered_map<u32, HostTexture *> g_by_page;
static HostTexture *FindHostTextureLocked(u32 va) { auto it = g_textures.find(va); return it == g_textures.end() ? nullptr : it->second.get(); }
static HostTexture *S4ResolveTargetByPageLocked(u32 page) { auto it = g_by_page.find(page); return it == g_by_page.end() ? nullptr : it->second; }
static int g_reads = 0;
static bool ReadResolvedTextureLocked(u32 va, u32 &w, u32 &h, std::vector<u32> &words) {
  HostTexture *t = FindHostTextureLocked(va);
  if (!t) return false;
  ++g_reads; w = std::min(w, t->width); h = std::min(h, t->height); words.resize(size_t(w) * h);
  for (u32 y = 0; y < h; ++y) for (u32 x = 0; x < w; ++x) words[size_t(y) * w + x] = t->pixels[size_t(y) * t->width + x];
  return true;
}
@STRUCT@
namespace detail {
struct ReadbackPlace { u32 guest_pa = 0, guest_bytes = 0; };
static bool ReinterpretedResolvesOn() { return true; }
static bool AliasDestination(const HostTexture &t) { return AliasSizeTaken(t.width, t.height); }
static ReadbackPlace AliasPlace(const TextureFetch &f, u32 level, TextureLevelLayout &l) {
  l = GetTextureLevelLayout(f, level); return {(l.page << 12) + l.offset, l.pitch_texels * l.height * 4};
}
}
static bool ResolveLockReadbackOn() { return g_readback_on; }
static thumbnail::ResolvedVaTable<1024> g_resolved_vas, g_resolved_memory;
@NOTES@
static std::vector<std::function<void()>> g_queue;
namespace render_thread { static void Queue(std::function<void()> f) { g_queue.push_back(std::move(f)); }
static void Drain() { for (auto &f : g_queue) f(); g_queue.clear(); } }
static struct { bool host_ready = true; std::atomic<bool> shutting_down{false}; } g_state;
static auto &State() { return g_state; }
namespace native { static u32 GlobalDevice() { return 1; } }
static bool g_recording = false;
static bool IsRecordingCommandBuffer(u32) { return g_recording; }
static void FlushDeferredVertices(u32) {}
static void RunReadyCallbacks() {}
@PARTS@

// the console's memory beside ours
static std::vector<u8> g_console(g_memory.size());
constexpr u32 kVas = 24, kRegions = 8, kRegionPages = 32;
static u32 VaOf(u32 i) { return 0x40010000u + i * 0x40; }
static void Resolve(u32 va, u32 x1, u32 y1, u32 x2, u32 y2, u32 colour) {
  const d3d::BaseTexture header = g_headers[va];
  NoteResolvedTextureVa(va);  // at the issue, on the game's thread
  render_thread::Queue([=] {
    const TextureFetch f = TextureFetch::FromHeader(header.Format);
    u32 w, h, d; f.Size(w, h, d);
    auto &t = g_textures[va];
    if (!t || std::memcmp(t->desc, f.dword, 24) != 0) {
      if (t) std::erase_if(g_by_page, [&](auto &e) { return e.second == t.get(); });
      t = std::make_unique<HostTexture>();
      t->guest_va = va; t->base_page = f.BasePage(); t->width = w; t->height = h; std::memcpy(t->desc, f.dword, 24); t->pixels.resize(size_t(w) * h);
    }
    g_by_page[f.BasePage()] = t.get();
    ++g_interval;
    detail::NoteAliasResolveLocked(*t, f, 0, x1, y1, std::min(x2, w) - x1, std::min(y2, h) - y1);
    ++g_interval;
    const TextureLevelLayout l = GetTextureLevelLayout(f, 0);
    for (u32 y = y1; y < std::min(y2, h); ++y) for (u32 x = x1; x < std::min(x2, w); ++x) {
      const u32 word = colour + y * 0x10000 + x;
      t->pixels[size_t(y) * w + x] = word;
      const u32 v = thumbnail::GuestPixelWord(word, f.Endian());
      const u32 at = (f.BasePage() << 12) + (f.Tiled() ? TiledOffset2D(x, y, l.pitch_texels, 2) : (y * l.pitch_texels + x) * 4);
      std::memcpy(&g_console[at], &v, 4);
    }
  });
}
int main(int argc, char **) {
  renut_resolve_lock_by_memory = argc < 2;  // (latched at the first note, as in the renderer)
  std::mt19937 rng(7);
  uint64_t locks = 0, wrong = 0, before = 0, by_memory = 0, twice = 0;
  for (int round = 0; round < 400; ++round) {
    for (u32 region = 0; region < kRegions; ++region) {  // both memories the same, nothing resolved
      Write(1 + region * kRegionPages, kRegionPages, 0x11111111u * (region + 1));
    }
    std::memcpy(g_console.data(), g_memory.data(), g_memory.size());
    g_textures.clear(); g_by_page.clear(); ++g_interval;
    for (u32 i = 0; i < kVas; ++i) {  // three headers a region: a tiled 8_8_8_8, a linear one, a DXT5 one
      const u32 region = i / 3, kind = i % 3, w = 32u << rng() % 3, h = 32u << rng() % 2;
      ForgetResolvedTextureVa(VaOf(i)); ForgetResolvedMemory(1 + region * kRegionPages);
      g_headers[VaOf(i)] = {3, {{2u | ((w + 31) & ~31u) << 8 | (kind == 0 ? 0x80000000u : 0u), (1 + region * kRegionPages) << 12 | (rng() % 4) << 6 | (kind == 2 ? 20u : 6u),
                                 (w - 1) | (h - 1) << 13, 0, 0, 0}}};
    }
    u32 last_resolved[kRegions] = {};  // the header of the region's last resolve, 0: none since the CPU wrote
    for (int step = 0; step < 40; ++step) {
      const u32 region = rng() % kRegions;
      switch (rng() % 4) {
        case 0: case 1: {
          if (last_resolved[region] && rng() % 2) { const u32 va = last_resolved[region]; Resolve(va, 0, 0, 4096, 4096, rng() & 0xFF000000u); break; }
          const u32 va = VaOf(region * 3 + rng() % 2);
          // (another header's resolve over one not read yet is out of the model's reach: the older one stays the host's)
          if (last_resolved[region] && last_resolved[region] != va) break;
          const bool part = rng() % 4 == 0;
          Resolve(va, part ? 8 : 0, part ? 8 : 0, part ? 24 : 4096, part ? 24 : 4096, rng() & 0xFF000000u);
          last_resolved[region] = va;
          break;
        }
        case 2:
          render_thread::Drain();
          ++g_interval;
          Write(1 + region * kRegionPages, kRegionPages, rng());
          std::memcpy(&g_console[(1 + region * kRegionPages) * kPageBytes], &g_memory[(1 + region * kRegionPages) * kPageBytes], kRegionPages * kPageBytes);
          ++g_interval;
          last_resolved[region] = 0;
          break;
        default: {
          const u32 at = (1 + region * kRegionPages) * kPageBytes, va = VaOf(region * 3 + rng() % 3);
          std::vector<u8> old(&g_memory[at], &g_memory[at] + kRegionPages * kPageBytes);
          const int reads = g_reads;
          ReadBackResolvedForLock(va);
          render_thread::Drain();
          ++locks;
          before += std::memcmp(old.data(), &g_console[at], old.size()) != 0;
          wrong += std::memcmp(&g_memory[at], &g_console[at], old.size()) != 0;
          by_memory += g_reads != reads && va != last_resolved[region];
          const int again = g_reads;
          ReadBackResolvedForLock(va);
          twice += g_reads != again;
          ++g_interval;
        }
      }
    }
    render_thread::Drain();
  }
  std::printf("  %llu locks, %llu with other memory than the console's (%llu before the lock), %llu read back through another header, "
              "%llu read back twice\n", (unsigned long long)locks, (unsigned long long)wrong, (unsigned long long)before,
              (unsigned long long)by_memory, (unsigned long long)twice);
  // while a command buffer is recorded, and with port 618's key off: nothing
  Resolve(VaOf(0), 0, 0, 4096, 4096, 5);
  int reads = g_reads;
  g_recording = true; ReadBackResolvedForLock(VaOf(2)); g_recording = false;
  g_readback_on = false; ReadBackResolvedForLock(VaOf(2)); g_readback_on = true;
  const bool quiet = g_reads == reads;
  // a level that ends before its texels do: nothing outside it is written
  std::vector<u8> small(64, 0xEE); const std::vector<u32> words(64, 1);
  const u32 outside = thumbnail::StoreTexels(small.data(), 32, words.data(), 8, 0, 0, 8, 8, 2, [](u32 x, u32 y) { return (y * 8 + x) * 4; });
  const bool bounds = outside == 56 && small[32] == 0xEE && small[31] != 0xEE;
  std::printf("  quiet while recording or off: %s; the level's end: %s\n", quiet ? "yes" : "NO", bounds ? "kept" : "PASSED");
  if (argc > 1)
    return wrong * 4 < locks || twice;  // the key off: as before the port
  return wrong || twice || !by_memory || !before || !quiet || !bounds;
}
""".replace('@STRUCT@', struct).replace('@NOTES@', notes).replace('@PARTS@', '\n'.join(parts))

with tempfile.TemporaryDirectory() as d:
    src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
    open(src, 'w', encoding='utf-8', newline='\n').write(SRC)
    cxx = os.environ.get('CXX_HOST', 'clang++')
    r = subprocess.run([cxx, '-std=c++20', '-O1', '-static', '-w', '-I', os.path.join(ROOT, 'app', 'src'), src, '-o', exe], capture_output=True, text=True)
    if r.returncode:
        sys.exit('resolve_lock_by_memory_test: does not compile\n' + r.stderr[:4000])
    for args in ([], ['off']):
        r = subprocess.run([exe] + args, capture_output=True, text=True, timeout=50)
        print('  renut_resolve_lock_by_memory', 'off:' if args else 'on:')
        print(r.stdout.rstrip())
        bad += r.returncode != 0
print('resolve_lock_by_memory_test:', 'FAILED' if bad else 'ok')
sys.exit(1 if bad else 0)
