#!/usr/bin/env python3
"""Ports 1417 and 1634 (host code rounds, 2026-12-27): the held resolves and clears (ports 796, 797, 1061) as the program does them.

The whole text from ResolveArgs to the end of QueueResolve (backend/queued.cpp), QueueClear in it, is compiled with the real ring of records
(backend/draw_stream.h) and stand-ins for the render thread's queue and the renderer, and driven with random resolves: strips side
by side, down, with gaps and over one another, one to three textures, with and without a clear of their own, a rect, stack
headers and a second device, single- and multisampled targets, more of them than there is room for, clears and other pushes
between. In a third of the rounds there is no render thread (ports 1800, 1813): what can be made at once is, unless another thread is at
work; or (port 1824) all of it waits in a list of the thread's own, which runs when it is so long, or for the next other push. The render thread is behind by nothing, a little, or far more than the ring holds (records on the heap then), and at the last it
stops with records unread while pushes run in place. What the renderer is asked for, in which order, is compared with a list kept
in plain words here; every heap block must be freed, nothing may be left held or armed at the end, and the lock is never taken twice.

    python tools/tests/held_resolves_test.py [queued.cpp]        (needs a host C++ compiler; skipped without)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, '..', '..', 'app', 'src', 'renut_engine', 'gpu', 'backend', 'queued.cpp')

TEST = r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <functional>
#include <iterator>
#include <malloc.h>
#include <new>
#include <random>
#include <set>
#include <string>
#include <vector>
#include "renut_engine/gpu/backend/draw_stream.h"
using renut::gpu::LoadWord; using renut::gpu::StreamRows;
using u8 = uint8_t; using u16 = uint16_t; using u32 = uint32_t; using i32 = int32_t;
#ifndef RENUT_FEW_TURNS
#define RENUT_FEW_TURNS
#endif
#define RGPU_INFO(...) ((void)0)
#define REXCVAR_GET(name) (g_key_##name)
bool g_key_renut_resolve_clears_held = true, g_key_renut_resolve_clear_joins = false, g_key_renut_resolve_joins = true,
     g_key_renut_resolve_strips_whole = true;
namespace rex {
template <typename F> bool LatchedFlag(std::atomic<int8_t> &, F ask) { return ask(); }  // (asked anew: the test changes the keys)
}
namespace banjo::renut_gpu { int g_ab_off_plain = 0; int g_msaa = 4; int MsaaLevel() { return g_msaa; } }
namespace d3d {
struct Resource { u32 w[6]; };
struct SurfaceDesc { u32 SurfaceInfo; u32 w[5]; };
struct TextureFetchConstant { u32 dword[6]; };
struct BaseTexture { TextureFetchConstant Format; };
}
struct ClearRect { i32 x1, y1, x2, y2; };
constexpr u32 kResolveTargetWords = 8;
struct StackHeaderSet { u32 count = 0; u32 va[5] = {}; d3d::SurfaceDesc desc[5] = {}; };
bool SameStackHeaders(const StackHeaderSet &a, const StackHeaderSet &b) {
  if (a.count != b.count) return false;
  return !a.count || (!std::memcmp(a.va, b.va, sizeof(a.va)) && !std::memcmp(a.desc, b.desc, sizeof(a.desc)));
}
struct ReadbackClaim { u32 id = 0; };
int g_fail = 0;
void Check(bool ok, const char *what) { if (!ok && g_fail++ < 10) std::printf("FAIL %s\n", what); }

// a block of the heap's in a record's place
int g_blocks = 0, g_blocks_made = 0;
void *AlignedNew(std::size_t n) {
#ifdef _WIN32
  return _aligned_malloc(n, 64);
#else
  return std::aligned_alloc(64, (n + 63) & ~std::size_t(63));
#endif
}
void AlignedFree(void *p) {
#ifdef _WIN32
  _aligned_free(p);
#else
  std::free(p);
#endif
}

// the guest: one block of words a device, textures and surfaces
u8 g_memory[1 << 16];
template <typename T> T *GuestPtr(u32 va) { return va ? reinterpret_cast<T *>(g_memory + va) : nullptr; }
constexpr u32 kDeviceA = 0x1000, kDeviceB = 0x2000, kTextures = 0x3000, kSurfaces = 0x4000;
void ReadResolveTargets(const u8 *device, u32 (&out)[kResolveTargetWords]) { std::memcpy(out, device, sizeof(out)); }
void CaptureStackHeaders(const u8 *device, StackHeaderSet &out) {
  std::memcpy(&out.count, device + 64, 4);
  if (out.count) { std::memcpy(out.va, device + 68, sizeof(out.va)); std::memcpy(out.desc, device + 100, sizeof(out.desc)); }
}
int g_target_heads = 0;
void CaptureTargetHeaders(const u8 *device, const u32 *targets, StackHeaderSet &out) {  // (port 1887: the words must be read before it is asked)
  Check(!std::memcmp(targets, device, 20), "the bound surfaces' words are there");
  ++g_target_heads;
  CaptureStackHeaders(device, out);
}

// what the renderer is asked for
std::vector<std::string> g_seen;
std::string g_headers, g_strips; u32 g_claim = 0;
std::string RectText(const ClearRect *r) {
  char t[64] = "none";
  if (r) std::snprintf(t, sizeof(t), "%d,%d-%d,%d", r->x1, r->y1, r->x2, r->y2);
  return t;
}
std::string HeadersText(const StackHeaderSet *h) {
  std::string t;
  if (h && h->count) {
    t = std::to_string(h->count);
    for (u32 i = 0; i < 5; ++i) t += "/" + std::to_string(h->va[i]) + ":" + std::to_string(h->desc[i].SurfaceInfo);
  }
  return t;
}
std::string OpText(const u32 *targets, u32 flags, const ClearRect *rect, u32 dest, const d3d::TextureFetchConstant *format, i32 x, i32 y,
                   u32 level, u32 slice, const float *color, float depth, u32 stencil, const std::string &headers, u32 claim,
                   const std::string &strips) {
  char t[400];
  std::snprintf(t, sizeof(t), "t%u,%u f%x r%s d%x fmt%d at%d,%d l%u s%u c%s%g z%g s%u h[%s] claim%u strips[%s]", targets[0], targets[4], flags,
                RectText(rect).c_str(), dest, format ? int(format->dword[0]) : -1, x, y, level, slice, color ? "" : "-",
                color ? color[0] + 10 * color[1] + 100 * color[2] + 1000 * color[3] : 0.0f, depth, stencil, headers.c_str(), claim,
                strips.c_str());
  return t;
}
void SetReplayStackHeaders(const StackHeaderSet *h) { g_headers = HeadersText(h); }
void SetClearStripsLocked(const ClearRect *r, u32 count) {
  g_strips.clear();
  for (u32 i = 0; i < count; ++i) g_strips += RectText(r + i) + " ";
}
void ResolveTargetsLocked(const u32 *targets, u32 flags, const ClearRect *rect, u32 dest, const d3d::TextureFetchConstant *format,
                          i32 x, i32 y, u32 level, u32 slice, const float *color, float depth, u32 stencil) {
  g_seen.push_back(OpText(targets, flags, rect, dest, format, x, y, level, slice, color, depth, stencil, g_headers, g_claim, g_strips));
}
// Port 1721's question before a claim, always left open here: every resolve asks for one, and whose it is stays in what is
// compared (the rule itself: resolve_readback_rule_test.py). Port 1720's code pieces are the Switch's alone.
constexpr bool ResolveReadbackNever(u32, u32, u32, u32, u32, bool, i32, i32, i32, i32, i32, i32) { return false; }
#define RENUT_CODE_PIECE(name, site, function, lines) static_assert(true)
u32 g_claims = 0;
namespace detail {
void SetResolveReadbackClaimLocked(const ReadbackClaim *c) { g_claim = c ? c->id : 0; }
ReadbackClaim ClaimResolveReadback(u32, const d3d::TextureFetchConstant &, const ClearRect *, i32, i32, u32, u32) { return {++g_claims}; }
}

// the render thread's queue: an item runs when 'g_behind' newer ones wait, after the hook every push runs first
struct Deferred { void (*fn)(void *); void *arg; std::function<void()> work; };
std::deque<Deferred> g_ring;
size_t g_behind = 0;
bool g_in_place = false;
std::atomic<bool> g_ring_rows{false};  // port 1817
int g_ring_starts = 0;
void RowDone();
void RunOne() {
  Deferred d = std::move(g_ring.front());
  g_ring.pop_front();
  d.fn ? d.fn(d.arg) : d.work();
  if (g_ring_rows && g_ring.empty()) RowDone();
}
namespace render_thread {
struct { std::atomic<bool> clears_held{false}; bool hold_passes = false; } g_push_look;
// Port 1813: no render thread; 'g_others': another thread has the turn (its items then wait in the ring for the next holder).
bool g_direct = false, g_others = false, g_in_turn = false;
int g_straight = 0;
template <typename Look> bool UsualDirect(const Look &look) { return g_direct && !look.clears_held.load(); }
bool BeginDirect() {
  Check(!g_in_turn, "one turn");
  Check(!g_push_look.hold_passes, "nothing made at once where it is to be held");
  if (g_others) return false;
  while (!g_ring.empty()) RunOne();
  ++g_straight;
  return g_in_turn = true;
}
void EndDirect() { Check(g_in_turn, "a turn to end"); g_in_turn = false; }
void (*g_hook)() = nullptr;
std::atomic<bool> *g_hook_armed = nullptr;
void SetBeforePushHook3(void (*hook)(), std::atomic<bool> *armed) { g_hook = hook; g_hook_armed = armed; }
void QueueHeld() { if (g_hook && g_hook_armed->load()) g_hook(); }
// Port 1824: the row's length, what it holds (g_ring, in this model: nothing goes past it), and the rows that ran full.
size_t g_row = 32;
int g_rows = 0, g_held_passes = 0;
void HoldPass(void (*fn)(void *), void *arg) {
  Check(g_push_look.hold_passes && g_direct, "held only then");
  QueueHeld();
  g_ring.push_back({fn, arg, nullptr});
  ++g_held_passes;
  if (g_ring.size() >= g_row && !g_others)
    for (++g_rows; !g_ring.empty();) RunOne();
}
void QueuePlain(void (*fn)(void *), void *arg) {
  QueueHeld();
  if (g_in_place) return fn(arg);
  g_ring.push_back({fn, arg, nullptr});
  while (g_ring.size() > g_behind) RunOne();
}
}
// (the real one: queued.cpp; here it says when a thread takes it twice)
struct ChainMutex {
  constexpr explicit ChainMutex(int) {}
  bool held = false;
  struct Hold {
    ChainMutex &m;
    explicit Hold(ChainMutex &mutex, bool = false) : m(mutex) { Check(!m.held, "the lock taken twice"); m.held = true; }
    ~Hold() { m.held = false; }
  };
};
@RING@

void RowDone() { g_resolve_stream.RowDone(), ++g_ring_starts; }  // (queued.cpp HeldRowDone, of this ring)

bool g_late = false;
bool DepthResolveLateOn() { return g_late; }
void HookFirstLooks(u32) {}
namespace cold_start {  // port 1889: prefetches, only where passes are held
enum class Pass { kClear };
void AskPass(Pass) { Check(render_thread::g_push_look.hold_passes, "a clear's code asked for only where it is to be held"); }
void AskResolve(u32, bool) { Check(render_thread::g_push_look.hold_passes, "a resolve's code asked for only where it is to be held"); }
}
bool VerticesWaitingNone(u32) { return true; }
void FlushDeferredVertices(u32) {}
bool CallbacksWaitingNone() { return true; }
void RunReadyCallbacks() {}
void NoteDrawer(u32) {}
struct { bool inline_rc = true, inline_ok = true; } g_host_round;
struct { std::atomic<bool> ready_inline{true}; } g_delta;
struct DrawHot { bool inline_ok = true; } g_hot;
const DrawHot &DrawHotNow() { return g_hot; }
void ReadClearViewport(const u8 *device, float out[4]) { std::memcpy(out, device + 32, 16); }
std::string ClearText(const u32 *targets, const float *viewport, u32 flags, const ClearRect *rect, const float *color, float depth, u32 stencil,
                      const std::string &headers) {
  char t[300];
  std::snprintf(t, sizeof(t), "clear t%u,%u v%g,%g f%x r%s c%g%g%g%g z%g s%u h[%s]", targets[0], targets[4], viewport[0], viewport[3], flags,
                RectText(rect).c_str(), color[0], color[1], color[2], color[3], depth, stencil, headers.c_str());
  return t;
}
void ClearTargetsLocked(const u32 *targets, const float *viewport, u32 flags, const ClearRect *rect, const float *color, float depth, u32 stencil) {
  g_seen.push_back(ClearText(targets, viewport, flags, rect, color, depth, stencil, g_headers));
}
namespace {
@PROGRAM@

// ---- the same in plain words
struct Op {
  u32 device, targets[8], flags, dest, level, slice, stencil, claim;
  bool has_rect, has_color, has_format, single;
  ClearRect rect; i32 x, y; float color[4], depth; int format; StackHeaderSet headers;
  std::vector<ClearRect> strips;
};
std::vector<Op> g_resolves, g_clears;  // held
std::vector<std::string> g_want;
void Ask(const Op &op) {
  d3d::TextureFetchConstant f{{u32(op.format)}};
  std::string strips;
  if (op.strips.size() > 1) for (const ClearRect &r : op.strips) strips += RectText(&r) + " ";
  g_want.push_back(OpText(op.targets, op.flags, op.has_rect ? &op.rect : nullptr, op.dest, op.has_format ? &f : nullptr, op.x, op.y, op.level,
                          op.slice, op.has_color ? op.color : nullptr, op.depth, op.stencil, HeadersText(&op.headers), op.claim, strips));
}
bool NextTo(ClearRect &a, const ClearRect &b) {
  if (b.x1 == a.x2 && b.y1 == a.y1 && b.y2 == a.y2) { a.x2 = b.x2; return true; }
  if (b.y1 == a.y2 && b.x1 == a.x1 && b.x2 == a.x2) { a.y2 = b.y2; return true; }
  return false;
}
bool SameSource(const Op &a, const Op &b) {
  return a.flags == b.flags && !std::memcmp(a.targets, b.targets, 32) && HeadersText(&a.headers) == HeadersText(&b.headers);
}
void AskHeld() {
  bool late = false;
  if (g_clears.size() > 1 && g_late)
    for (const Op &r : g_resolves) late |= (r.flags & 7) == 4 && r.dest;
  std::vector<Op> joined;
  for (Op &c : g_clears) {
    c.strips = {c.rect};
    if (!joined.empty()) {
      Op &a = joined.back();
      const bool may = (g_key_renut_resolve_clear_joins && banjo::renut_gpu::g_ab_off_plain != 622) || late || (a.single && c.single);
      const ClearRect strip = c.rect;
      if (may && SameSource(a, c) && a.has_color == c.has_color && !std::memcmp(a.color, c.color, 16) && a.depth == c.depth &&
          a.stencil == c.stencil && NextTo(a.rect, c.rect)) {
        a.strips.push_back(strip);
        continue;
      }
    }
    joined.push_back(c);
  }
  for (const Op &r : g_resolves) Ask(r);
  for (const Op &c : joined) Ask(c);
  g_resolves.clear(); g_clears.clear();
}
void Resolve(Op op) {
  const bool whole = g_key_renut_resolve_strips_whole && banjo::renut_gpu::g_ab_off_plain != 861;
  const bool may = g_key_renut_resolve_clears_held && banjo::renut_gpu::g_ab_off_plain != 620 && op.has_rect && op.rect.x2 > op.rect.x1 &&
                   op.rect.y2 > op.rect.y1;
  bool passes = may && g_clears.size() < 16 && (g_clears.empty() || g_clears[0].device == op.device);
  for (const Op &c : g_clears)
    passes = passes && (op.rect.x2 <= c.rect.x1 || c.rect.x2 <= op.rect.x1 || op.rect.y2 <= c.rect.y1 || c.rect.y2 <= op.rect.y1);
  if (!passes) { AskHeld(); passes = may && whole; }
  if (!passes) { Ask(op); return; }
  Op clear = op;
  if (op.flags & 0x300) {
    clear.dest = clear.level = clear.slice = clear.claim = 0; clear.x = clear.y = 0; clear.has_format = false;
    for (float &c : clear.color) c = op.has_color ? c : -1.0f;  // (not read)
    op.flags &= ~0x300u;
  }
  const bool joins = g_key_renut_resolve_joins && banjo::renut_gpu::g_ab_off_plain != 621;
  Op *only = nullptr; u32 same = 0;
  for (Op &r : g_resolves) if (r.dest == op.dest) { only = &r; ++same; }
  if (joins && same == 1 && op.dest && SameSource(*only, op) && only->level == op.level && only->slice == op.slice &&
      only->has_format == op.has_format && only->format == op.format && only->x - only->rect.x1 == op.x - op.rect.x1 &&
      only->y - only->rect.y1 == op.y - op.rect.y1 && NextTo(only->rect, op.rect)) {
  } else if (!joins && g_resolves.empty()) {
    Ask(op);  // ahead of the held clears
  } else if (g_resolves.size() < 16) {
    g_resolves.push_back(op);
  } else {
    AskHeld(); Ask(op);
  }
  if (clear.flags & 0x300) g_clears.push_back(clear);
}

u32 g_most_resolves = 0, g_most_clears = 0, g_joined_items = 0, g_full = 0, g_plain_clears = 0;
bool g_look = true;  // everything asked for has been done: the two lists are whole
void Round(std::mt19937_64 &rng, int kind) {
  if (g_look) g_seen.clear(), g_want.clear();
  g_look = g_in_place;
  const u32 steps = 1 + rng() % 60;
  const bool one_colour = rng() % 2;
  i32 x = 0, y = 0;
  for (u32 s = 0; s < steps; ++s) {
    if (rng() % 9 == 0) render_thread::g_others = rng() % 3 == 0;
    if (rng() % 24 == 0) {  // another push, or a wait: what is held goes first
      if (rng() % 2) {
        render_thread::QueuePlain([](void *) { g_seen.push_back("other"); }, nullptr);
        AskHeld(); g_want.push_back("other");
      } else {  // a clear of the game's
        const u8 *device = g_memory + kDeviceA;
        const float color[4] = {float(rng() % 3), 1, 2, 3}, depth = float(rng() % 5);
        float view[4] = {float(rng() % 640), 0, 0, 1};
        std::memcpy(g_memory + kDeviceA + 32, view, 16);
        const ClearRect rect{i32(rng() % 9), 1, 20, 30};
        const u32 flags = u32(rng() % 16), stencil = u32(rng() % 4);
        const bool has_rect = rng() % 2;
        u32 targets[8]; StackHeaderSet headers;
        ReadResolveTargets(device, targets); CaptureStackHeaders(device, headers);
        AskHeld();
        g_want.push_back(ClearText(targets, view, flags, has_rect ? &rect : nullptr, color, depth, stencil, HeadersText(&headers)));
        QueueClear(kDeviceA, flags, has_rect ? &rect : nullptr, color, depth, stencil);
        ++g_plain_clears;
      }
      continue;
    }
    Op op{};
    op.device = kind == 1 && rng() % 6 == 0 ? kDeviceB : kDeviceA;
    u8 *device = g_memory + op.device;
    for (u32 i = 0; i < 8; ++i) op.targets[i] = i == 4 ? kSurfaces + 0x100 : kSurfaces + u32(kind == 2 ? rng() % 2 : 0) * 0x40;
    std::memcpy(device, op.targets, 32);
    op.headers.count = kind == 3 ? u32(rng() % 2) : 0;
    for (u32 i = 0; i < 5 && op.headers.count; ++i) op.headers.va[i] = i, op.headers.desc[i].SurfaceInfo = u32(rng() % 8 == 0);
    std::memcpy(device + 64, &op.headers.count, 4);
    std::memcpy(device + 68, op.headers.va, 20); std::memcpy(device + 100, op.headers.desc, sizeof(op.headers.desc));
    op.flags = (rng() % 8 ? 0u : 4u) | (rng() % 3 ? 0x300u : 0u);
    op.has_rect = rng() % 40 != 0;
    const u32 way = u32(rng() % 12);  // the next strip across mostly; down, a gap, over the one before, empty
    if (way == 0) x = 0, y += 8; else if (way == 1) x += 16; else if (way == 2) x = std::max(0, x - 8); else if (way == 3 && rng() % 4 == 0) x = y = 0;
    op.rect = {x, y, x + (rng() % 60 ? 8 : 0), y + 8};
    x += 8;
    const u32 texture = u32(rng() % (kind == 4 ? 20 : 3));
    op.dest = rng() % 30 ? kTextures + texture * 0x40 : 0;
    op.x = op.rect.x1 + (rng() % 20 == 0); op.y = op.rect.y1;
    op.level = rng() % 30 == 0; op.slice = rng() % 30 == 0;
    op.has_color = rng() % 20 != 0;
    for (u32 i = 0; i < 4; ++i) op.color[i] = one_colour ? 1.0f : float(rng() % 2);
    op.depth = 1.0f; op.stencil = 0;
    op.format = op.dest ? int(GuestPtr<d3d::BaseTexture>(op.dest)->Format.dword[0]) : -1;
    op.has_format = op.dest != 0;
    op.claim = op.dest ? g_claims + 1 : 0;
    const auto one = [&](u32 slot) { return ((GuestPtr<d3d::SurfaceDesc>(op.targets[slot] + 24)->SurfaceInfo >> 16) & 3) == 0; };
    op.single = banjo::renut_gpu::g_msaa < 2 || (one(op.flags & 7) && one((op.flags & 7) == 4 ? 0 : 4));
    op.single = op.single && g_key_renut_resolve_strips_whole && banjo::renut_gpu::g_ab_off_plain != 861;
    if (rng() % 3 == 0)  // (port 1887: what an older resolve has left in the places behind the held ones is never read)
      std::memset(static_cast<void *>(g_held_clears.copy + g_held_clears.copies), 0xEE, (std::size(g_held_clears.copy) - g_held_clears.copies) * sizeof(ResolveArgs));
    if (rng() % 3 == 0)
      std::memset(static_cast<void *>(g_held_clears.args + g_held_clears.count), 0xEE, (std::size(g_held_clears.args) - g_held_clears.count) * sizeof(ResolveArgs));
    QueueResolve(op.device, op.flags, op.has_rect ? &op.rect : nullptr, op.dest, op.x, op.y, op.level, op.slice,
                 op.has_color ? op.color : nullptr, op.depth, op.stencil);
    if (!op.has_color) for (float &c : op.color) c = -1.0f;
    const size_t before = g_resolves.size();
    Resolve(op);
    g_full += before == 16 && g_resolves.empty();
    g_most_resolves = std::max(g_most_resolves, u32(g_resolves.size())); g_most_clears = std::max(g_most_clears, u32(g_clears.size()));
    Check(g_held_clears.count == g_clears.size() && g_held_clears.copies == g_resolves.size(), "how many are held");
    Check(g_held_clears_armed.load() == !(g_clears.empty() && g_resolves.empty()), "the flag every push looks at");
  }
  render_thread::QueueHeld(); AskHeld();
  if (rng() % (g_behind > 1000 ? 40 : 2) == 0 && !g_in_place) {  // (else what waits is looked at in a later round)
    g_look = true;
    while (!g_ring.empty()) RunOne();
  }
  if (!g_look) return;
  for (const std::string &s : g_want) g_joined_items += s.find("strips[]") == std::string::npos;
  Check(g_seen.size() == g_want.size(), "as many operations");
  for (size_t i = 0; i < std::min(g_seen.size(), g_want.size()); ++i)
    if (g_seen[i] != g_want[i]) {
      Check(false, "the same operation");
      if (g_fail < 4) std::printf("  %zu\n  is     %s\n  wanted %s\n", i, g_seen[i].c_str(), g_want[i].c_str());
      break;
    }
  Check(g_blocks == 0, "every block of the heap's freed");
  Check(!g_held_clears_armed.load() && !g_held_clears.count && !g_held_clears.copies && !t_held_clears_push, "nothing left held");
}
}
void *operator new(std::size_t n, std::align_val_t) { if (n == 1024) ++g_blocks, ++g_blocks_made; return AlignedNew(n); }
void operator delete(void *p, std::align_val_t) noexcept { if (p) --g_blocks; AlignedFree(p); }
int main() {
  std::mt19937_64 rng(1417);
  for (u32 t = 0; t < 32; ++t) GuestPtr<d3d::BaseTexture>(kTextures + t * 0x40)->Format.dword[0] = 100 + t;
  const int off[] = {0, 0, 0, 620, 621, 622, 861};
  for (int round = 0; round < 12000; ++round) {
    g_key_renut_resolve_clear_joins = rng() % 3 == 0;
    g_key_renut_resolve_joins = rng() % 6 != 0;
    g_late = rng() % 4 == 0;
    banjo::renut_gpu::g_ab_off_plain = off[rng() % 7];
    banjo::renut_gpu::g_msaa = rng() % 3 ? 4 : 0;
    for (u32 s = 0; s < 8; ++s) GuestPtr<d3d::SurfaceDesc>(kSurfaces + s * 0x40 + 24)->SurfaceInfo = u32(rng() % 3 == 0) << 16;
    if (rng() % 8 == 0) { const size_t far_behind[] = {0, 0, 1, 5, 40, 3000}; g_behind = far_behind[rng() % 6]; }
    const size_t behind = g_behind;
    if ((render_thread::g_direct = round / 1000 % 3 == 0)) g_behind = 3000;  // (left ones wait for the turn)
    render_thread::g_push_look.hold_passes = render_thread::g_direct && rng() % 2;
    render_thread::g_row = 1 + rng() % 40;
    g_ring_rows = render_thread::g_push_look.hold_passes && round % 7;
    Round(rng, round % 5);
    render_thread::g_direct = render_thread::g_push_look.hold_passes = false, g_behind = behind;
  }
  g_look = true;
  while (!g_ring.empty()) RunOne();
  const u32 heap = u32(g_blocks_made), records = g_resolve_stream.owner.records;
  const auto laps = g_resolve_stream.TakeCounts();
  g_ring_rows = false;
  Check(g_ring_starts > 1000, "rows with the ring at its start behind them");
  // The render thread stops with records unread; what comes then runs where it is pushed, out of their turn.
  g_look = true;
  g_behind = 7;
  g_seen.clear(); g_want.clear();
  g_key_renut_resolve_clears_held = false;
  banjo::renut_gpu::g_ab_off_plain = 0;
  ClearRect rect{1, 2, 3, 4};
  for (int i = 0; i < 7; ++i) QueueResolve(kDeviceA, 0, &rect, kTextures, i, 0, 0, 0, nullptr, 0.0f, 0);
  const std::deque<Deferred> left = std::move(g_ring);
  g_ring.clear();
  std::vector<std::vector<u8>> kept;
  for (const Deferred &d : left) kept.emplace_back(static_cast<const u8 *>(d.arg), static_cast<const u8 *>(d.arg) + kArgsUsual);
  g_in_place = true;
  for (int round = 0; round < 4000; ++round) Round(rng, round % 5);
  for (size_t i = 0; i < left.size(); ++i) Check(!std::memcmp(kept[i].data(), left[i].arg, kept[i].size()), "a record nobody has read yet is left alone");
  Check(render_thread::g_straight > 10000, "resolves and clears made at once");
  Check(g_target_heads > 100000, "the stack's headers asked for by the words just read");
  Check(render_thread::g_held_passes > 10000 && render_thread::g_rows > 500, "resolves and clears held, and rows of them");
  Check(heap > 100 && records > 50000 && laps.laps > 100 && g_plain_clears > 1000, "the ring's laps, its heap blocks and the clears were reached");
  Check(g_most_resolves == 16 && g_most_clears == 16 && g_full && g_joined_items, "the drive reached a full list and joined clears");
  std::printf("%s: %u resolves and %u clears held at most, %u times no room, %u joined clears, %u clears; %u records, %u on the heap, %u laps, %u after the stop, %d made at once\n",
              g_fail ? "FAILED" : "all pass", g_most_resolves, g_most_clears, g_full, g_joined_items, g_plain_clears, records, heap, u32(laps.laps),
              u32(g_blocks_made) - heap, render_thread::g_straight);
  return g_fail != 0;
}
'''


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe', r'C:\Program Files\LLVM\bin\clang++.exe') if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    text = open(sys.argv[1] if len(sys.argv) > 1 else SOURCE, encoding='utf-8').read().replace('\r\n', '\n')
    a = text.index('struct ResolveArgs {')
    b = text.index('\n}\n', text.index('\nvoid QueueResolve(', a)) + 3
    program = text[a:b]
    ring = text[text.index('struct HeldWords {'):text.index('constinit ChainMutex g_deferred_mutex{2};')]  # (port 1637: the lock, the counts and the ring)
    program = re.sub(r'REXCVAR_DEFINE_BOOL\(.*?\.lifecycle\([^;]*;', '', program, flags=re.S)
    # (the text opens its unnamed namespace before this part; what is left open closes the test's)
    program = re.sub(r'static const bool (on|hold_key) = ', r'const bool \1 = ', program)  # (the test changes the keys)
    if text.count('RENUT_FEW_TURNS') and '#define RENUT_FEW_TURNS' in program:
        program = '#undef RENUT_FEW_TURNS\n' + program
    program += '\nnamespace {\n' if program.count('}  // namespace\n') > program.count('\nnamespace {\n') else ''
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 'h.cpp'), os.path.join(d, 'h.exe')
        open(src, 'w', encoding='utf-8').write(TEST.replace('@RING@', ring).replace('@PROGRAM@', program))
        env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
        p = subprocess.run([cxx, '-std=c++20', '-O1', '-w', '-I', os.path.join(HERE, '..', '..', 'app', 'src'), '-o', exe, src], capture_output=True, text=True, env=env)
        if p.returncode:
            print(p.stderr[:4000])
            return 1
        p = subprocess.run([exe], capture_output=True, text=True, env=env)
        print(p.stdout.strip())
        return p.returncode


if __name__ == '__main__':
    sys.exit(main())
