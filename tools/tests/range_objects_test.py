"""tt_range_objects (render/draw.cpp RangeObjectFind, RangeObjectProve, BindRangeObject and what they call, as they stand in the file), run against a model of the
game's memory: draws that come again in several passes, buffers rewritten each frame, now and then or never, stores between two draws, copies made, found changed and
dropped idle, uploads recycled each frame, few slots so that objects push each other out. Every span a draw binds is alive, is of the draw's own vertices, and holds
what the memory held at some moment of the interval; a copy that is still drawn is never dropped as idle.
Needs clang++ (C:/devkitPro/msys2/clang64/bin or the PATH)."""
import os, re, shutil, subprocess, sys, tempfile
R = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
S = open(os.path.join(R, 'app/src/renut_engine/gpu/render/draw.cpp'), encoding='utf-8').read()


def body(head):
    """the text from 'head' to the brace that closes it"""
    i = S.index(head)
    d = 0
    for k in range(S.index('{', i), len(S)):
        d += (S[k] == '{') - (S[k] == '}')
        if d == 0:
            return S[i:k + 1] + '\n'


def sources():
    """what the model cannot see: who lets a copy go, and who counts idle frames"""
    bad = []
    for head in ('void DropCachedCopy(CachedStream &c)', 'void DropCachedIndices(CachedIndices &c)'):
        if 'g_range_gen += std::exchange(c.named, false);\n  NoteDrop(&c);\n' not in body(head):
            bad.append(head + ' does not retire the range objects, or does not note which copy went')
    if len(re.findall(r'g_copy_pool\.Free\(', S)) != 4:  # those two; DropUpIndices and DropFetchCopy, whose copies no object names
        bad.append('a copy is let go elsewhere too')
    calls = re.findall(r'WholeIdleFrames\(([^;\n]*)\) (?:<|>=)|= WholeIdleFrames\(([^;\n]*)\);', S)
    if len(calls) != 6 or not all('named' in a + b for a, b in calls):
        bad.append('an idle pass does not know the objects\' marks: %s' % calls)
    if body('bool WholeGeometryLocked(const GuestDevice &device, const DrawCall &call, const ShaderRecord &vs,').count('g_range_draw.object = nullptr;') != 1:
        bad.append('a draw may begin with the last one\'s object')
    if 'copy_pages::Same(' not in body('bool SameAsProven(const u8 *data, size_t size, uint64_t proven, uint64_t hash) {'):
        bad.append('a copy is not checked by the written pages and the ones behind them (copy_pages_rule.h)')
    return bad


block = S[S.index('constexpr u32 kRangeStreams = 3;'):S.index('} g_range_seldom;')] + '} g_range_seldom;\n'
block = re.sub(r'kRangeEntryBits = \d+;', 'kRangeEntryBits = 7;', block)
block = re.sub(r'kRangeChangingKept = \d+;', 'kRangeChangingKept = 64;', block)
find = body('[[gnu::noinline]] bool RangeObjectFind(')
code = (block + body('[[gnu::always_inline]] inline RangeObject *RangeObjectOf(') + body('[[gnu::always_inline]] inline bool RangeObjectHeld(') +
        body('inline u32 RangePages(const u8 *guest') + body('[[gnu::noinline]] void RangeIndexKeep(') +
        'template <class C>\n' + body('[[gnu::noinline]] bool ProveWrittenCopy(') + 'template <class Guest>\n' + body('[[gnu::always_inline]] inline bool RangePagesStand(') + body('[[gnu::noinline]] bool RangeObjectProve(') +
        body('[[gnu::noinline]] bool RangeObjectStands(') + 'enum RangeAsk : u32 { kRangeDraws, kRangeWaiting, kRangeTried };\n' +
        body('[[gnu::noinline]] RangeObject *RangeObjectElsewhere(') + find +
        'bool PrepareGeometryLong(const GuestDevice &, const DrawCall &, Geometry &);\nbool RangeIndexVerify(const GuestDevice &, const DrawCall &, Geometry &g) { return true; }\n' +
        body('[[gnu::noinline]] bool PrepareGeometry(const GuestDevice &device, const DrawCall &call, Geometry &g) {') +
        body('struct StreamTaken {') + ';\n' + 'bool BindOneStream(plume::RenderCommandList *, const GuestDevice &, const DrawCall &, const ShaderRecord &, const u32 *,\n'
        '                   const HostVertexLayout &, uint64_t, const Geometry &, const GpuStreams &, const StreamSource *, u32, StreamTaken *);\n' +
        body('[[gnu::noinline]] bool BindRangeAsked(') + body('[[gnu::noinline]] bool RangeUpload(') +
        'void RangeStreamVerify(const RangeObject &, u32, const GuestDevice &, const DrawCall &, const ShaderRecord &, const u32 *, const HostVertexLayout &, uint64_t, const Geometry &, u32) {}\n' +
        body('[[gnu::noinline]] bool BindRangeObject(RangeObject &e, const GuestDevice &device, const DrawCall &call, const ShaderRecord &vs,\n'))
code = code.replace('::banjo::renut_gpu::g_draw_switches.w[::banjo::renut_gpu::kDwPagesClean]', 'g_word')
code = code.replace('::banjo::renut_gpu::g_draw_switches.w[::banjo::renut_gpu::kDwMesh]', 'g_mesh_word')

HEAD = r'''
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <memory>
#include <random>
#include <set>
#include <tuple>
#include <utility>
#include <vector>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef int32_t i32;
#include "renut_engine/gpu/render/draw_hash.h"
#include "renut_engine/gpu/render/drop_stamps.h"
#include "renut_engine/gpu/render/mesh_pages.h"
#include "renut_engine/gpu/render/render_thread_rules.h"
#include "renut_engine/gpu/render/stream_cache_math.h"
using namespace renut::gpu;
namespace plume {
struct RenderBuffer {};
struct RenderCommandList {};
struct RenderBufferReference { const RenderBuffer *ref = nullptr; uint64_t offset = 0; };
enum class RenderFormat { R16_UINT, R32_UINT };
struct RenderIndexBufferView { RenderBufferReference buffer; u32 size = 0; RenderFormat format = RenderFormat::R16_UINT;
  RenderIndexBufferView() = default; RenderIndexBufferView(RenderBufferReference b, u32 s, RenderFormat f) : buffer(b), size(s), format(f) {} };
}
namespace d3d { struct IndexBuffer { struct { u32 Common; } resource; u32 Address, Size; }; }
namespace ask_ahead { void Line(const void *) {} }
static std::mt19937 rnd(20261229);
static int bad = 0;
static void Check(bool ok, const char *what) { if (!ok && ++bad <= 20) std::printf("WRONG: %s\n", what); }

// The memory: 4,096 pages with a version each, the version each had when the interval began, and the interval of its last store.
constexpr u32 kPages = 4096;
static u32 version[kPages], began[kPages], written[kPages], g_page_serial_super[0x200];
static uint64_t g_flush_serial = 100, g_queued_generation = 7, g_stream_cache_frame = 50, g_stream_mark_flush = 100, g_word, g_mesh_word;
static u8 *const physical = reinterpret_cast<u8 *>(uintptr_t(1) << 33);
static u32 PhysicalOf(const u8 *p) { return u32(p - physical); }
static void Store(u32 page) { ++version[page]; written[page] = u32(g_flush_serial); g_page_serial_super[page >> 8] = u32(g_flush_serial); }
// A store that begins in the page's last bytes and changes the next page's first ones alone: only the first is marked.
static void StoreOver(u32 page) { const u32 was = version[page]; Store(page); version[page] = was; ++version[page + 1]; }
static std::vector<u32> Versions(const u8 *guest, u32 bytes) {
  return {version + (PhysicalOf(guest) >> 12), version + ((PhysicalOf(guest) + bytes - 1) >> 12) + 1};
}
static bool Older(u32 first, u32 last, u64 proven);
'''.replace('u64 proven', 'uint64_t proven') + r'''
static bool Older(u32 first, u32 last, uint64_t proven) { for (u32 p = first; p <= last; ++p) if (written[p] >= proven) return false; return true; }
static u8 g_groups[1];
static const u8 *CardGroupBytes() { return g_groups; }
#define CardGroupsStandQuick(groups, first, last) ((void)(groups), (first) != 0 && rnd() % 4 != 0)
static bool PageSerialsOlder(u32 first, u32 last, u32 proven) { return Older(first, last, proven); }
constexpr uint64_t kPcLeft = 64;
constexpr u32 kCardLeftSweep = 64;
static bool PagesCleanLeft(u32 first, u32 last, u32 proven) {
  Check(first >= 1 && last - first < 256u, "PagesCleanLeft within its conditions");
  return Older(first, last, proven);
}
static bool PagesCleanImpl(const u8 *guest, size_t bytes, uint64_t proven) {
  const u32 first = PhysicalOf(guest) >> 12, last = u32((PhysicalOf(guest) + bytes - 1) >> 12);
  return rnd() % 16 && Older(first ? first - 1 : 0, last, proven);
}

struct GuestDevice { u32 words[16][4]; const d3d::IndexBuffer *ib; };
struct DrawCall { u32 primitive = 4; bool indexed = false; i32 base_vertex = 0; u32 start_index = 0, start_vertex = 0, count = 0; };
struct ShaderRecord { uint64_t hash; };
struct HostVertexElement {};
struct HostVertexStream { u32 host_stride = 0; bool used = false; std::vector<HostVertexElement> elements; };
struct HostVertexLayout { u32 used_mask = 0; HostVertexStream streams[16]; };
struct StreamSource {};
struct GpuStreams {} static const kNoGpuStreams;
struct Geometry { u32 first_vertex = 0, vertex_range = 0, vertex_count = 0; bool indexed = false; u32 index_count = 0; plume::RenderIndexBufferView index_view; bool per_instance = false; };
struct PoolSpan { plume::RenderBuffer *buffer = nullptr; uint64_t offset = 0; explicit operator bool() const { return buffer != nullptr; }
  plume::RenderBufferReference Ref() const { return {buffer, offset}; } };
struct CachedStream { PoolSpan copy; u32 bytes = 0; uint64_t last_used = 0, proven_flush = UINT64_MAX, drawn = 0; bool named = false; u32 seen = 0; };
struct CachedIndices : CachedStream { u32 index_count = 0, lo = 0, max_index = 0; bool wide = false; };
struct StreamKey { const u8 *guest = nullptr; uint64_t layout_hash = 0; u32 stream = 0, stride = 0, count = 0, endian = 0;
  auto operator<=>(const StreamKey &) const = default; };
struct IndexKey { const u8 *src; u32 count, primitive, endian; bool is32; auto operator<=>(const IndexKey &) const = default; };
struct UploadAllocation { plume::RenderBufferReference ref; void *cpu = nullptr; u32 size = 0; explicit operator bool() const { return cpu != nullptr; } };
constexpr u32 kMeshStreams = 3, kTriangleFan = 5, kRectangleList = 8, kQuadList = 13, kMaxDrawVertices = 1u << 20, kQuadIndexVertices = 1u << 16;
static bool QuadIndicesOn() { return false; }
static const plume::RenderIndexBufferView *QuadIndexBuffer() { return nullptr; }
static u32 g_quad_static_draws;
static bool RangeObjectsVerifyOn() { return false; }
template <class C> static void RangeBytesVerify(const u8 *, u32, const C &, u32) {}
static std::vector<int> g_held_exports;
static u32 g_range_gen = 1;
static drop_stamps::Drops g_range_drops;
constexpr uint64_t kMsDropStamps = 1, kMsRangeTwoSets = 2, kMsRangeUploads = 4, kMsRangeAskNext = 8;
namespace banjo::renut_gpu { constexpr bool TtAbOn(int) { return true; } }
static struct { plume::RenderCommandList *command_list; } g_state;
static auto &State() { return g_state; }
static bool OpsInline(plume::RenderCommandList *) { return true; }
static bool BindZeroStream(plume::RenderCommandList *, const HostVertexLayout &) { return true; }

// Every span ever given: what it holds, or will at the kick. Offsets are never given twice, so a span let go is known.
struct Span { StreamKey key; std::vector<u32> holds; bool alive = true, waits = false; u32 bytes = 0; };
static std::map<uint64_t, Span> pool_spans, upload_spans;
static plume::RenderBuffer pool_buffer, upload_buffer;
static uint64_t next_offset = 0;
static void Drop(CachedStream &c) {
  if (!c.copy) return;
  pool_spans.at(c.copy.offset).alive = false;
  g_range_gen += std::exchange(c.named, false);
  g_range_drops.Note(&c, g_range_gen);
  c.copy = {};
}
static bool DropStampsVerifyOn() { return true; }  // (each copy kept past another's drop: still its record's)
static bool DropStampsVerify(const void *, const plume::RenderBuffer *buffer, u32 offset, u32 bytes) {
  const Span &s = pool_spans.at(offset);
  Check(buffer == &pool_buffer && s.alive && s.bytes == bytes, "an object keeps a copy that went");
  return true;
}
template <class C> static bool HashCopyRange(const u8 *guest, size_t bytes, C &c) {  // (the pages written since its proof, compared: SameAsProven)
  const u32 first = PhysicalOf(guest) >> 12, last = u32((PhysicalOf(guest) + bytes - 1) >> 12);
  const auto &holds = pool_spans.at(c.copy.offset).holds;
  bool same = true;
  for (u32 p = first; p <= last; ++p)
    if (c.proven_flush == UINT64_MAX || written[p] >= c.proven_flush || (p && written[p - 1] >= c.proven_flush)) same &= holds[p - first] == version[p];
    else Check(holds[p - first] == version[p], "a page changed that is not among those to hash");
  if (!same) { Drop(c); c.seen = 0; return false; }
  c.proven_flush = g_flush_serial;
  return true;
}
template <class C> static bool ProveCopyRange(const u8 *guest, size_t bytes, C &c) {
  if (!c.copy) return false;
  if (c.proven_flush == g_flush_serial) return true;
  const u32 first = PhysicalOf(guest) >> 12, last = u32((PhysicalOf(guest) + bytes - 1) >> 12);
  if (c.proven_flush == UINT64_MAX || !Older(first ? first - 1 : 0, last, c.proven_flush)) return HashCopyRange(guest, bytes, c);
  Check(pool_spans.at(c.copy.offset).holds == Versions(guest, u32(bytes)), "the model's own cards");
  c.proven_flush = g_flush_serial;
  return true;
}
namespace banjo::renut_gpu { static void CountCards(uint64_t, bool) {} }
struct UploadRing { static uint64_t resets; static uint64_t Resets() { return resets; }
  UploadAllocation Allocate(u32 bytes, u32) { next_offset += 256; upload_spans[next_offset] = {{}, {}, true, true, bytes}; return {{&upload_buffer, next_offset}, this, bytes}; } };
uint64_t UploadRing::resets = 1;
struct Video { static UploadRing &UploadsLocked() { static UploadRing r; return r; } };
struct Queued { UploadAllocation alloc; uint64_t generation; };
static std::map<StreamKey, Queued> queued;
static std::vector<std::pair<StreamKey, u32>> fills;
static u32 kicks_reused = 0;
static u32 GuestBytes(const StreamKey &key) { return key.stride ? key.count * key.stride : 64; }  // (a stride of 0: one vertex)
static const UploadAllocation *FindQueuedStream(const StreamKey &key) {
  const auto it = queued.find(key);
  if (it == queued.end()) return nullptr;
  if (it->second.generation != g_queued_generation) {
    if (!key.stride || upload_spans.at(it->second.alloc.ref.offset).holds != Versions(key.guest, GuestBytes(key))) return nullptr;
    ++kicks_reused;
  }
  return &it->second.alloc;
}
static void QueueStreamFill(const HostVertexStream &, const StreamKey &key, const UploadAllocation &alloc, bool, bool) {
  upload_spans.at(alloc.ref.offset).key = key;
  fills.push_back({key, 0});
}
static void AddQueuedStream(const StreamKey &key, const UploadAllocation &alloc) { queued[key] = {alloc, g_queued_generation}; }
using QueuedStream = Queued;
static QueuedStream *QueuedStreamSlot(const StreamKey &key, bool &held) {
  static QueuedStream unused;
  held = FindQueuedStream(key) != nullptr;
  return held ? &queued.at(key) : &unused;
}
static void FillQueuedStream(QueuedStream &, const StreamKey &key, const UploadAllocation &alloc) { queued[key] = {alloc, g_queued_generation}; }
struct Bind { plume::RenderBufferReference ref; u32 bytes = 0, stride = 0; bool set = false; };
static Bind bound[16];
static void BindStream(plume::RenderCommandList *, const plume::RenderBufferReference &ref, u32 bytes, u32 stride, u32 stream, bool) { bound[stream] = {ref, bytes, stride, true}; }
'''

MAIN = r'''
static std::map<StreamKey, CachedStream> streams;
static std::map<IndexKey, CachedIndices> index_lists;
static u32 stream_copies, index_copies, asked_ways, from_objects, uploads_bound, drops, idle_drops;
// Pages below 1,024 are rewritten each frame; the changing mark is theirs.
static bool ChangingPage(const u8 *guest) { return PhysicalOf(guest) >> 12 < 1024; }
static StreamKey KeyOf(const GuestDevice &d, const HostVertexLayout &, uint64_t layout_hash, const Geometry &g, u32 stream) {
  const u32 stride = d.words[stream][3] & 0xFF;
  if (!stride) return {physical + d.words[stream][0], layout_hash, stream, 0, 1, d.words[stream][2] & 3};
  const u32 vertices = d.words[stream][1] / stride;
  const u32 count = g.first_vertex < vertices ? std::min(g.vertex_range, vertices - g.first_vertex) : 0;
  return {physical + d.words[stream][0] + size_t(g.first_vertex) * stride, layout_hash, stream, stride, count, d.words[stream][2] & 3};
}
bool BindOneStream(plume::RenderCommandList *cmd, const GuestDevice &d, const DrawCall &, const ShaderRecord &, const u32 *, const HostVertexLayout &layout, uint64_t layout_hash,
                   const Geometry &g, const GpuStreams &, const StreamSource *, u32 stream, StreamTaken *taken) {
  const StreamKey key = KeyOf(d, layout, layout_hash, g, stream);
  const u32 bytes = std::max(key.count, 1u) * layout.streams[stream].host_stride, guest_bytes = GuestBytes(key), stride = key.stride ? layout.streams[stream].host_stride : 0;
  ++asked_ways;
  if (!key.count) {  // nothing to fill: an upload of zeros, and nothing to keep
    const UploadAllocation a = Video::UploadsLocked().Allocate(bytes, 16);
    upload_spans.at(a.ref.offset).key = key;
    BindStream(cmd, a.ref, bytes, layout.streams[stream].host_stride, stream, false);
    return true;
  }
  const bool changing = ChangingPage(key.guest) && rnd() % 8;  // (some of them still have an entry)
  if (!changing && key.stride) {
    CachedStream &c = streams[key];
    c.last_used = g_stream_cache_frame;
    if (!ProveCopyRange(key.guest, guest_bytes, c) && ++c.seen > 3) {
      next_offset += 256;
      pool_spans[next_offset] = {key, Versions(key.guest, guest_bytes), true, false, bytes};
      c.copy = {&pool_buffer, next_offset}, c.bytes = bytes, c.proven_flush = g_flush_serial;
    }
    if (c.copy) {
      BindStream(cmd, c.copy.Ref(), c.bytes, layout.streams[stream].host_stride, stream, false);
      if (taken) taken->key = key, taken->copy = &c;
      return true;
    }
  }
  UploadAllocation a;
  if (const UploadAllocation *q = FindQueuedStream(key)) a = *q;
  else { a = Video::UploadsLocked().Allocate(bytes, 16); QueueStreamFill(layout.streams[stream], key, a, false, false); AddQueuedStream(key, a); }
  BindStream(cmd, a.ref, bytes, stride, stream, false);
  if (taken) taken->key = key, taken->upload = a, taken->kind = !key.stride ? kRangeOne : changing ? kRangeChanging : kRangeCounted;
  return true;
}
// An index list's vertices follow from its bytes: other versions of its pages, another range.
static void IndexRange(const std::vector<u32> &v, u32 start, u32 count, u32 primitive, u32 &lo, u32 &max_index) {
  u32 h = (start * 31 + count) * 16 + primitive;
  for (u32 x : v) h = h * 0x9E3779B1u + x;
  lo = h % 50, max_index = 40 + h % 90;
}
bool PrepareGeometryLong(const GuestDevice &d, const DrawCall &call, Geometry &g) {
  const IndexKey key{physical + d.ib->Address + call.start_index * 2, call.count, call.primitive, 1, false};
  CachedIndices &c = index_lists[key];
  c.last_used = g_stream_cache_frame;
  const auto now = Versions(key.src, key.count * 2);
  if (!ProveCopyRange(key.src, key.count * 2, c) && ++c.seen > 3) {
    next_offset += 256;
    pool_spans[next_offset] = {{key.src, 0, 99, 2, key.count, 0}, now, true, false, key.count * 2};
    c.copy = {&pool_buffer, next_offset}, c.bytes = key.count * 2, c.proven_flush = g_flush_serial, c.index_count = key.count;
    IndexRange(now, call.start_index, call.count, call.primitive, c.lo, c.max_index);
  }
  u32 lo, max_index;
  if (c.copy) lo = c.lo, max_index = c.max_index; else IndexRange(now, call.start_index, call.count, call.primitive, lo, max_index);
  g.first_vertex = u32(call.base_vertex) + lo, g.vertex_range = max_index + 1, g.indexed = true, g.index_count = call.count;
  if (!c.copy) return true;
  g.index_view = {c.copy.Ref(), c.bytes, plume::RenderFormat::R16_UINT};
  if (RangeObject *const e = RangeObjectOf(call)) RangeIndexKeep(*e, key, c, g);
  return true;
}
static bool Within(const std::vector<u32> &holds, const u8 *guest, u32 bytes) {  // each page as it was at some moment of this interval
  const u32 first = PhysicalOf(guest) >> 12, last = (PhysicalOf(guest) + bytes - 1) >> 12;
  if (holds.size() != last - first + 1) return false;
  for (u32 p = first; p <= last; ++p) if (holds[p - first] < began[p] || holds[p - first] > version[p]) return false;
  return true;
}
struct Template { GuestDevice device; DrawCall call; int layout, vs; };
int main(int argc, char **argv) {
  g_word = kPcLeft;
  g_mesh_word = std::atoi(argv[1]);
  const bool mixed = g_mesh_word & 16;  // an A/B in the run: every 8 frames other keys, now and then no objects at all
  bool without_objects = false;
  g_mesh_word &= 15;
  static plume::RenderCommandList list;
  g_state.command_list = &list;
  HostVertexLayout layouts[4];
  for (int i = 0; i < 4; ++i) {
    for (u32 s : {0u, u32(1 + i % 3), 5u})
      if (s == 0 || s != 5u || i > 1) layouts[i].used_mask |= 1u << s, layouts[i].streams[s] = {16u + 4u * i, true, {}};
  }
  ShaderRecord shaders[3] = {{11}, {12}, {13}};
  u32 strides[2] = {};
  std::vector<std::unique_ptr<d3d::IndexBuffer>> buffers;
  const auto random_template = [&] {
    Template t{};
    t.layout = rnd() % 4, t.vs = rnd() % 3;
    for (u32 s = 0; s < 16; ++s) {
      const u32 region = rnd() % 3;  // rewritten each frame; now and then; never
      const u32 page = region == 0 ? 2 + rnd() % 900 : region == 1 ? 1200 + rnd() % 800 : 2200 + rnd() % 1500;
      t.device.words[s][3] = (rnd() % 6 ? 8u + 4u * (rnd() % 8) : 0u) | s << 8;
      t.device.words[s][0] = page * 4096 + (rnd() % 1024) * 4, t.device.words[s][1] = 4000 + rnd() % 60000, t.device.words[s][2] = rnd() % 4;
    }
    buffers.push_back(std::make_unique<d3d::IndexBuffer>(d3d::IndexBuffer{{rnd()}, ((rnd() % 8 ? 2200 + rnd() % 1500 : 1200 + rnd() % 800) * 4096u), 60000}));
    t.device.ib = buffers.back().get();
    t.call.indexed = rnd() % 4 != 0, t.call.primitive = rnd() % 2 ? 4 : 6, t.call.count = 30 + rnd() % 300;
    if (t.call.indexed) t.call.base_vertex = rnd() % 60, t.call.start_index = rnd() % 200; else t.call.start_vertex = rnd() % 60;
    return t;
  };
  std::vector<Template> draws;
  for (int i = 0; i < 90; ++i) draws.push_back(random_template());
  for (int i = 0; i < 30; ++i) {  // the same buffers, another part of them
    Template t = draws[rnd() % 90];
    if (rnd() % 3 == 0) t.vs = (t.vs + 1) % 3;  // (the same copies under another object)
    else rnd() % 3 == 0 ? t.call.primitive ^= 2 : (rnd() & 1) ? t.call.count += 3 : t.call.indexed ? t.call.start_index += 7 : t.call.start_vertex += 7;
    draws.push_back(t);
  }
  u32 drawn = 0, without = 0, ones = 0, apart_kicks = 0, waited = 0, waiting = 0, tries = 0;
  const auto kick = [&] {
    for (auto &[key, unused] : fills) {
      Span &s = upload_spans.at(queued.at(key).alloc.ref.offset);
      s.holds = Versions(key.guest, GuestBytes(key)), s.waits = false;
    }
    fills.clear();
    ++g_flush_serial, ++g_queued_generation;
    std::memcpy(began, version, sizeof(began));
  };
  const auto draw = [&](const Template &t, bool quiet) {
    const HostVertexLayout &layout = layouts[t.layout];
    const uint64_t layout_hash = 1000 + t.layout;
    u32 words[kMeshStreams][4], n = 0, h = draw_hash::kSeed;
    for (u32 left = layout.used_mask; left; left &= left - 1, ++n) {
      std::memcpy(words[n], t.device.words[std::countr_zero(left)], 16);
      h = draw_hash::Step(h, uint64_t(words[n][0]) << 32 | words[n][1]);
    }
    static DrawCall call;  // (at one address, as the draws' own are)
    call = t.call;
    g_range_draw.object = nullptr;
    const u32 base = call.indexed ? u32(call.base_vertex) : call.start_vertex;
    // (As WholeGeometryLocked asks: now and then a draw is tried whole first, unless its object waits.)
    const auto find = [&](RangeAsk ask) { return RangeObjectFind(call, shaders[t.vs], strides, layout, layout_hash, base, words, n, h, call.indexed ? t.device.ib : nullptr, ask); };
    if (without_objects) {
    } else if (rnd() % 4 || !find(kRangeWaiting)) {
      if (rnd() % 4 == 0) {
        Check(find(kRangeTried), "found or begun");
        RangeObject &o = *g_range_draw.object;
        if (RangeWholeWaits(o.whole_wait, g_flush_serial)) { ++waiting; } else {
          o.whole_wait = RangeWholeWait(o.whole_wait, g_flush_serial), ++tries;
          Check(RangeWholeWaits(o.whole_wait, g_flush_serial) && !RangeWholeWaits(o.whole_wait, g_flush_serial + 256), "a wait begins, of at most 256 kicks");
        }
      } else find(kRangeDraws);
    } else ++waited;
    Geometry g;
    PrepareGeometry(t.device, call, g);
    if (g.index_view.buffer.ref) {
      const Span &s = pool_spans.at(g.index_view.buffer.offset);
      const u8 *src = physical + t.device.ib->Address + call.start_index * 2;
      Check(s.alive && s.key.guest == src && s.key.count == call.count && s.bytes == g.index_view.size, "an index copy of another draw, or one let go");
      Check(Within(s.holds, src, call.count * 2), "an index copy of old bytes");
      u32 lo, max_index;
      IndexRange(s.holds, call.start_index, call.count, call.primitive, lo, max_index);
      Check(g.first_vertex == base + lo && g.vertex_range == max_index + 1 && g.index_count == call.count, "the index copy's vertices");
      ++index_copies;
    }
    const bool apart = rnd() % 200 == 0;
    if (rnd() % (quiet ? 2000 : 40) == 0 || (apart && (rnd() & 1)))  // another thread's store, in the middle of a draw
      Store((t.device.words[std::countr_zero(rnd() & 1 ? layout.used_mask : layout.used_mask & (layout.used_mask - 1))][0] >> 12) + rnd() % 2);
    if (apart) kick(), ++apart_kicks;  // and a kick
    for (Bind &b : bound) b = {};
    RangeObject *const e = RangeObjectOf(call);
    Check(e || without_objects || (g_mesh_word & kMsRangeTwoSets), "a draw without its object");
    const u32 before = asked_ways;
    if (e) {
      BindRangeObject(*e, t.device, call, shaders[t.vs], strides, layout, layout_hash, g);
      from_objects += n - (asked_ways - before);
    } else {  // (the first time it is seen: BindStreamsLong)
      ++without;
      for (u32 left = layout.used_mask; left; left &= left - 1)
        BindOneStream(&list, t.device, call, shaders[t.vs], strides, layout, layout_hash, g, kNoGpuStreams, nullptr, std::countr_zero(left), nullptr);
    }
    for (u32 left = layout.used_mask; left; left &= left - 1) {
      const u32 stream = std::countr_zero(left);
      const StreamKey key = KeyOf(t.device, layout, layout_hash, g, stream);
      const Bind &b = bound[stream];
      const bool pool = b.ref.ref == &pool_buffer;
      auto &spans = pool ? pool_spans : upload_spans;
      const auto it = spans.find(b.ref.offset);
      if (!b.set || it == spans.end()) { Check(false, "a stream not bound, or to no span"); continue; }
      const Span &s = it->second;
      Check(s.alive, "a span let go is bound");
      Check(s.key == key && s.bytes == b.bytes && b.stride == (key.stride ? layout.streams[stream].host_stride : 0u), "another draw's vertices");
      if (key.count && !s.waits) Check(Within(s.holds, key.guest, GuestBytes(key)), "old bytes");
      ones += !key.stride;
      if (pool) { ++stream_copies; streams.at(key).drawn = g_stream_cache_frame; } else ++uploads_bound;
    }
    ++drawn;
  };
  for (int frame = 0; frame < 6000; ++frame) {
    if (mixed && frame % 8 == 0) without_objects = rnd() % 4 == 0, g_mesh_word = rnd() % 16;
    ++g_stream_cache_frame;
    if (g_stream_cache_frame % kWholeMarkFrames == 0) g_stream_mark_flush = g_flush_serial;
    for (u32 p = 2; p < 1000; ++p) Store(p);
    const bool quiet = frame / 300 % 2;  // (now and then objects live long: hardly a store, few draws)
    if (rnd() % (quiet ? 64 : 8) == 0) for (int i = 0; i < (quiet ? 1 : 6); ++i) (i % 3 == 0 && rnd() % 2 ? StoreOver : Store)(1200 + rnd() % 830);
    if (!quiet && rnd() % 4 == 0) draws[rnd() % draws.size()] = random_template();
    std::vector<int> frame_draws;
    for (size_t i = 0; i < draws.size(); ++i) if ((i * 7 + frame / 40) % 5 && (!quiet || i % 4 == 0)) frame_draws.push_back(int(i));  // (some rest for 40 frames)
    for (int pass = 0; pass < 3; ++pass) {
      for (int i : frame_draws) {
        if (rnd() % 3 == 0) continue;
        const Template &t = draws[i];
        draw(t, quiet);
      }
      if (pass < 2) kick();
      if (rnd() % 4 == 0) for (u32 p = 2 + rnd() % 4; p < 1000; p += 1 + rnd() % 3) Store(p);  // (some buffers are written for each pass)
    }
    kick();
    ++UploadRing::resets;  // the frame's uploads go
    queued.clear(), upload_spans.clear();
    if (frame % 10 == 9) {
      for (auto it = streams.begin(); it != streams.end();) {
        CachedStream &c = it->second;
        if (WholeIdleFrames(g_stream_cache_frame, c.last_used, c.named) < 25) { ++it; continue; }
        if (c.copy) { Check(g_stream_cache_frame - c.drawn >= 25 - 1, "a copy still drawn is dropped as idle"); ++idle_drops; }
        Drop(c);
        it = streams.erase(it);
      }
      for (auto it = index_lists.begin(); it != index_lists.end();)
        if (WholeIdleFrames(g_stream_cache_frame, it->second.last_used, it->second.named) >= 25) { Drop(it->second); it = index_lists.erase(it); } else ++it;
    }
  }
  if (mixed) without_objects = false, g_mesh_word = 15;
  // An index copy let go alone, and its record with it: the only copy of its draw.
  for (int round = 0; round < 200; ++round) {
    Template t = random_template();
    for (auto &w : t.device.words) w[0] = (2 + rnd() % 900) * 4096;
    t.call.indexed = true;
    for (int i = 0; i < 6; ++i) draw(t, true), kick();
    const IndexKey key{physical + t.device.ib->Address + t.call.start_index * 2, t.call.count, t.call.primitive, 1, false};
    const u32 before = g_range_draw.indices;
    draw(t, true);
    Check(g_range_draw.indices == before + 1 && index_lists.at(key).copy, "its index copy from the object");
    Drop(index_lists.at(key));
    index_lists.erase(key);
    draw(t, true);
  }
  // The waits' lengths, at an interval whose low 24 bits run over too.
  for (const uint64_t begin : {uint64_t(5), (uint64_t(1) << 24) - 40, (uint64_t(1) << 32) - 7}) {
    uint64_t now = begin;
    u32 word = 0;
    Check(!RangeWholeWaits(word, now), "no miss, no wait");
    for (u32 miss = 1; miss < 12; ++miss) {
      word = RangeWholeWait(word, now);
      const uint64_t wait = uint64_t(1) << std::min(miss, 8u);
      Check(RangeWholeWaits(word, now + wait - 1) && !RangeWholeWaits(word, now + wait), "2, 4, 8 ... 256 kicks");
      now += wait;
    }
    word = RangeWholeWait(word, now + 300);
    Check(!RangeWholeWaits(word, now + 302), "a miss long after the last wait begins with 2 again");
  }
  std::printf("%u draws waited, %u tried whole\n", waited, tries);
  Check(waited > 10000 && tries > 1000, "enough waits");
  const RangeDraw &r = g_range_draw;
  std::printf("%u draws: %u streams from their objects, %u asked; %u copies and %u uploads bound, %u index copies (%u from objects); %u objects made, %u proven anew, "
              "%u asked again, %u kicks in a draw, %u idle copies dropped, %u uploads of an earlier kick: %s\n", drawn, from_objects, asked_ways, stream_copies, uploads_bound,
              index_copies, r.indices, r.made, r.proven, g_range_seldom.stale, apart_kicks, idle_drops, kicks_reused, bad ? "FAILED" : "ok");
  std::printf("keys %u: %u objects stood past another copy's drop, %u of their parts did not; %u in their second set, %u draws without an object\n", u32(g_mesh_word), g_range_seldom.stood, g_range_seldom.gone, g_range_seldom.second, without);
  std::printf("asked: %u copies, %u changing, %u of one vertex, %u counted, %u others; %u streams of one vertex\n", g_range_seldom.asked[1], g_range_seldom.asked[2], g_range_seldom.asked[3],
              g_range_seldom.asked[4], g_range_seldom.asked[0], ones);
  if (mixed) {
    Check(from_objects > 300000 && g_range_seldom.stood > 5000 && g_range_seldom.stale > 100 && without > 50000, "enough of each");
    return bad != 0;
  }
  Check(!(g_mesh_word & kMsRangeTwoSets) || (g_range_seldom.second > 1000 && without > 500 && without < drawn / 4), "the second set is used");
  Check(ones > 100000 && (!(g_mesh_word & kMsRangeUploads) || g_range_seldom.asked[3] < ones / 15), "streams of one vertex, kept");
  Check(from_objects > 500000 && r.indices > 1000 && r.proven > 1000 && r.made > 1000 && ((g_mesh_word & kMsDropStamps) ? g_range_seldom.stood > 10000 && g_range_seldom.gone > 100 : g_range_seldom.stale > 100) && idle_drops > 100 && kicks_reused > 100, "enough of each");
  return bad != 0;
}
'''


def main():
    wrong = sources()
    for b in wrong:
        print('WRONG:', b)
    if wrong:
        return 1
    cxx = shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
    if not os.path.exists(cxx):
        print('no host C++ compiler: skipped')
        return 0
    with tempfile.TemporaryDirectory() as t:
        open(t + '/t.cpp', 'w', encoding='utf-8').write(HEAD + code + MAIN)
        exe = t + '/t.exe'
        env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
        if subprocess.run([cxx, '-std=c++20', '-O1', '-g', '-w', '-I', os.path.join(R, 'app/src'), '-o', exe, t + '/t.cpp'], env=env).returncode:
            return 1
        return max(subprocess.run([exe, word], env=env).returncode for word in ('15', '3', '1', '0', '16'))


sys.exit(main())
