#!/usr/bin/env python3
"""Port 1656 (host code round 2, 2026-12-27): a draw and the vertex streams it binds in one command.

The program's own functions, cut out of their files: BindMeshStreams (a command a stream, port 1615) and MeshStreamsNew with
record::detail::DrawStreams on the render thread; Deko3DCommandList::setVertexBuffers and bindVertexRanges, and Play's case, on the stage. Random
meshes over a few buffers (one of them without memory), layouts and base vertices, the same draws through both ways. Checked: at every draw
the GPU's sixteen vertex buffers and the draw's words are the same, as many binds reach the GPU, what the renderer holds as bound is the same,
the command's size is what was written; and all of it with deko3d's own calls (no room in the block), with the comparison off
(banjo_deko3d_vtx_dedupe false) and with the diagnostics that bind zeros or nothing."""
import os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, '..', '..', 'app')
GPU = os.path.join(APP, 'src', 'renut_engine', 'gpu')


def text(*path):
    return open(os.path.join(APP, *path), encoding='utf-8').read().replace('\r\n', '\n')


def body(t, start, indent=''):
    """From 'start' to the end of that function (a brace at 'indent')."""
    i = t.index(start)
    assert t.count(start) == 1, start
    return t[i:t.index('\n' + indent + '}', i) + len(indent) + 2] + '\n'


PRE = r'''
#include <algorithm>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>
using u8 = uint8_t; using u32 = uint32_t;
namespace plume {
struct RenderBuffer {};
struct RenderBufferReference { const RenderBuffer *ref = nullptr; uint64_t offset = 0; };
struct RenderVertexBufferView { RenderBufferReference buffer; uint32_t size = 0; };
enum class RenderInputSlotClassification { UNKNOWN, PER_VERTEX_DATA, PER_INSTANCE_DATA };
struct RenderInputSlot { uint32_t index = 0, stride = 0; RenderInputSlotClassification classification = RenderInputSlotClassification::PER_VERTEX_DATA; };
struct RenderCommandList {};
struct Deko3DBuffer : RenderBuffer { void *block = nullptr; uint64_t gpu = 0; };
struct Deko3DDevice { uint64_t zeroAddr = 0xABC000; static constexpr uint32_t ZeroSize = 65536; };
struct DkBufExtents { uint64_t addr; uint32_t size; };
@RANGE@
struct Options { bool vtxStateChecked = false; } g_options;
const Options &Deko3DGetOptions() { return g_options; }
bool g_vtxDedupe = true;
uint32_t g_deko3dAblate = 0;
uint64_t ablateZeros(Deko3DDevice *) { return 0xDEAD0000; }
// The GPU's side: what is bound, how often, and each draw with it.
struct Drawn { DkBufExtents bound[16]; uint32_t words[6]; };
struct Gpu { DkBufExtents bound[16]{}; std::vector<Drawn> draws; uint64_t binds = 0; } *g_gpu;
using DkCmdBuf = int;
void Bind(uint32_t slot, uint64_t address, uint32_t size) { g_gpu->bound[slot] = {address, size}; ++g_gpu->binds; }
void dkCmdBufBindVtxBuffers(DkCmdBuf, uint32_t first, const DkBufExtents *e, uint32_t n) { for (uint32_t i = 0; i < n; ++i) Bind(first + i, e[i].addr, e[i].size); }
namespace words {
uint32_t g_words[16 * 6 + 1]; bool g_open = false;
uint32_t *BindVtxBuffer(uint32_t *w, uint32_t slot, uint64_t address, uint32_t size) { Bind(slot, address, size); return w + 6; }
void Done(DkCmdBuf, uint32_t *w) { if (!g_open || w > g_words + 96) std::printf("FAIL: words written that were not taken\n"); g_open = false; }
}
bool g_room = true;
struct Deko3DCommandList : RenderCommandList {
  Deko3DDevice the_device, *device = &the_device;
  DkCmdBuf cmd = 0;
  uint32_t boundVtxValid = 0;
  DkBufExtents boundVtx[16]{};
  void setVertexBuffers(uint32_t startSlot, const RenderVertexBufferView *views, uint32_t viewCount, const RenderInputSlot *inputSlots);
  void setVertexBuffersOther(uint32_t startSlot, const RenderVertexBufferView *views, uint32_t viewCount, const RenderInputSlot *inputSlots);
  void bindVertexRanges(const Deko3DVertexRange *ranges, uint32_t count);
  void bindVertexRangesOther(const Deko3DVertexRange *ranges, uint32_t count);
  void Add(bool indexed, uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e) {
    Drawn w{{}, {indexed, a, b, c, d, e}};
    std::memcpy(w.bound, g_gpu->bound, sizeof(w.bound));
    g_gpu->draws.push_back(w);
  }
  void drawIndexedInstanced(uint32_t a, uint32_t b, uint32_t c, int32_t d, uint32_t e) { Add(true, a, b, c, uint32_t(d), e); }
  void drawInstanced(uint32_t a, uint32_t b, uint32_t c, uint32_t d) { Add(false, a, b, c, 0, d); }
};
uint32_t *ownRoom(Deko3DCommandList *, uint32_t) { words::g_open = g_room; return g_room ? words::g_words : nullptr; }
@STAGE@
}  // namespace plume
namespace banjo::renut_gpu::record {
constexpr uint16_t kEmitOpSetVertexBuffers = 16, kEmitOpD3DrawStreams = 63;
struct Emitted { uint8_t *at; bool due; };
struct { uint32_t draw_streams = 0; } g_emit;
std::vector<std::vector<uint64_t>> g_commands;  // each: the op, then its payload
size_t g_bytes = 0;
Emitted EmitBegin(uint16_t op, size_t payload) {
  g_commands.emplace_back(2 + (payload + 7) / 8, 0xEEEEEEEEEEEEEEEEull);
  g_commands.back()[0] = op;
  g_bytes += 8 + ((payload + 7) & ~size_t(7));
  return {reinterpret_cast<uint8_t *>(&g_commands.back()[1]), false};
}
void EmitEnd(const Emitted &) { if (g_commands.back().back() != 0xEEEEEEEEEEEEEEEEull) std::printf("FAIL: written past the command\n"); }
template <typename... Words> void PutWords(uint8_t *p, Words... words) { ((std::memcpy(p, &words, 4), p += 4), ...); }
namespace detail {
@EMIT@
}
}
constexpr u32 kMaxVertexStreams = 16;
struct HostVertexStream { u32 host_stride = 0; };
struct HostVertexLayout { u32 used_mask = 0; HostVertexStream streams[16]; };
struct MeshBind { plume::RenderBuffer *buffer = nullptr; u32 offset = 0; u32 bytes = 0; };
MeshBind g_mesh_binds[16];
struct Bound { struct Stream { uint8_t set = 0; plume::RenderVertexBufferView view; plume::RenderInputSlot slot; }; Stream streams[17]; } g_bound;
bool BindZeroStream(plume::RenderCommandList *, const HostVertexLayout &) { return true; }
@RENDER@
'''

MAIN = r'''
namespace rec = banjo::renut_gpu::record;
struct VbHead { uint32_t start, count, has_slots, pad; };
template <typename T> const T &At(const uint8_t *&p) { const T &t = *reinterpret_cast<const T *>(p); p += (sizeof(T) + 7) & ~size_t(7); return t; }
namespace detail = rec::detail;
void Play(plume::Deko3DCommandList *list) {
  using DL = plume::Deko3DCommandList;
  enum { kD3DrawStreams = rec::kEmitOpD3DrawStreams };
  for (const auto &c : rec::g_commands) {
    const uint8_t *p = reinterpret_cast<const uint8_t *>(&c[1]);
    switch (c[0]) {
@CASE@
    case rec::kEmitOpSetVertexBuffers: {
      const VbHead &v = At<VbHead>(p);
      list->setVertexBuffers(v.start, reinterpret_cast<const plume::RenderVertexBufferView *>(p), v.count, nullptr);
      break;
    }
    default: std::printf("FAIL: an unknown command\n");
    }
  }
  rec::g_commands.clear();
}
int main(int argc, char **argv) {
  const char *const mode = argc > 1 ? argv[1] : "";
  if (!std::strcmp(mode, "noroom")) plume::g_room = false;
  if (!std::strcmp(mode, "all")) plume::g_vtxDedupe = false;
  if (!std::strcmp(mode, "zeros")) plume::g_deko3dAblate = 0x100;
  if (!std::strcmp(mode, "none")) plume::g_deko3dAblate = 4;
  std::mt19937 r(11);
  plume::Deko3DBuffer buffers[6];
  for (int i = 0; i < 6; ++i) { buffers[i].block = i == 5 ? nullptr : &buffers[i]; buffers[i].gpu = 0x500000000ull + i * 0x4000000ull; }
  HostVertexLayout layouts[6];
  for (int i = 0; i < 6; ++i) {
    layouts[i].used_mask = i == 0 ? 1 : i == 5 ? 0xFFFF : (r() & r() & 0xFFFF) | 1;
    for (auto &s : layouts[i].streams) s.host_stride = 4 * (1 + r() % 16);
  }
  struct Mesh { MeshBind b[16]; };
  std::vector<Mesh> meshes(40);
  for (auto &m : meshes)
    for (auto &b : m.b) b = {&buffers[r() % 40 ? r() % 5 : 5], u32(r() % 1000 * 64), u32(r() % 9 ? 4000 + r() % 60000 : 1600 + r() % 3)};
  meshes[1] = meshes[0]; meshes[1].b[0].bytes += 64;
  plume::Gpu gpu[2];
  plume::Deko3DCommandList lists[2];
  Bound bound[2];
  uint64_t bytes[2] = {}, brought = 0;
  u32 bad = 0;
  for (int round = 0; round < 60000 && bad < 5; ++round) {
    const HostVertexLayout &layout = layouts[r() % 6];
    const Mesh &mesh = meshes[r() % 3 ? r() % 4 : r() % 40];
    const u32 base = r() % 3 ? 0 : r() % 20;
    const bool indexed = r() % 5;
    const u32 count = r() % 5000, instances = 1 + r() % 3, first = r() % 9000, tag = indexed ? r() % 2 : 0;
    const int32_t vertex = indexed ? int32_t(r() % 100) - 50 : 0;
    std::memcpy(g_mesh_binds, mesh.b, sizeof(g_mesh_binds));
    for (int way = 0; way < 2; ++way) {
      g_bound = bound[way];
      plume::g_gpu = &gpu[way];
      rec::g_bytes = 0;
      auto &list = lists[way];
      if (way == 0) {
        BindMeshStreams(&list, layout, base);
        Play(&list);
        indexed ? list.drawIndexedInstanced(count, instances, first, vertex, tag) : list.drawInstanced(count, instances, first, tag);
        rec::g_bytes += indexed ? 32 : 24;
      } else {
        const u32 n = MeshStreamsNew(layout, base);
        brought += n;
        if (n) {
          rec::detail::DrawStreams(indexed, count, instances, first, vertex, tag, g_new_streams, n);
          Play(&list);
        } else {
          indexed ? list.drawIndexedInstanced(count, instances, first, vertex, tag) : list.drawInstanced(count, instances, first, tag);
          rec::g_bytes += indexed ? 32 : 24;
        }
      }
      bytes[way] += rec::g_bytes;
      bound[way] = g_bound;
    }
    const plume::Drawn &a = gpu[0].draws.back(), &b = gpu[1].draws.back();
    const auto differs = [&](const char *what) { ++bad; std::printf("FAIL: %s (round %d)\n", what, round); };
    if (gpu[0].draws.size() != gpu[1].draws.size() || std::memcmp(a.words, b.words, sizeof(a.words))) differs("the draw");
    for (int s = 0; s < 16; ++s) {
      if (a.bound[s].addr != b.bound[s].addr || a.bound[s].size != b.bound[s].size) differs("a stream at the draw");
      const auto &x = bound[0].streams[s], &y = bound[1].streams[s];
      if (x.set != y.set || x.view.buffer.ref != y.view.buffer.ref || x.view.buffer.offset != y.view.buffer.offset || x.view.size != y.view.size ||
          x.slot.stride != y.slot.stride || x.slot.index != y.slot.index || x.slot.classification != y.slot.classification) differs("what the renderer holds");
    }
    if (gpu[0].binds != gpu[1].binds) differs("the number of binds");
    if (gpu[0].draws.size() > 4000) gpu[0].draws.clear(), gpu[1].draws.clear();
  }
  if (rec::g_emit.draw_streams != uint32_t(brought) || !brought) ++bad, std::printf("FAIL: the count of the streams\n");
  std::printf("%s%s%s: 60000 draws, %llu streams with them, %llu binds, %llu -> %llu KB of commands\n", bad ? "FAIL" : "ok", *mode ? " " : "", mode,
              (unsigned long long)brought, (unsigned long long)gpu[1].binds, (unsigned long long)bytes[0] >> 10, (unsigned long long)bytes[1] >> 10);
  return bad != 0;
}
'''


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe',) if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    header, commands = text('thirdparty', 'plume', 'plume_deko3d.h'), text('thirdparty', 'plume', 'plume_deko3d_commands.cpp')
    record, play = text('src', 'renut_engine', 'gpu', 'banjo_renut_record.h'), text('src', 'renut_engine', 'gpu', 'banjo_renut_record.cpp')
    draw = text('src', 'renut_engine', 'gpu', 'render', 'draw.cpp')
    ranges = body(header, '    struct Deko3DVertexRange {', '    ').rstrip() + ';\n' + body(header, '    inline Deko3DVertexRange Deko3DVertexRangeOf(', '    ')
    ranges = ranges.replace('};;', '};').replace('}\n;', '};\n')
    stage = ''.join(body(commands, s, '    ') for s in (
        '    static inline DkBufExtents vertexRange(', '    void Deko3DCommandList::setVertexBuffers(', '    void Deko3DCommandList::bindVertexRanges(',
        '    [[gnu::noinline, gnu::cold]] void Deko3DCommandList::bindVertexRangesOther('))
    # the old way's other half, by its text too, without the strides that this test has no use for
    other = body(commands, '    [[gnu::noinline, gnu::cold]] void Deko3DCommandList::setVertexBuffersOther(', '    ')
    other = re.sub(r'\n            if \(checked\) \{.*?\n            \}(?=\n            extents)', '', other, flags=re.S)
    other = re.sub(r'\n +if \(checked && .*?\n +bindVtxBufferStateChecked\(.*?;', '', other)
    stage += other
    emit = body(record, 'struct DrawStreamsHead {').rstrip() + ';\n' + body(record, '[[gnu::always_inline]] inline void DrawStreams(')
    emit = emit.replace('};;', '};').replace('}\n;', '};\n')
    render = body(draw, '[[gnu::always_inline]] inline void BindSpanInline(') + body(draw, '[[gnu::noinline]] bool BindMeshStreams(') + 'alignas(64) plume::Deko3DVertexRange g_new_streams[kMaxVertexStreams];\n' + \
        body(draw, '[[gnu::noinline]] u32 MeshStreamsNew(')
    case = body(play, '    case kD3DrawStreams: {', '    ').replace('list->DL::', 'list->')
    source = PRE.replace('@RANGE@', ranges).replace('@STAGE@', stage).replace('@EMIT@', emit).replace('@RENDER@', render) + MAIN.replace('@CASE@', case)
    # In the program the one command stands where the draw's stood: nothing between the streams' choice and it may leave.
    for start, end in (('draw_streams = MeshStreamsNew(declaration->layout', 'EmitFastDraw(cmd, geometry, whole, base_draw, whole_place, fw, ft, draw_streams)'),
                       ('draw_streams = MeshStreamsNew(layout', 'EmitFastDraw(cmd, geometry, whole, base_draw, whole_place, fw, ft, draw_streams)')):
        i = draw.index(start)
        between = draw[i:draw.index(end, i)]
        # (the ways that bind each stream by itself come before in the text's 'else', and leave with none chosen)
        after = between[between.index('return -1;') + 10:] if 'return -1;' in between else between
        while 'return -1;' in after:
            after = after[after.index('return -1;') + 10:]
        assert 'return' not in after and len(between) < 6000, 'a way out between a draw\'s streams and the draw'
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(src, 'w', encoding='utf-8').write(source)
        r = subprocess.run([cxx, '-std=c++20', '-O1', '-Wall', '-Wno-unused', '-o', exe, src] + (['-static'] if os.name == 'nt' else []), capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[:5000])
            return 1
        bad = 0
        for mode in ('', 'noroom', 'all', 'zeros', 'none'):
            p = subprocess.run([exe, mode], capture_output=True, text=True, timeout=100)
            print(p.stdout.strip() or 'FAIL: exit %d' % p.returncode)
            bad += p.returncode != 0 or 'FAIL' in p.stdout
        print('FAIL' if bad else 'ALL OK')
        return bad != 0


if __name__ == '__main__':
    sys.exit(main())
