"""Ports 1416 and 1418 (backend/queued.cpp): the render thread's way of a usual delta (TakeDelta: each chunk compared and put in
place in one pass, the groups by their highest bit) against the loops it replaced, over random deltas: the same device bytes,
changed chunks and fields, dirty groups and numbers. The Switch's vector compare runs here too, through simde. Then the float
constants a shader reads (FindShaderReads, CopyGroups) and the waiting Begin*Vertices draws (DeferredMap) against theirs.
The functions are the program's own text. Needs a host C++ compiler (CXX, or clang++/g++); skipped without.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
SOURCE = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'backend', 'queued.cpp')

TEST = r'''
#define SIMDE_ENABLE_NATIVE_ALIASES
#include <simde/arm/neon.h>
#define RENUT_DELTA_WRITE_NEON 1
#include <algorithm>
#include <atomic>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <unordered_map>
#include <vector>
#define RENUT_FEW_TURNS
using u8 = uint8_t;
using u32 = uint32_t;
namespace d3d { constexpr u32 kDeviceSnapshotSize = 0x3240; }
constexpr u32 kDeltaVertexF = 0x780, kDeltaPixelF = kDeltaVertexF + 4096, kDeltaTailBegin = kDeltaPixelF + 4096;
constexpr u32 kDeltaUnitBytes = 64, kDeltaHeadChunks = kDeltaVertexF / kDeltaUnitBytes;
constexpr u32 kDeltaTailBytes = @SNAPSHOT@ - kDeltaTailBegin;
constexpr u32 kDeltaChunks = kDeltaHeadChunks + (kDeltaTailBytes + kDeltaUnitBytes - 1) / kDeltaUnitBytes;
constexpr u32 kFieldsAll = 0x00FFFFFF;
// (any split of a chunk's words into fields: one, several, some words in none, none at all; not more than sixteen chunks have several, port 1872)
constexpr u32 FieldOfOffset(u32 at) {
  const u32 chunk = at / 64, word = at / 4 % 16;
  switch (chunk % 4) {
    case 0: return 1u << (chunk % 23);
    case 1: return 1u << (chunk % 8 == 1 ? word / 4 * 5 + chunk % 9 : chunk % 19);
    case 2: return word % 3 ? 1u << (chunk % 21) : 0u;
    default: return chunk % 16 != 7 ? 0u : word < 5 ? 3u : word == 9 ? 0x800000u : 0u;
  }
}
@OFFSETS@
@PARTS@
@DIFFER@
@NEON@
@FIELDS@
@SHORTCOPY@
@HEADER@
struct Hint { uint64_t seq = 0, changed[2] = {}; u32 fields = 0; } g_chain_hint;
struct Resume { bool valid = false; uint64_t last_seq = 0; } g_chain_resume;
uint64_t g_chain_seq = 0, g_chain_vs_dirty = 0, g_chain_ps_dirty = 0;
std::atomic<uint64_t> g_word_fields_deltas{0};
u8 g_delta_device[16384];
@TAKE@
int g_fail = 0;
void Check(bool ok, const char *what) {
  if (!ok && g_fail++ < 10)
    std::printf("FAIL: %s\n", what);
}
u32 OldTake(u8 *device, const std::vector<u8> &delta, bool next) {
  DeltaHeader h;
  std::memcpy(&h, delta.data(), sizeof(h));
  const u8 *from = delta.data() + sizeof(h);
  u32 fields = 0;
  for (u32 word = 0; word < 2; ++word)
    for (uint64_t bits = h.chunks[word]; bits; bits &= bits - 1) {
      const u32 i = word * 64 + u32(std::countr_zero(bits)), size = DeltaChunkSize(i);
      const u32 diff = ChunkWordsDiffer(size / 4, device + DeltaChunkOffset(i), from);
      for (u32 k = 0; k < kChunkFieldTable.c[i].n; ++k)
        if (diff & kChunkFieldTable.c[i].mask[k])
          fields |= kChunkFieldTable.c[i].field[k];
      std::memcpy(device + DeltaChunkOffset(i), from, size);
      from += size;
    }
  for (const auto &[mask, base] : {std::pair{h.vs, kDeltaVertexF}, std::pair{h.ps, kDeltaPixelF}})
    for (u32 g = 0; g < 64; ++g)
      if ((mask >> (63 - g)) & 1) {
        std::memcpy(device + base + g * 64, from, 64);
        from += 64;
      }
  Check(from == delta.data() + delta.size(), "the delta's length");
  return next ? fields : kFieldsAll;
}
uint64_t Mask(std::mt19937_64 &rng) {
  switch (rng() % 5) {
    case 0: return 0;
    case 1: return uint64_t(1) << (rng() % 64);
    case 2: return rng() & rng() & rng();
    case 3: return ~uint64_t(0);
    default: return rng();
  }
}
void Deltas(std::mt19937_64 &rng) {
  std::vector<u8> old(sizeof(g_delta_device));
  for (size_t i = 0; i < old.size(); ++i)
    old[i] = g_delta_device[i] = u8(rng());
  for (int round = 0; round < 60000; ++round) {
    DeltaHeader h{{Mask(rng), Mask(rng) & ((uint64_t(1) << (kDeltaChunks - 64)) - 1)}, Mask(rng), Mask(rng)};
    std::vector<u8> delta(sizeof(h));
    std::memcpy(delta.data(), &h, sizeof(h));
    const auto add = [&](u32 at, u32 size) {
      const size_t k = delta.size();
      delta.insert(delta.end(), old.begin() + at, old.begin() + at + size);
      for (u32 n = u32(rng() % 4); n; --n)
        delta[k + rng() % size] ^= u8(1u << (rng() % 8));
    };
    for (u32 i = 0; i < kDeltaChunks; ++i)
      if ((h.chunks[i / 64] >> (i % 64)) & 1)
        add(DeltaChunkOffset(i), DeltaChunkSize(i));
    for (u32 g = 0; g < 64; ++g)
      if ((h.vs >> (63 - g)) & 1)
        add(kDeltaVertexF + g * 64, 64);
    for (u32 g = 0; g < 64; ++g)
      if ((h.ps >> (63 - g)) & 1)
        add(kDeltaPixelF + g * 64, 64);
    const bool next = rng() % 3 != 0;
    const uint64_t seq = g_chain_seq + (next ? 1 : 2 + rng() % 5), vs = g_chain_vs_dirty = Mask(rng), ps = g_chain_ps_dirty = Mask(rng);
    const uint64_t counted = g_word_fields_deltas;
    g_chain_resume.valid = !next && rng() % 2;
    const u32 fields = OldTake(old.data(), delta, next);
    next ? TakeDelta<true>(delta.data(), seq) : TakeDelta<false>(delta.data(), seq);
    Check(!std::memcmp(old.data(), g_delta_device, old.size()), "the device's bytes");
    Check(g_chain_hint.fields == fields, "the changed fields");
    Check(g_chain_hint.changed[0] == (next ? h.chunks[0] : ~uint64_t(0)) && g_chain_hint.changed[1] == (next ? h.chunks[1] : ~uint64_t(0)),
          "the changed chunks");
    Check(g_chain_vs_dirty == (vs | h.vs) && g_chain_ps_dirty == (ps | h.ps), "the dirty groups");
    Check(g_chain_seq == seq && g_chain_hint.seq == seq && g_chain_resume.last_seq == seq && !g_chain_resume.valid, "the numbers");
    Check(g_word_fields_deltas == counted + next, "the count");
  }
}
struct ShaderCacheEntry { uint32_t floatConstants[8]; };
@READS@
struct ImageStream {  // (port 1639: a line taken over is zeroes until it is written)
  static void OwnLine(u8 *line) { std::memset(line, 0, 64); }
};
@GROUPS@
void Reads(std::mt19937_64 &rng) {
  for (int round = 0; round < 40000; ++round) {
    ShaderCacheEntry e;
    for (auto &w : e.floatConstants)
      w = rng() % 3 ? u32(Mask(rng)) : 0u;
    u32 count = 0;
    uint64_t groups = 0;
    for (u32 r = 0; r < 256; ++r)
      if ((e.floatConstants[r / 32] >> (r % 32)) & 1) {
        count = r + 1;
        groups |= uint64_t(1) << (r / 4);
      }
    ShaderReads got;
    FindShaderReads(&e, got);
    Check(got.entry == &e && got.count == count && got.groups == groups && got.group_bytes == u32(std::popcount(groups)) * 64 &&
              !std::memcmp(got.mask, e.floatConstants, 32),
          "the registers a shader reads");
    std::vector<u8> from(4096), to(4096, 0xAA), want(4096, 0xAA);
    for (auto &b : from)
      b = u8(rng());
    CopyGroups(to.data(), from.data(), groups, rng() % 2 != 0);
    for (u32 g = 0; g < 64; ++g)
      if ((groups >> g) & 1)
        std::memcpy(want.data() + g * 64, from.data() + g * 64, 64);
    Check(to == want, "the groups copied");
  }
}
bool g_short_vector = true;
namespace ssasr::host50 { bool On(int) { return g_short_vector; } }
struct DrawCapture {};
using u16 = uint16_t;
struct WaitingVertices { std::atomic<u32> recorded{0}; std::atomic<u16> deferred{0}, image{0}; } g_vertices_waiting[64];
u32 VerticesWaitingSlot(u32 va) { return (va * 2654435761u) >> 26; }
@MAP@
void Waiting(std::mt19937_64 &rng) {
  DeferredMap map;
  g_deferred_count = 0;
  std::unordered_map<u32, DrawCapture *> want;
  for (auto &w : g_vertices_waiting)
    w.deferred = 0;
  std::vector<DrawCapture> captures(64);
  for (int round = 0; round < 20000; ++round) {
    const u32 va = 0x40000000u + u32(rng() % 6) * 0x4000u;
    if (rng() % 2) {
      DrawCapture *const c = &captures[rng() % captures.size()];
      DeferredDraw d{c, nullptr, u32(round), nullptr, 0};
      DrawCapture *const before = want.count(va) ? want[va] : nullptr;
      DeferredDraw old;
      Check(map.Put(va, d, old) == (before != nullptr) && old.capture == before, "the draw another replaces");
      want[va] = c;
    } else {
      DeferredDraw d;
      const bool waits = want.count(va) != 0;
      Check(map.Take(va, d) == waits && (!waits || d.capture == want[va]), "the waiting draw");
      want.erase(va);
    }
    u32 slots[64] = {};
    for (const auto &[k, v] : want)
      ++slots[VerticesWaitingSlot(k)];
    bool same = g_deferred_count == want.size();
    for (u32 s = 0; s < 64; ++s)
      same = same && g_vertices_waiting[s].deferred == slots[s];
    Check(same, "the counts the hooks read");
  }
}
// Port 1814: the masks of a chunk of eight and of sixteen words, with the copy: the scalar compare's, and the new bytes put there.
void Masks(std::mt19937_64 &rng) {
  for (int round = 0; round < 40000; ++round) {
    const u32 words = round % 2 ? 8 : 16, few = u32(rng()) & u32(rng());
    alignas(16) u8 old[64], now[64], was[64];
    for (u8 &b : old)
      b = u8(rng());
    std::memcpy(now, old, 64);
    for (u32 w = 0; w < words; ++w)
      if (few >> w & 1)
        now[w * 4 + rng() % 4] ^= u8(1u << rng() % 8);
    std::memcpy(was, old, 64);
    const u32 want = ChunkWordsDiffer(words, old, now);
    Check(want == (few & ((1u << words) - 1)), "the words that differ");
    if (words == 16)
      Check(ChunkWordsDiffer16(old, now) == want, "the mask of sixteen words");
    Check((words == 8 ? ChunkWordsDiffer8Copy(old, now) : ChunkWordsDiffer16Copy(old, now)) == want, "the mask of the words with the copy");
    Check(!std::memcmp(old, now, words * 4) && !std::memcmp(old + words * 4, was + words * 4, 64 - words * 4), "the new bytes, and no more");
  }
}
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
  std::mt19937_64 rng(1416);
  Deltas(rng);
  Mixed();
  Masks(rng);
  Reads(rng);
  Waiting(rng);
  g_short_vector = false;
  Waiting(rng);
  std::printf(g_fail ? "%d FAILED\n" : "all pass (%u chunks)\n", g_fail ? u32(g_fail) : kDeltaChunks);
  return g_fail != 0;
}
'''


def between(text, start, end, more=0):
    at = text.index(start)
    assert text.count(start) == 1, start
    return text[at:text.index(end, at + len(start)) + more]


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe', r'C:\Program Files\LLVM\bin\clang++.exe') if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    text = open(SOURCE, encoding='utf-8').read()
    neon = between(text, 'alignas(16) constexpr uint16_t kWordBits[8]', '#endif\n// Port 1416: the scalar')
    take = between(text, '[[gnu::always_inline]] inline u32 TakeWholeChunk(', '[[gnu::noinline]] void TakeLaterDelta(')
    parts = {
        'OFFSETS': between(text, 'constexpr u32 DeltaChunkOffset(u32 i) {', '\n// pgr4-nx (2026-12-07, the emulation'),
        'PARTS': between(text, 'constexpr u32 kChunkFieldParts = 6;', 'REXCVAR_DEFINE_BOOL(renut_chunk_field_one'),
        'DIFFER': between(text, '[[gnu::always_inline]] inline u32 ChunkWordsDiffer(u32 words', '// pgr4-nx (2026-12-08, the 16.5'),
        'NEON': neon,
        'FIELDS': between(text, '[[gnu::always_inline]] inline u32 ChunkMaskFieldsParts(', '// The fields of chunk'),
        'SHORTCOPY': between(text, 'inline void ShortChunkCopy(', '\n}\n', 3),
        'HEADER': between(text, 'struct DeltaHeader {', '};', 2),
        'TAKE': take.replace('#if defined(__aarch64__)', '#if 1'),
        'READS': between(text, 'struct ShaderReads {', '};', 2) + '\n' +
                 between(text, '[[gnu::noinline]] void FindShaderReads(', '\n}\n', 3),
        'GROUPS': between(text, '[[gnu::always_inline]] inline void CopyGroups(', '\n}\n', 3),
        'MAP': 'struct ImageDraw;\n' + between(text, 'struct DeferredDraw {', '};', 2) + '\n' + between(text, 'class DeferredMap {', '\n};\n', 4) +
               'std::atomic<size_t> g_deferred_count{0};\n' +
               between(text, 'inline std::atomic<u16> &DeferredOf(u32 device_va)', '// blur-nx (2026-11-13, #52'),
        'SNAPSHOT': 'd3d::kDeviceSnapshotSize',
    }
    source = TEST
    for name, piece in parts.items():
        source = source.replace('@%s@' % name, piece)
    work = tempfile.mkdtemp(prefix='draw_item_delta_')
    try:
        path = os.path.join(work, 'test.cpp')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(source)
        exe = os.path.join(work, 'test.exe')
        build = [cxx, '-std=c++20', '-O2', '-w', '-I', os.path.join(ROOT, 'sdk', 'thirdparty', 'simde'), path, '-o', exe,
                 *(['-static'] if os.name == 'nt' else [])]
        done = subprocess.run(build, capture_output=True, text=True)
        if done.returncode:
            print(done.stderr[:4000])
            print('FAIL: does not compile')
            return 1
        done = subprocess.run([exe], capture_output=True, text=True)
        print(done.stdout.strip())
        print('PASS' if done.returncode == 0 else 'FAIL')
        return done.returncode
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
