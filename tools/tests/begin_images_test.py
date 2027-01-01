#!/usr/bin/env python3
"""Port 1631 (renut_image_stream): a Begin*Vertices draw's device image in a ring, not in a pooled capture.

Port 1635: the draw waits in its record (WaitingImage), everything of its Begin is one function (BeginImage). Port 1760: a draw with the
state of the one that waits joins it (JoinImmediateRun). Port 1636: BeginVertices goes from its words while its device's way is kept
(KeepBeginWay, QueueBeginUsual). Port 1638: a draw of the kept way joins the one that waits by what was marked since its image (JoinByMarks):
it must join just when the whole compare would, and a change that nothing marked must be found by the whole look. The way must be gone as soon as a hook could find anything else than what it was kept for (a declaration
of the game's own, the end of the game, a step without its picture, other switches), and never lead a draw of another size, a device
that records, or one whose draw waits.

The program's own code (backend/queued.cpp: BeginImage, QueueBeginUsual, KeepBeginWay, NoPlainDraws, PausePlainDraws, QueueDeferredDraw, QueueDeferredOther, CaptureDeferred, ClearPending,
KeptReads, DeferredMap, QueueWaitingImage, QueueWaitingDraw, FlushDeferredVertices, RunImageDraw, ImageHash; backend/draw_stream.h;
guest/command_buffers.h WaitingVertices) with stand-ins around it: three devices of random bytes, draws begun, changed
behind their Begin, flushed, begun twice without a flush, given up; vertices and indices from none to more than a record takes; the
ring full and empty, off and on between two draws; dirty masks consumed by either way as the original's. At each draw (DrawStateLocked, a stand-in) the device's read bytes, the constants the two
shaders read, the vertices, the indices and the call must be the ones of its Begin (its vertices: of its flush), in the order of the pushes. First
by turns, then with the reader on a thread of its own and two threads drawing with a device each.

    python tools/tests/begin_images_test.py [queued.cpp]        (needs a host C++ compiler; skipped without)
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
#define RENUT_DRAW_STREAM_TEST  // (port 1639: a line taken over without being read is zeroes here until it is written)
#include "renut_engine/gpu/backend/draw_stream.h"
#include "renut_engine/gpu/backend/immediate_run_rule.h"
#include <algorithm>
#include <atomic>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <memory>
#include <mutex>
#include <random>
#include <thread>
#include <unordered_map>
#include <vector>
using u8 = uint8_t;
using u16 = uint16_t;
using u32 = uint32_t;
using i32 = int32_t;
using renut::gpu::DrawStream;
using renut::gpu::ImageStream;
using namespace renut::gpu;
std::atomic<int> g_fail{0};
void Check(bool ok, const char *what) {
  if (!ok && g_fail.fetch_add(1) < 10)
    std::printf("WRONG %s\n", what);
}
namespace d3d {
@D3D@
constexpr u32 kPendingWords = 5;
struct Device {  // (the masks and the ring's address lie where no draw reads)
  uint64_t m_Pending[kPendingWords], none;
  u32 m_pRing;
  u8 rest[24576 - 8 * kPendingWords - 12];
};
static_assert(offsetof(Device, m_pRing) == 0x30 && kDeviceOffsetVerticesRingEnd >= kDeviceSnapshotSize && kDeviceOffsetCommandBuffer >= kDeviceSnapshotSize);
uint64_t PendingVertexGroups(const Device *d) { return d->m_Pending[0]; }
uint64_t PendingPixelGroups(const Device *d) { return d->m_Pending[1]; }
}
@UNITS@
#define RENUT_FEW_TURNS
#define REXCVAR_GET(x) key_##x
struct Key { Key lifecycle(int) { return *this; } };
#define REXCVAR_DEFINE_BOOL(x, ...) Key defined_##x = Key()
bool key_banjo_renut_deferred_narrow = true, key_banjo_renut_deferred_narrow_poison = false, key_banjo_renut_deferred_narrow_groups = true;
namespace rex::cvar::Lifecycle { constexpr int kInitOnly = 0; }
namespace rex { template <typename F> bool LatchedFlag(std::atomic<int8_t> &, F &&f) { return f(); } }
namespace ssasr::host50 {
constexpr int H(int i) { return 100 + i; }
bool On(int) { return true; }
}
namespace banjo::renut_gpu {
std::atomic<int> g_ab_off{0};
int g_draws_counted = 0;
bool Line64Differs(const u8 *a, const u8 *b, bool) { return std::memcmp(a, b, 64) != 0; }
int g_ab_off_plain = 0;
constexpr bool TtAbOn(int) { return true; }
uint64_t ContentHash64(const void *p, size_t n) {
  uint64_t h = 1469598103934665603ull;
  for (size_t i = 0; i < n; ++i)
    h = (h ^ static_cast<const u8 *>(p)[i]) * 1099511628211ull;
  return h;
}
}
std::atomic<int> g_warned{0}, g_warnings_wanted{0};
#define RGPU_WARN(...) (++g_warned, Check(g_warned <= g_warnings_wanted, "a hash, a kept answer or a join that differs"))
std::atomic<uint64_t> g_stream_checked{0}, g_stream_differ{0};
struct ShaderCacheEntry { u32 floatConstants[8]; };
enum class RecordKind { VertexShader, PixelShader };
@CALL@
enum class SnapshotKind { Whole, Other };
struct DrawCapture {
  alignas(64) std::vector<u8> state, vertices, indices;
  std::unique_ptr<u8[]> narrow;
  DrawCall call;
  SnapshotKind snapshot = SnapshotKind::Whole;
  bool narrowed = false, staged = false;
  const ShaderCacheEntry *narrow_vs = nullptr, *narrow_ps = nullptr;
  std::vector<u8> verify;
};
struct Pool {
  std::mutex m;
  std::vector<DrawCapture *> free;
  int out = 0, taken = 0;
  DrawCapture *TakeBig() {
    std::lock_guard lock(m);
    ++out, ++taken;
    if (free.empty())
      return new DrawCapture;
    DrawCapture *c = free.back();
    free.pop_back();
    c->vertices.clear(), c->indices.clear(), c->narrowed = false;
    return c;
  }
  void Give(DrawCapture *c) {
    std::lock_guard lock(m);
    --out;
    free.push_back(c);
  }
} g_capture_pool;
struct ChainMutex {
  std::mutex m;
  struct Hold { std::lock_guard<std::mutex> l; explicit Hold(ChainMutex &c) : l(c.m) {} };
  using FastHold = Hold;
};
struct DeltaChain {
  ChainMutex mutex;
  std::atomic<d3d::Device *> device{nullptr};
  std::atomic<int8_t> skip_guard{0}, ready_inline{0};
  bool stream_verify = true, kick_notes = false;
  uint64_t vs = 0, ps = 0, whole = 0, narrowed = 0, narrowed_bytes = 0, narrowed_prefix_bytes = 0;
  std::atomic<uint64_t> plain{0};
  std::atomic<u32> usual_va{0};
  bool direct = false, holds = false;
  std::atomic<u8> joins{0};
  uint64_t always = 0;
  u32 own_word = 1;
  std::atomic<bool> direct_plain{false};  // (port 1800; port 1811: of 'usual_va')
} g_delta;
@JOINBITS@
// (begin_held_test.py's: a draw that waits in the draw stream)
constexpr u16 kWaitsHeld = 2;
void QueueBegun(u32);
bool BeginHeldOn() { return false; }
u32 QueueBeginHeld(u32, u32, u32, u32, u32, u32) { return 0; }
std::atomic<bool> g_no_plain_draws{false};
constexpr u32 kNoUsualDevice = 0;
constexpr uint64_t PlainWord(u32 device_va, u32 waiting_slot) { return device_va | uint64_t(waiting_slot) << 32; }
bool key_renut_index_copy_at_draw = false;
struct { bool copy_ahead = true, index_ahead = true, begins_usual = true, inline_rc = false; } g_host_round;
struct DrawHot { bool stack_fast = true, inline_ok = true; std::atomic<u32> note_last{0}; } g_draw_hot;
struct { std::atomic<u32> waiting{0}; } g_callback_line;
using renut::gpu::LoadWord;
namespace native {
struct SetterHot { u32 dev_va = 0, dev_slot = 0; } g_setter_hot;
@TOUCH@
TouchSlot g_touch[16];
u32 g_log_slot = ~0u;
uint64_t g_log_raw = 0;
u32 TouchSlotOf(u32 va) { return va; }
uint64_t TagChunks(uint64_t states, uint64_t fetch, uint64_t misc, bool = false) { return states * 3 | fetch << 7 | misc; }
}
struct {  // the layout guard: what it was shown
  uint64_t vs = 0, ps = 0;
  void Fold(const void *, uint64_t v, uint64_t p) { vs |= v, ps |= p; }
} g_layout_guard;
void MarkUnmarkedGroups(d3d::Device *) {}  // (none configured)
// The touch bits: a chunk of the device that draws read each, in their order (the program's own table is delta_write_test's and others').
constexpr u32 ChunkOfBit(u32 bit) {
  for (u32 at = kDeltaUnreadEnd; at < d3d::kDeviceSnapshotSize; at += kDeltaUnitBytes)
    if (!(at >= kDeltaVertexF && at < kDeltaTailBegin) && !(at >= kDeltaPrivateUnreadBegin && at < kDeltaPrivateUnreadEnd) && !bit--)
      return at;
  return 0;
}
constexpr uint64_t kReadTouchBits = [] {
  uint64_t bits = 0;
  for (u32 b = 0; b < 64; ++b)
    bits |= uint64_t(ChunkOfBit(b) != 0) << b;
  return bits;
}();
// The own declaration's (port 601): the chunk of the declaration's word, and one more.
constexpr uint64_t kOwnDeclarationBits = [] {
  uint64_t bits = uint64_t(1) << 5;
  for (u32 b = 0; b < 64; ++b)
    if (const u32 at = ChunkOfBit(b); at && d3d::kDeviceOffsetVertexDeclaration - at < 64)
      bits |= uint64_t(1) << b;
  return bits;
}();
static_assert(std::popcount(kOwnDeclarationBits) == 2);
uint64_t DifferingChunks(uint64_t bits, const u8 *a, const u8 *b, bool) {
  Check(!(bits & ~kReadTouchBits), "chunks that draws read");
  uint64_t differ = 0;
  for (; bits; bits &= bits - 1) {
    const u32 at = ChunkOfBit(std::countr_zero(bits));
    differ |= uint64_t(std::memcmp(a + at, b + at, std::min(64u, d3d::kDeviceSnapshotSize - at)) != 0) << std::countr_zero(bits);
  }
  return differ;
}
// Byte 'at' of the device changed by the game: what marks it (native::g_touch by a setter's mark or a tag, or a dirty constant group).
void MarkByte(u32 va, u32 at, std::mt19937_64 &rng);
@WAITING@
WaitingVertices g_vertices_waiting[64];
u32 VerticesWaitingSlot(u32 va) { return (va * 2654435761u) >> 26; }
@NONEIN@
@MAP@
constexpr u32 kDevices = 3;
alignas(128) d3d::Device g_devices[kDevices];
constexpr u32 kScratchVa = 0x1000;  // (+ the device's address: its scratch memory)
u8 *g_scratch_at[kDevices + 1];
template <typename T> T *GuestPtr(u32 va) {
  return va > kScratchVa ? reinterpret_cast<T *>(g_scratch_at[va - kScratchVa]) : va ? reinterpret_cast<T *>(&g_devices[va - 1]) : nullptr;
}
ShaderCacheEntry g_shaders[40];
// (the registry's look-ups are other tests': a shader's address here is 1 + its number, 0 none, 999 a shader nobody knows. The device
// has it as the game writes it, the high byte first, and it is read by the real ShaderWord: port 1638 swapped its answer once more,
// which a ShaderWord and a ShaderRecordAt made up here agreed with, and in the game no draw joined another)
u32 GetWord(const u8 *at) { return u32(at[0]) << 24 | u32(at[1]) << 16 | u32(at[2]) << 8 | at[3]; }
void PutWord(u8 *at, u32 word) { at[0] = u8(word >> 24), at[1] = u8(word >> 16), at[2] = u8(word >> 8), at[3] = u8(word); }
@SHADERWORD@
bool AskShaderRecord(u32) { return true; }
struct ShaderRecord { const ShaderCacheEntry *entry; struct { u8 reads_vertex_id; } draw_summary; } g_records[40];
const ShaderRecord *ShaderRecordAt(u32 va, RecordKind) {
  Check(va <= 40 || va == 999, "a look for a shader at an address that the device does not have");
  return va && va <= 40 ? &g_records[va - 1] : nullptr;
}
const ShaderCacheEntry *const kEntryUnknown = reinterpret_cast<const ShaderCacheEntry *>(uintptr_t(1));
const ShaderCacheEntry *ShaderEntryOf(u32 va, RecordKind kind) {
  return va && va <= 40 ? &g_shaders[va - 1] : !va && kind == RecordKind::PixelShader ? nullptr : kEntryUnknown;
}
@READS@
const ShaderReads *ShaderReadsOf(const u8 *device, u32 offset, RecordKind kind, ShaderReads &kept) {
  const ShaderCacheEntry *const entry = ShaderEntryOf(ShaderWord(device, offset), kind);
  if (entry == kEntryUnknown)
    return nullptr;
  if (!entry)
    return &kReadsNothing;
  if (kept.entry != entry)
    FindShaderReads(entry, kept);
  return &kept;
}
bool StackSurfaceBound(const u8 *bytes) { return bytes[d3d::kDeviceOffsetRenderTargets] == 0x70; }
void StackHeadersFast(const u8 *, DrawCapture *) {}
struct { int count; } g_no_headers;
@CLEAR@
bool DeltasVerifyOn() { return false; }
void SasrtNoteKickStreams(const u8 *) { Check(false, "the kicks' notes are off"); }
DrawCapture *Capture(u32, const DrawCall &) { return nullptr; }  // (no vertex shader: no draw)
void NoteDrawer(u32) {}
void FlushDeferredVertices(u32 va);
const DrawHot &HookFirstLooks(u32 va) { FlushDeferredVertices(va); return g_draw_hot; }
void UsualLooksOther(u32 va) { FlushDeferredVertices(va); }
void AskDeferredDraw(u32) {}
@CALLWRITER@
@RECORDS@
bool DeltasOn() { return true; }
bool DeferredChainOn() { return false; }
@IMAGE@
int g_owned = 0, g_read_first = 0, g_lines_asked = 0;  // (images made with their lines taken over unread, not, and with the lines to come asked for)
@KEPT@
bool QueueDeferredChain(u32, const DrawCall &, const DeferredDraw &) { return false; }
enum GrowSite { kGrowDeferred, kGrowDeferredIndices };
void CopyIntoCapture(std::vector<u8> &to, const u8 *from, u32 n, GrowSite, u32, bool) { to.assign(from, from + n); }

// What each draw must see: its Begin's device, its flush's vertices.
struct Want {
  u32 device;
  std::vector<u8> bytes, vertices, indices;
  uint64_t vs = 0, ps = 0;
  DrawCall call;
};
std::unique_ptr<Want> g_begun[kDevices], g_begun_later;  // the device's waiting draw
std::mutex g_order;
std::deque<std::pair<void *, std::unique_ptr<Want>>> g_ring;  // the render thread's ring
thread_local u32 t_device = 0;                                 // whose waiting draw is being flushed
const Want *g_now = nullptr;
int g_images = 0, g_pooled = 0;
std::atomic<uint64_t> g_hashed_images{0};
int g_own_joined = 0, g_early_joined = 0, g_by_callbacks = 0;  // port 1891: with the device's own declaration, before the first plain draw
int g_by_marks = 0, g_apart = 0, g_asked = 0;  // of the draws behind a waiting one: joined by the marks, told to be another state, left to the general way
struct PlainWay {  // (the word that names a device, whichever of the two forms it has)
  operator uint64_t() const {
    const u32 va = g_delta.usual_va;
    return !g_delta.direct ? uint64_t(g_delta.plain) : g_delta.direct_plain ? PlainWord(va, VerticesWaitingSlot(va)) : 0;
  }
  void operator=(uint64_t word) const {
    if (g_delta.direct)
      g_delta.direct_plain = word != 0;
    else
      g_delta.plain = word;
  }
};
PlainWay Word() { return {}; }
int g_records_seen = 0;  // (a device's plain draws brought back behind a recording)
std::atomic<int> g_joined{0}, g_unknown{0};

void RunCaptureItem(void *) {}
struct { u8 v[1]; } g_unused;
namespace render_thread {
std::atomic<u32> g_unseen_device{0};
u32 UnseenDevice() { return g_unseen_device.load(std::memory_order_relaxed); }
constexpr u32 kNarrowedImageBytes = 255 * 64;
bool RingNarrowLinesOn() { return true; }
void Push(void *item) {
  std::lock_guard lock(g_order);
  Check(g_begun[t_device] != nullptr, "a push for a draw that waited");
  g_ring.emplace_back(item, std::move(g_begun[t_device]));
}
void QueuePrefetchedPlain(const void *a, const void *b, void (*fn)(void *), void *item, u32 bytes) {
  Check(a == item && fn == &RunCaptureItem && bytes == kNarrowedImageBytes && (uintptr_t(item) & ~uintptr_t(3)) == uintptr_t(b) &&
        !(uintptr_t(b) & 63), "the push's words");
  g_hashed_images += static_cast<const ImageDraw *>(b)->end & kHashed;
  Push(item);
}
}
void QueueCapture(DrawCapture *c) { render_thread::Push(c); }
void WholeForDraw(const u8 *) {}
void NarrowCheckLocked(const ShaderCacheEntry *vs, const ShaderCacheEntry *ps, const u8 *device) {
  u32 v, p;
  v = GetWord(device + d3d::kDeviceOffsetVertexShader);
  p = GetWord(device + d3d::kDeviceOffsetPixelShader);
  Check(v && vs == &g_shaders[v - 1] && ps == (p ? &g_shaders[p - 1] : nullptr), "the shaders the image was narrowed for");
}
void SetReplayStackHeaders(const void *h) { Check(!h, "no headers with an image"); }
void CountImmediateDraw() { ++banjo::renut_gpu::g_draws_counted; }
void ClearChainHint() {}
bool Read(const Want &w, u32 i) {  // whether the draw reads byte i of its device
  const bool constant = i >= kDeltaVertexF && i < kDeltaTailBegin;
  const u32 group = constant ? ((i - kDeltaVertexF) / 64) % 64 : 0;
  return constant ? ((i < kDeltaPixelF ? w.vs : w.ps) >> group) & 1
                  : i >= kDeltaUnreadEnd && !(i >= kDeltaPrivateUnreadBegin && i < kDeltaPrivateUnreadEnd);
}
void DrawStateLocked(const u8 *device, const DrawCall &call, const void *) {
  const Want &w = *g_now;
  bool same = true;
  for (u32 i = 0; i < d3d::kDeviceSnapshotSize; ++i)
    same = same && (device[i] == w.bytes[i] || !Read(w, i));
  Check(same, "the device is its Begin's");
  Check(call.primitive == w.call.primitive && call.count == w.call.count && call.up_stride == w.call.up_stride && call.indexed == w.call.indexed,
        "the call");
  Check(w.vertices.empty() ? !call.up_vertices : call.up_vertices && !std::memcmp(call.up_vertices, w.vertices.data(), w.vertices.size()), "the vertices");
  Check(w.indices.empty() ? !call.up_indices : call.up_indices && !std::memcmp(call.up_indices, w.indices.data(), w.indices.size()), "the indices");
}
@CAPTURE@
std::atomic<uint64_t> g_deferred_vertex_bytes{0}, g_deferred_vertex_draws{0};
bool CallbacksWaitingNone() { return true; }
u32 g_callback_draws = 0;  // port 1891: the device that a callback of the game calls Direct3D with, once
void RunReadyCallbacks() {
  if (const u32 va = std::exchange(g_callback_draws, 0u))
    FlushDeferredVertices(va);
}
u32 RawWord(const u8 *at) { u32 w; std::memcpy(&w, at, 4); return w; }
bool key_renut_merge_immediate_draws = true;
std::atomic<uint64_t> g_immediate_joined{0}, g_joined_by_marks{0}, g_joins_checked{0};
std::atomic<bool> g_join_marks_failed{false};
@REFUSALS@
void QueueBegun(u32) { Check(false, "no draw waits in the draw stream here"); }
@QUEUE@
@KEEPPLAIN@
@NOPLAIN@
void FlushRecordedVertices(u32) {}
bool NoneDeferred(u32 va) {  // (FlushDeferredVertices before the first draw)
  QueueWaitingImage(va);
  return DeferredOf(va).load() == 0;
}
void QueueWaitingChainDraw(u32) {}
@FLUSH@
@RUN@
void FlushDeferredVertices(u32 va) {
  t_device = va - 1;
  FlushDevice(va);
}
// The render thread: the next item, as RunCaptureItem tells an image from a capture. False: none.
bool RunNext() {
  std::pair<void *, std::unique_ptr<Want>> item;
  {
    std::lock_guard lock(g_order);
    if (g_ring.empty()) {
      g_image_stream.RowDone();  // (port 1817: the reader has nothing more to read for now)
      return false;
    }
    item = std::move(g_ring.front());
    g_ring.pop_front();
  }
  g_now = item.second.get();
  const uintptr_t arg = uintptr_t(item.first);
  if (arg & kImageTag) {
    ++g_images;
    Check(g_now->bytes[d3d::kDeviceOffsetRenderTargets] != 0x70, "a surface of the stack: a capture, which has its headers");
    RunImageDraw(*reinterpret_cast<const ImageDraw *>(arg & ~kImageTag));
  } else {
    ++g_pooled;
    auto *c = static_cast<DrawCapture *>(item.first);
    DrawCall call = c->call;
    if (!c->vertices.empty())
      call.up_vertices = c->vertices.data();
    if (!c->indices.empty())
      call.up_indices = c->indices.data();
    DrawStateLocked(c->narrow.get(), call, nullptr);
    g_capture_pool.Give(c);
  }
  return true;
}
// BeginVertices as its hook has it (d3d/hooks/draw.cpp), with the looks of its own way: 'usual' is what they find. The scratch of a device is
// told by its address: here it stands for the test's vector.
constexpr u32 kScratchBytes = 32768;
std::atomic<bool> g_own_declaration{false};
std::atomic<int> g_by_words{0}, g_other_way{0};
void RefreshBegins() {  // RefreshDrawHot's end
@REFRESH@
}
bool Usual(u32 va) { return !g_own_declaration && !g_no_plain_draws && render_thread::UnseenDevice() != va; }
u32 BeginHook(u32 va, u32 primitive, u32 count, u32 stride) {
  const uint64_t bytes = uint64_t(count) * stride;
  const bool waits = g_vertices_waiting[VerticesWaitingSlot(va)].image.load() != 0;
  u32 end;
  std::memcpy(&end, reinterpret_cast<u8 *>(&g_devices[va - 1]) + d3d::kDeviceOffsetVerticesRingEnd, 4);
  if (const u32 scratch = QueueBeginUsual(va, primitive, count, stride)) {
    Check(Usual(va) && bytes && bytes <= kScratchBytes && scratch == kScratchVa + va && !waits &&
          !RecordsNow(reinterpret_cast<const u8 *>(&g_devices[va - 1])), "a draw by its words is a usual one");
    std::memcpy(&end, reinterpret_cast<u8 *>(&g_devices[va - 1]) + d3d::kDeviceOffsetVerticesRingEnd, 4);
    Check(end == g_devices[va - 1].m_pRing, "the end of the ring is noted");
    ++g_by_words;
    return scratch;
  }
  u32 now;
  std::memcpy(&now, reinterpret_cast<u8 *>(&g_devices[va - 1]) + d3d::kDeviceOffsetVerticesRingEnd, 4);
  Check(now == end, "nothing done for a draw that is not by its words");
  if (!bytes || bytes > kScratchBytes)
    return 0;
  ++g_other_way;
  if (Usual(va))
    KeepBeginWay(va, kScratchVa + va, kScratchBytes);
  DrawCall call;
  call.primitive = primitive, call.count = call.up_vertex_count = count, call.up_stride = stride, call.up_vertices = GuestPtr<const u8>(kScratchVa + va);
  QueueDeferredDraw(va, call, call.up_vertices, u32(bytes), nullptr, 0);
  return kScratchVa + va;
}
bool JoinsTold(u32 va) { return g_delta.joins && native::g_setter_hot.dev_va == va; }  // (port 1891: with or without the usual way)
// One hook of the game's with device 'd' (its scratch memory: 'scratch').
void Hook(u32 d, std::mt19937_64 &rng, std::vector<u8> &scratch, bool whole_sizes) {
  const u32 va = d + 1;
  d3d::Device &device = g_devices[d];
  u8 *const bytes = reinterpret_cast<u8 *>(&device);
  FlushDeferredVertices(va);  // (every hook does; the vertices are complete now)
  for (int k = 0; k < 6; ++k)
    bytes[rng() % d3d::kDeviceSnapshotSize] = u8(rng());
  bytes[d3d::kDeviceOffsetRenderTargets] = rng() % 40 ? 0x40 : 0x70;  // (a surface of the stack now and then)
  // (a few shaders, many now and then: more than are kept; one that nobody knows)
  const bool many = rng() % 5 == 0;
  const u32 vs = 1 + rng() % (many ? 40 : 6), ps = rng() % (many ? 41 : 7);
  if (rng() % 50 == 0) {  // no vertex shader the registry knows: no draw at all here (Capture)
    const u32 none = rng() % 2 ? 0 : 999;
    PutWord(bytes + d3d::kDeviceOffsetVertexShader, none);
    PutWord(bytes + d3d::kDeviceOffsetPixelShader, ps);
    const uint64_t was = device.m_Pending[2];
    QueueDeferredDraw(va, DrawCall{}, scratch.data(), 0, nullptr, 0);
    Check(device.m_Pending[2] == was && LoadWord(DeferredOf(va)) == 0, "nothing of a draw that is none");
    return;
  }
  PutWord(bytes + d3d::kDeviceOffsetVertexShader, vs);
  PutWord(bytes + d3d::kDeviceOffsetPixelShader, ps);
  u32 n = rng() % 20 == 0 ? 0 : whole_sizes && rng() % 30 == 0 ? u32(rng() % 30000) : u32(rng() % 700);
  const u32 ni = rng() % 3 ? 0 : u32(rng() % 200);
  auto want = std::make_unique<Want>();
  want->device = d;
  want->call.primitive = u32(rng() % 14), want->call.count = u32(rng()), want->call.up_stride = u32(rng() % 64), want->call.indexed = ni != 0;
  if (!ni && rng() % 2)  // (vertices as a list of primitives has them: such a draw may be joined)
    want->call.primitive = 13, want->call.up_stride = 16, want->call.count = 12 * u32(1 + rng() % 3), n = want->call.count * 16;
  // By BeginVertices: its size is its count times its stride, none and past the scratch now and then.
  const bool by_hook = !ni && rng() % 3 != 0;
  if (by_hook && !(want->call.primitive == 13 && n == want->call.count * 16)) {
    want->call.up_stride = 1 + u32(rng() % 60);
    if (rng() % 60 == 0)
      n = kScratchBytes - 100 + u32(rng() % 200);
    want->call.count = n / want->call.up_stride;
    n = want->call.count * want->call.up_stride;
  }
  want->call.up_vertices = scratch.data();
  want->bytes.assign(bytes, bytes + d3d::kDeviceSnapshotSize);
  ShaderReads r;
  FindShaderReads(&g_shaders[vs - 1], r), want->vs = r.groups;
  want->ps = ps ? (FindShaderReads(&g_shaders[ps - 1], r), r.groups) : 0;
  const uint64_t first_vs = want->vs, first_ps = want->ps;
  scratch.assign(60000, 0xCD);
  g_scratch_at[va] = scratch.data();
  // The dirty masks: what they were is the chain's (its own device's), the guard's and the marks', and they are 0 behind the draw.
  uint64_t was[5];
  for (uint64_t &w : was)
    w = rng() % 3 ? 0 : uint64_t(1) << (rng() % 64);
  std::memcpy(device.m_Pending, was, sizeof(was));
  uint64_t chain_vs = 0, chain_ps = 0, marks = 0;
  if (whole_sizes) {  // (by turns)
    chain_vs = g_delta.vs, chain_ps = g_delta.ps, marks = native::g_touch[va].chunks | native::g_touch[va].before;
    g_layout_guard.vs = g_layout_guard.ps = 0;
  }
  const bool given_up = !by_hook && rng() % 50 == 0;
  const DrawCall call = want->call;
  if (by_hook) {
    if (rng() % 16 == 0) {  // while it records: not here, nor a plain draw (port 1637: the kept words say it, not the device)
      const u32 list = 1u << (rng() % 32), none = 0;
      const u32 other = 1 + va % kDevices;
      const uint64_t others_way = u32(g_waiting_image.way) == other ? g_waiting_image.way.load() : 0;
      const u32 usual_was = g_delta.usual_va;
      if (whole_sizes) {
        g_delta.usual_va = rng() % 3 ? va : rng() % 2 ? other : kNoUsualDevice;
        g_delta.direct = rng() % 4 == 0;  // (port 1800: no render thread, the word is the other one)
        g_delta.plain = 0, g_delta.direct_plain = false;
        Word() = g_delta.usual_va && rng() % 4 ? PlainWord(g_delta.usual_va, VerticesWaitingSlot(g_delta.usual_va)) : 0;
      }
      const uint64_t plain = Word();
      std::memcpy(bytes + d3d::kDeviceOffsetCommandBuffer, &list, 4);
      PlainDrawsWhileRecording(va, true);
      Check(!QueueBeginUsual(va, call.primitive, call.count, call.up_stride), "a device that records");
      KeepBeginWay(va, kScratchVa + va, kScratchBytes);
      Check(!QueueBeginUsual(va, call.primitive, call.count, call.up_stride), "nor is its way kept while it does");
      if (whole_sizes) {
        Check(u32(g_delta.plain) != va && u32(Word()) != va, "no plain draw of a device that records");
        Check(u32(plain) == va || Word() == plain, "another device's plain draws stay");
        Check(!others_way || g_waiting_image.way == others_way, "and its BeginVertices");
        key_renut_index_copy_at_draw = rng() % 8 == 0;
        KeepPlainWord(g_delta, va, bytes);  // (as a rebase would)
        Check(g_delta.plain == kNoUsualDevice && !g_delta.direct_plain, "nor is its word kept while it does");
        Word() = u32(plain) == va ? 0 : plain;
      }
      std::memcpy(bytes + d3d::kDeviceOffsetCommandBuffer, &none, 4);
      PlainDrawsWhileRecording(va, false);
      if (whole_sizes) {
        const bool back = g_delta.usual_va == va && render_thread::UnseenDevice() != va;
        Check(!g_delta.direct || g_delta.plain == kNoUsualDevice, "without a render thread the plain word names no device");
        Check(Word() == (!back ? u32(plain) == va ? 0 : plain
                                      : g_no_plain_draws || key_renut_index_copy_at_draw ? 0 : PlainWord(va, VerticesWaitingSlot(va))),
              "behind it the plain draws are as the usual way says");
        g_records_seen += back && Word();
        g_delta.direct = false;
        g_delta.direct_plain = false;
        key_renut_index_copy_at_draw = false;
        g_delta.usual_va = usual_was;
      }
    }
    device.m_pRing = u32(rng());
    const u32 at = BeginHook(va, call.primitive, call.count, call.up_stride);
    Check(at == (n && n <= kScratchBytes ? kScratchVa + va : 0), "the hook's answer");
    if (!at) {
      std::memset(device.m_Pending, 0, sizeof(was));
      return;
    }
  } else
    QueueDeferredDraw(va, call, given_up ? nullptr : scratch.data(), n, ni ? scratch.data() + 32768 : nullptr, ni);
  bool zero = true;
  for (const uint64_t w : device.m_Pending)
    zero = zero && w == 0;
  Check(zero, "the dirty masks are consumed");
  if (whole_sizes) {
    const bool own = g_delta.device.load() == &device, guard = !g_delta.skip_guard.load();
    Check(g_delta.vs == (chain_vs | (own ? was[0] : 0)) && g_delta.ps == (chain_ps | (own ? was[1] : 0)), "the chain has its device's constant groups");
    const native::TouchSlot &slot = native::g_touch[va];
    Check((slot.chunks | slot.before) == (marks | native::TagChunks(was[2], was[3], was[4])), "the tags' chunks are marked");
    if (g_waiting_image.device == va)
      ++(g_image_stream.OwnsLines() ? g_owned : g_image_stream.AsksLines() ? g_lines_asked : g_read_first);  // (ports 1639, 1874)
    if (g_waiting_image.device == va)
      Check(!!(reinterpret_cast<const ImageDraw *>(g_image_stream.Begun())->hash & kByMarks) == JoinsTold(va) && (!JoinsTold(va) || !slot.chunks),
            "and what comes behind the image is told apart from them where the marks are trusted");
    if (g_waiting_image.device == va)
      Check(!!(reinterpret_cast<const ImageDraw *>(g_image_stream.Begun())->hash & kEarlyImage) == (JoinsTold(va) && g_delta.usual_va != va),
            "an image before the frame's first plain draw says so");
    Check(!guard || (g_layout_guard.vs == was[0] && g_layout_guard.ps == was[1]), "the layout guard saw the masks");
    if (rng() % 4 == 0)
      g_delta.vs = g_delta.ps = 0, (void)native::TakeMarks(native::g_touch[va]);  // (the chain's next draw)
  }
  if (given_up)
    return;
  for (u32 i = 0; i < n; ++i)  // the game writes its vertices behind the Begin
    scratch[i] = u8(rng());
  for (u32 i = 0; i < ni; ++i)
    scratch[32768 + i] = u8(rng());
  want->vertices.assign(scratch.begin(), scratch.begin() + n);
  want->indices.assign(scratch.begin() + 32768, scratch.begin() + 32768 + ni);
  g_begun[d] = std::move(want);
  // More draws like it, with no hook between: one joins when the device is the same in all that is read, whatever else has changed.
  for (int more = rng() % 2 ? 0 : 1 + int(rng() % 5); more > 0; --more) {
    for (int k = int(rng() % 3); k > 0; --k) {  // (the marks say more than there is: a byte written that is as it was)
      const u32 at = u32(rng() % d3d::kDeviceSnapshotSize);
      if (at < sizeof(device.m_Pending) || (at & ~3u) == offsetof(d3d::Device, m_pRing))
        continue;
      if ((at & ~3u) == d3d::kDeviceOffsetVertexShader || (at & ~3u) == d3d::kDeviceOffsetPixelShader) {  // (another one that is known)
        const u32 other = 1 + rng() % 6;
        PutWord(bytes + (at & ~3u), other);
      } else {
        bytes[at] ^= u8(rng() % 3 == 0);
      }
      MarkByte(va, at, rng);
    }
    if (g_delta.own_word != 1 && rng() % 24 == 0)  // (SetFVF: the device's own declaration, with no mark)
      std::memcpy(bytes + d3d::kDeviceOffsetVertexDeclaration, &g_delta.own_word, 4);
    if (by_hook && rng() % 100 == 0) {  // a vertex shader nobody knows: the one that waits is queued as it was, and this one is no draw
      const u32 none = 999;
      PutWord(bytes + d3d::kDeviceOffsetVertexShader, none);
      MarkByte(va, d3d::kDeviceOffsetVertexShader, rng);
      const u32 seen = QueueBeginUsual(va, 13, 12, 16);
      if (!seen) {
        DrawCall unknown;
        unknown.primitive = 13, unknown.count = unknown.up_vertex_count = 12, unknown.up_stride = 16;
        unknown.up_vertices = GuestPtr<const u8>(kScratchVa + va);
        Check(!JoinImmediateRun(va, unknown, 192, 32768), "a draw without a known shader joins none");
        QueueDeferredDraw(va, unknown, unknown.up_vertices, 192, nullptr, 0);
      }
      Check((!seen || seen == kScratchVa + va) && !g_begun[d] && LoadWord(DeferredOf(va)) == 0 &&
            !g_vertices_waiting[VerticesWaitingSlot(va)].image.load(), "a draw without a known shader behind one that waits");
      ++g_unknown;
      return;
    }
    Want &w = *g_begun[d];
    DrawCall next;
    next.primitive = rng() % 8 ? w.call.primitive : u32(rng() % 14), next.up_stride = rng() % 8 ? w.call.up_stride : 16;
    next.count = rng() % 50 ? 12 * u32(1 + rng() % 3) : 0xFFFFu, next.up_vertex_count = next.count;
    const u32 size = next.count * next.up_stride, was_n = u32(w.vertices.size());
    u32 vs_first;  // (the shader of the one that waits, which need not be the first draw's)
    vs_first = GetWord(w.bytes.data() + d3d::kDeviceOffsetVertexShader);
    const bool waits = g_vertices_waiting[VerticesWaitingSlot(va)].image.load() != 0;
    bool same = true;
    for (u32 i = kDeltaUnreadEnd; i < d3d::kDeviceSnapshotSize; ++i)
      same = same && (bytes[i] == w.bytes[i] || !Read(w, i));
    const bool joins = waits && same && next.primitive == w.call.primitive && next.up_stride == w.call.up_stride && w.indices.empty() && was_n &&
                       RunListVertices(next.primitive) && next.up_stride && next.up_stride % 4 == 0 && next.count % RunListVertices(next.primitive) == 0 &&
                       w.call.count % RunListVertices(next.primitive) == 0 && uint64_t(w.call.count) * w.call.up_stride == was_n &&
                       w.call.count + next.count <= kRunMostVertices && was_n + size <= kImageUpMost && !g_records[vs_first - 1].draw_summary.reads_vertex_id;
    u32 at = 0;
    bool joined = false;
    if (waits && by_hook) {  // by the hook's own way
      uint64_t masks[5];
      std::memcpy(masks, device.m_Pending, sizeof(masks));
      const u8 joins_was = g_delta.joins;
      const native::SetterHot hot_was = native::g_setter_hot;
      if (whole_sizes && va == 1 && !joins_was && rng() % 2)  // (the marks are trusted, but were not when the image was made)
        g_delta.joins = kJoinMarks | kJoinKept, native::g_setter_hot = {1, 1};
      else if (whole_sizes && rng() % 16 == 0)  // (another device's first draw between them)
        native::g_setter_hot = {1 + va % kDevices, 1 + va % kDevices};
      // (by turns alone: with two threads the record begun last may be the other's, and its place is only read by whoever has it)
      const bool by_marks = whole_sizes && reinterpret_cast<const ImageDraw *>(g_image_stream.Begun())->hash & kByMarks;
      const bool own = RawWord(bytes + d3d::kDeviceOffsetVertexDeclaration) == g_delta.own_word, kept = g_delta.joins & kJoinKept;
      const bool words = u32(g_waiting_image.way) == va && size && size <= kScratchBytes;  // (else JoinByMarks is not asked)
      if (whole_sizes && words && kept && g_callback_line.waiting && rng() % 16 == 0) {  // a callback calls Direct3D: the draw that waits is queued
        g_callback_draws = va;
        const u32 none = QueueBeginUsual(va, next.primitive, next.count, next.up_stride);
        Check(!none && !g_callback_draws && !g_begun[d] && VerticesWaitingNoneIn(VerticesWaitingSlot(va)), "a callback has queued the draw that waits");
        g_delta.joins = joins_was, native::g_setter_hot = hot_was;
        ++g_by_callbacks;
        return;
      }
      const bool marked = g_image_stream.marked,
                 told = words && JoinsTold(va) && by_marks && (kept || (!g_callback_line.waiting && !own));
      device.m_pRing = u32(rng());
      u32 end_was, end_now;
      std::memcpy(&end_was, bytes + d3d::kDeviceOffsetVerticesRingEnd, 4);
      if (whole_sizes)
        g_image_stream.marked = rng() % 2 != 0;
      const uint64_t whole = g_joins_checked;
      const u32 seen = QueueBeginUsual(va, next.primitive, next.count, next.up_stride);
      if (whole_sizes)
        Check(!g_image_stream.marked || g_joins_checked == whole + (told && joins), "with the verify every join is looked at whole");
      g_image_stream.marked = marked;
      if (whole_sizes) {
        g_delta.joins = joins_was, native::g_setter_hot = hot_was;
        g_own_joined += seen && own && g_begun[d];
        g_early_joined += seen && g_begun[d] && g_delta.usual_va != va;
      }
      std::memcpy(&end_now, bytes + d3d::kDeviceOffsetVerticesRingEnd, 4);
      Check(end_now == (seen ? device.m_pRing : end_was), "the end of the ring is noted for a draw that is taken here");
      Check(!whole_sizes || told == (seen != 0), "answered here if the way is kept and the marks are told apart");
      if (seen && g_begun[d]) {
        at = seen - (kScratchVa + va), joined = true;
        ++g_by_marks;
        Check(!std::memcmp(masks, device.m_Pending, sizeof(masks)), "the dirty masks are left for whoever takes them");
      } else if (seen) {  // another state: the first one is queued as it was, and this one waits
        ++g_apart;
        Check(!joins, "a draw that could have joined");
        Check(seen == kScratchVa + va, "a draw of its own");
        g_begun[d] = std::make_unique<Want>();
        Want &n = *g_begun[d];
        n.device = d, n.call = next, n.call.up_vertices = scratch.data();
        n.bytes.assign(bytes, bytes + d3d::kDeviceSnapshotSize);
        u32 vs_now, ps_now;
        vs_now = GetWord(bytes + d3d::kDeviceOffsetVertexShader), ps_now = GetWord(bytes + d3d::kDeviceOffsetPixelShader);
        FindShaderReads(&g_shaders[vs_now - 1], r), n.vs = r.groups;
        n.ps = ps_now ? (FindShaderReads(&g_shaders[ps_now - 1], r), r.groups) : 0;
        for (u32 i = 0; i < size; ++i)
          scratch[i] = u8(rng());
        n.vertices.assign(scratch.begin(), scratch.begin() + size);
        continue;
      } else {
        ++g_asked;
        Check(!std::memcmp(masks, device.m_Pending, sizeof(masks)) && g_begun[d], "nothing done for a draw that is not told here");
      }
    }
    if (!joined && !(at = JoinImmediateRun(va, next, size, 32768)))
      continue;
    ++g_joined;
    Check(joins && at == was_n, "a draw that joins is like the one that waits");
    Check(at + size <= 32768, "with room");
    w.call.count += next.count;
    for (u32 i = 0; i < size; ++i)
      scratch[at + i] = u8(rng());
    w.vertices.assign(scratch.begin(), scratch.begin() + at + size);
  }
  const auto first_again = [&](Want &w) {  // the Begin of above once more, its vertices whatever the scratch has now
    w.call = call, w.vs = first_vs, w.ps = first_ps;
    w.vertices.assign(scratch.begin(), scratch.begin() + n);
    w.indices.assign(scratch.begin() + 32768, scratch.begin() + 32768 + ni);
    w.bytes.assign(bytes, bytes + d3d::kDeviceSnapshotSize);
  };
  for (int k = 0; k < 20; ++k)  // and changes the device behind it too
    bytes[kDeltaUnreadEnd + rng() % (d3d::kDeviceSnapshotSize - kDeltaUnreadEnd)] ^= u8(rng());
  if (rng() % 10 == 0 && DeferredOf(va).load()) {  // a capture put in the place of one that waits: it replaces the first
    PutWord(bytes + d3d::kDeviceOffsetVertexShader, vs);
    PutWord(bytes + d3d::kDeviceOffsetPixelShader, ps);
    DeferredDraw draw{nullptr, scratch.data(), n, ni ? scratch.data() + 32768 : nullptr, ni}, old;
    {
      const ChainMutex::Hold chain(g_delta.mutex);  // (as QueueDeferredOther)
      draw.capture = CaptureDeferred(va, call, true, g_draw_hot);
    }
    first_again(*g_begun[d]);
    const ChainMutex::Hold lock(g_deferred_mutex);
    Check(g_deferred.Put(va, draw, old), "it replaces");
    g_capture_pool.Give(old.capture);
  } else if (whole_sizes && rng() % 20 == 0) {  // a second Begin without a hook between: both are drawn, the first with its vertices
    g_begun_later = std::make_unique<Want>(*g_begun[d]);
    PutWord(bytes + d3d::kDeviceOffsetVertexShader, vs);
    PutWord(bytes + d3d::kDeviceOffsetPixelShader, ps);
    first_again(*g_begun_later);  // (without those that joined the first)
    QueueDeferredDraw(va, call, scratch.data(), n, ni ? scratch.data() + 32768 : nullptr, ni);
    g_begun[d] = std::move(g_begun_later);
  }
}
void MarkByte(u32 va, u32 at, std::mt19937_64 &rng) {
  d3d::Device &device = g_devices[va - 1];
  const bool word = at - d3d::kDeviceOffsetVertexDeclaration < 4;
  if (word)  // (another declaration: a setter's; what SetFVF wrote into the device's own before that has no mark either)
    native::g_touch[va].chunks |= kOwnDeclarationBits;
  const bool own = RawWord(reinterpret_cast<const u8 *>(&device) + d3d::kDeviceOffsetVertexDeclaration) == g_delta.own_word;
  if (at >= kDeltaVertexF && at < kDeltaTailBegin) {
    const u32 group = (at - kDeltaVertexF) / 64;
    device.m_Pending[group / 64] |= (uint64_t(1) << 63) >> (group % 64);
    return;
  }
  for (u32 b = 0; b < 64; ++b)
    if (const u32 chunk = ChunkOfBit(b); chunk && at - chunk < 64) {
      if (g_delta.always >> b & 1)  // (known to change with no mark)
        return;
      if (own && (kOwnDeclarationBits >> b & 1) && rng() % 2)  // (SetFVF's)
        return;
      if (rng() % 2)
        native::g_touch[va].chunks |= uint64_t(1) << b;
      else
        device.m_Pending[4] |= uint64_t(1) << b;  // (a tag, by the stand-in's TagChunks)
    }
}
int main() {
  std::mt19937_64 rng(1631);
  for (auto &s : g_shaders)
    for (u32 &w : s.floatConstants)
      w = rng() % 3 ? 0 : u32(rng());
  for (u32 i = 0; i < 40; ++i)
    g_records[i] = {&g_shaders[i], {u8(i % 7 == 3)}};
  for (auto &d : g_devices)
    for (u32 i = 0; i < sizeof(d); ++i)
      reinterpret_cast<u8 *>(&d)[i] = u8(rng());
  Check(g_image_stream.Make(ImageStream::kLeast), "the ring's memory");
  Check(kDeltaPrivateUnreadBegin % 64 == 0, "an image holds whole chunks (kImageWholeChunks)");
  g_image_stream.marked = true;
  for (auto &d : g_devices)  // (none records)
    std::memset(reinterpret_cast<u8 *>(&d) + d3d::kDeviceOffsetCommandBuffer, 0, 4);
  g_delta.device = &g_devices[0];
  g_image_stream.Use(true);
  std::vector<u8> scratch[kDevices];
  for (int i = 0; i < 40000; ++i) {
    if (rng() % 200 == 0) {
      g_image_stream.Use(rng() % 4 != 0, rng() % 2 != 0, rng() % 2 ? renut::gpu::StreamReadyWhen::kStart : rng() % 3 ? renut::gpu::StreamReadyWhen::kAsk : rng() % 2 ? renut::gpu::StreamReadyWhen::kBehind : renut::gpu::StreamReadyWhen::kNone,
                         rng() % 2 ? renut::gpu::StreamRows::kEach : renut::gpu::StreamRows::kNone);
      g_host_round.begins_usual = rng() % 8 != 0;
      banjo::renut_gpu::g_ab_off_plain = rng() % 8 ? 0 : 1134;
      RefreshBegins();
      // What the way of a device does not hold with, and its end again (the first two are for good in a game).
      g_own_declaration = rng() % 6 == 0;
      g_no_plain_draws = false;
      if (g_own_declaration || rng() % 8 == 0)
        NoPlainDraws();
      render_thread::g_unseen_device = rng() % 6 ? 0 : 1 + u32(rng() % kDevices);
      if (render_thread::UnseenDevice())
        PausePlainDraws();
      g_draw_hot.inline_ok = rng() % 8 != 0;
      g_draw_hot.note_last = u32(rng() % 4);
      g_callback_line.waiting = rng() % 8 == 0;
      g_delta.skip_guard = int8_t(rng() % 2);
      g_delta.usual_va = rng() % 4 ? 1 : 0;
      native::g_setter_hot = {g_delta.usual_va ? 1 : u32(rng() % 2), 1};
      g_delta.joins = rng() % 8 == 0 ? 0 : rng() % 4 ? kJoinMarks | kJoinKept : kJoinMarks;
      g_delta.own_word = 1;
      if (rng() % 3 == 0)
        g_delta.own_word = RawWord(reinterpret_cast<const u8 *>(&g_devices[0]) + d3d::kDeviceOffsetVertexDeclaration);
      g_delta.always = rng() % 2 ? 0 : kReadTouchBits & rng() & rng() & rng();
    }
    Hook(u32(rng() % 8 ? 0 : rng() % kDevices), rng, scratch[0], true);
    // (one scratch for all: the others' draws are flushed before it is used again)
    for (u32 d = 0; d < kDevices; ++d)
      FlushDeferredVertices(d + 1);
    for (int k = int(rng() % 3) + (i % 4096 > 1024 && rng() % 4 == 0); k > 0; --k)  // (now and then behind: the ring full)
      RunNext();
    while (g_ring.size() > 40)
      RunNext();
  }
  while (RunNext()) {
  }
  std::printf("by turns: %d by the ring, %d by the pool, %d joined\n", g_images, g_pooled, g_joined.load());
  std::printf("BeginVertices: %d by its words, %d the other way\n", g_by_words.load(), g_other_way.load());
  Check(g_by_words > 5000 && g_other_way > 1000 && g_records_seen > 200, "by turns: enough of both ways of the hook");
  std::printf("behind one that waits: %d joined by the marks, %d told to be another state, %d asked the general way\n", g_by_marks, g_apart, g_asked);
  Check(g_joined > 1000 && g_immediate_joined == uint64_t(g_joined), "by turns: enough that joined");
  Check(g_unknown > 50, "by turns: enough without a known shader");
  Check(g_by_marks > 500 && g_apart > 500 && g_asked > 300 && g_joined_by_marks == uint64_t(g_by_marks), "by turns: enough by the marks, and counted");
  Check(g_images > 15000 && g_pooled > 1000, "by turns: enough of each");
  std::printf("port 1891: %d with the device's own declaration, %d before the first plain draw, %d behind a callback\n", g_own_joined, g_early_joined, g_by_callbacks);
  Check(g_own_joined > 50 && g_early_joined > 50 && g_by_callbacks > 5 && g_joined_early == uint64_t(g_early_joined), "by turns: enough of each, and counted");
  for (u32 i = 0; i < kJoinRefusals; ++i)
    Check(g_joins_refused[i] || i == kJoinOtherWait, "each reason not to be told by the marks is counted");
  std::printf("images whose lines were taken over unread: %d, asked for: %d, neither: %d; %u looks at a shader's registers\n", g_owned, g_lines_asked, g_read_first, g_images_told.reads_made);
  Check(g_owned > 3000 && g_read_first > 1500 && g_lines_asked > 3000, "by turns: enough of the three ways with an image's lines");
  Check(g_images_told.reads_made > 0, "the looks at a shader's registers are counted");
  Check(g_capture_pool.out == 0 && !g_waiting_image.device, "nothing left out");
  Check(g_waiting_image.number == u32(g_images), "the images are counted");
  const uint64_t by_turns = g_images;
  // Threads.
  g_images = g_pooled = 0;
  g_image_stream.Use(true);
  g_host_round.begins_usual = g_draw_hot.inline_ok = true;
  g_own_declaration = g_no_plain_draws = false, render_thread::g_unseen_device = 0, banjo::renut_gpu::g_ab_off_plain = 0;
  g_delta.usual_va = 1, native::g_setter_hot = {1, 1}, g_delta.joins = kJoinMarks | kJoinKept, g_delta.own_word = 1, g_delta.always = 0, g_callback_line.waiting = 0;
  const int words_before = g_by_words;
  std::atomic<int> going{2};
  std::thread game[2];
  for (u32 d = 0; d < 2; ++d)
    game[d] = std::thread([&, d] {
      std::mt19937_64 r(d + 7);
      for (int i = 0; i < 30000; ++i) {
        for (;;) {
          std::unique_lock lock(g_order);
          if (g_ring.size() < (i % 4096 < 1024 ? 64u : 6u))
            break;
          lock.unlock();
          std::this_thread::yield();
        }
        Hook(d, r, scratch[d], false);
      }
      FlushDeferredVertices(d + 1);
      --going;
    });
  while (going.load())
    if (!RunNext())
      std::this_thread::yield();
  for (auto &t : game)
    t.join();
  while (RunNext()) {
  }
  std::printf("two threads: %d by the ring, %d by the pool, %d joined in all\n", g_images, g_pooled, g_joined.load());
  Check(g_images > 5000 && g_pooled > 100, "two threads: enough of each");
  Check(g_by_words - words_before > 1000, "two threads: enough by their words");  // (one way is kept: they take it from each other)
  // A change that nothing marked: the whole look finds it, the draw does not join, and from then on every one is compared whole.
  for (int i = 0; i < 4000 && !g_join_marks_failed; ++i) {
    g_draw_hot.note_last = 1;
    while (RunNext()) {
    }
    Hook(0, rng, scratch[0], true);
    const u32 waits = g_waiting_image.device;
    ImageDraw &draw = *reinterpret_cast<ImageDraw *>(g_image_stream.Begun());
    if (waits != 1 || !(draw.hash & kByMarks) || draw.call.up_indices || !draw.up_bytes || draw.call.primitive != 13 || draw.call.up_stride != 16 ||
        draw.call.count % 4 || draw.up_bytes != draw.call.count * 16 || u32(g_waiting_image.way) != 1)
      continue;
    // (the device as the image has it, but for one byte)
    u8 *const bytes = reinterpret_cast<u8 *>(&g_devices[0]);
    const u8 *const image = reinterpret_cast<const u8 *>(&draw);
    std::memcpy(bytes + kDeltaUnreadEnd, image + kDeltaUnreadEnd, kDeltaVertexF - kDeltaUnreadEnd);
    std::memcpy(bytes + kDeltaTailBegin, image + kDeltaTailBegin, kDeltaPrivateUnreadBegin - kDeltaTailBegin);
    std::memcpy(bytes + kDeltaPrivateUnreadEnd, image + kDeltaPrivateUnreadEnd, d3d::kDeviceSnapshotSize - kDeltaPrivateUnreadEnd);
    for (u32 g = 0; g < 64; ++g) {
      if (draw.vs_groups >> g & 1)
        std::memcpy(bytes + kDeltaVertexF + g * 64, image + kDeltaVertexF + g * 64, 64);
      if (draw.ps_groups >> g & 1)
        std::memcpy(bytes + kDeltaPixelF + g * 64, image + kDeltaPixelF + g * 64, 64);
    }
    if (!FirstJoin(draw, bytes))
      continue;
    native::g_touch[1].chunks = 0;
    bytes[kDeltaUnreadEnd + 5] ^= 1;
    Want next = *g_begun[0];
    next.call.primitive = 13, next.call.count = 4, next.call.up_stride = 16;
    next.bytes.assign(bytes, bytes + d3d::kDeviceSnapshotSize);
    g_warnings_wanted = 1;
    t_device = 0;
    const u32 at = QueueBeginUsual(1, 13, 4, 16);
    Check(at == kScratchVa + 1 && !g_begun[0] && g_warned == 1 && g_join_marks_failed && !g_delta.joins, "a change with no mark is found and ends it");
    next.vertices.assign(scratch[0].begin(), scratch[0].begin() + 64), next.indices.clear();
    g_begun[0] = std::make_unique<Want>(next);
    Check(!QueueBeginUsual(1, 13, 4, 16) && g_begun[0], "the general way from then on");
  }
  Check(g_join_marks_failed, "the unmarked change came about");
  FlushDeferredVertices(1);
  while (RunNext()) {
  }
  // A way kept in the very moment in which it is no good any more: it is gone behind both.
  {
    std::atomic<u32> turn{0}, done{0};
    constexpr u32 kTurns = 60000;
    std::thread other([&] {
      for (u32 i = 1; i <= kTurns; ++i) {
        while (turn.load(std::memory_order_acquire) != i) {
        }
        if (i % 3 == 0) {
          NoPlainDraws();
        } else if (i % 3 == 1) {
          render_thread::g_unseen_device.store(1, std::memory_order_relaxed);
          PausePlainDraws();
        } else {
          std::atomic_ref(g_host_round.begins_usual).store(false, std::memory_order_relaxed);
          RefreshBegins();
        }
        done.store(i, std::memory_order_release);
      }
    });
    int left = 0, kept = 0;
    for (u32 i = 1; i <= kTurns; ++i) {
      g_waiting_image.way = 0, g_no_plain_draws = false, render_thread::g_unseen_device = 0, g_host_round.begins_usual = true;
      turn.store(i, std::memory_order_release);
      for (volatile u32 wait = i % 64; wait; wait = wait - 1) {
      }
      KeepBeginWay(1, kScratchVa + 1, kScratchBytes);
      kept += g_waiting_image.way.load(std::memory_order_relaxed) != 0;
      while (done.load(std::memory_order_acquire) != i) {
      }
      left += g_waiting_image.way != 0;
    }
    other.join();
    std::printf("a way kept as it ends: %d times kept first, %d left\n", kept, left);
    Check(!left, "a way outlives what it was kept for");
  }
  Check(g_capture_pool.out == 0 && !g_waiting_image.device && g_stream_checked == 2 * g_hashed_images && g_hashed_images > by_turns / 2 && !g_stream_differ,
        "nothing left out, every hashed image looked at twice");
  for (const WaitingVertices &w : g_vertices_waiting)
    Check(!w.recorded && !w.deferred && !w.image, "no slot says that something waits");
  std::printf(g_fail ? "%d WRONG\n" : "ALL OK\n", g_fail.load());
  return g_fail != 0;
}
"""


def between(text, start, end, more=0):
    assert text.count(start) == 1, (start, text.count(start))
    at = text.index(start)
    return text[at:text.index(end, at + len(start)) + more]


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', 'C:/Program Files/LLVM/bin/clang++.exe') if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    read = lambda p: open(p, encoding='utf-8').read()
    text = read(sys.argv[1] if len(sys.argv) > 1 else GPU + 'backend/queued.cpp')
    draw, d3d, waiting = read(GPU + 'render/draw.h'), read(GPU + 'd3d/d3d.h'), read(GPU + 'guest/command_buffers.h')
    native = read(GPU + 'd3d/d3d_native.h')
    values = {}

    def value(name):  # d3d.h's constant, after the ones it is made of
        if name not in values:
            m = re.search(r'\bconstexpr\s+u32\s+%s\s*=\s*([^;,]+)[;,]' % name, d3d) or re.search(r'\b%s\s*=\s*([^,;]+)[,;]' % name, d3d)
            assert m, 'd3d.h has no ' + name
            for other in re.findall(r'\bk[A-Z]\w+', m[1]):
                value(other)
            values[name] = m[1]

    for n in ('kDeviceSnapshotSize', 'kDeviceOffsetVertexShader', 'kDeviceOffsetPixelShader', 'kDeviceOffsetRenderTargets', 'kDeviceUnreadBegin',
              'kDeviceUnreadEnd', 'kDeviceOffsetVerticesRingEnd', 'kDeviceOffsetCommandBuffer', 'kDeviceOffsetVertexDeclaration'):
        value(n)
    image = between(text, 'constexpr size_t kImageAlways = ', '\n// The render thread\'s side: the device the chain\'s draws rebuild.')
    parts = {
        'JOINBITS': between(text, 'constexpr u8 kJoinMarks = ', '\n', 1),
        'REFUSALS': between(text, 'std::atomic<uint64_t> g_joined_early{0};', '\n\n', 1),
        'D3D': '\n'.join('constexpr u32 %s = %s;' % x for x in values.items()),
        'UNITS': 'constexpr u32 kDeltaVertexF = 0x780, kDeltaPixelF = kDeltaVertexF + 4096, kDeltaTailBegin = kDeltaPixelF + 4096, kDeltaUnitBytes = 64;\n' +
                 between(text, 'constexpr u32 kDeltaUnreadEnd = ', '\n', 1) + between(text, 'constexpr u32 kDeltaPrivateUnreadBegin = ', '\n', 1),
        'CALL': between(draw, 'struct DrawCall {', '\n};\n', 4),
        'MAP': between(text, 'struct DeferredDraw {', '};', 2) + '\nChainMutex g_deferred_mutex;\n' +
               between(text, 'class DeferredMap {', '\n};\n', 4) + 'DeferredMap g_deferred;\nstd::atomic<size_t> g_deferred_count{0};\n' +
               between(text, 'inline std::atomic<u16> &DeferredOf(u32 device_va)', '// blur-nx (2026-11-13, #52'),
        'READS': between(text, 'struct ShaderReads {', '};', 2) + '\nconstexpr ShaderReads kReadsNothing{};\n' +
                 between(text, '[[gnu::noinline]] void FindShaderReads(', '\n}\n', 3),
        'KEPT': between(text, 'struct alignas(32) KeptReads {', '// blur-nx (2026-11-13, #53): the groups of') +
                 between(text, '[[gnu::always_inline]] inline void CopyGroups(', '\n}\n', 3),
        'SHADERWORD': between(text, '[[gnu::always_inline]] inline u32 ShaderWord(const u8 *device, u32 offset) {', '\n}\n', 3),
        'WAITING': between(waiting, 'struct alignas(8) WaitingVertices {', '\n};\n', 4),
        'TOUCH': between(native, 'struct alignas(64) TouchSlot {', '\n};\n', 4) + between(native, '[[gnu::always_inline]] inline uint64_t TakeMarks(', '\n}\n', 3),
        'NONEIN': between(waiting, '[[gnu::always_inline]] inline bool VerticesWaitInImageAlone(', '\n}\n', 3) +
                  between(waiting, '[[gnu::always_inline]] inline bool VerticesWaitingNoneIn(', '\n}\n', 3) +
                  between(waiting, '[[gnu::always_inline]] inline bool VerticesWaitInImage(', '\n}\n', 3),
        'CLEAR': between(text, 'void ClearPending(d3d::Device *device, u32 device_va) {', '\n}\n', 3),
        'RECORDS': between(text, '[[gnu::always_inline]] inline bool RecordsNow(const u8 *bytes) {', '\n}\n', 3),
        'NOPLAIN': between(text, 'void NoPlainDraws() {', '\n}\n', 3) + between(text, 'void PausePlainDraws() {', '\n}\n', 3) +
                   between(text, 'void PlainDrawsWhileRecording(', '\n}\n', 3),
        'KEEPPLAIN': between(text, 'void KeepPlainWord(', '\n}\n', 3),
        'REFRESH': between(text, '  if (!g_host_round.begins_usual || banjo::renut_gpu::g_ab_off_plain == 1134) [[unlikely]] {', '\n}\n'),
        'CALLWRITER': between(text, '[[gnu::always_inline]] inline void WritePlainCall(', '\n}\n', 3),
        'IMAGE': 'constexpr uintptr_t kStreamTag = 1;\nconstexpr uint64_t kHashed = 1;\n' + image,
        'CAPTURE': (between(text, 'enum : u8 { kNarrowKnown = 1', '// Port 1635 (host code round 2, 2026-12-27): whether every switch') +
                    between(text, '[[gnu::cold, gnu::noinline]] void PoisonNarrow(', '// QueueDeferredDraw\'s chain draw')).replace(
                        'constinit ', '').replace('CaptureStackHeaders(bytes, capture->stack_headers);', ';'),
        'QUEUE': re.sub(r'\n// tabletennis-nx \(2026-12-29, tt_begin_held\): JoinByMarks for a draw that waits.*?(?=\n// Port 1635: BeginVertices\' draw from the hook)', '',
                        between(text, 'template <u32 kFrom, u32 kTo>\n', '// FlushDeferredVertices\' looks without the draw line'), flags=re.S),
        'FLUSH': between(text, 'bool QueueWaitingDraw(u32 device_va) {', '\n}\n', 3) +
                 between(text, 'void FlushDeferredVertices(u32 device_va) {', '\n}\n', 3).replace('void FlushDeferredVertices(', 'void FlushDevice('),
        'RUN': between(text, '[[gnu::cold, gnu::noinline]] void ImageVerify(', '\n}\n', 3) + between(text, 'void RunImageDraw(const ImageDraw &draw) {', '\n}\n', 3),
    }
    source = TEST
    for name, piece in parts.items():
        source = source.replace('@%s@' % name, piece)
    # The ring is used by its key and its A/B number (port 1817: and by the frame's rows), under the chain's lock at each Swap; BeginsUsual asks every switch BeginImage takes for granted.
    if not re.search(r'g_image_stream\.Use\(made && banjo::renut_gpu::g_ab_off_plain != 1131, banjo::renut_gpu::g_ab_off_plain != 1136,\s+'
                     r'banjo::renut_gpu::g_ab_off_plain == 1138 \? StreamReadyWhen::kBehind[^\n]*\n\s+: rows && WarmRowsOn\(\)\s+\? \(ImageLinesOn\(\) \? StreamReadyWhen::kAsk : StreamReadyWhen::kNone\)[^\n]*\n\s+'
                     r': StreamReadyWhen::kStart,\s+rows \? StreamRows::kEach : StreamRows::kNone\);', text) or \
            text.count('KeepImageStream();') != 1:
        print('WRONG the ring no longer goes by its key and 1131, 1136, 1138')
        return 1
    usual = between(text, 'bool BeginsUsual() {', '\n}\n', 3)
    for switch in ('h.inline_ok', 'h.note_fast', 'h.stack_fast', 'r.inline_rc', 'set(c.ready_inline)', 'set(c.mutex.fast_)', 'set(c.skip_unmarked)',
                   'c.staging.load', 'r.tags_off', 'h50::On(2)', 'DeltasOn()', '!DeferredChainOn()', '!SasrtKickNotesOn()',
                   'how == (kNarrowKnown | kNarrowOn | kNarrowGroups | kNarrowKept)'):
        if switch not in usual:
            print('WRONG BeginsUsual no longer asks', switch)
            return 1
    # Port 1638: by the marks only while its key, the joins' own and both A/B numbers are on, decided before the usual way is told.
    joins, way = between(text, 'bool JoinsByMarks() {', '\n}\n', 3), between(text, '\nvoid KeepUsualWay(', '\n}\n', 3)
    for word in ('kImageWholeChunks', 'REXCVAR_GET(renut_join_by_marks)', 'REXCVAR_GET(renut_merge_immediate_draws)', '!g_join_marks_failed',
                 'g_ab_off_plain != 1210', 'g_ab_off_plain != 1135'):
        if word not in joins:
            print('WRONG JoinsByMarks no longer asks', word)
            return 1
    if not 0 < way.find('c.joins.store(missing ? 0 : JoinsNow()') < way.find('c.usual_va.store(usual'):
        print('WRONG the joins are decided behind the usual way')
        return 1
    # Port 1891: they stay over the Swap with their key and A/B number, and every other end of the usual way ends them.
    now, drop = between(text, 'u8 JoinsNow() {', '\n}\n', 3), between(text, 'inline void DropUsualWay() {', '\n}\n', 3)
    if '!JoinsByMarks() ? 0' not in now or 'REXCVAR_GET(renut_join_marks_kept)' not in now or 'g_ab_off_plain != 1295 ? kJoinMarks | kJoinKept : kJoinMarks' not in now or \
            'g_delta.joins.store(0' not in drop or 'DropUsualDraws();' not in drop or \
            len(re.findall(r'^\s+DropUsualDraws\(\);', text, re.M)) != 3:  # (its own, the Swap's kept way, the frame's end behind it)
        print('WRONG what the joins by the marks end with')
        return 1
    # Whoever takes the marks takes those from before the last image with them.
    if re.search(r'\bmarks = 0;|\.chunks = 0;', text.replace('slot_marks.chunks = 0;', '')) or text.count('native::TakeMarks(') != 4:
        print('WRONG marks taken without TakeMarks')
        return 1
    work = tempfile.mkdtemp(prefix='begin_images_')
    try:
        path, exe = work + '/test.cpp', work + '/test.exe'
        with open(path, 'w', encoding='utf-8') as f:
            f.write(source)
        done = subprocess.run([cxx, '-std=c++20', '-O2', '-w', '-I', ROOT + '/app/src', path, '-o', exe, *(['-static'] if os.name == 'nt' else ['-pthread'])],
                              capture_output=True, text=True)
        if done.returncode:
            print(done.stderr[:4000])
            print('WRONG does not compile')
            return 1
        done = subprocess.run([exe], capture_output=True, text=True)
        print(done.stdout.strip())
        return done.returncode
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
