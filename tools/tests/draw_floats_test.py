#!/usr/bin/env python3
"""Port 1880 (renut_floats_any_draw): a draw's float constants by the short way, whatever chain, recording or image the draw is of.

The program's own PushDrawFloats, PushGroupsRecorded, PushLiteralRuns, PushDrawFloatsLeft, PushFloatConstantsGroups, ResetConstantModel and
FloatConstants (render/draw.cpp, draw.h) go through one row of random draws three times: with the key, without it, and by the general push alone.
The draws are of two delta chains in turn, of recordings (whose groups lie where their ops wrote them, the rest is a running device's), of whole
images without a chain, with and without a pixel shader, with and without literals; new command lists begin between them.

1. Every push (its buffer, its groups, their bytes, the literals; in the order of their buffer, one a stage), the models left behind and the chains' written groups are the
   same in all three, draw by draw.
2. What the shaders of a draw read of the pushed buffers is what the draw's constants (or its shader's literals) are.
3. With the key only what the short way cannot know (no cache entry, a summary or literal runs not made) goes the general way.
4. Forms broken on purpose are noticed.

Run: python tools/tests/draw_floats_test.py
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RENDER = ROOT / 'app/src/renut_engine/gpu/render'

CPP = r'''
#include <algorithm>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <iterator>
#include <memory>
#include <random>
#include <utility>
#include <vector>
using u8 = uint8_t; using u32 = uint32_t; using i32 = int32_t;
namespace d3d {
struct Constants { u8 VertexShaderF[4096], PixelShaderF[4096]; };
struct Device { u8 head[256]; Constants m_Constants; };
}
namespace plume { struct RenderCommandList {}; }
namespace renut::gpu::census { enum { kPushConstants }; struct Scope { explicit Scope(int) {} }; }
constexpr u32 kConstantGroupBytes = 64, kFloatConstantsUboBytes = 4096;
struct Push { uint64_t ubo, groups; u32 offset; std::vector<u8> bytes; bool operator==(const Push &) const = default; };
std::vector<Push> g_log;
u8 g_gpu[2][4096];  // the pushed buffers as the GPU has them
constexpr uint64_t kUbo = 0x10000;
constexpr uint64_t kPushedFloatStride = 0x1000;
struct { uint64_t address = kUbo; } g_pushed_buffers;
namespace banjo::renut_gpu {
int g_ab_off_plain = 0;
uint64_t g_bytes = 0;
void CountPushedConstants(uint64_t bytes, int) { g_bytes += bytes; }
bool PushConstantsVerifyOn() { return false; }
bool ConstNanFlushOn() { return true; }
namespace record {
plume::RenderCommandList g_list, *g_proxy = &g_list;
namespace detail {
template <typename Copy> void PushGroups(uint64_t ubo, uint64_t groups, u32 count, bool nan, Copy &&copy) {
  Push p{ubo | u32(nan), groups, 0, std::vector<u8>(count * 64)};
  if (count != u32(std::popcount(groups))) std::printf("a wrong count\n"), std::exit(3);
  u8 *to = p.bytes.data();
  for (uint64_t rest = groups; rest; to += 64) {
    const u32 g = u32(std::countl_zero(rest));
    rest &= ~(uint64_t(1) << 63 >> g);
    copy(g, to);
    std::memcpy(g_gpu[(ubo - kUbo) / kPushedFloatStride] + g * 64, to, 64);
  }
  g_log.push_back(std::move(p));
}
void PushUniform(uint64_t ubo, u32, u32 offset, const void *from, u32 bytes) {
  Push p{ubo, 0, offset, std::vector<u8>(bytes)};
  std::memcpy(p.bytes.data(), from, bytes);
  std::memcpy(g_gpu[(ubo - kUbo) / kPushedFloatStride] + offset, from, bytes);
  g_log.push_back(std::move(p));
}
u8 *PushUniformRawBegin(uint64_t, u32, u32, u32, bool) { std::exit(4); }
void PushUniformRawEnd() {}
}
void PushUniform(plume::RenderCommandList *, uint64_t ubo, u32 size, u32 offset, const void *from, u32 bytes) { detail::PushUniform(ubo, size, offset, from, bytes); }
}
}
bool StageSwapOn() { return true; }
bool ConstGroupsOn() { return true; }
bool LiteralGroupsKeptOn() { return true; }
bool ConstEmptyExitOn() { return true; }
bool DiagPushOn() { return false; }
bool g_diag_draw_no_ps = false, g_group_pointers_verify = false;
uint64_t g_group_pointer_reads = 0, g_group_pointer_differ = 0;
uint64_t g_const_group_pushes = 0, g_const_group_literal_pushes = 0, g_const_group_draws = 0, g_const_empty_exits = 0;
struct { u32 float_stages = 0, float_empty = 0, float_groups = 0; } g_shared_marks;
struct { u32 float_literals = 0; } g_seldom;
struct UploadAllocation { u32 x = 0; };
struct ShaderCacheEntry { u32 floatConstants[8] = {}; u32 literalCount = 0; const void *runs = nullptr; };
//HEADER
//LITERALS
const LiteralRuns *LiteralRunsOf(const ShaderCacheEntry *e) { return static_cast<const LiteralRuns *>(e->runs); }
struct ShaderRecord {
  struct DrawSummary { const u32 *used = nullptr; uint64_t groups = 0; const void *literal_runs = nullptr; bool known = false, has_literals = false; u32 used_words[8] = {}; };
  const ShaderCacheEntry *entry = nullptr;
  DrawSummary draw_summary;
};
using GroupSummary = ShaderRecord::DrawSummary;
constexpr uint64_t UsedGroups(const u32 used[8]);
GroupSummary g_made;
const GroupSummary &DrawSummaryOf(const ShaderRecord &r) {
  if (r.draw_summary.known) return r.draw_summary;
  g_made = r.draw_summary, g_made.known = true;
  g_made.has_literals = r.entry && r.entry->literalCount;
  g_made.literal_runs = g_made.has_literals ? r.entry->runs : nullptr;
  return g_made;
}
const GroupSummary &SummaryOf(const u32 used[8]) { static GroupSummary g; g.used = used, g.groups = UsedGroups(used); return g; }
//UPLOAD
struct { ConstantUpload pushed_vs, pushed_ps; } g_bound;
void PushGroupsSwapped(plume::RenderCommandList *, const FloatConstants &, ConstantUpload &, uint64_t, u32, u32, bool, bool) {}
void DiagPushFloatNote(uint64_t, uint64_t, const GroupSummary &) {}
void VerifyConstantGroups(const FloatConstants &, const u32 *, ConstantUpload &, const LiteralRuns *, uint64_t) {}
void PushFloatConstantsRegisters(plume::RenderCommandList *, const FloatConstants &, const u32 *, ConstantUpload &, const ShaderCacheEntry *, uint64_t, const GroupSummary &) { std::exit(5); }
//PIECES
struct Shader { ShaderCacheEntry entry; ShaderRecord record; std::vector<u32> block; u32 values[256][4] = {}; bool literal[256] = {}; };
struct Chain { d3d::Device device; uint64_t vs_dirty = ~0ull, ps_dirty = ~0ull; uint64_t id; };
struct Recording { d3d::Device image; std::vector<std::unique_ptr<u8[]>> arena; const u8 *groups[128] = {}; ReplayConstants r; uint64_t vs_dirty, ps_dirty; bool live = false; };
struct Left { std::vector<Push> log; uint64_t words[24]; };
u32 g_left = 0, g_stages = 0, g_unknown = 0;
enum Way { kKey, kNoKey, kGeneral };
std::vector<Left> Run(u32 seed, Way way) {
  std::mt19937_64 rng(seed);
  const auto r = [&](u32 n) { return u32(rng() % n); };
  auto shaders = std::make_unique<Shader[]>(10);
  for (u32 i = 0; i < 10; ++i) {
    Shader &s = shaders[i];
    const u32 kind = r(8);
    for (u32 g = 0; kind && g < 64; ++g)
      if (kind == 1 || r(kind == 2 ? 3 : 12) == 0) s.entry.floatConstants[g / 8] |= (1 + r(15)) << (g % 8 * 4);
    std::vector<std::pair<u32, u32>> runs;
    if (r(2)) for (u32 at = r(40); at < 250 && runs.size() < 5; at += 2 + r(60)) { const u32 n = 1 + r(3); runs.push_back({at, n}); at += n; }
    if (!runs.empty()) {
      s.entry.literalCount = 1;
      const u32 head = u32(sizeof(LiteralRuns) + runs.size() * sizeof(LiteralRuns::Run));
      s.block.resize(head / 4 + 64);
      auto *const lr = new (s.block.data()) LiteralRuns{};
      lr->run_count = u32(runs.size()), lr->value_offset = head;
      u32 word = 0;
      for (size_t k = 0; k < runs.size(); ++k) {
        reinterpret_cast<LiteralRuns::Run *>(lr + 1)[k] = {runs[k].first, runs[k].second, word};
        for (u32 q = runs[k].first; q < runs[k].first + runs[k].second; ++q) {
          lr->mask[q / 32] |= 1u << (q % 32), s.literal[q] = true;
          for (u32 c = 0; c < 4; ++c) s.values[q][c] = s.block[head / 4 + word++] = u32(rng());
        }
      }
      lr->groups = UsedGroups(lr->mask);
      s.entry.runs = lr;
    }
    s.record.entry = r(12) ? &s.entry : nullptr;
    GroupSummary &d = s.record.draw_summary;
    if (r(12)) d.known = true;
    d.used = s.record.entry ? (r(12) ? s.entry.floatConstants : nullptr) : nullptr;
    d.groups = UsedGroups(s.entry.floatConstants);
    d.has_literals = s.record.entry && s.entry.literalCount;
    d.literal_runs = d.has_literals && r(8) ? s.entry.runs : nullptr;
  }
  auto chains = std::make_unique<Chain[]>(2);
  for (u32 k = 0; k < 2; ++k) { chains[k].id = 1000 + k; for (u32 i = 0; i < sizeof(d3d::Device); ++i) reinterpret_cast<u8 *>(&chains[k].device)[i] = u8(rng()); }
  auto image = std::make_unique<d3d::Device>();
  auto rec = std::make_unique<Recording>();
  uint64_t ids = 1;
  std::memset(static_cast<void *>(&g_bound), 0x5A, sizeof(g_bound));
  std::memset(g_gpu, 0, sizeof(g_gpu));
  for (ConstantUpload *u : {&g_bound.pushed_vs, &g_bound.pushed_ps}) ::new (static_cast<void *>(static_cast<ConstantUploadHead *>(u))) ConstantUploadHead{};
  g_shared_marks = {}, g_seldom = {}, g_left = g_stages = g_unknown = 0;
  g_const_group_pushes = g_const_group_literal_pushes = g_const_group_draws = g_const_empty_exits = banjo::renut_gpu::g_bytes = 0;
  std::vector<Left> out;
  Shader *vs = &shaders[0], *ps = &shaders[1];
  u32 kind = 0;
  for (u32 n = 0; n < 500; ++n) {
    if (!r(40)) for (ConstantUpload *u : {&g_bound.pushed_vs, &g_bound.pushed_ps}) ::new (static_cast<void *>(static_cast<ConstantUploadHead *>(u))) ConstantUploadHead{};  // a new list
    if (!r(3)) vs = &shaders[r(5)];
    if (!r(3)) ps = r(6) ? &shaders[5 + r(5)] : nullptr;
    if (!r(4)) kind = r(6);
    const u8 *state;
    ReplayConstants own, *replay = nullptr;
    if (kind < 3) {  // a chain's draw
      Chain &c = chains[kind == 2];
      for (u32 k = r(4); k; --k) {
        const u32 g = r(128);
        for (u32 b = 0; b < 64; b += 1 + r(16)) reinterpret_cast<u8 *>(&c.device.m_Constants)[g * 64 + b] = u8(rng());
        (g < 64 ? c.vs_dirty : c.ps_dirty) |= uint64_t(1) << (63 - g % 64);
      }
      state = reinterpret_cast<const u8 *>(&c.device);
      own = {nullptr, ~0ull, ~0ull, &c.vs_dirty, &c.ps_dirty, c.id};
      if (!r(60)) c.id = ++ids + 5000, own.replay = c.id, c.vs_dirty = c.ps_dirty = ~0ull;
      if (!r(50)) own.replay = 0;       // no number: compared whole, its words left
      if (!r(50)) own.vs_dirty = nullptr;
      replay = &own;
    } else if (kind == 3) {  // a whole image, no chain
      for (u32 k = 0; k < 40; ++k) reinterpret_cast<u8 *>(image.get())[r(sizeof(d3d::Device))] = u8(rng());
      state = reinterpret_cast<const u8 *>(image.get());
    } else {  // a recording's: its sets, the running device behind them
      if (!rec->live || !r(12)) {
        rec->live = true, rec->arena.clear();
        std::fill(std::begin(rec->groups), std::end(rec->groups), nullptr);
        std::memcpy(&rec->image, &chains[1].device, sizeof(d3d::Device));
        rec->vs_dirty = rec->ps_dirty = ~0ull;
        rec->r = {r(4) ? reinterpret_cast<const u8 *>(&chains[0].device) : nullptr, 0, 0, &rec->vs_dirty, &rec->ps_dirty, ++ids + 9000, r(5) ? rec->groups : nullptr};
        for (u32 k = 0; k < 2; ++k) (k ? chains[0].ps_dirty : chains[0].vs_dirty) |= 0;
      }
      for (u32 k = r(5); k; --k) {
        const u32 g = r(128);
        u8 *const at = reinterpret_cast<u8 *>(&rec->image.m_Constants) + g * 64;
        const bool pointed = rec->r.groups && r(6);
        auto bytes = std::make_unique<u8[]>(64);
        for (u32 b = 0; b < 64; ++b) bytes[b] = u8(rng());
        if (!pointed) std::memcpy(at, bytes.get(), 64);
        rec->groups[g] = pointed ? bytes.get() : nullptr;
        rec->arena.push_back(std::move(bytes));
        (g < 64 ? rec->r.vs_set : rec->r.ps_set) |= uint64_t(1) << (63 - g % 64);
        (g < 64 ? rec->vs_dirty : rec->ps_dirty) |= uint64_t(1) << (63 - g % 64);
      }
      state = reinterpret_cast<const u8 *>(&rec->image);
      replay = &rec->r;
    }
    // (The running device does not change within a recording: a chain that draws ends it.)
    if (kind < 2) rec->live = false;
    u32 stages = ps ? 3u : 1u;
    if (way != kGeneral && (replay || way == kKey))
      stages &= PushDrawFloats(state, replay, vs->record, ps ? &ps->record : nullptr, kFloatsNanFlush | (way == kKey ? kFloatsAny : 0u)) | (ps ? 0u : 2u);
    g_stages += ps ? 2 : 1, g_left += u32(std::popcount(stages));
    for (const Shader *s : {vs, ps})
      if (s && (stages >> (s == ps) & 1) && s->record.entry && s->record.draw_summary.known && s->record.draw_summary.used == s->entry.floatConstants &&
          (!s->record.draw_summary.has_literals || s->record.draw_summary.literal_runs))
        ++g_unknown;
    if (stages)
      PushDrawFloatsLeft(banjo::renut_gpu::record::g_proxy, state, replay, vs->record, ps ? &ps->record : nullptr, stages, true);
    for (u32 stage = 0; stage < (ps ? 2u : 1u); ++stage) {  // what the shaders read
      const Shader &s = stage ? *ps : *vs;
      const FloatConstants c = DrawFloatConstants(state, replay, stage != 0);
      for (u32 q = 0; q < 256; ++q)
        if (s.record.entry && (s.entry.floatConstants[q / 32] >> (q % 32) & 1) &&
            std::memcmp(g_gpu[stage] + q * 16, s.literal[q] ? reinterpret_cast<const u8 *>(s.values[q]) : c.Register(q), 16)) {
          std::printf("run %u, draw %u, way %d: register %u of stage %u is not the draw's (kind %u)\n", seed, n, way, q, stage, kind);
          std::exit(1);
        }
    }
    Left l;
    l.log.swap(g_log);
    std::stable_sort(l.log.begin(), l.log.end(), [](const Push &a, const Push &b) { return (a.ubo & ~1ull) < (b.ubo & ~1ull); });  // a buffer a stage
    std::memset(l.words, 0, sizeof(l.words));
    u32 w = 0;
    for (const ConstantUpload *u : {&g_bound.pushed_vs, &g_bound.pushed_ps})
      l.words[w++] = u->pending, l.words[w++] = u->literal_groups, l.words[w++] = u->replay, l.words[w++] = u->literals ? u32(u->literals->literalCount) + 1 : 0,
      l.words[w++] = u->model;
    for (const Chain *c : {&chains[0], &chains[1]}) l.words[w++] = c->vs_dirty, l.words[w++] = c->ps_dirty;
    l.words[w++] = rec->live ? rec->vs_dirty : 0, l.words[w++] = rec->live ? rec->ps_dirty : 0;
    // (Not the log's counts of stages and of empty ones: a stage with runs not made yet is counted by both ways, one behind another's literals as empty
    // by the general way alone.)
    l.words[w++] = g_shared_marks.float_groups + g_const_group_pushes, l.words[w++] = g_seldom.float_literals + g_const_group_literal_pushes;
    l.words[w++] = banjo::renut_gpu::g_bytes;
    out.push_back(std::move(l));
  }
  return out;
}
int main() {
  u32 left[3] = {}, stages = 0, unknown = 0;
  size_t pushes = 0;
  for (u32 seed = 1; seed <= 300; ++seed) {
    std::vector<Left> l[3];
    for (Way way : {kGeneral, kNoKey, kKey}) {
      l[way] = Run(seed, way), left[way] += g_left;
      if (way == kKey) stages += g_stages, unknown += g_unknown;
    }
    for (Way way : {kNoKey, kKey})
      for (size_t i = 0; i < l[way].size(); ++i) {
        const bool log = l[way][i].log == l[kGeneral][i].log;
        if (!log || std::memcmp(l[way][i].words, l[kGeneral][i].words, sizeof(l[way][i].words))) {
          std::printf("run %u, draw %zu, way %d: the %s differ\n", seed, i, way, log ? "words left behind" : "pushes");
          return 1;
        }
        pushes += way == kKey ? l[way][i].log.size() : 0;
      }
  }
  std::printf("%u stages, %zu pushes the same; the general way %u times with the key (none of them needlessly: %u), %u without", stages, pushes,
              left[kKey], unknown, left[kNoKey]);
  return unknown == 0 && left[kKey] < left[kNoKey] && pushes > 10000 ? 0 : 2;
}
'''


def cut(text, start, end, more=''):
    i = text.index(start)
    return text[i:text.index(end, i)] + more


def main():
    draw = (RENDER / 'draw.cpp').read_text(encoding='utf-8', errors='replace').replace('\r\n', '\n')
    head = (RENDER / 'draw.h').read_text(encoding='utf-8', errors='replace').replace('\r\n', '\n')
    clang = shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
    body = lambda start, text=draw: cut(text, start, '\n}\n', '\n}\n')
    struct = lambda start, text=draw: cut(text, start, '\n};\n', '\n};\n')
    header = struct('struct ReplayConstants {', head) + struct('struct FloatConstants {')
    literals = struct('struct LiteralRuns {')
    upload = struct('struct ConstantUploadHead {') + struct('struct alignas(64) ConstantUpload : ConstantUploadHead {')
    pieces = '\n'.join([
        body('FloatConstants DrawFloatConstants('), body('constexpr uint64_t UsedGroups('),
        'uint64_t RegisterGroupsCall(const u32 *m) { return UsedGroups(m); }\n', body('[[gnu::always_inline]] inline void CopyGroupRawOnly('),
        body('[[gnu::cold, gnu::noinline]] void ResetConstantModel('), body('[[gnu::noinline]] void PushFloatConstantsGroups('),
        body('[[gnu::always_inline]] inline void PushFloatConstants('), body('[[gnu::noinline]] u32 PushLiteralRuns('),
        'void PushGroupRuns(uint64_t, uint64_t, uint64_t, const u8 *, const u8 *, bool) { std::exit(6); }\n',
        cut(draw, 'enum FloatsHow : u32 {', '\n', '\n'), cut(draw, 'constexpr ReplayConstants kFloatsNoReplay;', '\n', '\n'),
        body('[[gnu::noinline]] void PushGroupsRecorded('), body('[[gnu::noinline]] u32 PushDrawFloats('), body('[[gnu::noinline]] void PushDrawFloatsLeft(')])
    broken = {
        'real': None,
        'another chain taken for the last one': ('last.replay == chain && last.model == 1 && chain;', 'last.model == 1 && chain;'),
        'a new list\'s model not started over': ('        if (last.model != 1)\n          ResetConstantModel(last, 1);\n', ''),
        'the chain not kept behind a push': ('        last.pending = pending;\n        last.replay = chain;\n        *dirty = 0;', '        last.pending = pending;\n        *dirty = 0;'),
        'the chain not kept behind an empty one': ('          last.pending = pending;\n          last.replay = chain;\n          *dirty = 0;', '          last.pending = pending;\n          *dirty = 0;'),
        'a recording read from its image': ('at[g] ? at[g] : own', 'own'),
        'the running device passed over': ('const bool mine = !running || int64_t(set << g) < 0;', 'const bool mine = true;'),
        'the pixel shader\'s groups not its own': ('replay.groups + stage * 64', 'replay.groups'),
        'a chain without a number has its words cleared': ('if (!dirty || !chain) {', 'if (!dirty) {'),
    }
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        for i, (name, change) in enumerate(broken.items()):
            p = pieces
            if change:
                if p.count(change[0]) != 1:
                    print('FAIL: the text to break is gone:', name); bad += 1
                    continue
                p = p.replace(*change)
            c, exe = pathlib.Path(d) / ('t%d.cpp' % i), pathlib.Path(d) / ('t%d.exe' % i)
            c.write_text(CPP.replace('//HEADER', header).replace('//LITERALS', literals).replace('//UPLOAD', upload).replace('//PIECES', p), encoding='utf-8')
            r = subprocess.run([clang, '-std=c++20', '-O1', '-static', '-w', str(c), '-o', str(exe)], capture_output=True, text=True)
            if r.returncode:
                print(name, 'does not compile:\n', r.stderr[:4000]); return 1
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            print(name + ':', r.stdout.strip() or 'code %d' % r.returncode)
            if (r.returncode == 0) != (name == 'real'):
                print('FAIL' if name == 'real' else 'FAIL: not noticed'); bad += 1
    print('ok' if not bad else '%d faults' % bad)
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
