#!/usr/bin/env python3
"""Ports 1630, 1632 and 1633 (renut_draw_stream): the usual draws' records, their delta, the shadow noted in the stream, the ring's laps.

The program's own code (backend/queued.cpp: MarkedDelta<true>, SettleShadow, CopyAndNote, TakeStreamSizes, StreamPlaceFor, QueueStreamDraw,
QueuePlainDraw's form of it, HashStreamDraw, RunCaptureItem, RunStreamDraw, StreamVerify; backend/draw_stream.h and delta_write.h, the
vector form too, through simde) with stand-ins around it, against a model that compares and copies one thing after the other and
writes its shadow at every draw, as the code did before port 1633. The device changes at random: chunks a setter marks, chunks
only a tag names, seldom one nothing names (the sparse check's), constant groups dirty and changed or dirty and the same; draws
with data of their own up to the most that fits; the pool's way in between; the reader far behind, near and at the end. Each
draw's delta, call, bind, data and counts must be the model's, and once settled the shadow too.

    python tools/tests/stream_draw_test.py [queued.cpp]        (needs a host C++ compiler; skipped without)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu/'

TEST = r"""
#define SIMDE_ENABLE_NATIVE_ALIASES
#include <simde/arm/neon.h>
#define RENUT_DELTA_WRITE_NEON 1
#define RENUT_DRAW_STREAM_TEST 1  // (the lines made ready ahead are written over here too)
#include "renut_engine/gpu/backend/draw_stream.h"
#include "renut_engine/gpu/backend/delta_write.h"
#include <atomic>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <random>
#include <vector>
using u8 = uint8_t;
using u16 = uint16_t;
using u32 = uint32_t;
using i32 = int32_t;
using u64 = uint64_t;
using renut::gpu::DrawStream;
using renut::gpu::DrawStreamWith; using renut::gpu::StreamReadyWhen;
namespace delta_write = renut::gpu::delta_write;
int g_fail = 0;
void Check(bool ok, const char *what) {
  if (!ok && g_fail++ < 12)
    std::printf("WRONG %s\n", what);
}
struct be_u64 {
  uint64_t raw;
  operator uint64_t() const { return __builtin_bswap64(raw); }
  be_u64 &operator=(uint64_t v) { return raw = __builtin_bswap64(v), *this; }
};
namespace d3d {
constexpr u32 kDeviceSnapshotSize = @SNAPSHOT@;
constexpr u32 kDeviceOffsetVertexDeclaration = @DECLARATION@;
@UNREAD@
struct Device { be_u64 m_Pending[5]; };
u64 PendingVertexGroups(const Device *d) { return d->m_Pending[0]; }
u64 PendingPixelGroups(const Device *d) { return d->m_Pending[1]; }
}
constexpr u32 kDeltaVertexF = 0x780, kDeltaPixelF = kDeltaVertexF + 4096, kDeltaTailBegin = kDeltaPixelF + 4096;
constexpr u32 kDeltaUnitBytes = 64, kDeltaHeadChunks = kDeltaVertexF / kDeltaUnitBytes;
constexpr u32 kDeltaTailBytes = d3d::kDeviceSnapshotSize - kDeltaTailBegin;
constexpr u32 kDeltaChunks = kDeltaHeadChunks + (kDeltaTailBytes + kDeltaUnitBytes - 1) / kDeltaUnitBytes;
@OFFSETS@
@READ@
@HEADER@
constexpr size_t kDeltaMaxBytes = sizeof(DeltaHeader) + d3d::kDeviceSnapshotSize;
namespace native {
constexpr u32 kTouchFetchBegin = kDeltaUnreadEnd, kTouchFetchEnd = kDeltaVertexF, kTouchTailBegin = kDeltaTailBegin;
struct SetterHot { u8 *dev_bytes = nullptr; u32 dev_slot = 3, dev_va = 0x40001000; u8 round4 = 128 | 1 | 2; } g_setter_hot;
constexpr u8 kRound4AskRecords = 128;  // port 1831
constexpr u8 kRound4AskStream = 1, kRound4AskGroups = 2;  // port 1841
@SLOT@
TouchSlot g_touch[8];
uint64_t TagChunks(uint64_t states, uint64_t fetch, uint64_t misc, bool) { return states | fetch | misc; }  // (the tag words name the bits themselves)
}
@TOUCH@
namespace banjo::renut_gpu {
int g_ab_off_plain = 0;
uint64_t ContentHash64(const void *p, size_t n) {
  uint64_t h = 1469598103934665603ull;
  for (size_t i = 0; i < n; ++i)
    h = (h ^ static_cast<const u8 *>(p)[i]) * 1099511628211ull;
  return h;
}
}
namespace ssasr::host50 {
constexpr bool CensusOn() { return false; }
enum { kDeltas, kChunksMarked, kChunksCompared, kChunksTaken, kChunksTakenBlind, kEmptyDeltas, kGroupsDirty, kGroupsSame, kDeltaBytes };
void Add(int, uint64_t = 1) {}
void NoteTags(uint64_t, uint64_t, uint64_t, uint64_t) {}
int MarkCheckEvery() { return 0; }
bool VerifyOn() { return false; }
}
#define RGPU_WARN(...) Check(false, "something said to differ")
template <typename T> T LoadWord(const std::atomic<T> &w) { return w.load(std::memory_order_relaxed); }
@CALL@
struct DrawCapture { alignas(64) std::vector<u8> state; };
constexpr u32 kNoUsualDevice = ~0u;
struct ChainMutex { constexpr explicit ChainMutex(int) {} };
@WORDS@
struct DeltaChain { static constexpr ChainMutex &mutex = g_draw_stream.owner.mutex; std::atomic<const d3d::Device *> device{nullptr};
  static constexpr uint64_t &vs = g_draw_stream.owner.vs, &ps = g_draw_stream.owner.ps; uint64_t learned = 0; bool out_prefetch = false,
  groups_compared = true, blind = true;
@CHAIN@
DeltaChain g_delta;
@RECORD@
constexpr u8 kHandOverUsual = 1;
struct { u8 hand_over = 0; } g_draw_side;  // (port 1814)
struct { bool on = true, verify = false; int mark_check = 0; u32 marked_deltas = 0; } g_draw_hot;
using DrawHot = decltype(g_draw_hot);
struct { bool marks_slot = true, tags_off = true; } g_host_round;
u32 g_marked_deltas = 0;
bool g_capture_full_check = false;
enum { kGrowMarked };
void NoteGrow(int, size_t, size_t) {}
void GrowDeltaOut(DrawCapture *capture, u32 room) { capture->state.resize(room); }
bool NeonCompareOn() { return true; }
native::TouchSlot &DeltaMarksOf(u32) { return native::g_touch[0]; }
uint64_t OwnDeclarationBits(const u8 *, u32) { return 0; }
void OwnDeclarationMet(const u8 *) { Check(false, "no declaration of its own here"); }
uint64_t AlwaysCompareBits() { return 0; }
bool g_stack_bound = false;
std::atomic<int> g_twin_holding{0};
bool StackSurfaceBound(const u8 *) { return g_stack_bound; }
@DIFFER@
int g_unmarked = 0;
uint64_t CheckUnmarked(uint64_t, uint64_t, const u8 *, bool) { return 0; }
uint64_t CheckUnmarkedUsual(uint64_t named, uint64_t always, const u8 *bytes) {  // (the real one compares the same chunks, then reports them)
  const uint64_t missed = DifferingChunks(kReadTouchBits & ~(named | always), bytes, g_delta.shadow, true);
  g_unmarked += missed != 0;
  return missed;
}
void SettleShadowFromCopy() { Check(false, "no direct mode here"); }  // (port 1800: direct_draw_test.py)
namespace render_thread { void FinishHeld() { Check(false, "nothing held here"); } }  // (port 1815: there too)
@SETTLE@
@DELTA@
struct Want { std::vector<u8> delta, vertices, indices; DrawCall call; u32 binding; };
Want g_next;  // what the drawing side is about to queue
std::deque<std::pair<void *, Want>> g_ring;
u32 UsualBinding(const u8 *) { return g_next.binding; }
void RunCaptureItem(void *arg);
namespace render_thread {
void QueuePrefetchedPlain(const void *a, const void *b, void (*fn)(void *), void *item, u32 bytes) {
  Check(a == item && fn == &RunCaptureItem && uintptr_t(b) == (uintptr_t(item) & ~uintptr_t(63)) + 128 && bytes == g_next.delta.size() &&
        (bytes + 63) / 64 < 255, "the push's words");
  g_ring.emplace_back(item, std::move(g_next));
}
}
@QUEUE@
int g_drawn = 0, g_own = 0, g_other = 0;
void Drawn(const u8 *delta, const DrawCall &call, u32 binding) {
  const Want &w = g_ring.front().second;
  Check(!std::memcmp(delta, w.delta.data(), w.delta.size()), "the delta");
  Check(binding == w.binding, "the bind");
  Check(call.primitive == w.call.primitive && call.count == w.call.count && call.up_stride == w.call.up_stride, "the call");
  Check(w.vertices.empty() ? !call.up_vertices : call.up_vertices && !(uintptr_t(call.up_vertices) & 63) &&
        !std::memcmp(call.up_vertices, w.vertices.data(), w.vertices.size()), "the vertices");
  Check(w.indices.empty() ? !call.up_indices : call.up_indices && !(uintptr_t(call.up_indices) & 63) &&
        !std::memcmp(call.up_indices, w.indices.data(), w.indices.size()), "the indices");
  ++g_drawn;
  g_own += !w.vertices.empty() || !w.indices.empty();
}
void DrawUsualDelta(const u8 *delta, const DrawCall &call, u32 binding, u32) { Drawn(delta, call, binding); }
void RunStreamOther(const StreamDraw &draw) { ++g_other; Drawn(reinterpret_cast<const u8 *>(&draw + 1), draw.call, draw.binding); }
@RUN@
void RunCaptureItem(void *arg) {
  Check(uintptr_t(arg) & kStreamTag, "a record");
  RunStreamDraw(*reinterpret_cast<const StreamDraw *>(uintptr_t(arg) & ~kStreamTag));
}
// The model: the marks' delta made plainly, its shadow written at every draw.
struct Model {
  std::vector<u8> shadow = std::vector<u8>(d3d::kDeviceSnapshotSize);
  uint64_t bytes = 0, chunks = 0, groups = 0, draws = 0;
  std::vector<u8> Delta(const std::vector<u8> &now, uint64_t touched, uint64_t tagged, uint64_t always, uint64_t vs, uint64_t ps, bool check) {
    std::vector<u8> out(32);
    DeltaHeader h{};
    for (u32 b = 0; b < 64; ++b) {
      if (!((kReadTouchBits >> b) & 1))
        continue;
      const u32 at = kTouchBit.at[b], size = DeltaChunkSize(kTouchBit.chunk[b]);
      const bool differs = std::memcmp(&now[at], &shadow[at], size) != 0;
      if (!(((touched >> b) & 1) || (differs && ((((tagged | always) >> b) & 1) || check))))
        continue;
      out.insert(out.end(), &now[at], &now[at] + size);
      std::memcpy(&shadow[at], &now[at], size);
      const u32 i = kTouchBit.chunk[b];
      h.chunks[i / 64] |= uint64_t(1) << (i % 64);
      ++chunks;
    }
    for (int stage = 0; stage < 2; ++stage)
      for (u32 g = 0; g < 64; ++g) {
        const u32 at = (stage ? kDeltaPixelF : kDeltaVertexF) + g * 64;
        if (!(((stage ? ps : vs) >> (63 - g)) & 1) || !std::memcmp(&now[at], &shadow[at], 64))
          continue;
        out.insert(out.end(), &now[at], &now[at] + 64);
        std::memcpy(&shadow[at], &now[at], 64);
        (stage ? h.ps : h.vs) |= uint64_t(1) << (63 - g);
        ++groups;
      }
    std::memcpy(out.data(), &h, sizeof(h));
    bytes += out.size();
    ++draws;
    return out;
  }
};
uint64_t Few(std::mt19937_64 &rng) {
  uint64_t m = 0;
  for (u32 n = u32(rng() % 6); n; --n)
    m |= uint64_t(1) << (rng() % 64);
  return rng() % 300 == 0 ? ~uint64_t(0) : m;
}
int main() {
  std::mt19937_64 rng(1633);
  std::vector<u8> buffer(d3d::kDeviceSnapshotSize + 64);
  std::vector<u8> now(d3d::kDeviceSnapshotSize);
  for (u8 &b : now)
    b = u8(rng());
  std::memset(now.data(), 0, 40);
  alignas(64) static u8 device[d3d::kDeviceSnapshotSize];
  native::g_setter_hot.dev_bytes = device;
  Model model;
  DeltaChain &c = g_delta;
  c.own_word = 0x12345678;
  Check(g_draw_stream.Make(DrawStream::kLeast), "the ring's memory");
  g_stream_hashed.resize(g_draw_stream.size() / 128);
  g_draw_stream.Use(true);
  g_draw_hot.mark_check = 37;
  int full = 0, most = 0, pooled = 0, settled = 0, noted = 0, rebased = 0;
  size_t behind = 3;
  uint64_t told_draws = 0;
  const auto run = [] {
    RunCaptureItem(g_ring.front().first);
    g_ring.pop_front();
  };
  const auto same = [&](const char *what) {
    for (u32 b = 0; b < 64; ++b)
      if ((kReadTouchBits >> b) & 1)
        Check(!std::memcmp(c.shadow + kTouchBit.at[b], &model.shadow[kTouchBit.at[b]], DeltaChunkSize(kTouchBit.chunk[b])), what);
    Check(!std::memcmp(c.shadow + kDeltaVertexF, &model.shadow[kDeltaVertexF], 8192), "the shadow's constants");
  };
  for (int i = 0; i < 90000; ++i) {
    if (i % 1500 == 0) {  // a frame's first draw: RebaseChain, KeepDrawStream
      std::memcpy(device, now.data(), now.size());
      std::memset(device, 0, 40);
      std::memcpy(c.shadow, device, sizeof(device));
      std::memcpy(model.shadow.data(), device, sizeof(device));
      c.stale = 0;
      native::g_touch[3] = {};
      c.vs = c.ps = 0;
      c.stream_verify = i % 6000 >= 3000 && i % 6000 < 4500;
      c.shadow_copied = i % 6000 >= 4500;
      c.always = rng() % 2 ? uint64_t(1) << 20 : 0;
      g_draw_hot.mark_check = i % 3000 ? 37 : 5000;  // (far away: what is noted stays so until the stream goes on over it)
      if (u32(c.check_at - c.stream_draws - 1) >= u32(g_draw_hot.mark_check))
        c.check_at = c.stream_draws + u32(g_draw_hot.mark_check);
      g_draw_stream.Use(true, rng() % 4 != 0, rng() % 4 ? StreamReadyWhen::kStart : StreamReadyWhen(1 + rng() % 3));
      ++rebased;
    }
    if (rng() % 500 == 0)
      behind = rng() % 4 == 0 ? 0 : rng() % 200;
    g_draw_side.hand_over = rng() % 10 ? kHandOverUsual : 0;
    // What the game does before the draw.
    const uint64_t touched = Few(rng) & kReadTouchBits, named = Few(rng) & Few(rng) & kReadTouchBits, vs = Few(rng) & Few(rng), ps = Few(rng) & Few(rng);
    for (u32 b = 0; b < 64; ++b) {
      const bool lost = rng() % 15000 == 0 && ((kReadTouchBits >> b) & 1);  // (written with no mark: the sparse check's to find)
      if (lost || ((touched >> b) & 1) || (((named >> b) & 1) && rng() % 2)) {
        const u32 at = kTouchBit.at[b], size = DeltaChunkSize(kTouchBit.chunk[b]);
        for (u32 n = u32(rng() % 3) + lost; n; --n)
          device[at + rng() % size] ^= u8(1u << (rng() % 8));
      }
    }
    for (int stage = 0; stage < 2; ++stage)
      for (u32 g = 0; g < 64; ++g)
        if (((stage ? ps : vs) >> (63 - g)) & 1 && rng() % 3)
          device[(stage ? kDeltaPixelF : kDeltaVertexF) + g * 64 + rng() % 64] ^= u8(1u << (rng() % 8));
    const uint64_t apart = i % 3 ? 0 : touched & 0x5555555555555555u * (1 + i % 2);  // (port 1638: some of them from before an image)
    native::g_touch[3].chunks = (touched & ~apart) | (rng() & ~kReadTouchBits), native::g_touch[3].before = apart;
    auto *const dev = reinterpret_cast<d3d::Device *>(device);
    dev->m_Pending[0] = vs, dev->m_Pending[1] = ps, dev->m_Pending[2] = named & 0xFFFF, dev->m_Pending[3] = named & 0xFFFF0000, dev->m_Pending[4] = named >> 32 << 32;
    const auto want = [&](bool check) {
      std::vector<u8> bytes(device, device + sizeof(device));
      return model.Delta(bytes, touched, named, c.always, vs, ps, check);
    };
    Want w;
    w.binding = u32(rng());
    w.call.primitive = u32(rng() % 14), w.call.count = u32(rng()), w.call.up_stride = u32(rng() % 64);
    const bool own = rng() % 4 == 0;
    if (own) {
      u32 v = u32(rng() % 1200), n = rng() % 2 ? 0 : u32(rng() % 300);
      if (rng() % 25 == 0)
        n = rng() % 2 ? 0 : u32(rng() % 5000), v = kStreamOwnMost - n, ++most;
      if (rng() % 30 == 0)
        v = 0;
      w.vertices.resize(v), w.indices.resize(n);
      for (u8 &b : w.vertices)
        b = u8(rng());
      for (u8 &b : w.indices)
        b = u8(rng());
    }
    std::vector<u8> vertices = w.vertices, indices = w.indices;  // (the game's memory; 'g_next' is moved into the ring at the push)
    w.call.up_vertices = vertices.empty() ? nullptr : vertices.data(), w.call.up_indices = indices.empty() ? nullptr : indices.data();
    g_stack_bound = rng() % 60 == 0;
    StreamDraw *const draw = StreamPlaceFor(device);
    const uint64_t stale = c.stale;
    if (!draw) {  // the pool's way, here at once: as QueueUsualDraw, its own count of the check's draws
      full += !g_stack_bound;
      ++pooled;
      if (c.stale)
        SettleShadow(~uint64_t(0));
      DrawCapture capture;
      const bool check = g_draw_hot.marked_deltas + 1 >= u32(g_draw_hot.mark_check);
      const std::vector<u8> delta = want(check);
      const u32 size = MarkedDelta<true>(0, dev, device, CapturePlace{&capture});
      Check(size == delta.size() && !std::memcmp(capture.state.data(), delta.data(), size), "the pool's delta");
      Check(!c.stale, "nothing noted there");
      same("the shadow after the pool's way");
      if (!g_stack_bound)
        Check(!g_ring.empty(), "full only while something waits"), run();
    } else {
      draw->call = w.call;
      w.delta = want(c.stream_draws + 1 == c.check_at);
      g_next = std::move(w);
      const u32 v = u32(vertices.size()), n = u32(indices.size());
      if (!own && !PlainLooks(c))
        PutStreamDraw<true>(draw, 0, 0);
      else
        QueueStreamDraw(draw, v, n);
      noted += c.stale != stale && c.stale;
      Check(!c.shadow_copied || !c.stale, "nothing noted in the off half");
      if (rng() % 97 == 0) {
        SettleShadow(rng());
        SettleShadow(~uint64_t(0));
        ++settled;
        same("the settled shadow");
      }
    }
    Check(!(dev->m_Pending[0] | dev->m_Pending[1] | dev->m_Pending[2] | dev->m_Pending[3] | dev->m_Pending[4]) && !native::g_touch[3].before && !(native::g_touch[3].chunks & kReadTouchBits),
          "the marks are taken");
    while (g_ring.size() > behind)
      run();
    if (i % 7001 == 7000) {
      uint64_t draws = 0;
      TakeStreamSizes(c, draws);
      told_draws += draws;
      Check(c.deltas == model.draws && c.bytes == model.bytes && c.groups == model.groups && c.chunks == model.chunks, "the 10 s report's counts");
    }
    std::memcpy(now.data(), device, sizeof(device));
  }
  while (!g_ring.empty())
    run();
  const DrawStream::Counts counts = g_draw_stream.TakeCounts();
  std::printf("%d draws, %d with data of their own (%d of the most), %d the other way, %d by the pool (%d full), %d times noted, %d settled by hand, "
              "%d frames, %d unmarked changes found, %llu laps, %llu looks at a hash\n", g_drawn, g_own, most, g_other, pooled, full, noted, settled, rebased,
              g_unmarked, (unsigned long long)counts.laps, (unsigned long long)g_stream_checked.load());
  Check(g_drawn > 50000 && g_own > 10000 && most > 100 && g_other > 1000 && full > 500 && pooled > 2000 && noted > 20000 && settled > 300 && g_unmarked > 20 &&
        counts.laps > 200 && told_draws > 40000 && g_stream_checked > 20000 && !g_stream_differ, "enough of each");
  std::printf(g_fail ? "%d WRONG\n" : "ALL OK\n", g_fail);
  return g_fail != 0;
}
"""


def between(text, start, end, more=0):
    assert text.count(start) == 1, (start, text.count(start))
    at = text.index(start)
    return text[at:text.index(end, at + len(start)) + more]


def source_of(text, test=TEST):
    """The program: 'test' with queued.cpp's own code (its text) put in."""
    read = lambda p: open(p, encoding='utf-8').read()
    d3d, native = read(GPU + 'd3d/d3d.h'), read(GPU + 'd3d/d3d_native.h')
    no_asserts = lambda s: re.sub(r'^static_assert\([^;]*\);.*$', '', s, flags=re.M)
    fn = lambda start: between(text, start, '\n}\n', 3)
    parts = {
        'SNAPSHOT': re.search(r'constexpr u32 kDeviceSnapshotSize = (\w+);', d3d)[1],
        'UNREAD': '\n'.join(re.findall(r'^constexpr u32 kDeviceUnread\w+ = [^;]+;', d3d, re.M)),
        'DECLARATION': re.search(r'constexpr u32 kDeviceOffsetVertexDeclaration = (\w+);', d3d)[1],
        'OFFSETS': between(text, 'constexpr u32 DeltaChunkOffset(u32 i) {', '\n// pgr4-nx (2026-12-07, the emulation'),
        'READ': no_asserts(between(text, 'constexpr u32 kDeltaUnreadEnd = ', '\nstatic_assert(kDeltaReadChunks.count == 39)')),
        'HEADER': between(text, 'struct DeltaHeader {', '};', 2),
        'TOUCH': between(text, 'constexpr u32 kTouchFetchBits = ', '\nu32 g_marked_deltas = 0;') + '\n' +
                 between(text, 'struct TouchBitTable {', '\nconstexpr bool TouchBitsInRows() {'),
        'CALL': between(read(GPU + 'render/draw.h'), 'struct DrawCall {', '\n};\n', 4),
        # (the chain's fields from its second line on, and what follows it)
        'CHAIN': re.sub(r'\[d3d::kDeviceSnapshotSize \+ 16384\]', '[d3d::kDeviceSnapshotSize + 16384]',
                        between(text, '  alignas(64) uint64_t stream_sizes = 0;', '\n};\nDeltaChain g_delta;', 4)),
        'RECORD': between(text, 'struct StreamDraw {', '\n// Port 1631 (host code round 2') + '\n' +
                  between(text, 'constexpr uint64_t PlainWord(', '\nstd::atomic<bool> g_no_plain_draws'),
        # (port 1637: the chain's words on the ring's line, and the ring)
        'SLOT': between(native, 'struct alignas(64) TouchSlot {', '\n};\n', 4) + between(native, '[[gnu::always_inline]] inline uint64_t TakeMarks(', '\n}\n', 3),
        'WORDS': between(text, 'struct ChainWords {', '\n#if defined(__SWITCH__)', 1),
        'DIFFER': fn('inline bool ShortChunkDiffers(') + fn('[[gnu::noinline]] uint64_t DifferingChunks('),
        'SETTLE': fn('[[gnu::noinline]] void SettleShadow('),
        'DELTA': between(text, '[[gnu::cold, gnu::noinline]] delta_write::Groups TakeChangedGroupsPlain(', '\n// Port 1412: the sparse check at a usual delta') +
                 fn('[[gnu::cold, gnu::noinline]] uint64_t CheckUnmarkedStream(') + between(text, 'struct CapturePlace {', '\n// ----------'),
        'QUEUE': between(text, '[[gnu::noinline]] u8 *MoreStream() {', '\n// Port 1412: a draw of the chain\'s device with every switch'),
        'RUN': fn('[[gnu::cold, gnu::noinline]] void StreamVerify(') + fn('\nvoid RunStreamDraw(const StreamDraw &draw) {'),
    }
    source = test
    for name, piece in parts.items():
        source = source.replace('@%s@' % name, piece)
    return source


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', 'C:/Program Files/LLVM/bin/clang++.exe') if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    read = lambda p: open(p, encoding='utf-8').read()
    text = read(sys.argv[1] if len(sys.argv) > 1 else GPU + 'backend/queued.cpp')
    source = source_of(text)
    fn = lambda start: between(text, start, '\n}\n', 3)
    # The draws with their own data go this way only when it fits, and none that is tessellated; the ring by its key and its A/B number;
    # every way that reads or writes the shadow itself settles it first, and the rebase, which writes all of it, notes nothing.
    capture, rebase, usual = fn('DrawCapture *CaptureDelta('), fn('void RebaseChain('), fn('void QueueUsualDraw(DrawCapture *capture, SnapshotKind kind) {')
    settle = capture.find('if (c.stale && !rebase)')
    place = fn('inline StreamDraw *StreamPlaceFor(')  # (port 1639: once the draw is known to go by the stream, before it writes)
    put = fn('inline void PutStreamDraw(')  # (port 1636: the next record's lines behind the push)
    if not re.search(r'if \(!call\.tessellation && \(!own \|\| uint64_t\(up_vertex_bytes\) \+ up_index_bytes <= kStreamOwnMost\)\)', text) or \
            not re.search(r'g_draw_stream\.Use\(made && \(!c\.direct \|\| c\.holds\) && banjo::renut_gpu::g_ab_off_plain != 1130, banjo::renut_gpu::g_ab_off_plain != 1136,\s*banjo::renut_gpu::g_ab_off_plain == 1137\s*\? StreamReadyWhen::kBehind', text) or \
            not re.search(r': rows && WarmRowsOn\(\)\s*\? \(HeldLinesOn\(\) \? StreamReadyWhen::kAsk : StreamReadyWhen::kNone\)[^\n]*\n\s*: StreamReadyWhen::kStart,\s*rows \? StreamRows::kTold', text) or \
            not 0 < place.find('return nullptr;') < place.find('g_draw_stream.ReadyWindow();') < place.find('return reinterpret_cast<StreamDraw *>(at);') or \
            not 0 < put.find('g_draw_stream.Commit(end);') < put.find('render_thread::QueuePrefetchedPlain(') < put.find('g_draw_stream.Ready(end);') or \
            not 0 < settle < min(capture.find(s) for s in ('RebaseChain(', 'MarkedStage(', 'MarkedDelta<false>(', 'CompareAllStage(', 'CompareAllDelta(')) or \
            not 0 < usual.find('if (g_delta.stale)') < usual.find('MarkedDelta<true>(') or 'c.stale = capture ? 0 : kStaleWhole;' not in rebase:
        print('WRONG the way into the stream, or the shadow\'s settling, is another one')
        return 1
    work = tempfile.mkdtemp(prefix='stream_draw_')
    try:
        path, exe = work + '/test.cpp', work + '/test.exe'
        with open(path, 'w', encoding='utf-8') as f:
            f.write(source)
        done = subprocess.run([cxx, '-std=c++20', '-O2', '-w', '-I', ROOT + '/app/src', '-I', ROOT + '/sdk/thirdparty/simde', path, '-o', exe,
                               *(['-static'] if os.name == 'nt' else [])], capture_output=True, text=True)
        if done.returncode:
            print(done.stderr[:5000])
            print('WRONG does not compile')
            return 1
        done = subprocess.run([exe], capture_output=True, text=True)
        print(done.stdout.strip() or 'exit code %d' % done.returncode)
        return done.returncode
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
