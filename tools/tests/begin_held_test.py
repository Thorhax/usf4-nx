#!/usr/bin/env python3
"""tabletennis-nx (tt_begin_held): a Begin*Vertices draw as a held draw of the chain, not with an image of the device.

The program's own code (backend/queued.cpp: QueueBeginHeld, JoinBegun, PutBegun, QueueBegun, EndBegun, BegunByOther, QueuePlainHeld, WriteHeldMarks,
RunHeldDraw, ...; guest/command_buffers.h WaitingVertices; backend/draw_stream.h) with the stand-ins of direct_draw_test.py, and a game that
changes its device at random between its calls: plain draws and Begins in any order, a Begin's vertices written only behind it, joined ones behind each
other, flushes by other hooks, images (what the old way does when the new one hands a draw on) in between, full rows run at any of these places, the
sparse check, a frame's rebase, both locks or neither free. Each draw is looked at as it is made, long after the game has gone on: the renderer's copy
must be the device as it was at the draw's call wherever a draw reads it, the hint must name every chunk, field and constant group that differs from
the draw's before, the vertices must be the game's, the call and its bind right, the order the calls'. A joined draw must have had the waiting
one's state in all that its shaders read.

    python tools/tests/begin_held_test.py        (needs a host C++ compiler; skipped without)
"""
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('direct_draw_test', HERE + '/direct_draw_test.py')
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)
S = D.S

BEGUN = r"""
@WAITING@
WaitingVertices g_vertices_waiting[64];
u32 VerticesWaitingSlot(u32 va) { return (va * 2654435761u) >> 26; }
@NONEIN@
struct WaitingImage { std::atomic<u32> device{0}, scratch_bytes{19000}; } g_waiting_image;
constexpr u32 kImageQueued = ~0u;
bool g_verify = false;
bool BeginHeldVerifyOn() { return g_verify; }
@TOLD@
@BEGUNBODY@
constexpr u32 kVa = 0x40001000;
void Collect();
void QueueHeldApart(u32 va, u32 primitive, u32 start, u32 count, u32 base, bool indexed) {  // (the general way in short: flushed first, then a record)
  ++g_apart;
  if (g_vertices_waiting[VerticesWaitingSlot(va)].image == kWaitsHeld)
    QueueBegun(va), Collect();
  StreamDraw *const draw = HeldPlaceFor<false>(native::g_setter_hot.dev_bytes);
  Check(draw, "the stream has room");
  WritePlainCall(draw->call, primitive, start, count, base, indexed);
  (void)PutHeldDraw<true>(g_delta, draw, 0, 0);
  Collect();
}
// The shaders: ten vertex shaders and ten pixel shaders by the last digit of their word, each reading some groups; the last is one nobody knows.
struct ShaderCacheEntry { uint64_t groups; };
enum class RecordKind { VertexShader, PixelShader };
struct KeptReads { uint64_t groups; };
ShaderCacheEntry g_entries[2][10];
const ShaderCacheEntry *const kEntryUnknown = reinterpret_cast<const ShaderCacheEntry *>(uintptr_t(1));
struct ShaderRecord { const ShaderCacheEntry *entry; struct { u8 reads_vertex_id; } draw_summary; } g_records[2][10];
u32 ShaderWord(const u8 *device, u32 offset) { u32 w; std::memcpy(&w, device + offset, 4); return __builtin_bswap32(w); }
const ShaderCacheEntry *ShaderEntryOf(u32 va, RecordKind kind) { return va % 10 == 9 ? kEntryUnknown : &g_entries[int(kind)][va % 10]; }
KeptReads KeptReadsOf(const ShaderCacheEntry *entry) { return {entry->groups}; }
const ShaderRecord *ShaderRecordAt(u32 va, RecordKind kind) { return va % 10 == 9 ? nullptr : &g_records[int(kind)][va % 10]; }
@LAYOUT@
@JOIN@
"""

MAIN = r"""
u8 *g_game_scratch = nullptr;
struct Seen {
  std::vector<u8> device, vertices;  // the device at the draw's call
  DrawCall call;
  u32 bind = 0;
  bool image = false, begin = false;
};
std::deque<Seen> g_want;       // the draws in the order of their calls
std::vector<void *> g_list;    // the held row: records, or null: an image, which takes a number and leaves the chain's copy alone
std::vector<u8> g_was(d3d::kDeviceSnapshotSize);  // the renderer's copy before the draw
std::vector<bool> g_read;
bool Read(u32 at) {
  if (at >= kDeltaVertexF && at < kDeltaTailBegin)
    return true;
  for (u32 b = 0; b < 64; ++b)
    if (((kReadTouchBits >> b) & 1) && at >= kTouchBit.at[b] && at < kTouchBit.at[b] + DeltaChunkSize(kTouchBit.chunk[b]))
      return true;
  return false;
}
bool g_next_in_row = false;
int g_rows = 0, g_early = 0, g_made = 0, g_begins = 0, g_images = 0, g_named = 0, g_all_named = 0, g_verified = 0, g_most_row = 0;
void DrawStateLocked(const u8 *device, const DrawCall &call, const int *) {
  const Seen &w = g_want.front();
  Check(!w.image, "the order");
  bool same = device == g_delta_device;
  for (u32 at = 0; at < d3d::kDeviceSnapshotSize; ++at)
    same &= !g_read[at] || device[at] == w.device[at];
  Check(same, w.begin ? "a Begin's device" : "a plain draw's device");
  Check(call.primitive == w.call.primitive && call.count == w.call.count && call.up_stride == w.call.up_stride && call.up_vertex_count == w.call.up_vertex_count &&
        call.indexed == w.call.indexed && !call.up_indices && !call.tessellation && !call.own_declaration && call.base_vertex == w.call.base_vertex, "the call");
  if (w.begin)
    Check(call.up_vertices && !(uintptr_t(call.up_vertices) & 63) && !std::memcmp(call.up_vertices, w.vertices.data(), w.vertices.size()) &&
          w.vertices.size() == size_t(call.count) * call.up_stride, "the vertices");
  else
    Check(!call.up_vertices, "no vertices of its own");
  Check(g_bound == w.bind, w.begin ? "a Begin applies no bind" : "the bind");
  Check(g_chain_hint.seq == g_seq && g_chain_seq == g_seq, "the draw's number");
  // What differs from the copy the draw before left must be named.
  bool named = true;
  u32 fields = 0;
  for (u32 b = 0; b < 64; ++b)
    if ((kReadTouchBits >> b) & 1) {
      const u32 c = kTouchBit.chunk[b], at = kTouchBit.at[b], diff = ChunkWordsDiffer(DeltaChunkSize(c) / 4, &g_was[at], &w.device[at]);
      named &= !diff || ((g_chain_hint.changed[c / 64] >> (c % 64)) & 1);
      if (diff)
        fields |= FieldsOf(c, diff);
    }
  for (u32 g = 0; g < 64; ++g) {
    named &= !std::memcmp(&g_was[kDeltaVertexF + g * 64], &w.device[kDeltaVertexF + g * 64], 64) || ((g_chain_vs_dirty >> (63 - g)) & 1);
    named &= !std::memcmp(&g_was[kDeltaPixelF + g * 64], &w.device[kDeltaPixelF + g * 64], 64) || ((g_chain_ps_dirty >> (63 - g)) & 1);
  }
  Check(named && !(fields & ~g_chain_hint.fields), "what has changed is named");
  Check(g_next_in_row ? g_chain_hint.fields == fields && (g_chain_hint.changed[0] & g_chain_hint.changed[1]) != ~uint64_t(0) : g_chain_hint.fields == kFieldsAll,
        "and no more than that behind a draw of the chain, all of it behind an image");
  ++(g_next_in_row ? g_named : g_all_named);
  g_chain_vs_dirty = g_chain_ps_dirty = 0;  // (the renderer has taken them)
  std::memcpy(g_was.data(), g_delta_device, g_was.size());
  ++g_made;
  g_begins += w.begin;
}
void DirectVerify(const u8 *before, const u8 *now) {
  ++g_verified;
  Check(!std::memcmp(before, g_was.data(), g_was.size()) && !std::memcmp(now + 40, g_want.front().device.data() + 40, d3d::kDeviceSnapshotSize - 40), "the device kept for the check");
}
void RunRow() {
  if (g_list.empty())
    return;
  ++g_rows;
  g_most_row = std::max(g_most_row, int(g_list.size()));
  static u8 kept[d3d::kDeviceSnapshotSize];
  u8 *const device = native::g_setter_hot.dev_bytes;
  std::memcpy(kept, device, sizeof(kept));
  for (u8 &b : std::span(device, sizeof(kept)))  // (no draw may read the game's device or its scratch memory any more)
    b ^= 0x5A;
  const std::vector<void *> list = std::exchange(g_list, {});
  for (void *item : list) {
    if (!item) {
      Check(g_want.front().image, "an image in its place");
      NextChainSeq();
      ++g_images;
    } else {
      g_bound = 0;
      g_next_in_row = g_seq == g_chain_seq;
      RunHeldDraw(item);
    }
    g_want.pop_front();
  }
  std::memcpy(device, kept, sizeof(kept));
  HeldRowDone();
}
void render_thread::FinishHeld() { ++g_early; RunRow(); }
void RunLeft() {}
u32 g_row_most = 7;
void Collect() {  // what a push has left for the list
  if (!g_pushed)
    return;
  Check(g_pushed_fn == &RunHeldDraw, "a held draw");
  g_list.push_back(std::exchange(g_pushed, nullptr));
}
bool render_thread::PutHeld(const void *b, void (*fn)(void *), void *item) {
  const direct::Door &door = g_delta.mutex.door;
  Check(door.flag && door.who == (direct::ThisThreadKey() | direct::kShort), "with both locks");
  Check(b == static_cast<const u8 *>(item) + 128 && fn == &RunHeldDraw, "the push's words");
  g_list.push_back(item);
  return g_list.size() >= g_row_most;
}
void render_thread::RunFullRow(direct::Key me) {
  Check(g_delta.mutex.door.who == (me | direct::kShort), "the turn is still taken");
  ++g_full;
  RunRow();
  g_delta.mutex.door.who = 0;  // (HoldFull gives it back)
}
int main() {
  std::setvbuf(stdout, nullptr, _IONBF, 0);
  std::mt19937_64 rng(143);
  for (u32 at = 0; at < d3d::kDeviceSnapshotSize; ++at)
    g_read.push_back(Read(at));
  for (int k = 0; k < 2; ++k)
    for (int i = 0; i < 10; ++i)
      g_entries[k][i].groups = rng() & rng(), g_records[k][i] = {&g_entries[k][i], {u8(!k && i == 5)}};
  alignas(64) static u8 device[24576], scratch[20000];
  for (u8 &b : device)
    b = u8(rng());
  std::memset(device, 0, 40);
  g_game_scratch = scratch;
  native::g_setter_hot.dev_bytes = device;
  DeltaChain &c = g_delta;
  const native::SetterHot &sh = native::g_setter_hot;
  c.own_word = 0x12345678;
  c.direct = c.holds = true, c.usual_va = kVa, c.direct_plain = true, c.joins = 1;
  g_ring_rows = true;
  Check(g_draw_stream.Make(16 * DrawStream::kLeast), "the ring's memory");
  g_draw_stream.Use(true, true, StreamReadyWhen::kAsk, renut::gpu::StreamRows::kTold);
  g_held_devices.resize(size_t(kHeldDevices) * d3d::kDeviceSnapshotSize);
  g_draw_side.hand_over = kHandOverUsual | kHandOverHeldLines;
  auto *const dev = reinterpret_cast<d3d::Device *>(device);
  direct::Door &door = c.mutex.door;
  const u32 slot = VerticesWaitingSlot(kVa);
  Seen waiting;              // the draw that is begun and waits
  bool waits = false;
  int joined = 0, refused = 0, could = 0, plains = 0, handed_on = 0, flushes = 0, others = 0, frames = 0, longest = 0, big = 0;
  const auto now = [&] { return std::vector<u8>(device, device + d3d::kDeviceSnapshotSize); };
  const auto same_state = [&](const std::vector<u8> &was) {  // for the shaders bound now
    uint64_t groups[2] = {~uint64_t(0), ~uint64_t(0)};  // (all of an unknown shader's)
    if (const u32 v = ShaderWord(device, d3d::kDeviceOffsetVertexShader) % 10; v != 9)
      groups[0] = g_entries[0][v].groups;
    if (const u32 p = ShaderWord(device, d3d::kDeviceOffsetPixelShader) % 10; p != 9)
      groups[1] = g_entries[1][p].groups;
    for (u32 at = 0; at < d3d::kDeviceSnapshotSize; ++at)
      if (device[at] != was[at] && g_read[at]) {
        if (at < kDeltaVertexF || at >= kDeltaTailBegin)
          return false;
        const int stage = at >= kDeltaPixelF;
        if (groups[stage] >> ((at - (stage ? kDeltaPixelF : kDeltaVertexF)) / 64) & 1)
          return false;
      }
    return true;
  };
  const auto flushed = [&] {  // the draw that waited is in the list, or has been made already
    Check(!g_vertices_waiting[slot].image && !g_waiting_image.device, "nothing waits");
    waits = false;
  };
  // The image way of a draw that is handed on: whatever waits is flushed, the marks stay for the next record (BeginImage).
  const auto image = [&] {
    if (g_vertices_waiting[slot].image == kWaitsHeld)
      QueueBegun(kVa), Collect();
    waits = false;
    native::TouchSlot &t = native::g_touch[sh.dev_slot];
    t.before |= t.chunks | native::TagChunks(dev->m_Pending[2], dev->m_Pending[3], dev->m_Pending[4], true), t.chunks = 0;
    c.vs |= dev->m_Pending[0], c.ps |= dev->m_Pending[1];
    std::memset(device, 0, 40);
    Seen w;
    w.image = true;
    g_want.push_back(w);
    g_list.push_back(nullptr);
  };
  uint64_t touched = 0, named = 0, vs = 0, ps = 0;
  size_t held = 0;
  for (int i = 0; i < 400000 && g_fail < 10; ++i) {
    if (i % 700 == 0) {  // a frame's end: flushed, all made, the whole device anew
      if (waits)
        g_want.push_back(waiting), QueueBegun(kVa), Collect(), flushed();
      RunRow();
      Check(g_want.empty(), "every draw made");
      std::memset(device, 0, 40);
      native::g_touch[sh.dev_slot] = {};
      c.vs = c.ps = 0;
      std::memcpy(g_delta_device, device, d3d::kDeviceSnapshotSize);
      std::memcpy(g_was.data(), device, d3d::kDeviceSnapshotSize);
      g_chain_seq = NextChainSeq();
      c.stale = c.StaleGroups() = 0;
      c.always = rng() % 2 ? uint64_t(1) << 20 : 0;
      g_draw_hot.mark_check = i % 2100 ? 41 : 9;
      c.check_at = c.stream_draws + u32(g_draw_hot.mark_check);
      g_verify = rng() % 5 == 0;
      g_row_most = rng() % 3 == 0 ? 128 : 1 + u32(rng() % 20);
      c.joins = rng() % 12 != 0;
      g_draw_stream.LookNext(renut::gpu::StreamRows::kTold);
      ++frames;
    }
    // What the game does before the call: marks, with a change or (often) with the same value again.
    const bool quiet = rng() % 2, again = waits && rng() % 2;  // (again: as the last call's, which the waiting draw's record has)
    const uint64_t few = rng() % 3 ? 0 : Few(rng);
    touched = again ? touched & rng() : few & kReadTouchBits, named = again ? named & rng() : rng() % 3 ? 0 : Few(rng) & kReadTouchBits;
    vs = again ? vs & rng() : rng() % 3 ? 0 : Few(rng), ps = again ? ps & rng() : rng() % 4 ? 0 : Few(rng);
    if (!quiet) {
      for (u32 b = 0; b < 64; ++b)
        if (((touched | named) >> b) & 1 && rng() % 2)
          device[kTouchBit.at[b] + rng() % DeltaChunkSize(kTouchBit.chunk[b])] ^= u8(1u << (rng() % 8));
      for (int stage = 0; stage < 2; ++stage)
        for (u32 g = 0; g < 64; ++g)
          if (((stage ? ps : vs) >> (63 - g)) & 1 && rng() % 3)
            device[(stage ? kDeltaPixelF : kDeltaVertexF) + g * 64 + rng() % 64] ^= u8(1u << (rng() % 8));
    }
    if (rng() % 300 == 0)  // the learned chunk changes with no mark: it is compared at every draw
      if (c.always & (uint64_t(1) << 20))
        device[kTouchBit.at[20] + rng() % 60] ^= 1;
    native::g_touch[sh.dev_slot].chunks |= touched | (rng() & ~kReadTouchBits);
    dev->m_Pending[0] = vs | dev->m_Pending[0], dev->m_Pending[1] = ps | dev->m_Pending[1], dev->m_Pending[2] = (named & 0xFFFF) | dev->m_Pending[2];
    dev->m_Pending[3] = (named & 0xFFFF0000) | dev->m_Pending[3], dev->m_Pending[4] = (named >> 32 << 32) | dev->m_Pending[4];
    if (rng() % 2000 == 0) {  // the device's own declaration, with no mark (port 601)
      c.own_word = u32(rng()) | 2;
      std::memcpy(device + d3d::kDeviceOffsetVertexDeclaration, &c.own_word, 4);
    }
    if (rng() % 50 == 0) {
      const bool begun = g_waiting_image.device != 0;
      Check(BegunByOther(kVa + 0x100) == begun && !BegunByOther(kVa), "another device's draws go outside the chain while one waits");
    }
    // One thing that is not as usual at this call.
    const u32 odd = rng() % 25 == 0 ? 1 + u32(rng() % 9) : 0;
    const auto change = [&](bool on) {
      switch (odd) {
      case 1: render_thread::g_push_look.hold_both = !on; break;
      case 2: g_callback_line.waiting = on; break;
      case 3: g_vertices_waiting[slot].deferred = on; break;
      case 4: g_note_last = on ? 0x40002000 : kVa; break;
      case 5: door.who = on ? 0x5550 : 0; break;
      case 6: c.direct_plain = !on; break;
      case 7: c.guard_look = on; break;
      case 8: render_thread::g_push_look.held = on; break;
      case 9: render_thread::g_left_there = on; break;
      }
    };
    const u32 what = u32(rng() % 100);
    if (what < 45) {
      Seen w;
      w.device = now();
      w.bind = g_next.binding = u32(rng()) | 1;
      w.call.primitive = u32(rng() % 14), w.call.count = u32(rng()), w.call.base_vertex = i32(rng()), w.call.indexed = rng() % 2;
      if (waits)
        g_want.push_back(waiting);
      g_want.push_back(std::move(w));
      const DrawCall call = g_want.back().call;
      change(true);
      const int apart = g_apart;
      QueuePlainHeld(kVa, call.primitive, 7, call.count, u32(call.base_vertex), call.indexed);
      Check(!odd || g_apart == apart + 1, "handed on");
      change(false);
      Collect();
      ++plains;
      flushed();
    } else if (what < 92) {
      static constexpr u32 kPrimitives[] = {13, 13, 13, 4, 8, 6};
      const u32 primitive = kPrimitives[rng() % 6], stride = rng() % 4 ? 24 : 4 * (1 + u32(rng() % 12));
      u32 count = 12 * (1 + u32(rng() % (rng() % 40 ? 3 : 60)));
      if (rng() % 400 == 0)
        count = kStreamOwnMost / stride + 1 - u32(rng() % 3), ++big;
      const u32 bytes = count * stride;
      const std::vector<u8> state = now();
      const u32 ring = u32(rng());
      std::memcpy(&dev->m_pRing, &ring, 4);
      std::memcpy(device + d3d::kDeviceOffsetVerticesRingEnd, &state[8], 4);
      const bool fits = waits && primitive == waiting.call.primitive && (primitive == 13 || primitive == 4) && stride == waiting.call.up_stride &&
                        waiting.vertices.size() + bytes <= std::min<u32>(19000, kStreamOwnMost);
      const bool same = fits && same_state(waiting.device);
      if (waits)  // (it may be made inside of the next call)
        g_want.push_back(waiting);
      change(true);
      const u32 at = QueueBeginHeld(kVa, primitive, count, stride, bytes, kScratchVa);
      change(false);
      Check(!g_pushed, "no other push");
      Check(!door.flag && !door.who, "both locks free");
      if (at)
        Check(!std::memcmp(device + d3d::kDeviceOffsetVerticesRingEnd, &ring, 4), "the inline end's word");
      if (at > kScratchVa) {
        Check(same && at == kScratchVa + waiting.vertices.size() && !odd, "joined: the same state, behind the vertices that wait");
        const u32 shader = ShaderWord(device, d3d::kDeviceOffsetVertexShader) % 10;
        Check(shader != 5 && shader != 9, "not with a shader that may read the vertex's number");
        g_want.pop_back();
        waiting.call.count += count, waiting.call.up_vertex_count += count;
        waiting.vertices.resize(waiting.vertices.size() + bytes);
        ++joined;
      } else if (at) {
        could += same, refused += fits;
        Check(!odd && bytes <= kStreamOwnMost, "begun only when all is as usual");
        waiting = Seen{};
        waiting.device = state, waiting.begin = true;
        std::memcpy(waiting.device.data() + 0x30, &ring, 4);
        waiting.call.primitive = primitive, waiting.call.count = waiting.call.up_vertex_count = count, waiting.call.up_stride = stride;
        waiting.vertices.resize(bytes);
        waits = true;
      } else {
        Check(odd || bytes > kStreamOwnMost, "handed on for nothing");
        ++handed_on;
        image();  // (what waited has been taken there, in front of it)
      }
      if (at) {
        Check(g_vertices_waiting[slot].image == kWaitsHeld && g_waiting_image.device == kVa, "it waits");
        for (size_t k = waiting.vertices.size() - bytes; k < waiting.vertices.size(); ++k)
          waiting.vertices[k] = scratch[k] = u8(rng());  // (the game writes them now)
        longest = std::max(longest, int(waiting.call.count));
      }
    } else {  // another hook flushes
      if (waits)
        g_want.push_back(waiting);
      change(true);
      QueueBegun(kVa);
      change(false);
      Collect();
      flushed();
      QueueBegun(kVa);
      Check(!g_pushed, "once");
      ++flushes;
    }
    held = g_list.empty() ? 0 : held + 12000 + (waits ? waiting.vertices.size() : 0);
    if (held + kStreamOwnMost > 8 * DrawStream::kLeast)  // (the stream never full: a full one is stream_draw_test.py's)
      RunRow();
  }
  if (waits)
    g_want.push_back(waiting), QueueBegun(kVa), Collect(), flushed();
  RunRow();
  Check(g_want.empty() && !door.flag && !door.who, "nothing left");
  std::printf("%d draws made in %d rows (%d at most, %d early): %d plain, %d begun and %d joined to them (%d with the same state were not, of %d that fit; %d vertices "
              "in one), %d by an image, %d flushed by other hooks; %d with what has changed named, %d with everything; %d looked at whole; %d frames\n",
              g_made, g_rows, g_most_row, g_early, plains, g_begins, joined, could, refused, longest, g_images, flushes, g_named, g_all_named, g_verified, frames);
  Check(g_begun_told.draws == u32(g_begins) && g_begun_told.joined == u32(joined), "the report's counts");
  Check(g_begins > 50000 && joined > 5000 && plains > 50000 && g_images > 3000 && g_named > 100000 && g_verified > 3000 && big > 100 && handed_on > 3000 && g_early > 100 &&
        render_thread::g_full > 1000 && !g_unmarked && !g_direct_differ, "enough of each");
  std::printf(g_fail ? "%d WRONG\n" : "ALL OK\n", g_fail);
  return g_fail != 0;
}
"""


def main():
    cxx = D.find_cxx()
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    read = lambda p: open(p, encoding='utf-8').read()
    text, d3d, waiting = read(S.GPU + 'backend/queued.cpp'), read(S.GPU + 'd3d/d3d.h'), read(S.GPU + 'guest/command_buffers.h')
    fn = lambda t, start: S.between(t, start, '\n}\n', 3)
    value = lambda name: re.search(r'\bconstexpr u32 %s = (\w+);' % name, d3d)[1]
    begun = BEGUN
    for name, piece in {
        'WAITING': S.between(waiting, 'struct alignas(8) WaitingVertices {', '\n};\n', 4),
        'NONEIN': fn(waiting, '[[gnu::always_inline]] inline bool VerticesWaitBegunAlone(') + fn(waiting, '[[gnu::always_inline]] inline bool VerticesWaitingNoneIn('),
        'TOLD': S.between(text, "struct {  // the 10 s report's, under the chain's lock\n  u32 draws = 0, joined = 0;", '\n}', 2) + ' g_begun_told;\n',
        'BEGUNBODY': S.between(text, 'constexpr u16 kWaitsHeld = 2;', "\n// Port 1815: QueueDraw's usual draw without"),
        'LAYOUT': S.between(text, 'constexpr ImmediateStateLayout kImmediateLayout{', ';\n', 2),
        'JOIN': S.between(text, '// tabletennis-nx (2026-12-29, tt_begin_held): JoinByMarks for a draw that waits', '\nbool BeginHeldOn() {'),
    }.items():
        begun = begun.replace('@%s@' % name, piece)
    begun = begun.replace('g_draw_hot.note_last', 'g_note_last')
    source = D.source_with(text, MAIN, begun)
    for was, now in (
            ('template <typename T> T *GuestPtr(u32) { return reinterpret_cast<T *>(native::g_setter_hot.dev_bytes); }',
             'constexpr u32 kScratchVa = 0x1000;\nextern u8 *g_game_scratch;\ntemplate <typename T> T *GuestPtr(u32 va) { return reinterpret_cast<T *>(va == kScratchVa ? '
             'g_game_scratch : native::g_setter_hot.dev_bytes); }'),
            ('struct Device { be_u64 m_Pending[5]; };', 'struct Device { be_u64 m_Pending[5], none; u32 m_pRing; };'),
            ('kDeviceOffsetVertexShader = 0x100;', 'kDeviceOffsetVertexShader = %s, kDeviceOffsetPixelShader = %s, kDeviceOffsetVerticesRingEnd = %s;' % tuple(
                value(n) for n in ('kDeviceOffsetVertexShader', 'kDeviceOffsetPixelShader', 'kDeviceOffsetVerticesRingEnd'))),
            ('#include "renut_engine/gpu/backend/delta_write.h"\n', '#include "renut_engine/gpu/backend/delta_write.h"\n#include "renut_engine/gpu/backend/held_record_rule.h"\n'
             '#include "renut_engine/gpu/backend/immediate_run_rule.h"\n#include <span>\nusing renut::gpu::ImmediateRunAt; using renut::gpu::ImmediateStateLayout; using renut::gpu::SameImmediateState;\n'
             'namespace held_record = renut::gpu::held_record;\n'),
            ('ChainMutex(int) {}\n  direct::Door door;\n', 'ChainMutex(int) {}\n  direct::Door door;\n  struct Hold {\n    ChainMutex &m;\n    explicit Hold(ChainMutex &m) : m(m) '
             '{ Check(!m.door.flag.exchange(true), "the lock is free"); }\n    ~Hold() { m.door.flag = false; }\n  };\n')):
        assert source.count(was) == 1, was
        source = source.replace(was, now)
    # What the hooks do with it: the flush of every hook, the joins of the old way, and the way in by its key.
    flush, usual = fn(text, '[[gnu::noinline]] static void QueueWaitingImage('), fn(text, '[[gnu::hot]] u32 QueueBeginUsual(')
    joins = fn(text, '\nu32 JoinImmediateRun(')
    ok = 'image.load(std::memory_order_relaxed) == kWaitsHeld) [[likely]]\n    return QueueBegun(device_va);' in flush and \
        0 < usual.find('if (g_delta.holds && BeginHeldOn())') < usual.find('QueueBeginHeld(') < usual.find('QueueBegun(device_va);') < usual.find('JoinByMarks(') and \
        0 < joins.find('== kWaitsHeld)\n    return 0;') < joins.find('kImageQueued') and '(g_delta.holds && BegunByOther(device_va))' in fn(text, '\nvoid QueueDrawOther(u32 device_va')
    if not ok:
        print('WRONG the ways into and out of a begun draw are others')
        return 1
    return D.run(cxx, source, 'begin_held_')


if __name__ == '__main__':
    sys.exit(main())
