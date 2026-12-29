#!/usr/bin/env python3
"""Port 1589 (renut_index_header_early): the index buffer's header is asked for as soon as a queued draw's delta brings another one.

The program's own RunCaptureItem with TakeDelta, the table of fields and AskIndexHeader (backend/queued.cpp, render/draw.h, the device's
offsets from d3d.h) runs on random captures, half of them records of the draw stream (port 1630: RunStreamDraw, which says after the draw, not
before, that the record's bytes are the drawing thread's again): deltas that change the index buffer's word, others of its chunk, or neither; indexed draws and
others; numbers that follow and that do not; the switch on and off. At the draw itself (DrawStateLocked, a stand-in) the header of an indexed
draw whose index buffer is not the last one must have been asked for, its first byte and its last, and nothing else of the game's; for the same
buffer nothing is asked, nor for none, for a draw without indices, or with the switch off.

    python tools/tests/index_header_early_test.py [queued.cpp]        (needs a host C++ compiler; skipped without)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu/'

TEST = r'''
#define SIMDE_ENABLE_NATIVE_ALIASES
#include <simde/arm/neon.h>
#define RENUT_DELTA_WRITE_NEON 1  // (port 1872: a chunk of several fields as the Switch looks at it)
#include <algorithm>
#include <atomic>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>
using u8 = uint8_t;
using u32 = uint32_t;
std::vector<const void *> g_asked;
#define __builtin_prefetch(p) g_asked.push_back(p)
namespace d3d {
@D3D@
struct IndexBuffer { u8 bytes[@IBSIZE@]; };
}
@FIELD@
constexpr u32 kDeltaVertexF = 0x780, kDeltaPixelF = kDeltaVertexF + 4096, kDeltaTailBegin = kDeltaPixelF + 4096;
constexpr u32 kDeltaUnitBytes = 64, kDeltaHeadChunks = kDeltaVertexF / kDeltaUnitBytes;
constexpr u32 kDeltaTailBytes = d3d::kDeviceSnapshotSize - kDeltaTailBegin;
constexpr u32 kDeltaChunks = kDeltaHeadChunks + (kDeltaTailBytes + kDeltaUnitBytes - 1) / kDeltaUnitBytes;
@OFFSETS@
@PARTS@
@DIFFER@
@FIELDS@
@SHORTCOPY@
@HEADER@
struct Hint { uint64_t seq = 0, changed[2] = {}; u32 fields = 0; } g_chain_hint;
struct Resume { bool valid = false; uint64_t last_seq = 0; } g_chain_resume;
uint64_t g_chain_seq = 0, g_chain_vs_dirty = 0, g_chain_ps_dirty = 0, g_next_seq = 0;
uint64_t NextChainSeq() { return g_next_seq; }
std::atomic<uint64_t> g_word_fields_deltas{0};
alignas(64) u8 g_delta_device[16384];
u8 g_guest[1 << 16];
template <typename T> T *GuestPtr(u32 va) { return va ? reinterpret_cast<T *>(g_guest + va) : nullptr; }
struct { u8 hand_over = 0; } g_draw_side;  // (port 1814)
void CountImmediateDraw() {}
@BITS@
enum class SnapshotKind { Whole, DeltaAlone };
struct GiveHint { bool held, measured, big; };
struct DrawCall { bool indexed; };
struct DrawCapture { SnapshotKind snapshot; std::vector<u8> state; bool held, measured, big; u32 binding; DrawCall call; };
struct { void Give(DrawCapture *, bool, const GiveHint *) {} } g_capture_pool;
struct { int constants; } g_render_chain;
void ApplyBindingLocked(u32) {}
void ClearChainHint() {}
int g_fail = 0, g_draws = 0, g_want = 0;
u32 g_last = 0;  // the index buffer the device had at the draw before
bool g_expect_any = false;
void Check(bool ok, const char *what) {
  if (!ok && g_fail++ < 10)
    std::printf("WRONG %s\n", what);
}
void DrawStateLocked(const u8 *device, const DrawCall &call, const int *) {
  u32 word;
  std::memcpy(&word, device + d3d::kDeviceOffsetIndexBuffer, 4);
  word = __builtin_bswap32(word);
  const bool all = g_chain_hint.fields == kFieldsAll;  // (not the next in the chain: every field counts as changed)
  const bool want = g_expect_any && call.indexed && word && (all || word != g_last);
  if (want) {
    ++g_want;
    Check(g_asked.size() == 2 && g_asked[0] == g_guest + word && g_asked[1] == g_guest + word + sizeof(d3d::IndexBuffer) - 1, "both ends of the header asked for");
  } else {
    Check(g_asked.empty(), "nothing asked");
  }
  g_last = word;
  ++g_draws;
}
@TAKE@
@ASK@
int g_any = 0, g_streamed = 0;
void RunAnyCapture(void *) { ++g_any; }
@RECORD@
constexpr uintptr_t kStreamTag = 1;
constexpr uint64_t kHashed = 1;
struct { uint64_t told = 0; u32 number = 0; int at_draw = 0; void Done(u32 n, uint64_t end) { number = n, told = end; at_draw = g_draws; } } g_draw_stream;
void StreamVerify(const StreamDraw &, const char *) { Check(false, "no record here has a hash"); }
void RunStreamOther(const StreamDraw &) { ++g_any; }
void RunStreamDraw(const StreamDraw &draw);
struct ImageDraw {};  // (port 1631: begin_images_test.py)
constexpr uintptr_t kImageTag = 2;
void RunImageDraw(const ImageDraw &) { Check(false, "no image here"); }
@USUAL@
@ITEM@
@STREAM@
// Port 1872: a chunk of several fields without the loop: the same answer for every mask there is.
void Mixed() {
  u32 chunks = 0;
  for (u32 c = 0; c < kDeltaChunks; ++c) {
    const u32 e = kChunkFieldOneTable.e[c];
    if (!(e & kChunkFieldMulti))
      continue;
    ++chunks;
    bool same = true;
    for (u32 diff = 0; diff < 65536; ++diff)
      same &= ChunkMixedFields(c, e, diff) == ChunkMaskFieldsParts(c, diff);
    Check(same, "the fields of a chunk of several");
  }
  std::printf("%u chunks of several fields\n", chunks);
  Check(chunks == kChunkFieldMixedTable.n && chunks > 4, "enough of them");
}
int main() {
  Mixed();
  std::mt19937_64 rng(1589);
  std::vector<u8> device(sizeof(g_delta_device));
  constexpr u32 kAt = d3d::kDeviceOffsetIndexBuffer;
  u32 chunk = ~0u;
  for (u32 i = 0; i < kDeltaChunks; ++i)
    if (kAt >= DeltaChunkOffset(i) && kAt < DeltaChunkOffset(i) + DeltaChunkSize(i))
      chunk = i;
  Check(chunk != ~0u, "the word is in a chunk");
  for (int round = 0; round < 200000; ++round) {
    const int what = int(rng() % 4);
    if (what == 0) {  // another buffer, or none
      const u32 word = __builtin_bswap32(rng() % 5 ? 0x1000u + u32(rng() % 1000) * 4 : 0u);
      std::memcpy(device.data() + kAt, &word, 4);
    } else if (what == 1) {  // a neighbour in its chunk
      const u32 at = DeltaChunkOffset(chunk) + u32(rng() % (DeltaChunkSize(chunk) / 4)) * 4;
      if (at != kAt)
        device[at] ^= u8(1 + rng() % 255);
    } else if (what == 2) {
      device[rng() % kDeltaVertexF] ^= 1;
    }
    DeltaHeader h{};
    DrawCapture c{};
    c.state.resize(sizeof(h));
    for (u32 i = 0; i < kDeltaChunks; ++i)
      if (rng() % 8 == 0 || std::memcmp(device.data() + DeltaChunkOffset(i), g_delta_device + DeltaChunkOffset(i), DeltaChunkSize(i))) {
        h.chunks[i / 64] |= uint64_t(1) << (i % 64);
        c.state.insert(c.state.end(), device.begin() + DeltaChunkOffset(i), device.begin() + DeltaChunkOffset(i) + DeltaChunkSize(i));
      }
    std::memcpy(c.state.data(), &h, sizeof(h));
    c.snapshot = rng() % 50 ? SnapshotKind::DeltaAlone : SnapshotKind::Whole;
    c.call.indexed = rng() % 4 != 0;
    g_expect_any = rng() % 10 != 0;
    g_draw_side.hand_over = u8(kHandOverKnown | kHandOverUsual | (g_expect_any ? kHandOverAskIndex : 0));
    g_next_seq = g_chain_seq + (rng() % 6 ? 1 : 2);
    g_asked.clear();
    const int drawn = g_draws;
    if (c.snapshot == SnapshotKind::DeltaAlone && rng() % 2) {
      alignas(64) static u8 record[sizeof(StreamDraw) + 16384];
      const StreamDraw head{c.call, (uint64_t(round) + 1) * 64, 0, u32(round) + 7};
      std::memcpy(record, &head, sizeof(head));
      std::memcpy(record + sizeof(head), c.state.data(), c.state.size());
      RunCaptureItem(reinterpret_cast<void *>(reinterpret_cast<uintptr_t>(record) | kStreamTag));
      Check(g_draw_stream.told == (uint64_t(round) + 1) * 64 && g_draw_stream.number == u32(round) + 7 && g_draw_stream.at_draw == drawn + 1, "a record given back once, after its draw");
      ++g_streamed;
    } else {
      RunCaptureItem(&c);
    }
    if (c.snapshot == SnapshotKind::Whole) {
      Check(g_draws == drawn && g_asked.empty(), "another capture goes the other way");
      std::memcpy(device.data(), g_delta_device, device.size());
    } else {
      Check(g_draws == drawn + 1 && !std::memcmp(device.data(), g_delta_device, device.size()), "one draw with the capture's device");
    }
  }
  Check(g_want > 20000 && g_any > 1000 && g_streamed > 50000, "enough of each");
  std::printf("%d draws, the header asked for at %d of them\n", g_draws, g_want);
  std::printf(g_fail ? "%d WRONG\n" : "ALL OK\n", g_fail);
  return g_fail != 0;
}
'''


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
    draw, d3d = read(GPU + 'render/draw.h'), read(GPU + 'd3d/d3d.h')
    field = between(draw, 'enum DrawField : u32 {', '};', 2) + '\n' + between(draw, 'constexpr u32 kDeviceOwnDeclarationBegin', '// The fields of a run of device bytes.')
    names = sorted(set(re.findall(r'd3d::(k\w+)', field)) | {'kDeviceOffsetIndexBuffer', 'kDeviceSnapshotSize'})
    values = {}

    def value(name):  # d3d.h's constant, after the ones it is made of
        if name not in values:
            m = re.search(r'\bconstexpr\s+u32\s+%s\s*=\s*([^;]+);' % name, d3d) or re.search(r'\b%s\s*=\s*([^,;]+)[,;]' % name, d3d)
            assert m, 'd3d.h has no ' + name
            for other in re.findall(r'\bk[A-Z]\w+', m[1]):
                value(other)
            values[name] = m[1]

    for n in names:
        value(n)
    size = re.search(r'sizeof\((?:d3d::)?IndexBuffer\)\s*==\s*(\w+)', d3d)
    parts = {
        'D3D': '\n'.join('constexpr u32 %s = %s;' % x for x in values.items()),
        'IBSIZE': size[1] if size else '32',
        'FIELD': field,
        'OFFSETS': between(text, 'constexpr u32 DeltaChunkOffset(u32 i) {', '\n// pgr4-nx (2026-12-07, the emulation'),
        'PARTS': between(text, 'constexpr u32 kChunkFieldParts = 6;', 'REXCVAR_DEFINE_BOOL(renut_chunk_field_one'),
        'DIFFER': between(text, '[[gnu::always_inline]] inline u32 ChunkWordsDiffer(u32 words', '// pgr4-nx (2026-12-08, the 16.5'),
        'FIELDS': between(text, '[[gnu::always_inline]] inline u32 ChunkMaskFieldsParts(', '// The fields of chunk'),
        'SHORTCOPY': between(text, 'inline void ShortChunkCopy(', '\n}\n', 3),
        'HEADER': between(text, 'struct DeltaHeader {', '};', 2),
        'BITS': between(text, 'enum HandOverBits : u8 {', '};', 2),
        'TAKE': between(text, '[[gnu::always_inline]] inline u32 TakeWholeChunk(', '[[gnu::noinline]] void TakeLaterDelta(').replace(
            '#if defined(__aarch64__)', '#if 0') + 'void TakeLaterDelta(const u8 *from, uint64_t seq) { TakeDelta<false>(from, seq); }\n',
        'ASK': between(text, '[[gnu::always_inline]] inline void AskIndexHeader(', '\n}\n', 3),
        'RECORD': between(text, 'struct StreamDraw {', '\n};', 3),
        'USUAL': between(text, '[[gnu::always_inline]] inline void DrawUsualDelta(', '\n}\n', 3),
        'ITEM': between(text, '[[gnu::hot]] void RunCaptureItem(void *arg) {', '\n}\n', 3),
        'STREAM': between(text, '\nvoid RunStreamDraw(const StreamDraw &draw) {', '\n}\n', 3),
    }
    source = TEST
    for name, piece in parts.items():
        source = source.replace('@%s@' % name, piece)
    # The switch goes by its key and its A/B number.
    if not re.search(r'if \(REXCVAR_GET\(renut_index_header_early\) && banjo::renut_gpu::g_ab_off_plain != 645\)\s*b \|= kHandOverAskIndex;', text):
        print('WRONG the switch no longer goes by its key and 645')
        return 1
    work = tempfile.mkdtemp(prefix='index_header_early_')
    try:
        path, exe = work + '/test.cpp', work + '/test.exe'
        with open(path, 'w', encoding='utf-8') as f:
            f.write(source)
        done = subprocess.run([cxx, '-std=c++20', '-O2', '-w', '-I', ROOT + '/sdk/thirdparty/simde', path, '-o', exe, *(['-static'] if os.name == 'nt' else [])], capture_output=True, text=True)
        if done.returncode:
            print(done.stderr[:3000])
            print('WRONG does not compile')
            return 1
        done = subprocess.run([exe], capture_output=True, text=True)
        print(done.stdout.strip())
        return done.returncode
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
