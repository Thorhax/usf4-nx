#!/usr/bin/env python3
"""Port 1831 (renut_direct_ask_ahead): in the direct mode the setters ask for the lines the next draw looks up, a draw for its mesh object.

The program's own text is compiled for this PC with the prefetches written down: render/ask_ahead.h whole, TextureMemoWay0, MeshKeyStreams,
AskMeshObject and the key of WholeGeometryLocked (render/draw.cpp). On random work: the lines a texture's ask names are those of the entry
the draw asks first; a shader's and a declaration's the first lines a draw reads of the record, never one outside the records' block; the mesh
object asked for is the one WholeGeometryLocked's key names, the stream words are the device's. And in the sources: every ask of a setter
stands behind AsksForRecords, whose bit only the direct mode sets.

Port 1804 (renut_direct_ask_next): a texture's ask names as well the record of the texture two before it, by its entry; a mesh object found
asks for the object that came behind it the last time, and for no other; both in the direct mode alone, and never beside the key whose
links of MeshObject::next are another kind of number (renut_mesh_next_prefetch).

    python tools/tests/ask_ahead_test.py        (needs a host C++ compiler; skipped without)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu/'


def read(p):
    return open(GPU + p, encoding='utf-8').read().replace('\r\n', '\n')


def block(t, start):
    assert t.count(start) == 1, (t.count(start), start)
    i = t.index(start)
    k = t.index('{', i)
    n = 0
    while True:
        n += {'{': 1, '}': -1}.get(t[k], 0)
        k += 1
        if not n:
            return t[i:k] + '\n'


HEAD = r'''
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <random>
#include <set>
#include <vector>
#include "look.h"
#include "draw_hash.h"
using u8 = uint8_t; using u32 = uint32_t; using u64 = uint64_t; using i32 = int32_t;
std::set<const char *> g_asked;
#define __builtin_prefetch(p, ...) (void)g_asked.insert(reinterpret_cast<const char *>(uintptr_t(p) & ~uintptr_t(63)))
#define static_assert_text(...)
int g_bad = 0;
void Check(bool ok, const char *what) { if (!ok && ++g_bad <= 10) std::printf("WRONG: %s\n", what); }
namespace banjo::renut_gpu { struct { uint64_t w[8] = {}; } g_draw_switches; enum { kDwMesh }; }
namespace renut::gpu {
namespace d3d {
struct IndexBuffer { u32 words[8]; };
constexpr u32 kDeviceOffsetVertexShader = 0x3180, kDeviceOffsetVertexDeclaration = 0x3190, kDeviceOffsetStreamSources = 0x30A0,
              kDeviceOffsetStreamStrides = 0x30F0, kFirstVertexFetchIndex = 64 + 14;
constexpr u32 StreamFetchIndex(u32 stream) { return 17 - stream; }
}
enum class RecordKind : u32 { VertexShader, PixelShader, VertexDeclaration };
struct HostVertexLayout { u32 used_mask = 0; u32 zero_slot = 0; char streams[512]; };
struct VertexDeclarationRecord { char head[820]; u32 kind; u64 pad; uint64_t layout_hash, look_mark; char order[48]; HostVertexLayout layout; };
struct ShaderRecord { char head[40]; uint64_t look_mark; std::shared_ptr<VertexDeclarationRecord> bound_declaration; char rest[700]; };
constexpr size_t kDeclarationDrawLines = offsetof(VertexDeclarationRecord, layout_hash) & ~size_t(63);
ShaderLookSpan g_shader_look;
template <class R> R *LookAtRecord(u32 va, RecordKind kind) {
  if (!ShaderLookInside(va, g_shader_look.base, g_shader_look.granules)) return nullptr;
  auto *r = reinterpret_cast<R *>(g_shader_look.bias + va);
  return r->look_mark == ShaderLookMark(va, u32(kind)) ? r : nullptr;
}
ShaderRecord *ShaderRecordAt(u32 va, RecordKind kind) { return LookAtRecord<ShaderRecord>(va, kind); }
}
#include "ask_ahead.h"
namespace renut::gpu {
struct TextureFetch { u32 dword[6]; };
struct alignas(64) TextureSlotMemo { char b[128]; };
TextureSlotMemo g_texture_slot_memo[16384];
struct GuestDevice {
  const u8 *b;
  explicit GuestDevice(const u8 *p) : b(p) {}
  u32 U32(u32 at) const { u32 v; std::memcpy(&v, b + at, 4); return __builtin_bswap32(v); }
  u8 U8(u32 at) const { return b[at]; }
  u32 VertexFetchWord(u32 index, u32 word) const { return U32(0x400 + 0x80 + index * 8 + word * 4); }
};
constexpr u32 kMeshStreams = 3;
constexpr uint64_t kMsQuick = 1u << 17;
constexpr u32 kTriangleFan = 5, kQuadList = 13;
struct alignas(64) MeshObject { char b[184]; u32 next = 0; char c[132]; };
static_assert(sizeof(MeshObject) == 320);
MeshObject *g_mesh_objects;
// tabletennis-nx (2026-12-29; tt_range_objects): the draws that take the ranges ('g_gated' stands for the rewritten buffers' gate).
constexpr uint64_t kMsRangeObjects = 1u << 22;
constexpr u32 kRangeEntryBits = 12;
struct alignas(64) RangeObject { char b[384]; };
struct { RangeObject *table = nullptr; } g_range_draw;
bool g_live, g_gated;
bool DynamicEndsLive() { return g_live; }
bool DynamicEndsGate(const u32 (&)[kMeshStreams][4], u32) { return g_gated; }
struct DrawCall { u32 primitive = 4; bool indexed = false; i32 base_vertex = 0; u32 start_index = 0, start_vertex = 0, count = 0; bool tessellation = false;
  const u8 *up_vertices = nullptr, *up_indices = nullptr; };
#define __SWITCH__ 1
'''

MAIN = r'''
ask_ahead::Asks ask_ahead::g_asks{reinterpret_cast<const char *>(g_texture_slot_memo)};
std::mt19937 rnd(1831);
void Put(u8 *d, u32 at, u32 v) { v = __builtin_bswap32(v); std::memcpy(d + at, &v, 4); }
bool Only(std::set<const char *> want) { return g_asked == want; }
}
using namespace renut::gpu;
int main() {
  constexpr u32 kBase = 0xA1230000u, kBytes = 1u << 18;
  auto *block = static_cast<u8 *>(std::aligned_alloc_or(64, kBytes));
  std::memset(block, 0, kBytes);
  g_shader_look = {block - kBase, kBase, ShaderLookGranules(kBytes, 1600)};
  g_mesh_objects = new MeshObject[16384];
  // The textures.
  for (int i = 0; i < 20000; ++i) {
    TextureFetch f;
    for (u32 &w : f.dword) w = rnd();
    const u32 va = 0x40000000u + (rnd() & 0xFFFFFFu) * 4;
    g_asked.clear();
    ask_ahead::Texture(va, f.dword[0], f.dword[1]);
    const char *way = reinterpret_cast<const char *>(TextureMemoWay0(va, f));
    Check(Only({way, way + 64}), "a texture's ask is the first way of its set, both lines");
  }
  const u32 textures = ask_ahead::g_asks.textures;
  Check(textures == 20000, "counted");
  // The records: inside the block, at its ends, outside.
  for (int i = 0; i < 20000; ++i) {
    const u32 at = i < 64 ? kBytes - 1600 - 512 + i * 16 : (rnd() % (kBytes / 16)) * 16;
    const u32 va = i % 5 == 0 ? rnd() : i % 97 == 1 ? 0 : kBase + at;
    const bool inside = va >= kBase && va <= kBase + kBytes - 1600 && !(va & 15);
    g_asked.clear();
    (i & 1) ? ask_ahead::Shader(va) : ask_ahead::Declaration(va);
    if (!inside) { Check(g_asked.empty(), "nothing asked for an address that is no record's"); continue; }
    const auto line = [&](u64 off) { return reinterpret_cast<const char *>((uintptr_t(block) + va - kBase + off) & ~uintptr_t(63)); };
    const u64 first = (i & 1) ? 0 : offsetof(VertexDeclarationRecord, layout_hash) & ~u64(63);
    Check((i & 1) ? Only({line(first), line(first + 64)}) : Only({line(first), line(first + 64), line(first + 128)}),
          "a shader's two lines, a declaration's three");
    for (const char *p : g_asked) Check(p >= reinterpret_cast<char *>(block) && p < reinterpret_cast<char *>(block) + kBytes, "in the block");
  }
  // The mesh objects.
  const u32 vs_va = kBase + 0x1000, ps_va = kBase + 0x2000, decl_va = kBase + 0x3000, bound_va = kBase + 0x4000;
  auto *vs = new (block + 0x1000) ShaderRecord{};
  auto *decl = new (block + 0x3000) VertexDeclarationRecord{};
  auto *bound = new (block + 0x4000) VertexDeclarationRecord{};
  vs->look_mark = ShaderLookMark(vs_va, 0), decl->look_mark = ShaderLookMark(decl_va, 2), bound->look_mark = ShaderLookMark(bound_va, 2);
  vs->bound_declaration = std::shared_ptr<VertexDeclarationRecord>(bound, [](void *) {});
  std::vector<u8> device(0x4000);
  int asked = 0, too_many = 0, ranges = 0;
  g_range_draw.table = new RangeObject[1u << kRangeEntryBits];
  for (int i = 0; i < 60000; ++i) {
    for (int k = 0; k < 4; ++k) Put(device.data(), 0x480 + (rnd() % 0xC0) * 4, rnd());
    device[d3d::kDeviceOffsetStreamStrides + rnd() % 16] = u8(rnd());
    Put(device.data(), d3d::kDeviceOffsetStreamSources + (rnd() % 16) * 4, rnd());
    const int which = rnd() % 8;
    Put(device.data(), d3d::kDeviceOffsetVertexShader, which == 0 ? ps_va : which == 1 ? 0 : vs_va);
    const bool own = rnd() & 1;
    Put(device.data(), d3d::kDeviceOffsetVertexDeclaration, which == 2 ? rnd() : own ? decl_va : 0);
    decl->layout.used_mask = rnd() % 5 ? 1u << (rnd() % 16) | 1u << (rnd() % 16) : rnd() & 0xFFFF;
    bound->layout.used_mask = 1u | (rnd() & 2);
    DrawCall c;
    c.primitive = rnd() % 14, c.indexed = rnd() & 1, c.count = rnd() & 0xFFF, c.base_vertex = rnd() & 0xFFFF, c.start_index = c.indexed ? rnd() & 0xFFFF : 0;
    c.start_vertex = c.indexed ? 0 : rnd() & 0xFFFF, c.tessellation = rnd() % 16 == 0;
    if (rnd() % 16 == 0) c.up_vertices = device.data();
    const bool quick = rnd() % 16 != 0;
    const bool range_objects = rnd() & 1;
    banjo::renut_gpu::g_draw_switches.w[0] = (quick ? kMsQuick | 1 : 1) | (range_objects ? kMsRangeObjects : 0);
    g_live = rnd() & 1, g_gated = rnd() & 1;
    g_asked.clear();
    AskMeshObject(device.data(), c);
    const VertexDeclarationRecord *const d = own ? decl : bound;
    const bool looks = quick && which > 2 && !c.tessellation && !c.up_vertices && c.primitive != kTriangleFan && c.primitive != kQuadList;
    if (!looks) { if (which > 2) Check(g_asked.empty(), "a draw without a mesh object asks for none"); continue; }
    u32 words[kMeshStreams][4], h = 0;
    const u32 n = MeshKeyStreams(GuestDevice(device.data()), c, *vs, d->layout, c.indexed ? u32(c.base_vertex) : c.start_vertex, words, h);
    if (n > kMeshStreams) { ++too_many; Check(std::popcount(d->layout.used_mask) > int(kMeshStreams) && g_asked.empty(), "too many streams"); continue; }
    Check(n == u32(std::popcount(d->layout.used_mask)), "every stream of the declaration");
    u32 k = 0;
    for (u32 s = 0; s < 16; ++s)
      if (d->layout.used_mask >> s & 1) {
        const GuestDevice g(device.data());
        Check(words[k][0] == g.VertexFetchWord(d3d::kFirstVertexFetchIndex + 17 - s, 0) && words[k][1] == g.VertexFetchWord(d3d::kFirstVertexFetchIndex + 17 - s, 1) &&
              words[k][2] == g.U32(d3d::kDeviceOffsetStreamSources + s * 4) && words[k][3] == (g.U8(d3d::kDeviceOffsetStreamStrides + s) | s << 8), "a stream's words");
        ++k;
      }
    if (range_objects && g_live && g_gated) {
      const char *r = reinterpret_cast<const char *>(g_range_draw.table + draw_hash::Slot(h, kRangeEntryBits));
      Check(Only({r, r + 64, r + 128, r + 192}), "a draw from ranges: its range object, the lines of a hit, and no mesh object");
      ++ranges;
      continue;
    }
    const char *e = reinterpret_cast<const char *>(g_mesh_objects + @SLOT@);
    Check(Only({e, e + 64, e + 128, e + 256}), "the object the draw's key names, the lines of a hit");
    ++asked;
  }
  Check(asked > 20000 && too_many > 500 && ranges > 2000, "enough of each");
  // Port 1804: the records by the entries of two textures ago.
  {
    std::vector<char> records(1 << 20);
    std::vector<const TextureSlotMemo *> sets;
    ask_ahead::Asks &a = ask_ahead::g_asks;
    a.record_line = ask_ahead::kRecordLine;
    int named = 0;
    for (int i = 0; i < 20000; ++i) {
      TextureFetch f;
      for (u32 &w : f.dword) w = rnd();
      const u32 va = 0x40000000u + (rnd() & 0xFFFu) * 4;
      TextureSlotMemo *const way = TextureMemoWay0(va, f);
      const char *record = rnd() % 8 ? records.data() + rnd() % (records.size() - 1024) : nullptr;
      std::memcpy(way->b + ask_ahead::kMemoRecordAt, &record, sizeof(record));
      const char *w = reinterpret_cast<const char *>(way), *want = nullptr;
      std::set<const char *> lines{w, w + 64};
      if (sets.size() >= 2)
        std::memcpy(&want, sets[sets.size() - 2]->b + ask_ahead::kMemoRecordAt, sizeof(want));
      if (want) lines.insert(reinterpret_cast<const char *>(uintptr_t(want + 576) & ~uintptr_t(63))), ++named;
      g_asked.clear();
      ask_ahead::Texture(va, f.dword[0], f.dword[1]);
      Check(Only(lines), "a texture's ask names the record of the one two before it");
      sets.push_back(way);
    }
    Check(named > 15000 && a.records == u32(named), "records counted");
  }
  // Port 1804: the object behind the last one.
  {
    std::memset(static_cast<void *>(g_mesh_objects), 0, 16384 * sizeof(MeshObject));
    ask_ahead::Asks &a = ask_ahead::g_asks;
    a.last_mesh = 0;
    std::vector<int> behind(16384, -1), frame;
    for (int i = 0; i < 600; ++i) frame.push_back(i % 7 == 6 ? frame.back() : int(rnd() % 16384));
    int last = 0, asks = 0, right = 0;
    for (int n = 0; n < 60000; ++n) {
      int &place = frame[n % 600];
      if (rnd() % 50 == 0) place = int(rnd() % 400);
      const int m = place, next = behind[m];
      right += behind[last] == m || (m == 0 && behind[last] == -1);
      g_asked.clear();
      AskNextMesh(g_mesh_objects[m]);
      if (next <= 0 || next == m) {
        Check(g_asked.empty(), "no object behind this one: nothing asked for");
      } else {
        const char *e = reinterpret_cast<const char *>(g_mesh_objects + next);
        Check(Only({e, e + 64, e + 128, e + 256}), "the object that came behind this one the last time, the lines of a hit");
        ++asks;
      }
      behind[last] = m, last = m;
    }
    Check(asks > 40000 && a.next_meshes == u32(asks) && a.next_right == u32(right), "objects counted");
    std::printf("%d records, %d mesh objects by the one before, %d the same as the last time\n", int(a.records), asks, right);
  }
  std::printf("%d textures, %d mesh objects asked for, %d with too many streams: %s\n", int(textures), asked, too_many, g_bad ? "FAILED" : "all right");
  return g_bad != 0;
}
'''


def sources():
    s, bad = {p: read(p) for p in ('d3d/d3d_native_setters.h', 'd3d/hooks/draw.cpp', 'd3d/hooks/state.cpp', 'backend/queued.cpp', 'render/draw.cpp')}, []
    asks = 0
    for p in ('d3d/d3d_native_setters.h', 'd3d/hooks/draw.cpp', 'd3d/hooks/state.cpp'):
        lines = s[p].split('\n')
        for i, l in enumerate(lines):
            if 'ask_ahead::' in l and '#include' not in l:
                asks += 1
                if not any('AsksForRecords()' in x for x in lines[max(0, i - 2):i + 1]):
                    bad.append('%s:%d: an ask of a setter without AsksForRecords' % (p, i + 1))
    if asks < 5:
        bad.append('only %d asks of the setters found' % asks)
    q = s['backend/queued.cpp']
    if len(re.findall(r'\? native::kRound4AskRecords : 0', q)) != 1 or not re.search(r'render_thread::DirectOn\(\) && ab != 1260 && DirectAskAheadOn\(\) \? native::kRound4AskRecords', q):
        bad.append('the bit is not the direct mode\'s alone')
    if q.count('AskMeshObject(') != 1:
        bad.append('AskMeshObject is called elsewhere too')
    d = s['render/draw.cpp']
    whole = block(d, 'bool WholeGeometryLocked(')
    if not re.search(r'ask_next = REXCVAR_GET\(renut_direct_ask_next\) && render_thread::DirectOn\(\);', d) or \
            'bit(kMsAskNext, ask_next && ab != 1221 && !REXCVAR_GET(renut_mesh_next_prefetch));' not in d or \
            'g_asks.record_line = ask_next && ab != 1222 ? ask_ahead::kRecordLine : 0;' not in d or d.count('kMsAskNext') != 3 or \
            len(re.findall(r'if \(ms & kMsAskNext\)[^\n]*\n\s*AskNextMesh\(\*e\);', whole)) != 1:
        bad.append('port 1804 is not the direct mode\'s alone')
    if 'MeshKeyStreams(' not in whole or 'MeshObject *e = g_mesh_objects + draw_hash::Slot(h, 14);' not in whole:
        bad.append('WholeGeometryLocked no longer makes its key by MeshKeyStreams')
    if 'RangeObject *e = draw.table + draw_hash::Slot(h, kRangeEntryBits);' not in d or whole.count('RangeObjectFind(') != 3:
        bad.append('the range objects are not found by the slot that is asked for')
    return bad


def main():
    bad = sources()
    for b in bad:
        print('WRONG:', b)
    if bad:
        return 1
    cxx = shutil.which('clang++') or shutil.which('g++')
    if not cxx:
        print('no host C++ compiler: skipped')
        return 0
    d = read('render/draw.cpp')
    ask = block(d, 'void AskMeshObject(')
    way0 = block(d, '[[gnu::always_inline]] inline TextureSlotMemo *TextureMemoWay0(')
    key = block(d, '[[gnu::always_inline]] inline u32 MeshKeyStreams(')
    main_text = MAIN.replace('std::aligned_alloc_or(64, kBytes)', '::operator new(kBytes, std::align_val_t(64))').replace('@SLOT@', 'draw_hash::Slot(h, 14)')
    with tempfile.TemporaryDirectory() as t:
        h = read('render/ask_ahead.h').replace('#include "renut_engine/gpu/guest/resources.h"', '').replace('#include "renut_engine/gpu/render/draw_hash.h"', '')
        h = h.replace('[[gnu::visibility("hidden")]]', '')
        open(t + '/ask_ahead.h', 'w').write(h)
        open(t + '/look.h', 'w').write(read('guest/shader_look_rule.h'))
        open(t + '/draw_hash.h', 'w').write(read('render/draw_hash.h'))
        open(t + '/t.cpp', 'w').write(HEAD + way0 + key + block(d, '[[gnu::always_inline]] inline bool AskRangeObject(') + ask + block(d, '[[gnu::always_inline]] inline void AskNextMesh(') + main_text)
        exe = t + '/t.exe'
        r = subprocess.run([cxx, '-I', os.path.join(ROOT, 'app', 'src'), '-std=c++20', '-O1', '-DRENUT_DRAW_HASH_TEST_CRC', '-Wno-invalid-offsetof', '-static', t + '/t.cpp', '-o', exe], capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[:3000])
            return 1
        return subprocess.run([exe]).returncode


if __name__ == '__main__':
    sys.exit(main())
