#!/usr/bin/env python3
"""Port 2024 (juiced2-nx, EN07Z, 2026-12-28; renut_rewritten_resolves, renut_moved_resolves): the memory of a resolve destination
once the CPU has written over it or the game has moved it. render/textures.cpp's LookAfterRestingResolvesLocked and
FollowMovedResolveLocked are taken as they stand and run over a model of a game's textures: headers that share regions of memory,
resolves, whole and partial CPU writes, moves (the bytes copied, the header's address changed) and headers dropped without a word.
What each bind shows is held against what the 360's memory has.

    python tools/tests/resolve_memory_test.py
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
RENDER = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'render')
text = open(os.path.join(RENDER, 'textures.cpp'), encoding='utf-8').read()
draw = open(os.path.join(RENDER, 'draw.cpp'), encoding='utf-8').read()


def function(source, head):
    at = source.index(head)
    return source[at:source.index('\n}\n', at) + 3]


parts = [text[text.index('enum : uint8_t { kRestRewritten'):text.index('uint8_t RestingResolvesOn() {')],
         function(text, 'bool RestKindTaken(const HostTexture &t) {'),
         text[text.index('std::unordered_map<u32, uint32_t> g_rest_drops;'):text.index('// Once a frame: kRestVisits')],
         function(text, '[[gnu::noinline]] void LookAfterRestingResolvesLocked() {'),
         function(text, '[[gnu::noinline]] void BeginResolveRestLocked('),
         function(text, '[[gnu::noinline]] bool FollowMovedResolveLocked(')]
rewritten = function(draw, 'bool GuestRangeRewritten(const u8 *data, size_t bytes, uint64_t proven) {')

failed = 0


def check(what, ok):
    global failed
    print('  %s  %s' % ('ok  ' if ok else 'FAIL', what))
    failed += not ok


# where they are used
bind = function(text, 'TextureBinding BindTextureLocked(')
check('a bind through another header asks for a move first', re.search(
    r'ResolvedAlias\(texture_va, fetch, desc\);\s+resolved && !FollowMovedResolveLocked\(texture_va, fetch, desc\)\)', bind) is not None)
check("a texture of the header's own slot moves before it is dropped", re.search(
    r'!\(slot_key == texture_va && FollowMovedResolveLocked\(texture_va, fetch, desc\)\)\)[^\n]*\n\s+DropForOtherDataLocked\(', bind) is not None)
check('once a frame', function(text, 'void AdvanceTextureFrameLocked() {').count('LookAfterRestingResolvesLocked();') == 1)
note = function(open(os.path.join(RENDER, 'textures.h'), encoding='utf-8').read(), 'inline void NoteResolveDestLocked(HostTexture &dest) {')
target = function(text, 'HostTexture *ResolveTarget(')
check('each resolve is noted, the kept destinations\' too', target.count('NoteResolveDestLocked(*slot);') == 1 and
      target.count('NoteResolveDestLocked(*was);') == 1)
check('a read-back of 16 KB or more is not the CPU\'s write',
      'if (place_.guest_bytes >= kRestLeastBytes)' in function(draw, 'class ReadbackWrite {'))

CODE = r"""
#include "renut_engine/gpu/render/page_map.h"
#include "renut_engine/gpu/render/resolve_memory_rule.h"
#include <cstdio>
#include <cstring>
#include <map>
#include <memory>
#include <random>
#include <unordered_map>
#include <unordered_set>
#include <vector>
using u8 = uint8_t; using u32 = uint32_t;
using namespace renut::gpu;
#define RGPU_INFO(...) ((void)0)
enum class TextureDimension { Tex1D, Tex2D };
struct TextureFetch { u32 dword[6]; u32 BasePage() const { return dword[1] >> 12; } };
constexpr u32 kPages = 4, kFirst = 0x100, kRegions = 14, kHeaders = 9, kRam = kFirst + kRegions * kPages;
struct HostTexture {
  u32 guest_va = 0, base_page = 0, desc[6] = {}, width = 64, height = 64, guest_format = 6;
  bool texture = true, gpu_written = false, render_target = false, stacked = false, words = false, sample_known = false;
  bool uploaded = false;
  uint64_t used_frame = 0;
  TextureDimension dimension = TextureDimension::Tex2D;
  uint32_t sample_pages[2] = {}, sample_sizes[2] = {};
  uint64_t checked_frame = 0, resolve_signature = 0;
  ResolveRest rest;
  uint64_t image[kPages] = {};
};
uint64_t g_frame, g_texture_epoch, g_interval;
uint64_t TextureFrameLocked() { return g_frame; }
uint8_t g_on = 3;
uint8_t RestingResolvesOn() { return g_on; }
std::unordered_map<u32, std::unique_ptr<HostTexture>> g_textures;
PageMap<HostTexture *> g_resolve_targets;
uint64_t ram[kRam], truth[kRam];
bool card[kRam];
uint32_t g_page_serial[kRam];
std::unordered_set<u32> g_copied_back;
std::map<u32, TextureFetch> headers;
// (a page's address in the window: 4 KB a page; its content is one number here)
u8 *StoreCards() { return reinterpret_cast<u8 *>(uintptr_t(1) << 40); }
template <class T> T *GuestPhysicalPtr(u32 pa) { return reinterpret_cast<T *>((uintptr_t(1) << 40) + pa); }
u32 PhysicalOf(const u8 *data, u8 *base) { return u32(data - base); }
bool PagesClean(const u8 *data, size_t bytes, uint64_t proven) {
  bool clean = true;
  for (u32 p = PhysicalOf(data, StoreCards()) >> 12; p <= (PhysicalOf(data, StoreCards()) + bytes - 1) >> 12; ++p) {
    if (card[p])
      card[p] = false, g_page_serial[p] = u32(g_interval);
    clean &= g_page_serial[p] < u32(proven);
  }
  return clean;
}
bool GuestRangeCardsClean(const u8 *data, size_t bytes, uint64_t proven) { return PagesClean(data, bytes, proven); }
uint64_t CardsInterval() { return g_interval; }
void TextureGuestExtent(const TextureFetch &f, uint32_t pages[2], uint32_t sizes[2]) {
  pages[0] = f.BasePage(), sizes[0] = kPages << 12, pages[1] = sizes[1] = 0;
}
void KnowGuestExtent(const TextureFetch &f, HostTexture &t) {
  if (!t.sample_known)
    TextureGuestExtent(f, t.sample_pages, t.sample_sizes), t.sample_known = true;
}
uint64_t SampleHashOf(const uint32_t (&pages)[2], const uint32_t (&)[2]) {
  uint64_t h = 7;
  for (u32 i = 0; i < kPages; ++i)
    h = h * 0x9E3779B97F4A7C15ull ^ ram[pages[0] + i];
  return h;
}
uint64_t SampleHash(const TextureFetch &f, HostTexture &t) { KnowGuestExtent(f, t); return SampleHashOf(t.sample_pages, t.sample_sizes); }
bool ResolvesCopiedBackAt(u32 page) { return g_copied_back.contains(page); }
bool TextureHeaderNow(u32 va, TextureFetch &f) { return headers.contains(va) ? (f = headers[va], true) : false; }
void MaskedDesc(const TextureFetch &f, u32 (&out)[6]) { std::memcpy(out, f.dword, sizeof(out)); }
void UnlinkResolvePointersLocked(const HostTexture &t) { g_resolve_targets.erase_value(const_cast<HostTexture *>(&t)); }
void BumpTextureBindings(const HostTexture &) {}
void BumpTexturePage(u32) {}
void ResolvePageChangedLocked(u32) {}
void ReleaseHostTextureLocked(u32 va, bool) {
  if (auto it = g_textures.find(va); it != g_textures.end())
    UnlinkResolvePointersLocked(*it->second), g_textures.erase(it);
}
HostTexture *FindHostTextureLocked(u32 va) { auto it = g_textures.find(va); return it != g_textures.end() ? it->second.get() : nullptr; }
@REWRITTEN@
@PARTS@
@NOTE@
// ---- the game and the rest of the renderer
uint64_t g_token = 1;
u32 VaOf(u32 h) { return 0x1000 + 32 * h; }
TextureFetch FetchAt(u32 region) { return {{0x04000002u, (kFirst + region * kPages) << 12 | 6u, 0x0007E03Fu, 0, 0, 0x200u}}; }
u32 region_of[kHeaders];  // kRegions: none
void Resolve(u32 h) {
  const u32 va = VaOf(h);
  auto &slot = g_textures[va];
  if (!slot || !slot->render_target || std::memcmp(slot->desc, headers[va].dword, 24) != 0) {
    if (slot)
      UnlinkResolvePointersLocked(*slot);
    slot = std::make_unique<HostTexture>();
    slot->guest_va = va, slot->base_page = headers[va].BasePage(), slot->render_target = true;
    std::memcpy(slot->desc, headers[va].dword, 24);
  }
  NoteResolveDestLocked(*slot);
  g_resolve_targets[slot->base_page] = slot.get();
  for (u32 i = 0; i < kPages; ++i)
    truth[slot->base_page + i] = slot->image[i] = ++g_token;
}
void Write(u32 page) { ram[page] = truth[page] = ++g_token, card[page] = true; }
void Move(u32 h, u32 to) {  // the game copies what the memory has
  const u32 from = kFirst + region_of[h] * kPages, at = kFirst + to * kPages;
  for (u32 i = 0; i < kPages; ++i)
    ram[at + i] = ram[from + i], truth[at + i] = truth[from + i], card[at + i] = true;
  region_of[h] = to;
  headers[VaOf(h)] = FetchAt(to);
}
// BindTextureLocked's order: another header's resolve at this address, the header's own texture, the memory.
bool BindRight(u32 h) {
  const u32 va = VaOf(h);
  const TextureFetch fetch = headers[va];
  u32 desc[6];
  MaskedDesc(fetch, desc);
  uint64_t shown[kPages];
  HostTexture *const *latest = g_resolve_targets.find(fetch.BasePage());
  HostTexture *other = latest && (*latest)->guest_va != va && std::memcmp((*latest)->desc, desc, 24) == 0 ? *latest : nullptr;
  if (other && !FollowMovedResolveLocked(va, fetch, desc)) {
    std::memcpy(shown, other->image, sizeof(shown));
  } else {
    HostTexture *own = FindHostTextureLocked(va);
    if (own && std::memcmp(own->desc, desc, 24) != 0 && !FollowMovedResolveLocked(va, fetch, desc)) {
      ReleaseHostTextureLocked(va, true);
      own = nullptr;
    }
    std::memcpy(shown, own && own->gpu_written ? own->image : ram + fetch.BasePage(), sizeof(shown));
  }
  return std::memcmp(shown, truth + fetch.BasePage(), sizeof(shown)) == 0;
}
void Frame() { ++g_frame, g_interval += 3; LookAfterRestingResolvesLocked(); }
struct Result { long binds = 0, wrong = 0; };
// 'rest': frames between two of the game's steps; 'partial': single pages written too.
Result Run(uint8_t on, uint32_t seed, int rest, bool partial, std::vector<bool> *rights = nullptr) {
  g_on = on;
  g_textures.clear(), g_resolve_targets = {}, headers.clear(), g_copied_back.clear(), g_rest_drops.clear();
  g_frame = 100, g_interval = 1000, g_token = 1;
  std::memset(card, 0, sizeof(card)), std::memset(g_page_serial, 0, sizeof(g_page_serial));
  std::mt19937 rng(seed);
  for (u32 p = 0; p < kRam; ++p)
    ram[p] = truth[p] = ++g_token;
  for (u32 h = 0; h < kHeaders; ++h)
    region_of[h] = h, headers[VaOf(h)] = FetchAt(h);
  Result r;
  const auto free_region = [&] {
    for (;;) {
      const u32 at = rng() % kRegions;
      bool used = false;
      for (u32 h = 0; h < kHeaders; ++h)
        used |= region_of[h] == at;
      if (!used)
        return at;
    }
  };
  for (int step = 0; step < 60; ++step) {
    const u32 h = rng() % kHeaders;
    const u32 page = kFirst + region_of[h] * kPages;
    switch (rng() % (partial ? 7 : 6)) {
    case 0: case 1: Resolve(h); break;
    case 2: for (u32 i = 0; i < kPages; ++i) Write(page + i); break;
    case 3: Move(h, free_region()); break;
    case 4: {  // moved, and another texture's bytes put where it was (another header, moved there or filled)
      const u32 was = region_of[h], other = (h + 1 + rng() % (kHeaders - 1)) % kHeaders;
      Move(h, free_region());
      Move(other, was);
      if (rng() % 2)
        for (u32 i = 0; i < kPages; ++i) Write(kFirst + was * kPages + i);
      break;
    }
    case 5: {  // a header given up without a word, a new texture's bytes in its memory through another header
      const u32 other = (h + 1 + rng() % (kHeaders - 1)) % kHeaders, was = region_of[h];
      region_of[h] = free_region();
      headers[VaOf(h)] = FetchAt(region_of[h]);
      ReleaseHostTextureLocked(VaOf(h), true);  // (made again by the game for something new: D3D says so)
      for (u32 i = 0; i < kPages; ++i) Write(kFirst + region_of[h] * kPages + i);
      region_of[other] = was, headers[VaOf(other)] = FetchAt(was);
      for (u32 i = 0; i < kPages; ++i) Write(kFirst + was * kPages + i);
      break;
    }
    default: Write(page + rng() % kPages);
    }
    for (int f = 0; f < rest; ++f)
      Frame();
    for (u32 b = 0; b < kHeaders; ++b) {
      const bool right = BindRight(b);
      ++r.binds, r.wrong += !right;
      if (rights)
        rights->push_back(right);
    }
  }
  return r;
}
int main() {
  int bad = 0;
  // the rule's own pieces
  bad += NextRestStep(10, 10, 10) != RestStep::Live || NextRestStep(10 + kRestFrames, 10, UINT64_MAX) != RestStep::Note ||
         NextRestStep(10 + kRestFrames, 10, 10) != RestStep::Ask || NextRestStep(9, 10, 10) != RestStep::Live;
  bad += !RestMayBegin(100, 0) || !RestMayBegin(100, 100) || RestMayBegin(100, 99) || RestMayBegin(100, 100 - kRestFrames) ||
         !RestMayBegin(100, 99 - kRestFrames);
  const uint32_t serials[5] = {9, 5, 6, 5, 1};
  bad += !EveryPageSince(serials, 0, 3, 5) || EveryPageSince(serials, 0, 4, 5) || EveryPageSince(serials, 0, 3, 6) ||
         !EveryPageSince(serials, 1, 1, 5);
  const uint32_t a[6] = {2, 0x00100006, 77, 5, 0, 0x00200200};
  for (int w = 0; w < 6; ++w)
    for (int b = 0; b < 32; ++b) {
      uint32_t c[6];
      std::memcpy(c, a, sizeof(c));
      c[1] ^= 0x4000;
      bad += !SameButAddress(a, c);
      c[w] ^= 1u << b;
      bad += SameButAddress(a, c) != ((w == 1 && b >= 12 && b != 14) || (w == 5 && b >= 12));
    }
  bad += SameButAddress(a, a) || RestSizeTaken(16383) || !RestSizeTaken(16384) || !RestSizeTaken(4u << 20) || RestSizeTaken((4u << 20) + 1);
  std::printf("  the rule: %s\n", bad ? "FAILED" : "ok");
  // steps far apart: every bind shows what the 360's memory has
  Result on, off, one[2];
  for (uint32_t seed = 1; seed <= 300; ++seed) {
    const Result r = Run(3, seed, 40, false), s = Run(0, seed, 40, false), t = Run(1, seed, 40, false), u = Run(2, seed, 40, false);
    on.binds += r.binds, on.wrong += r.wrong, off.wrong += s.wrong, one[0].wrong += t.wrong, one[1].wrong += u.wrong;
  }
  std::printf("  steps 40 frames apart: %ld binds, %ld wrong; both keys off %ld, rewritten alone %ld, moved alone %ld\n", on.binds, on.wrong,
              off.wrong, one[0].wrong, one[1].wrong);
  bad += on.wrong != 0 || off.wrong < 1000;
  // close together, with single pages written: fewer wrong than before. (One in thousands was right before: a texture that has moved
  // and is written over at once shows the resolve until its turn to be looked at, a few frames; it lost the resolve at the move before.)
  long worse = 0, before = 0, after = 0, binds = 0;
  for (uint32_t seed = 1; seed <= 300; ++seed)
    for (int rest : {1, 3, 7}) {
      std::vector<bool> x, y;
      const Result r = Run(3, seed, rest, true, &x), s = Run(0, seed, rest, true, &y);
      after += r.wrong, before += s.wrong, binds += r.binds;
      for (size_t i = 0; i < x.size(); ++i)
        worse += !x[i] && y[i];
    }
  std::printf("  close together, single pages too: %ld binds, %ld wrong, %ld before, %ld of them right before\n", binds, after, before, worse);
  bad += after * 2 >= before || worse * 5000 > binds;
  // Renut's own copies into the memory let nothing go
  g_on = 3, g_textures.clear(), g_resolve_targets = {}, g_copied_back.clear();
  region_of[0] = 0, headers[VaOf(0)] = FetchAt(0);
  Resolve(0);
  for (int f = 0; f < 20; ++f) Frame();
  g_copied_back.insert(kFirst);
  for (u32 i = 0; i < kPages; ++i) ram[kFirst + i] = truth[kFirst + i], card[kFirst + i] = true;
  for (int f = 0; f < 40; ++f) Frame();
  bad += !FindHostTextureLocked(VaOf(0));
  // a header whose memory is written over again and again: let go kRestMostDrops times, then left alone
  g_copied_back.clear(), g_rest_drops.clear();
  uint32_t gone = 0;
  for (int n = 0; n < 60; ++n) {
    Resolve(0);
    for (int f = 0; f < 20; ++f) Frame();
    for (u32 i = 0; i < kPages; ++i) Write(kFirst + i);
    for (int f = 0; f < 20; ++f) Frame();
    gone += !FindHostTextureLocked(VaOf(0));
  }
  bad += gone != kRestMostDrops;
  std::printf("  let go %u times of 60, then left alone\n", gone);
  std::printf("%s\n", bad ? "FAILED" : "ALL OK");
  return bad != 0;
}
"""
code = CODE.replace('@REWRITTEN@', rewritten).replace('@PARTS@', '\n'.join(parts)).replace('@NOTE@', note)
with tempfile.TemporaryDirectory() as d:
    cpp, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
    open(cpp, 'w', encoding='utf-8').write(code)
    done = subprocess.run(['clang++', '-std=c++20', '-O2', '-static', '-Wno-unused', '-I', os.path.join(ROOT, 'app', 'src'), cpp, '-o', exe],
                          capture_output=True, text=True)
    if done.returncode:
        print(done.stderr[:4000])
        sys.exit(1)
    done = subprocess.run([exe], capture_output=True, text=True)
    print(done.stdout, end='')
    failed += done.returncode != 0
print('resolve_memory_test:', 'FAILED' if failed else 'ok')
sys.exit(1 if failed else 0)
