#!/usr/bin/env python3
"""Port 1624: a resolve's destination as kept (render/textures.h KeptResolveDest) against the whole look-up (A/B 1124).

The program's own ResolveTarget, GetDepthResolveTextureLocked, MakeResolveTargetLocked and the parked destinations' functions, taken
out of textures.cpp, run on the same random resolves (addresses that share pages, formats, scales whose ratio changes, headers that
change, textures retired and parked between them), once by each way: the texture found, what is noted in it and the two page tables
have to be the same after each step. Then the source: each place that retires, parks or exchanges a texture, or gives a scale another
ratio, ends the kept answers it has to. --mutants: breaks made on purpose have to be seen.

    python tools/tests/kept_resolve_dest_test.py [--mutants]
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

from run_bounded import run_bounded

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RENDER = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'render')
CLANG = shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'


def read(name):
    return open(os.path.join(RENDER, name), encoding='utf-8').read().replace('\r\n', '\n')


def function(source, start):
    a = source.index('\n' + start) + 1
    while source.find(';', a) < source.index('{', a):  # (declared before it is written)
        a = source.index('\n' + start, a) + 1
    return source[a:source.index('\n}\n', a) + 3]


def between(source, start, end):
    a = source.index(start)
    return source[a:source.index(end, a)]


PRELUDE = r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <random>
#include <unordered_map>
#include <vector>
#include "renut_engine/gpu/render/page_map.h"
#include "renut_engine/gpu/render/alt_resolve_rule.h"
#include "renut_engine/gpu/render/memo_check.h"
#include "renut_engine/gpu/render/resolve_component_rule.h"
using u32 = uint32_t; using u8 = uint8_t;
#define RGPU_INFO(...) ((void)0)
#define RGPU_ERROR(...) ((void)0)
#define REXCVAR_GET(key) (key)
static bool sasrt_gpu_words_probe_kept = true, renut_resolve_a8_alpha = true, sasrt_resolve_alias_previous = true;
static int32_t sasrt_resolve_remake_carry = 0;
namespace rex {
template <class F> bool LatchedFlag(std::atomic<int8_t> &, F f) { return f(); }
template <class F> int32_t LatchedInt(std::atomic<int64_t> &, F f) { return f(); }
}
namespace plume {
enum class RenderFormat { UNKNOWN, R8, FP16, R32_FLOAT, RG32 };
enum class RenderTextureLayout { COLOR_WRITE };
struct RenderTextureFlag { static constexpr u32 RENDER_TARGET = 1; };
struct RenderTexture { void setName(const char *) {} };
struct RenderFramebuffer {};
struct RenderTextureDesc { u32 flags = 0; static RenderTextureDesc Texture2D(u32, u32, u32, RenderFormat) { return {}; } };
struct RenderFramebufferDesc { RenderFramebufferDesc(const RenderTexture **, u32) {} };
struct RenderDevice {
  std::unique_ptr<RenderTexture> createTexture(const RenderTextureDesc &) { return std::make_unique<RenderTexture>(); }
  std::unique_ptr<RenderFramebuffer> createFramebuffer(const RenderFramebufferDesc &) { return std::make_unique<RenderFramebuffer>(); }
};
struct RenderCommandList { void discardTexture(RenderTexture *) {} };
}
namespace banjo::renut_gpu { static int32_t g_ab_off_plain = 0; bool ResolveKeepDestOn() { return true; } }
namespace d3d {
struct TextureFetchConstant { u32 dword[6]; };
struct BaseTexture { u32 Common; TextureFetchConstant Format; };
}
static std::unordered_map<u32, d3d::BaseTexture> g_headers;
template <class T> static T *GuestPtr(u32 va) { return &g_headers[va]; }
struct TextureFetch {
  u32 dword[6];
  static TextureFetch FromHeader(const d3d::TextureFetchConstant &h) { TextureFetch f; std::memcpy(f.dword, h.dword, 24); return f; }
  bool IsTexture() const { return (dword[0] & 3) == 2; }
  u32 BasePage() const { return dword[1] >> 12; }
  u32 Format() const { return dword[1] & 0x3F; }
  u32 Swizzle() const { return dword[3] & 0xFFF; }
};
static void MaskedDesc(const TextureFetch &f, u32 (&desc)[6]) { std::memcpy(desc, f.dword, 24); desc[4] &= ~0xFFu; }
struct RenderScale {
  static inline u32 n[8] = {1, 2, 3, 2, 9, 4, 5, 4}, d[8] = {1, 3, 2, 1, 10, 1, 4, 3};
  u32 code = 0;
  bool operator==(const RenderScale &) const = default;
  uint32_t Size(uint32_t g) const { return std::max(1u, (g * n[code] + d[code] / 2) / d[code]); }
};
enum class TextureDimension { Tex2D, Tex3D };
using namespace renut::gpu;
enum PassCount { kPassDestsWhole };
static uint64_t g_whole;
static void CountPass(PassCount) { ++g_whole; }
static constexpr plume::RenderFormat kDepthResolveFormat = plume::RenderFormat::R32_FLOAT, kDepthResolveWordsFormat = plume::RenderFormat::RG32;
struct Area { u32 a = 0; };
static uint64_t g_made;
struct HostTexture {
  uint64_t id = ++g_made;
  u32 guest_va = 0, desc[6] = {}, width = 0, height = 0, alloc_width = 0, alloc_height = 0, mip_levels = 1, extra_levels = 0;
  RenderScale scale; plume::RenderFormat host_format{};
  TextureDimension dimension = TextureDimension::Tex2D;
  std::unique_ptr<plume::RenderTexture> texture; std::unique_ptr<HostTexture> words; std::unique_ptr<plume::RenderFramebuffer> depth_framebuffer;
  bool render_target = false, gpu_written = false, uploaded = false, stacked = false, mips_pending = false, words_wanted = false, held_current = false;
  HostTexture *handed_from = nullptr;
  u32 words_probe = 0, view_x_source = 0, slot = 0, base_page = 0;
  uint64_t resolves = 0, used_frame = 0, checked_frame = 0, resolve_signature = 0, resolve_interval = 0;
  Area resolved_area;
};
static uint64_t g_frame = 1, g_texture_frame = 1;
static uint64_t TextureFrameLocked() { return g_texture_frame; }
static bool RestMayBegin(uint64_t, uint64_t) { return false; }  // port 2024 (resolve_memory_test.py's)
extern uint64_t g_texture_epoch, g_depth_epoch;
static struct { uint64_t texture_table_epoch = 1; } g_pass_state;  // port 1628
struct Video {
  static plume::RenderCommandList *CommandListLocked() { static plume::RenderCommandList c; return &c; }
  static plume::RenderDevice *Device() { static plume::RenderDevice d; return &d; }
  static void RetireLocked(std::unique_ptr<plume::RenderTexture>) {}
};
static bool g_words_fail;  // (only the words' images are asked about here)
static bool TextureCreated(void *) { return !g_words_fail; }
static void ReportDeviceLost(void *) {}
static void TransitionTextureLocked(HostTexture *, plume::RenderTextureLayout) {}
static void BumpTextureBindings(HostTexture &) {}
static void BumpTexturePage(u32) {}
static void DepthHandOverForgetLocked(HostTexture &t) { t.handed_from = nullptr; t.held_current = false; }
static bool ConvertibleResolveFormat(plume::RenderFormat) { return true; }
static bool SasrtCarryResolveContentLocked(HostTexture *, HostTexture *) { return true; }
static uint64_t HostTextureBytes(const HostTexture &t) { return uint64_t(t.alloc_width) * t.alloc_height * 4; }
static uint64_t g_resolve_carried, g_resolve_carry_failed;
static std::atomic<uint32_t> g_rt_made[16];
static bool AltResolveOn() { return true; }
static bool AltResolveScaleOn() { return true; }
struct AltResolveTexture { u32 va = 0; plume::RenderFormat format{}; uint64_t bytes = 0; std::unique_ptr<HostTexture> t; };
static std::vector<AltResolveTexture> g_rt_alt;
static uint64_t g_rt_alt_bytes, g_rt_alt_parked, g_rt_alt_taken;
static std::unordered_map<u32, std::unique_ptr<HostTexture>> g_textures;
static std::unique_ptr<HostTexture> &TextureSlot(u32 va) { return g_textures[va]; }
static void ForgetTextureMemo(u32) {}
static std::unordered_map<u32, std::array<HostTexture *, 2>> g_resolve_targets_previous;
static bool ResolveTargetExtrasOn() { return false; }
static void NoteResolvedTextureVa(u32) {}
namespace renut::gpu { uint64_t g_memo_mark = 0; uint64_t LatchMemoMark() { return 0; } bool MemoCheckDue(MemoKind) { return false; }
void MemoCompare(MemoKind, bool, uint64_t, uint64_t, uint64_t) {} }
static bool CheckResolveTargetLocked(std::unique_ptr<HostTexture> &, u32, plume::RenderFormat, RenderScale, bool, const TextureFetch &, const u32 (&)[6], uint32_t) { return true; }
'''

MOCKS = r'''
uint64_t g_texture_epoch = 1, g_depth_epoch = 1;
KeptResolveDest g_kept_resolve_dests[1u << kKeptResolveDestBits];
PageMap<HostTexture *> g_depth_words, g_resolve_targets;
u32 g_kept_resolve_dest_pages[1u << kKeptResolveDestBits];
@CHANGED@
void UnlinkResolvePointersLocked(const HostTexture &t);
static std::vector<std::unique_ptr<HostTexture>> g_dead;  // (never given back: a kept pointer to one is a wrong answer, not a crash)
static std::vector<std::unique_ptr<plume::RenderTexture>> g_dead_images;
// (Retire: the source is looked at below for the same line)
static bool Create(HostTexture &t, const TextureFetch &f, bool render_target, plume::RenderFormat format, bool, RenderScale scale, bool) {
  t.render_target = render_target; t.host_format = format; t.scale = scale; t.base_page = f.BasePage();
  t.width = (f.dword[2] & 0x1FFF) + 1; t.height = (f.dword[2] >> 13 & 0x1FFF) + 1;
  t.alloc_width = scale.Size(t.width); t.alloc_height = scale.Size(t.height);
  t.texture = std::make_unique<plume::RenderTexture>();
  return true;
}
static void Retire(HostTexture &t) {
  ResolveDestGoesLocked(t);
  t.texture.reset(); t.words.reset(); t.gpu_written = false; t.width = 9999;
  g_depth_words.erase_value(&t); UnlinkResolvePointersLocked(t);
}
'''

MAIN = r'''
static uint64_t Hash(uint64_t h, uint64_t v) { return (h ^ (v + 0x9E3779B97F4A7C15ull + (h << 6))) * 0x100000001B3ull; }
static uint64_t State() {
  uint64_t h = Hash(g_depth_epoch, g_textures.size());
  for (u32 va = 0xA0001000; va < 0xA0001000 + 14 * 64; va += 64) {
    auto it = g_textures.find(va);
    if (it == g_textures.end() || !it->second) { h = Hash(h, 1); continue; }
    const HostTexture &t = *it->second;
    for (uint64_t v : {t.id, t.used_frame, t.checked_frame, t.resolves, uint64_t(t.gpu_written) | uint64_t(t.uploaded) << 1 | uint64_t(t.words != nullptr) << 2,
                       uint64_t(t.host_format), uint64_t(t.scale.code), uint64_t(t.alloc_width)})
      h = Hash(h, v);
  }
  for (u32 page = 0x100; page < 0x10B; ++page) {
    HostTexture **a = g_resolve_targets.find(page), **b = g_depth_words.find(page);
    h = Hash(Hash(h, a && *a ? (*a)->id : 0), b && *b ? (*b)->id : 0);
  }
  return Hash(h, g_rt_alt.size());
}
static void Run(bool whole, uint32_t seed, int steps, std::vector<uint64_t> &log) {
  banjo::renut_gpu::g_ab_off_plain = whole ? 1124 : 0;
  for (auto &[va, t] : g_textures) if (t) g_dead.push_back(std::move(t));
  for (AltResolveTexture &e : g_rt_alt) g_dead.push_back(std::move(e.t));
  g_textures.clear(); g_rt_alt.clear(); g_rt_alt_bytes = 0; g_resolve_targets_previous.clear(); g_headers.clear();
  g_depth_words = {}; g_resolve_targets = {};
  g_made = 0; g_frame = g_texture_frame = 1; g_depth_epoch = 1; ++g_texture_table_epoch;
  RenderScale::n[4] = 9; RenderScale::d[4] = 10; RenderScale::n[6] = 5; RenderScale::d[6] = 4;
  std::mt19937 r(seed);
  struct Ask { u32 va; int format; u32 scale; bool depth, given; u32 cover; };
  auto header = [&](u32 va, bool turn) {
    d3d::BaseTexture &h = g_headers[va];
    const u32 k = (va >> 6) & 15;
    if (!h.Format.dword[0] || turn) {
      h.Format.dword[0] = 2 | (r() % 2) << 22;
      h.Format.dword[1] = (0x100 + k % 11) << 12 | (r() % 2 ? 6 : 26);
      h.Format.dword[2] = ((64u << r() % 3) - 1) | ((64u << r() % 3) - 1) << 13;
      h.Format.dword[3] = 0x688; h.Format.dword[4] = r() % 4; h.Format.dword[5] = r() % 2 << 9;
    }
  };
  std::vector<Ask> frame;
  const int asks = 1 + int(r() % 6);
  auto ask = [&] {
    if (!frame.empty() && r() % 3 == 0) {  // an address asked for as depth and as colour of the same format, or its page's other one
      Ask a = frame[r() % frame.size()];
      a.format = 3;
      if (r() % 2) a.depth = !a.depth;
      else if (const u32 k = (a.va >> 6) & 15; k < 3) a.va += 11 * 64;
      return a;
    }
    const u32 va = 0xA0001000 + (r() % 14) * 64;
    return Ask{va, 1 + int(r() % 3), r() % 3 == 0 ? r() % 8 : (r() % 2 ? 4u : 6u), r() % 4 == 0, r() % 4 != 0, r() % 3 ? 0u : 16u};
  };
  for (int i = 0; i < asks; ++i) frame.push_back(ask());
  for (int step = 0; step < steps; ++step) {
    ++g_frame; ++g_texture_frame; g_words_fail = r() % 5 == 0;
    if (r() % 24 == 0) frame[r() % frame.size()] = ask();
    if (r() % 24 == 0) frame[r() % frame.size()].scale = r() % 8;
    if (r() % 24 == 0) frame[r() % frame.size()].format = 1 + int(r() % 2);
    if (r() % 24 == 0) header(frame[r() % frame.size()].va, true);
    if (r() % 24 == 0) {  // CodeForHeightLocked
      const u32 code = r() % 2 ? 4 : 6;
      RenderScale::n[code] = 3 + r() % 5; RenderScale::d[code] = 4;
      ++g_texture_table_epoch;
    }
    if (r() % 24 == 0) {  // ReleaseHostTextureLocked
      auto it = g_textures.find(frame[r() % frame.size()].va);
      if (it != g_textures.end() && it->second) { Retire(*it->second); g_dead.push_back(std::move(it->second)); g_textures.erase(it); }
    }
    if (r() % 12 == 0) {  // the game wrote the memory
      auto it = g_textures.find(frame[r() % frame.size()].va);
      if (it != g_textures.end() && it->second) it->second->gpu_written = it->second->uploaded = false;
    }
    for (const Ask &a : frame) {
      header(a.va, false);
      const d3d::TextureFetchConstant given = g_headers[a.va].Format, *h = a.given ? &given : nullptr;
      HostTexture *const t = a.depth ? GetDepthResolveTextureLocked(a.va, RenderScale{a.scale}, h)
                                     : ResolveTarget(a.va, plume::RenderFormat(a.format), RenderScale{a.scale}, h, a.cover, false, nullptr);
      log.push_back(t ? t->id : 0);
      log.push_back(State());
    }
  }
}
int main() {
  uint64_t steps = 0, whole_looked = 0, kept_looked = 0, asked = 0;
  for (uint32_t seed = 1; seed <= 400; ++seed) {
    std::vector<uint64_t> a, b;
    uint64_t w0 = g_whole;
    Run(true, seed, 200, a);
    whole_looked += g_whole - w0; w0 = g_whole;
    Run(false, seed, 200, b);
    kept_looked += g_whole - w0;
    asked += a.size() / 2;
    if (a != b) {
      size_t i = 0;
      while (i < a.size() && i < b.size() && a[i] == b[i]) ++i;
      std::printf("seed %u: different at %zu of %zu (%s)\n", seed, i / 2, a.size() / 2, i % 2 ? "what is noted" : "the texture");
      return 1;
    }
  }
  if (whole_looked != asked || kept_looked * 5 > asked * 3) { std::printf("looked up whole: %llu, kept way %llu of %llu\n", (unsigned long long)whole_looked, (unsigned long long)kept_looked, (unsigned long long)asked); return 1; }
  std::printf("kept_resolve_dest_test: %llu resolves the same by both ways; %llu looked up whole (%llu before)\n",
              (unsigned long long)asked, (unsigned long long)kept_looked, (unsigned long long)whole_looked);
}
'''


def code(cpp, header):
    make = function(cpp, '[[gnu::noinline, gnu::cold]] bool MakeResolveTargetLocked(')
    # What leaves its address stays readable here (a kept pointer to it is then a wrong answer, not a crash).
    make = make.replace('slot.reset();', 'g_dead.push_back(std::move(slot));').replace('carry_from.reset();', 'g_dead.push_back(std::move(carry_from));')
    parts = [between(header, 'struct alignas(64) KeptResolveDest {', 'HostTexture *GetDepthResolveTextureLocked('),
             MOCKS.replace('@CHANGED@', between(cpp, '[[gnu::noinline]] void ResolvePageChangedLocked(', '// The last resolve destination into each')),
             function(cpp, 'void UnlinkResolvePointersLocked('),
             function(cpp, 'void EvictAltResolveAtLocked(').replace('g_rt_alt.erase(', 'if (g_rt_alt[i].t) g_dead.push_back(std::move(g_rt_alt[i].t));\n  g_rt_alt.erase('),
             function(cpp, 'void ParkAltResolveLocked(').replace('slot.reset();', 'g_dead.push_back(std::move(slot));'),
             function(cpp, 'bool TakeAltResolveLocked('), make,
             function(cpp, 'HostTexture *ResolveTarget('), function(cpp, 'HostTexture *GetDepthResolveTextureLocked(')]
    return PRELUDE + '\n'.join(parts) + MAIN


def run(cpp, header):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 't.cpp')
        open(path, 'w', encoding='utf-8').write(code(cpp, header))
        exe = os.path.join(d, 't.exe')
        r = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', '-I', os.path.join(ROOT, 'app', 'src'), path, '-o', exe], capture_output=True, text=True)
        if r.returncode:
            return 2, r.stderr
        return run_bounded([exe])


def places(cpp, surfaces):
    """The places that end the kept answers."""
    ends = re.compile(r'Resolve(?:DestGoes|PageChanged)Locked\(')
    wrong = [n for n in ('[[gnu::cold]] void Retire(', 'void UnlinkResolvePointersLocked(', 'void ParkLocked(', 'HostTexture *ResolveTarget(')
             if not ends.search(function(cpp, n))]
    # A page's entry is written, and a texture's description, only in functions that do.
    for m in re.finditer(r'\n(?!//)[^\n]*(?:g_resolve_targets\[|memcpy\(slot->desc)', cpp):
        body = cpp[cpp.rindex('\n}\n', 0, m.start()):cpp.index('\n}\n', m.end())]
        if not ends.search(body) and 'Create(*slot' not in body:
            wrong.append('a write outside: ' + m.group(0).strip())
    for m in re.finditer(r'RenderScale::SetRatio\([^\n]*\n([^\n]*)', surfaces):
        if '++g_texture_table_epoch;' not in m.group(1):
            wrong.append('a ratio: ' + m.group(0).split('\n')[0].strip())
    return wrong


MUTANTS = [  # (file, what, instead)
    (0, '                          (e.epoch ^ g_texture_table_epoch) |', '                         '),
    (0, '(e.header[1] ^ words[1]) | ', ''),
    (0, '(e.header[2] ^ words[2]) |\n', '\n'),
    (0, 'uint64_t(e.va ^ va) << 32 | (e.kind ^ kind)', 'uint64_t(e.va ^ va) << 32'),
    (0, '| u32(depth) | 0x80u', '| 0x80u'),
    (0, '  dest.gpu_written = true;\n', ''),
    (0, '  dest.uploaded = true;\n', ''),
    (0, '  dest.used_frame = now;\n', ''),
    (1, "    ++g_texture_epoch;  // banjo-nx (2026-10-19, render-thread proposal 3): ResolvedAlias's answer changes\n    ResolvePageChangedLocked(fetch.BasePage());", "    ++g_texture_epoch;\n"),
    (1, '      ++g_depth_epoch;\n      ++kept->resolves;\n', '      ++kept->resolves;\n'),
    (1, '      ++g_depth_epoch;\n      ++kept->resolves;\n', '      ++g_depth_epoch;\n'),
    (1, '  if (as_asked) [[likely]] {  //', '  if (true) {  //'),
    (1, 'kept && kept->words)', 'kept)'),
    (1, '    ResolvePageChangedLocked(t.base_page);', '    (void)t;'),
    (1, '  if (t.render_target)\n    ResolvePage', '  if (t.words)\n    ResolvePage'),
    (1, 'if (g_kept_resolve_dest_pages[i] == page)', 'if (i & 1)'),
    (1, '    g_kept_resolve_dest_pages[&kept - g_kept_resolve_dests] = fetch.BasePage();\n', ''),
]

SOURCES = [read('textures.h'), read('textures.cpp')]
bad = places(SOURCES[1], read('surfaces.cpp'))
if bad:
    sys.exit('kept_resolve_dest_test: the kept answers do not end at: ' + '; '.join(bad))
if '--mutants' in sys.argv:
    unseen = []
    for i, (f, a, b) in enumerate(MUTANTS):
        if a not in SOURCES[f]:
            sys.exit('mutant %d: not there' % i)
        s = list(SOURCES)
        s[f] = s[f].replace(a, b, 1)
        status, out = run(s[1], s[0])
        print('mutant %d: %s' % (i, 'does not compile: ' + out[:300] if status == 2 else 'seen' if status else 'NOT SEEN'), flush=True)
        if status in (0, 2):
            unseen.append(i)
    if unseen:
        sys.exit('kept_resolve_dest_test: mutants not seen: %s' % unseen)
    print('kept_resolve_dest_test: %d mutants seen' % len(MUTANTS))
else:
    status, out = run(SOURCES[1], SOURCES[0])
    print(out[:4000].strip())
    sys.exit(1 if status else 0)
