#!/usr/bin/env python3
"""Port 1800 (renut_direct): a usual draw's one pass from the game's device into the renderer's copy (backend/queued.cpp DirectDelta).

The program's own code (DirectDelta, DirectLaterDelta, DirectDraw, SettleShadow, and the other way: MarkedDelta<true> with a capture,
TakeDelta) with the stand-ins and the model of stream_draw_test.py: after every draw the copy must be the device wherever the renderer reads
it, the hint must name the chunks and fields that a record would have named, and the dirty constant groups must be its groups. In between draws
that go with a capture (another thread has the renderer: they are taken later, before the next one-pass draw), frames that begin, replays that
take a number, changes nothing marked (the sparse check's). Port 1812: a frame's first draw by the program's own RebaseChain, RebaseForDraw and
DirectRebase, with one copy and with a capture: the draw sees the same, and the shadow is the device once somebody wants it.
Port 1823 (renut_direct_batch): each frame has one of the two ways (the program's KeepDrawWay): straight, or its draws are written into the draw stream
and run in rows of any length; it may change between a straight rebase and the choice, as an A/B's halves do.
Port 1815 (renut_direct_held_marks): of the frames whose draws are held most have records with what the marks name as it is (PutHeldDraw, RunHeldDraw),
begun straight too; the draws are looked at by the same model as they are made, the game's device another one by then. A capture among them has what is
held run first, and too many of them in a frame turn the way off for a while.
Port 1871 (renut_direct_one_word): some of those draws are queued by the program's own QueuePlainHeld, the function a hook reaches, with the program's two
locks in one word: the same record, both locks free behind it; and with any one of its looks not as usual it hands the draw on with nothing of it done.

    python tools/tests/direct_draw_test.py        (needs a host C++ compiler; skipped without)
"""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('stream_draw_test', HERE + '/stream_draw_test.py')
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

PASS = r"""
#define REXCVAR_GET(name) true
namespace render_thread { bool HoldsDraws(); }
@HELDKEYS@
constexpr uint64_t DeclarationBit() {
  for (u32 b = 0; b < 64; ++b)
    if ((kReadTouchBits >> b & 1) && TouchBitOffset(b) == (d3d::kDeviceOffsetVertexDeclaration & ~63u))
      return uint64_t(1) << b;
  return 0;
}
constexpr uint64_t kDeclarationBit = DeclarationBit();
static_assert(kDeclarationBit != 0);
void OwnDeclarationMet(const u8 *) { ++g_met; g_delta.own_word = 0x12345678; g_delta.always |= kDeclarationBit; }
struct ChainHint { uint64_t seq = 0, changed[2] = {}; u32 fields = 0; uint64_t packet_key = 0; } g_chain_hint;
constexpr u32 kFieldsAll = 0xFFFFF;
uint64_t g_seq = 1, g_chain_seq = 0, g_chain_vs_dirty = 0, g_chain_ps_dirty = 0;
@LAST@
uint64_t CheckUnmarkedUsual(uint64_t named, uint64_t always, const u8 *bytes) {
  const uint64_t missed = DifferingChunks(kReadTouchBits & ~(named | always), bytes, LastDevice(g_delta), true);
  g_unmarked += missed != 0;
  return missed;
}
uint64_t NextChainSeq() { return ++g_seq; }
struct { uint64_t last_seq = 0; bool valid = false; } g_chain_resume;
std::atomic<uint64_t> g_word_fields_deltas{0}, g_direct_checked{0}, g_direct_differ{0};
struct { int constants = 0; } g_render_chain;
// Fields made up here: a chunk in three has several.
constexpr u32 kChunkFieldMulti = 1u << 31;
struct OneTable { u32 e[kDeltaChunks]; };
constexpr OneTable MakeOne() {
  OneTable t{};
  for (u32 c = 0; c < kDeltaChunks; ++c)
    t.e[c] = c % 3 == 0 ? kChunkFieldMulti : c % 7 == 1 ? 0 : (0x9E37u * c & 0xFFFF) | (c % 19) << 16;
  return t;
}
constexpr OneTable kChunkFieldOneTable = MakeOne();
u32 ChunkMaskFieldsParts(u32 c, u32 diff) { return ((diff & 0xFF) != 0) << (c % 17) | ((diff & 0xFF00) != 0) << (c % 13 + 3); }
u32 ChunkMixedFields(u32 c, u32 e, u32 diff) { return e == kChunkFieldOneTable.e[c] ? ChunkMaskFieldsParts(c, diff) : ~0u; }  // (port 1872: index_header_early_test.py)
u32 FieldsOf(u32 c, u32 diff) {
  const u32 e = kChunkFieldOneTable.e[c];
  return e & kChunkFieldMulti || (kShortTouchBit && c == kTouchFirstChunk + u32(std::countr_zero(kShortTouchBit))) ? ChunkMaskFieldsParts(c, diff)
         : u32((diff & e) != 0) << (e >> 16);
}
@WORDS@
bool g_busy = false, g_in_turn = false;
void RunLeft();
namespace render_thread {
struct Look { bool held = false; std::atomic<bool> hold_both{true}; } g_push_look;  // (port 1811: something is held back before a push)
using PushLook = Look;
int g_left_there = 0, g_puts = 0, g_full = 0;
bool HeldMayFollow(const PushLook &look) { return !look.held && !g_left_there; }
bool PutHeld(const void *b, void (*fn)(void *), void *item);  // (port 1871)
inline void RowHasMuch() {}  // (port 1875: held_row_length_test.py)
void RunFullRow(renut::gpu::direct::Key me);
int g_before = 0;
bool g_holds = false, g_holds_late = false;  // port 1823: this frame's draws are held; it comes to that while the frame is begun
bool DirectOn() { return true; }
bool HoldsDraws() { return g_holds; }
bool g_not_yet = false;  // the mode does not run
bool UsualDirect(const Look &look) { return !look.held; }
bool BeforeDirect() { Check(g_push_look.held, "asked only then"); if (g_not_yet) return false; ++g_before; return true; }
bool BeginDirect() { Check(!g_in_turn, "one turn"); Check(!g_push_look.held || g_before, "what is held goes first"); g_before = 0; if (g_busy) return false; RunLeft(); return g_in_turn = true; }
void EndDirect() { Check(g_in_turn, "a turn to end"); g_in_turn = false; }
}
constexpr u32 kHandOverAskIndex = 0, kHandOverHeldLines = 64;
u8 HandOverSwitches() { return g_draw_side.hand_over; }
void AskIndexHeader(const u8 *, u32) {}
void AskMeshObject(const u8 *bytes, const DrawCall &) { Check(g_in_turn && bytes == native::g_setter_hot.dev_bytes, "port 1831: asked in the turn, of the device"); }
void SetReplayStackHeaders(const void *) {}
void CountImmediateDraw() {}
// Around a rebase (port 1812): every key as its default has it.
enum { kGrowRebase = 9 };
constexpr u32 kHandOverWordCensus = 2, kHandOverMaterialKey = 4, kHandOverMaterialClasses = 8;
struct HandOverCensus { bool word_census = false, material_key = false, material_classes = false; static HandOverCensus Now() { return {}; } };
template <typename T> T *GuestPtr(u32) { return reinterpret_cast<T *>(native::g_setter_hot.dev_bytes); }
void TakeDeltaMarks(u32) { (void)native::TakeMarks(native::g_touch[3]); }
void PlaceDeltaShadow(u32, const u8 *, bool) {}
bool MarksLearnOn() { return false; }
uint64_t g_marks_learned = 0;
bool DeltasVerifyOn() { return false; }
bool SasrtKickNotesOn() { return false; }
bool NextDeltaPrefetchKey() { return false; }
bool MarksBlindTakeKey() { return true; }
bool GroupsUncomparedKey() { return false; }
bool FallbackGroupsKey() { return true; }
bool DeltaOutPrefetchOffKey() { return true; }
bool StagingOn() { return false; }
namespace ssasr::host50 { bool On(int) { return true; } int N(int n) { return n; } }
@WAY@
using renut::gpu::StreamReadyWhen;
std::atomic<bool> g_ring_rows{false};
bool g_new_row = false;
int g_ways_kept = 0, g_at_start = 0;
const void *g_ring_start = nullptr;
void HeldRowDone() { g_new_row = g_ring_rows; if (g_ring_rows) g_draw_stream.RowDone(); }  // (queued.cpp's, of the one ring that is here)
void KeepUsualWay(DeltaChain &c, u32 va, const u8 *) {
  render_thread::g_holds |= render_thread::g_holds_late;
  KeepDrawWay(c, true);
  g_ring_rows = !(g_ways_kept++ % 4 == 1);  // port 1817
  g_new_row = g_new_row && g_ring_rows;
  g_draw_stream.Use(!c.direct || c.holds, true, g_ways_kept % 3 == 0 ? StreamReadyWhen::kStart : g_ways_kept % 3 == 1 ? StreamReadyWhen::kNone : StreamReadyWhen::kAsk, g_ring_rows ? renut::gpu::StreamRows::kTold : renut::gpu::StreamRows::kNone);
  c.usual_va = va;
}
int g_steps = 0;  // MarkUnmarkedGroups, the guard's look, the kicks' notes: each once, before the marks are taken
struct { int period = 1; } g_layout_guard;
void MarkUnmarkedGroups(d3d::Device *) { ++g_steps; }
void LayoutGuardLook(const d3d::Device *) { ++g_steps; }
void SasrtNoteKickStreams(const u8 *) { ++g_steps; }
void SetChainId(uint64_t) {}
uint64_t g_chain_count = 0;
bool g_resume_verify_have = false;
bool ImmediatePacketKeysOn() { return false; }
bool ImmediateKeysFirst() { return false; }
void RebuildImmediatePacketKey(const u8 *) {}
void RebuildMaterialKey(const u8 *) {}
struct { int state = 0; } g_material_key;
void MaterialCensusNote(int) {}
void MaterialClassesNote(const u8 *, const void *) {}
struct { bool valid = false; int state = 0; } g_immediate_key;
uint64_t ImmediatePacketKeyOf(int, const DrawCall &) { return 0; }
void PrefetchHostPacket(uint64_t) {}
bool ChainConstantsOn() { return true; }
u32 LastBindingOf(u32) { return g_next.binding; }
u32 g_bound = 0;
void ApplyBindingLocked(u32 b) { g_bound = b; }
void ClearChainHint() {}
void DirectVerify(const u8 *before, const u8 *now);
void DrawStateLocked(const u8 *device, const DrawCall &call, const int *);
@TAKE@
@SETTLED@
@REBASE@
@DIRECT@
void DeltaForDraw(const u8 *delta) {
  const uint64_t seq = NextChainSeq();
  seq == g_chain_seq + 1 ? TakeDelta<true>(delta, seq) : TakeDelta<false>(delta, seq);
}
@HELD@
struct { std::atomic<size_t> waiting{0}; } g_callback_line;
std::atomic<u32> g_note_last{0x40001000};
int g_apart = 0;
@LOOKS@
@BEGUN@
@BOTH@
"""

# (begin_held_test.py has the program's own here: a Begin*Vertices draw that waits in the draw stream, tt_begin_held)
NONE_BEGUN = r"""
bool g_vertices_wait = false;
u32 VerticesWaitingSlot(u32) { return 0; }
bool VerticesWaitingNoneIn(size_t) { return !g_vertices_wait; }
bool VerticesWaitBegunAlone(size_t) { return false; }
enum class Begun : u32 { kPut, kNone, kTurnGone };
Begun PutBegun(u32, u32, renut::gpu::direct::Key) { Check(false, "no draw is begun here"); return Begun::kNone; }
void QueueHeldApart(u32, u32, u32, u32, u32, bool) { ++g_apart; }
"""

MAIN = r"""
struct Expect { std::vector<u8> delta, device; u32 bind; DrawCall call; bool next, rebase = false; std::vector<u8> own[2], actual; };
Expect g_expect;
std::deque<std::pair<std::vector<u8>, Expect>> g_left;
uint64_t g_want_vs = 0, g_want_ps = 0;
bool g_one_pass = false;  // the draw being made has no capture
int g_direct = 0, g_captured = 0, g_waited = 0, g_later = 0;
std::vector<u8> g_was(d3d::kDeviceSnapshotSize);  // the renderer's copy before the draw
bool Read(u32 at) { return (at >= kDeltaVertexF && at < kDeltaTailBegin) || [&] {
  for (u32 b = 0; b < 64; ++b)
    if (((kReadTouchBits >> b) & 1) && at >= kTouchBit.at[b] && at < kTouchBit.at[b] + DeltaChunkSize(kTouchBit.chunk[b])) return true;
  return false; }(); }
std::vector<bool> g_read;
void DrawStateLocked(const u8 *device, const DrawCall &call, const int *) {
  const Expect &w = g_expect;
  bool same = device == g_delta_device;
  for (u32 at = 0; at < d3d::kDeviceSnapshotSize; ++at)
    same &= !g_read[at] || device[at] == w.device[at];
  Check(same, "the renderer's copy is the device");
  Check(call.primitive == w.call.primitive && call.count == w.call.count, "the call");
  if (w.own[0].empty() && w.own[1].empty())
    Check(call.up_vertices == w.call.up_vertices, "the call's vertices");
  else
    for (int k = 0; k < 2; ++k) {  // (port 1815: in the record)
      const u8 *const has = k ? call.up_indices : call.up_vertices;
      Check(w.own[k].empty() ? !has : has && !(uintptr_t(has) & 63) && !std::memcmp(has, w.own[k].data(), w.own[k].size()), "the draw's own data");
    }
  DeltaHeader h;
  std::memcpy(&h, w.delta.data(), sizeof(h));
  Check(g_chain_hint.seq == g_seq && g_chain_seq == g_seq && (g_chain_resume.last_seq == g_seq || (g_chain_resume.last_seq < g_seq && g_one_pass)), "the draw's number");
  u32 fields = 0;
  for (u32 b = 0; b < 64; ++b)
    if ((kReadTouchBits >> b) & 1) {
      const u32 c = kTouchBit.chunk[b], at = kTouchBit.at[b];
      if ((h.chunks[c / 64] >> (c % 64)) & 1)
        fields |= FieldsOf(c, ChunkWordsDiffer(DeltaChunkSize(c) / 4, &g_was[at], &w.device[at]));
    }
  if (w.next)
    Check(g_chain_hint.changed[0] == h.chunks[0] && g_chain_hint.changed[1] == h.chunks[1] && g_chain_hint.fields == fields, "the chunks and fields named");
  else
    Check(!~g_chain_hint.changed[0] && !~g_chain_hint.changed[1] && g_chain_hint.fields == kFieldsAll, "everything named");
  g_want_vs |= h.vs, g_want_ps |= h.ps;
  Check(g_chain_vs_dirty == g_want_vs && g_chain_ps_dirty == g_want_ps, "the dirty groups");
  if (w.rebase)
    g_chain_vs_dirty = g_chain_ps_dirty = g_want_vs = g_want_ps = 0;  // (as the renderer that has taken them)
  Check(g_bound == w.bind, "the bind");
  std::memcpy(g_was.data(), g_delta_device, g_was.size());
}
void Capture(const std::vector<u8> &delta, Expect &&w) {  // DrawUsualDelta
  const uint64_t seq = NextChainSeq();
  w.next = seq == g_chain_seq + 1;
  g_expect = std::move(w);
  if (g_expect.next)
    TakeDelta<true>(delta.data(), seq);
  else
    TakeDelta<false>(delta.data(), seq);
  ApplyBindingLocked(g_expect.bind);
  DrawStateLocked(g_delta_device, g_expect.call, nullptr);
}
int g_held_draws = 0, g_rows = 0, g_way_kept = 0;
std::deque<Expect> g_held_expect;
std::vector<std::pair<void *, Expect>> g_held_marks;  // port 1815: the records that wait, and what each draw is to be
int g_both = 0;
bool render_thread::PutHeld(const void *b, void (*fn)(void *), void *item) {
  const direct::Door &door = g_delta.mutex.door;
  Check(door.flag && door.who == (direct::ThisThreadKey() | direct::kShort), "with both locks");
  QueuePrefetchedPlain(item, b, fn, item, 0);
  return ++g_puts % 7 == 0;
}
void render_thread::RunFullRow(direct::Key me) {
  Check(g_delta.mutex.door.who == (me | direct::kShort), "the turn is still taken");
  ++g_full;
  g_delta.mutex.door.who = 0x7770;  // (HoldFull; and another thread has taken it since)
}
int g_marks_draws = 0, g_marks_rows = 0, g_marks_early = 0, g_as_delta = 0, g_verified = 0, g_own_data = 0, g_rests = 0;
std::mt19937_64 g_row_rng(1815);
void DirectVerify(const u8 *before, const u8 *now) {
  ++g_verified;
  Check(!std::memcmp(before, g_was.data(), g_was.size()) && !std::memcmp(now, g_expect.actual.data(), d3d::kDeviceSnapshotSize), "the device kept for the check");
}
void RunHeldMarks() {
  if (g_held_marks.empty())
    return;
  Check(g_ring.empty() && !render_thread::g_not_yet, "one of the two ways in a frame");
  ++g_marks_rows;
  std::vector<u8> now(native::g_setter_hot.dev_bytes, native::g_setter_hot.dev_bytes + d3d::kDeviceSnapshotSize);
  for (u32 at = 0; at < now.size(); ++at)  // (the game goes on: no draw may read its device any more)
    native::g_setter_hot.dev_bytes[at] = u8(now[at] ^ 0x5A);
  const u8 switches = g_draw_side.hand_over;
  for (auto &[item, w] : g_held_marks) {
    if (g_row_rng() % 25 == 0)  // (an image or a replay was drawn in between)
      NextChainSeq();
    g_draw_side.hand_over = g_row_rng() % 12 ? kHandOverUsual | (g_row_rng() % 2 ? kHandOverHeldLines : 0) : 0;
    w.next = g_seq == g_chain_seq;
    g_own_data += !w.own[0].empty() || !w.own[1].empty();
    g_expect = std::move(w);
    g_one_pass = true;
    g_as_delta += !g_draw_side.hand_over;
    RunHeldDraw(item);
    g_one_pass = false;
    ++g_marks_draws;
  }
  g_draw_side.hand_over = switches;
  g_held_marks.clear();
  HeldRowDone();
  std::memcpy(native::g_setter_hot.dev_bytes, now.data(), now.size());
}
void RunHeldRow() {  // each record as the renderer takes it (its delta, call and bind are looked at there), then into its copy of the device
  RunHeldMarks();
  g_rows += !g_ring.empty();
  while (!g_ring.empty()) {
    const std::vector<u8> delta = g_ring.front().second.delta;
    ::RunCaptureItem(g_ring.front().first);
    g_ring.pop_front();
    Expect w = std::move(g_held_expect.front());
    g_held_expect.pop_front();
    g_one_pass = false;
    Capture(delta, std::move(w));
    ++g_held_draws;
  }
}
void render_thread::FinishHeld() {
  ++g_marks_early;
  RunHeldRow();
}
void RunLeft() {
  const Expect mine = g_expect;  // (a first draw's is there already: what was left goes before it)
  while (!g_left.empty()) {
    auto one = std::move(g_left.front());
    g_left.pop_front();
    Capture(one.first, std::move(one.second));
    ++g_waited;
  }
  g_expect = mine;
}
// A frame's first draw: with a capture (the shadow written too), or without.
void First(std::mt19937_64 &rng, Model &model, const u8 *device, int &direct, int &captured) {
  RunHeldRow();  // (g_expect is this draw's from here on)
  DeltaChain &c = g_delta;
  auto *const dev = reinterpret_cast<d3d::Device *>(native::g_setter_hot.dev_bytes);
  c.device = nullptr;
  std::memcpy(model.shadow.data(), device, d3d::kDeviceSnapshotSize);
  g_expect = Expect{std::vector<u8>(32), model.shadow, u32(rng()) | 1, {}, false, true};
  DeltaHeader all{};
  all.vs = all.ps = ~uint64_t(0);
  std::memcpy(g_expect.delta.data(), &all, sizeof(all));
  g_expect.call.primitive = u32(rng() % 14), g_expect.call.count = u32(rng());
  g_next.binding = g_expect.bind;
  const DrawCall call = g_expect.call;
  dev->m_Pending[0] = rng(), dev->m_Pending[3] = rng(), native::g_touch[3].chunks = rng(), native::g_touch[3].before = rng();
  std::memcpy(const_cast<u8 *>(model.shadow.data()), device, 40);
  g_expect.device = model.shadow;
  g_steps = 0, render_thread::g_not_yet = false;
  g_busy = rng() % 4 == 0;
  g_stack_bound = rng() % 8 == 0;
  render_thread::g_push_look.held = rng() % 6 == 0;
  g_twin_holding = render_thread::g_push_look.held && rng() % 2;
  g_draw_side.hand_over = rng() % 6 ? kHandOverUsual : 0;
  const bool was_direct = c.direct;
  render_thread::g_holds = rng() % 5 < 2;
  render_thread::g_holds_late = rng() % 9 == 0;
  banjo::renut_gpu::g_ab_off_plain = rng() % 4 == 0 ? 1230 : 0;  // (port 1815: the in-run A/B's halves)
  const bool marks = render_thread::g_holds && HeldMarksOn();
  const bool now = was_direct && (!render_thread::g_holds || marks) && !g_busy && !g_stack_bound && !g_twin_holding && g_draw_side.hand_over;
  if (!now)
    RunLeft();
  std::memset(c.shadow, 0xEE, d3d::kDeviceSnapshotSize);  // (nothing of it may be read before it is settled)
  if (now) {
    // (the pending masks are the device's first bytes: taken before the copy, so the copy has them as 0)
    std::memset(g_expect.device.data(), 0, 40);
    Check(DirectRebase(c, 0x40001000, call), "a frame's first draw in one copy");
    Check(c.stale == kStaleWhole && g_steps == 3, "its steps");
    ++direct;
    Check(c.direct, "begun straight, so all of it is");
    Check(c.holds == (render_thread::g_holds && HeldMarksOn()), "held by the marks if draws are held");
    g_way_kept += render_thread::g_holds && !c.holds;
  } else {
    Check(!was_direct || (render_thread::g_holds && !marks) || !DirectRebase(c, 0x40001000, call), "not straight now");
    Check(!g_steps && !c.device.load(), "not now, and nothing taken");
    render_thread::g_before = 0;
    DrawCapture capture;
    RebaseChain(0x40001000, dev, device, &capture, false);
    Check(c.direct == (!render_thread::g_holds || HeldMarksOn()) && c.holds == (render_thread::g_holds && HeldMarksOn()), "the frame's way");
    Check(!c.stale && capture.snapshot == SnapshotKind::Rebase && !std::memcmp(c.shadow, device, d3d::kDeviceSnapshotSize), "the shadow of a capture");
    std::memset(g_expect.device.data(), 0, 40);
    RebaseForDraw(capture.state.data());
    DrawChainOther(call, g_expect.bind);
    ++captured;
  }
  if (g_held_rest > 3)
    ++g_rests, g_held_rest = 3;
  Check(c.device.load() == dev && !native::g_touch[3].chunks && !native::g_touch[3].before && !dev->m_Pending[0] && !dev->m_Pending[3], "the marks are taken");
  Check(!std::memcmp(g_delta_device, device, d3d::kDeviceSnapshotSize), "all of the device");
  std::memset(model.shadow.data(), 0, 40);
  if (now && rng() % 5 == 0) {
    SettleShadow(~uint64_t(0));
    Check(!c.stale && !c.StaleGroups() && !std::memcmp(c.shadow, device, d3d::kDeviceSnapshotSize), "the shadow fetched at once");
  }
  g_busy = g_stack_bound = false;
}
int main() {
  std::mt19937_64 rng(1800);
  for (u32 at = 0; at < d3d::kDeviceSnapshotSize; ++at)
    g_read.push_back(Read(at));
  alignas(64) static u8 device[d3d::kDeviceSnapshotSize];
  for (u8 &b : device)
    b = u8(rng());
  std::memset(device, 0, 40);
  native::g_setter_hot.dev_bytes = device;
  Model model;
  DeltaChain &c = g_delta;
  c.own_word = 0x12345678;
  c.direct = true;
  Check(g_draw_stream.Make(DrawStream::kLeast), "the ring's memory");
  g_draw_stream.Use(true);
  g_ring_start = g_draw_stream.Begin();
  g_held_devices.resize(size_t(kHeldDevices) * d3d::kDeviceSnapshotSize);
  g_stream_hashed.resize(g_draw_stream.size() / 128);
  bool many = false;  // (a frame with many targets on the guest's stack)
  std::vector<u8> data(5000);
  for (u8 &b : data)
    b = u8(rng());
  int settled = 0, whole = 0, first = 0, first_captured = 0;
  for (int i = 0; i < 260000; ++i) {
    if (i % 150 == 0) {
      First(rng, model, device, first, first_captured);
      many = rng() % 40 == 0;
      c.always = rng() % 2 ? uint64_t(1) << 20 : 0;
      g_draw_hot.mark_check = 37;
      if (u32(c.check_at - c.stream_draws - 1) >= 37)
        c.check_at = c.stream_draws + 37;
    }
    g_draw_side.hand_over = rng() % 50 ? kHandOverUsual : 0;
    const uint64_t touched = Few(rng) & kReadTouchBits, named = Few(rng) & Few(rng) & kReadTouchBits, vs = Few(rng) & Few(rng), ps = Few(rng) & Few(rng);
    for (u32 b = 0; b < 64; ++b) {
      const bool lost = rng() % 15000 == 0 && ((kReadTouchBits >> b) & 1);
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
    const bool meets = rng() % 300 == 0;
    if (meets) {  // the device's own declaration bound, with no mark
      c.own_word = u32(rng()) | 2;
      std::memcpy(device + d3d::kDeviceOffsetVertexDeclaration, &c.own_word, 4);
    }
    const int met = g_met;
    Expect w;
    w.bind = u32(rng()) | 1;
    w.call.primitive = u32(rng() % 14), w.call.count = u32(rng());
    w.call.up_vertices = rng() % 3 ? nullptr : device;
    g_next.binding = w.bind;
    const auto want = [&](bool check) {
      std::vector<u8> now(device, device + sizeof(device));
      std::vector<u8> delta = model.Delta(now, touched, named, c.always | (meets ? kDeclarationBit : 0), vs, ps, check);
      w.device = model.shadow;  // (the device, but for a change nothing marked, until the sparse check finds it)
      return delta;
    };
    if (rng() % 40 == 0)
      g_busy = !g_busy && rng() % 3 == 0;
    g_stack_bound = rng() % 90 == 0;
    if (c.holds) {  // port 1815: ... by their marks alone
      const int early = g_marks_early;
      g_stack_bound = rng() % (many ? 8 : 200) == 0, g_twin_holding = 0;
      render_thread::g_push_look.held = render_thread::g_not_yet = false;
      w.call.up_vertices = nullptr;
      if (StreamDraw *const draw = HeldPlaceFor<true>(device)) {
        // Port 1817: a row's first record lies where every row's first record does.
        if (g_new_row)
          ++g_at_start, Check(draw == g_ring_start, "a row begins at the ring's start");
        const bool checked = c.stream_draws + 1 == c.check_at;
        w.delta = want(checked);
        c.direct_verify = rng() % 30 == 0, c.stream_verify = rng() % 30 == 0;
        w.actual.assign(device, device + sizeof(device));
        std::memset(w.actual.data(), 0, 40);  // (the masks are taken)
        u32 bytes[2] = {};
        draw->call = w.call;
        if (rng() % 8 == 0)
          for (int k = 0; k < 2; ++k)
            if ((bytes[k] = rng() % 3 ? u32(rng() % 5000) : 0) != 0) {
              w.own[k].assign(data.begin(), data.begin() + bytes[k]);
              (k ? draw->call.up_indices : draw->call.up_vertices) = data.data();
            }
        const bool plain = !PlainLooks(c) && !bytes[0] && !bytes[1] && rng() % 2;
        if (plain && rng() % 2) {  // (port 1871)
          c.direct_plain = true;
          const u32 start = u32(rng()), base = u32(rng());
          const bool indexed = rng() % 2;
          const auto queue = [&] { QueuePlainHeld(0x40001000, w.call.primitive, start, w.call.count, base, indexed); };
          direct::Door &door = c.mutex.door;
          if (rng() % 4 == 0) {  // one thing that is not as usual
            const u32 which = u32(rng() % 13), draws = c.stream_draws, usual = c.usual_va;
            const uint64_t head = g_draw_stream.head(), marks = native::g_touch[3].chunks | native::g_touch[3].before;
            const int apart = g_apart;
            uint64_t masks[5], after[5];
            std::memcpy(masks, device, 40);
            const auto change = [&](bool on) {
              switch (which) {
              case 0: render_thread::g_push_look.hold_both = !on; break;
              case 1: g_callback_line.waiting = on; break;
              case 2: g_vertices_wait = on; break;
              case 3: g_note_last = on ? 0x40002000 : 0x40001000; break;
              case 4: door.flag = on; break;
              case 5: door.who = on ? 0x5550 | u32(rng() % 2) : 0; break;
              case 6: c.usual_va = on ? kNoUsualDevice : usual; break;
              case 7: c.direct_plain = !on; break;
              case 8: c.holds = !on; break;
              case 9: c.guard_look = on; break;
              case 10: native::g_setter_hot.dev_va = on ? 0x40002000 : 0x40001000; break;
              case 11: render_thread::g_push_look.held = on; break;
              case 12: render_thread::g_left_there = on; break;
              }
            };
            change(true);
            const u32 who = door.who;
            const bool flag = door.flag;
            queue();
            std::memcpy(after, device, 40);
            Check(g_apart == apart + 1 && c.stream_draws == draws && g_draw_stream.head() == head && !std::memcmp(masks, after, 40) &&
                  marks == (native::g_touch[3].chunks | native::g_touch[3].before) && door.who == who && door.flag == flag, "handed on with nothing of it done");
            change(false);
          }
          const int puts = render_thread::g_puts, full = render_thread::g_full, apart = g_apart;
          queue();
          ++g_both;
          const bool row = render_thread::g_puts % 7 == 0;
          Check(render_thread::g_puts == puts + 1 && g_apart == apart && !door.flag && door.who == (row ? 0x7770 : 0), "put into the list, both locks free");
          Check(render_thread::g_full == full + row, "a full row is run");
          door.who = 0;
          Check(draw->call.indexed == indexed && draw->call.base_vertex == i32(base) && draw->call.start_index == (indexed ? start : 0) &&
                draw->call.start_vertex == (indexed ? 0 : start) && !draw->call.tessellation, "the call as its hook gives it");
        } else if (plain) {  // (port 1818)
          const auto *const word = PutHeldDraw<true>(c, draw, 0, 0);
          Check(word == (render_thread::g_plain_holds % 3 ? &render_thread::g_turn_word : nullptr), "the turn's word is handed on");
        } else {
          Check(!PutHeldDraw<false>(c, draw, bytes[0], bytes[1]), "nothing to hand on");
        }
        c.direct_verify = c.stream_verify = false;
        g_new_row = false;  // (also where the sparse check has had the row run: this record had been begun)
        Check(c.stale && g_pushed == draw && g_pushed_fn == &RunHeldDraw, "held, the shadow behind");
        Check(g_marks_early == early + checked, "run early for the sparse check alone");
        g_held_marks.emplace_back(draw, std::move(w));
      } else {
        Check(g_stack_bound, "full only while something waits");
        const u32 settles = g_held_settles;
        const bool stale = c.stale != 0;
        if (g_delta.stale)  // QueueUsualDraw
          SettleShadow(~uint64_t(0));
        Check(g_held_marks.empty() && g_marks_early == early + stale && g_held_settles == settles + stale, "what is held is run before the shadow is fetched");
        w.delta = want(g_draw_hot.marked_deltas + 1 >= u32(g_draw_hot.mark_check));
        DrawCapture capture;
        const u32 size = MarkedDelta<true>(0, dev, device, CapturePlace{&capture});
        Check(size == w.delta.size() && !std::memcmp(capture.state.data(), w.delta.data(), size), "the pool's delta behind held marks");
        bool same = !c.stale && !c.StaleGroups();
        for (u32 at = 0; at < d3d::kDeviceSnapshotSize; ++at)
          same &= !g_read[at] || c.shadow[at] == model.shadow[at];
        Check(same, "the shadow behind held marks");
        Capture(w.delta, Expect(w));
      }
      if (g_held_marks.size() >= size_t(1 + rng() % 60))
        RunHeldRow();
      Check(!(dev->m_Pending[0] | dev->m_Pending[1] | dev->m_Pending[2] | dev->m_Pending[3] | dev->m_Pending[4]) &&
            !((native::g_touch[3].chunks | native::g_touch[3].before) & kReadTouchBits), "the marks are taken by a draw held so");
      Check(g_met == met + meets, "the device's own declaration is met by a draw held so");
      if (g_fail > 10)
        break;
      continue;
    }
    if (!c.direct) {  // port 1823: a frame whose draws are held
      if (rng() % 25 == 0) {
        RunHeldRow();
        NextChainSeq();
      }
      g_stack_bound = false, g_twin_holding = 0, g_draw_side.hand_over = rng() % 10 ? kHandOverUsual : 0;
      w.call.up_vertices = nullptr;
      if (StreamDraw *const draw = StreamPlaceFor(device); draw && rng() % 40) {
        g_new_row = false;  // (these rows, in this model, do not tell the ring)
        w.delta = want(c.stream_draws + 1 == c.check_at);
        draw->call = w.call;
        g_next = Want{w.delta, {}, {}, w.call, w.bind};
        g_held_expect.push_back(std::move(w));
        PlainLooks(c) || rng() % 2 ? PutStreamDraw<false>(draw, 0, 0) : PutStreamDraw<true>(draw, 0, 0);
      } else {  // the pool's, behind what is held
        if (g_delta.stale)
          SettleShadow(~uint64_t(0));
        w.delta = want(g_draw_hot.marked_deltas + 1 >= u32(g_draw_hot.mark_check));
        DrawCapture capture;
        const u32 size = MarkedDelta<true>(0, dev, device, CapturePlace{&capture});
        Check(size == w.delta.size() && !std::memcmp(capture.state.data(), w.delta.data(), size), "the pool's delta in a held frame");
        RunHeldRow();
        Capture(w.delta, Expect(w));
      }
      if (g_ring.size() >= size_t(1 + rng() % 60))
        RunHeldRow();
      Check(!(dev->m_Pending[0] | dev->m_Pending[1] | dev->m_Pending[2] | dev->m_Pending[3] | dev->m_Pending[4]) &&
            !(native::g_touch[3].chunks & kReadTouchBits), "the marks are taken by a held draw");
      if (g_fail > 10)
        break;
      continue;
    }
    render_thread::g_push_look.held = rng() % 30 == 0;
    render_thread::g_not_yet = render_thread::g_push_look.held && rng() % 4 == 0;
    g_twin_holding = render_thread::g_push_look.held && rng() % 3 == 0;  // (the flag is one of those UsualDirect reads)
    const bool held_back = g_twin_holding || render_thread::g_not_yet;
    if (rng() % 25 == 0) {  // a replay draws in between
      RunLeft();
      NextChainSeq();
    }
    const bool usual = g_draw_side.hand_over != 0;
    // What the pass has to give is worked out before it (the marks are taken by it): the model's delta at its own count.
    if (!g_busy && !g_stack_bound && !held_back && usual) {
      w.delta = want(c.stream_draws + 1 == c.check_at);
      const DrawCall call = w.call;
      RunLeft();
      w.next = g_seq == g_chain_seq;
      g_later += !w.next;
      g_expect = std::move(w);
      g_one_pass = true;
      Check(rng() % 2 ? DirectDrawHere<true>(c, call) : DirectDraw(c, call), "a draw in one pass");
      g_one_pass = false;
      ++g_direct;
      Check(c.stale, "the shadow is behind");
    } else {
      const uint64_t stale = c.stale;
      Check(!(rng() % 2 ? DirectDrawHere<true>(c, w.call) : DirectDraw(c, w.call)), "not now");
      render_thread::g_before = 0;
      Check(((native::g_touch[3].chunks | native::g_touch[3].before) & kReadTouchBits) == touched, "nothing taken");
      if (g_delta.stale)  // QueueUsualDraw
        whole += c.stale == kStaleWhole, SettleShadow(~uint64_t(0)), ++settled;
      (void)stale;
      const bool check = g_draw_hot.marked_deltas + 1 >= u32(g_draw_hot.mark_check);
      w.delta = want(check);
      DrawCapture capture;
      const u32 size = MarkedDelta<true>(0, dev, device, CapturePlace{&capture});
      Check(size == w.delta.size() && !std::memcmp(capture.state.data(), w.delta.data(), size), "the capture's delta");
      Check(!c.stale && !c.StaleGroups(), "nothing stale while a draw waits");
      bool same = true;
      for (u32 at = 0; at < d3d::kDeviceSnapshotSize; ++at)
        same &= !g_read[at] || c.shadow[at] == model.shadow[at];
      Check(same, "the shadow");
      std::vector<u8> delta(capture.state.data(), capture.state.data() + size);
      if (g_busy)
        g_left.emplace_back(std::move(delta), std::move(w));
      else
        RunLeft(), Capture(delta, std::move(w));
      ++g_captured;
    }
    Check(!(dev->m_Pending[0] | dev->m_Pending[1] | dev->m_Pending[2] | dev->m_Pending[3] | dev->m_Pending[4]) && !native::g_touch[3].before && !(native::g_touch[3].chunks & kReadTouchBits),
          "the marks are taken");
    Check(g_met == met + meets, "the device's own declaration is met at the draw that has it first");
    if (g_left.size() > 300)
      g_busy = false;
    if (g_fail > 10)
      break;
  }
  RunHeldRow();
  RunLeft();
  const bool last = c.direct && !c.holds;
  render_thread::g_holds = last, c.stale = 0, g_held_rest = 5;
  KeepDrawWay(c, true);
  Check(c.direct != last && !c.holds && g_direct_draws_before == uint64_t(g_direct) && g_stream_draws_before > uint64_t(g_held_draws + g_marks_draws) - 5000 &&
        g_stream_draws_before <= uint64_t(g_held_draws + g_marks_draws), "the draws of each way, told apart");
  std::printf("%d draws held by their marks alone, in %d rows (%d times early), %d made as a delta, %d with data of their own, %d looked at whole, "
              "%d rests from it\n", g_marks_draws, g_marks_rows, g_marks_early, g_as_delta, g_own_data, g_verified, g_rests);
  std::printf("%d rows from the ring's start\n", g_at_start);
  Check(g_at_start > 1000, "enough rows from the ring's start");
  Check(g_marks_draws > 20000 && g_marks_early > 300 && g_as_delta > 1000 && g_own_data > 1000 && g_verified > 300 && g_rests > 3, "enough held so");
  std::printf("%d of them with both locks at once, %d handed on\n", g_both, g_apart);
  Check(g_both > 5000 && g_apart > 1000, "enough with both locks at once");
  Check(g_stream_checked > 1000 && !g_stream_differ, "the records' hashes");
  std::printf("%d draws held, in %d rows; %d frames begun straight as the halves changed\n", g_held_draws, g_rows, g_way_kept);
  Check(g_held_draws > 20000 && g_rows > 1000 && g_way_kept > 10, "enough held");
  std::printf("%d draws in one pass (%d behind another list's), %d with a capture (%d of them waited), the shadow fetched %d times (%d of them whole), "
              "%d unmarked changes found, %d first draws in one copy, %d with a capture\n",
              g_direct, g_later, g_captured, g_waited, settled, whole, g_unmarked, first, first_captured);
  Check(whole > 100 && first > 200 && first_captured > 100, "enough first draws");
  Check(g_direct > 40000 && g_captured > 2000 && g_waited > 1000 && settled > 500 && g_later > 1000 && g_unmarked > 20 && c.chunks < uint64_t(1) << 40, "enough of each");
  std::printf(g_fail ? "%d WRONG\n" : "ALL OK\n", g_fail);
  return g_fail != 0;
}
"""


def find_cxx():
    return os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', 'C:/Program Files/LLVM/bin/clang++.exe') if os.path.exists(p)), None)


def source_with(text, main, begun):
    """the test's program: the program's own code with the stand-ins, 'main' behind them; 'begun': what a draw begun in the draw stream is"""
    fn = lambda start: S.between(text, start, '\n}\n', 3)
    pieces = {
        'WORDS': fn('[[gnu::always_inline]] inline u32 ChunkWordsDiffer(u32 words') + fn('inline void ShortChunkCopy('),
        'TAKE': fn('[[gnu::always_inline]] inline u32 TakeWholeChunk(') + fn('[[gnu::always_inline]] inline const u8 *TakeGroups(') +
                S.between(text, 'template <bool kNext>\n[[gnu::always_inline]] inline void TakeDelta(', '\n[[gnu::noinline]] void TakeLaterDelta('),
        'SETTLED': fn('[[gnu::cold, gnu::noinline]] void SettleShadowFromCopy() {'),
        'DIRECT': S.between(text, 'struct Named {\n', '\n[[gnu::cold, gnu::noinline]] void DirectVerify(') + '\n' +
                  S.between(text, '[[gnu::always_inline]] inline bool DirectDrawBegins(', '\n[[gnu::noinline]] void HeldLater('),
        'HELDKEYS': S.between(text, 'constexpr u32 kHeldSettlesMost = ', '\n// The chain has no device: its next draw') + '\n' + fn('bool HeldMarksOn() {'),
        'HELD': fn('[[gnu::always_inline]] inline u32 TouchChunkBytes(') + S.between(text, '[[gnu::noinline]] void HeldLater(', '\n// ' + '-' * 75 + '\n// tabletennis-nx (2026-12-29): a Begin*Vertices draw as a held draw'),
        'BEGUN': begun,
        'WAY': S.between(text, 'uint64_t g_stream_draws_before = 0', '\nvoid KeepDrawStream('),
        'LAST': 'alignas(64) u8 g_delta_device[d3d::kDeviceSnapshotSize];\n' + S.between(text, 'constexpr uint64_t kStaleWhole = ', '\n\n'),
        'LOOKS': fn('[[gnu::always_inline]] inline void WritePlainCall('),
        'BOTH': fn('[[gnu::noinline, gnu::hot]] void QueuePlainHeld(').replace('g_draw_hot.note_last', 'g_note_last'),
        'REBASE': fn('void RebaseForDraw(const u8 *whole) {') + fn('[[gnu::noinline]] void DrawChainOther(') +
                  fn('[[gnu::cold, gnu::noinline]] void RebaseChain('),
    }
    # stream_draw_test's program, its own SettleShadowFromCopy and its main taken out, this one's put in (what the pass needs before
    # SettleShadow, which calls into it).
    test = S.TEST
    own = re.search(r'^void SettleShadowFromCopy\(\).*\n', test, re.M)
    assert own, 'stream_draw_test.py has another stand-in'
    test = test.replace(own[0], 'void SettleShadowFromCopy();\n')
    was = 'void FinishHeld() { Check(false, "nothing held here"); }'
    assert test.count(was) == 1
    test = test.replace(was, 'void FinishHeld();')
    own = re.search(r'^uint64_t CheckUnmarkedUsual\(.*?\n}\n', test, re.M | re.S)
    assert own, 'stream_draw_test.py has another stand-in'
    test = test.replace(own[0], 'uint64_t CheckUnmarkedUsual(uint64_t named, uint64_t always, const u8 *bytes);\n')
    for was, now in (('struct ChainMutex { constexpr explicit ChainMutex(int) {} };',  # (port 1871)
                      'namespace direct = renut::gpu::direct;\nstruct ChainMutex { constexpr explicit ChainMutex(int) {}\n  direct::Door door;\n' +
                      S.between(text, '  class BothHold {', '\n  };\n', 5) + '};'),
                     ('#include "renut_engine/gpu/backend/delta_write.h"\n', '#include "renut_engine/gpu/backend/delta_write.h"\n#include "renut_engine/gpu/backend/direct_turn.h"\n'),
                     ('struct DrawCapture { alignas(64) std::vector<u8> state; };',
                      'enum class SnapshotKind : u8 { Whole, Rebase };\n'
                      'struct DrawCapture { alignas(64) std::vector<u8> state; SnapshotKind snapshot = SnapshotKind::Whole; bool staged = false; u32 staged_va = 0; };'),
                     ('bool out_prefetch = false,', 'std::atomic<int8_t> skip_unmarked{0}, skip_guard{0}; bool guard_ready = true, marked = false, learn = false, '
                      'verify = false, kick_notes = false, next_delta_prefetch = false, fallback_groups = false; bool out_prefetch = false,'),
                     ('struct { bool on = true, verify = false; int mark_check = 0;', 'struct { bool on = true, verify = false, stack_fast = true; int mark_check = 0;'),
                     ('  Check(a == item && fn == &RunCaptureItem && ',  # (port 1815)
                      '  g_pushed = item, g_pushed_fn = fn;\n'
                      '  if (fn != &RunCaptureItem) {\n    Check(a == item && b == static_cast<const u8 *>(item) + 128 && (bytes + 63) / 64 < 255, "the push\'s words");\n    return;\n  }\n'
                      '  Check(a == item && fn == &RunCaptureItem && '),
                     ('void RunCaptureItem(void *arg);\nnamespace render_thread {', 'void RunCaptureItem(void *arg);\nvoid *g_pushed = nullptr;\nvoid (*g_pushed_fn)(void *) = nullptr;\nnamespace render_thread {\n'
                      'int g_plain_holds = 0;\nstd::atomic<u32> g_turn_word{0};\n'
                      'void QueuePrefetchedPlain(const void *a, const void *b, void (*fn)(void *), void *item, u32 bytes);\n'
                      'std::atomic<u32> *HoldPlain(const void *b, void (*fn)(void *), void *item, u32 bytes) {\n'
                      '  QueuePrefetchedPlain(item, b, fn, item, bytes);\n  return ++g_plain_holds % 3 ? &g_turn_word : nullptr;\n}'),
                     # (port 601: the game's SetFVF writes the declaration's word with no mark: it is looked for at every draw)
                     ('void OwnDeclarationMet(const u8 *) { Check(false, "no declaration of its own here"); }',
                      'int g_met = 0;\nvoid OwnDeclarationMet(const u8 *);'),
                     ('constexpr u32 kDeviceOffsetVertexDeclaration = @DECLARATION@;', 'constexpr u32 kDeviceOffsetVertexDeclaration = @DECLARATION@, kDeviceOffsetVertexShader = 0x100;')):
        assert test.count(was) == 1, was
        test = test.replace(was, now)
    where = 'int main() {\n  std::mt19937_64 rng(1633);'
    assert test.count(where) == 1
    test = test[:test.index(where)]
    source = S.source_of(text, test) + PASS + main
    for name, piece in pieces.items():
        source = source.replace('@%s@' % name, piece)
    return source


def run(cxx, source, prefix):
    work = tempfile.mkdtemp(prefix=prefix)
    try:
        path, exe = work + '/test.cpp', work + '/test.exe'
        with open(path, 'w', encoding='utf-8') as f:
            f.write(source)
        done = subprocess.run([cxx, '-std=c++20', '-O2', '-w', '-I', S.ROOT + '/app/src', '-I', S.ROOT + '/sdk/thirdparty/simde', path, '-o', exe,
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


def main():
    cxx = find_cxx()
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    text = open(S.GPU + 'backend/queued.cpp', encoding='utf-8').read()
    fn = lambda start: S.between(text, start, '\n}\n', 3)
    source = source_with(text, MAIN, NONE_BEGUN)
    # Whoever compares with the shadow fetches the stale chunks first, and a rebase leaves none.
    if text.count('SettleShadowFromCopy()') != 2 or 'if (c.direct)\n    c.StaleGroups() = 0;' not in fn('void RebaseChain(') or \
            'const u8 *const last = LastDevice(c);' not in fn('uint64_t CheckUnmarked(uint64_t named, uint64_t marked') or \
            not re.search(r'if \(deltas && !cross && g_delta\.direct && \(!render_thread::HoldsDraws\(\) \|\| HeldMarksOn\(\)\) &&\s*DirectRebase\(g_delta, device_va, call\)\)',
                          fn('\nvoid QueueDrawOther(u32 device_va')) or \
            'return QueueDirect(c, call, up_vertex_bytes, up_index_bytes);' not in text or \
            not re.search(r'if \(c\.direct\) \[\[(?:un)?likely\]\]\n    return SettleShadowFromCopy\(\);', text) or \
            'g_draw_stream.Use(made && (!c.direct || c.holds) && ' not in text:
        print('WRONG the shadow\'s settling in direct mode is another one')
        return 1
    # Port 1814: a usual draw does not set the replayed headers' pointer to null: whoever sets it to anything else sets it back in the same block, with
    # no way out in between.
    for name in ('backend/queued.cpp', 'guest/command_buffers.cpp'):
        code = re.sub(r'//[^\n]*', '', open(S.GPU + name, encoding='utf-8').read().replace('\r\n', '\n'))
        for m in re.finditer(r'\bSetReplayStackHeaders\((?!nullptr\))', code):
            rest = code[m.end():code.index('SetReplayStackHeaders(nullptr)', m.end())]
            depth = [rest[:i].count('{') - rest[:i].count('}') for i in range(len(rest) + 1)]
            if min(depth) < 0 or depth[-1] or re.search(r'\b(return|break|continue|goto|throw)\b', rest) or 'SetReplayStackHeaders(' in rest:
                print('WRONG %s: a replayed draw\'s headers are not set back behind it: %s' % (name, rest[:200]))
                return 1
    return run(cxx, source, 'direct_draw_')


if __name__ == '__main__':
    sys.exit(main())
