#!/usr/bin/env python3
"""Ports 1640 and 1642 (renut_shader_record_look): a shader's record, and a vertex declaration's, answers for its own address.

The program's own text is compiled for this PC and run on random work: guest/shader_look_rule.h whole; ShaderRecordAt, AskShaderRecord and
FindShaderLocked (guest/resources.h); FindShaderElsewhereLocked, SyncShaderLook, ReadyShaderRecord, KeepLastBinding, NoteLastBindingFast and the
LastBindingOf family (d3d/hooks/shader.cpp); AskLastBinding (guest/command_buffers.h). Shaders are made, bound, destroyed and made anew at the same
address, of either kind, between other records and with their old bytes left behind; some are the game's own, in place; the key's A/B half turns at
random. Checked: every shader found is the registry's, every last bind the map's (also the one an address keeps from an older shader); no address
outside the block, between two granules or so late that a record would end past the block is read; a copy of a record's bytes, a destroyed or an
unfinished record is no shader; with the check key on no difference is reported.

    python tools/tests/shader_look_test.py        (needs a host C++ compiler; skipped without)
"""
import os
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


def line(t, start):
    assert t.count(start) == 1, (t.count(start), start)
    i = t.index(start)
    return t[i:t.index('\n', i) + 1]


HEAD = r'''
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <mutex>
#include <random>
#include <unordered_map>
#include <vector>
#include "look.h"
using u8 = uint8_t; using u32 = uint32_t; using u64 = uint64_t;
bool g_key = true, g_check_key = false;
#define REXCVAR_GET(name) KeyOf(#name)
bool KeyOf(const char *n) { return std::strstr(n, "_check") ? g_check_key : g_key; }
int g_warned = 0;
#define RGPU_WARN(...) (++g_warned)
#define RGPU_INFO(...) ((void)0)
namespace banjo::renut_gpu { int g_ab_off_plain = 0; }
const void *g_asked = nullptr;
#define __builtin_prefetch(p) (g_asked = (p))
namespace renut::gpu {
enum class RecordKind : u32 { VertexShader, PixelShader, VertexDeclaration, Other };
struct ShaderRecord { char head[24]; RecordKind kind; u32 self_va; u64 a, b; u64 look_mark = 0; u32 last_binding = 0; u32 c; char rest[448]; };
struct VertexDeclarationRecord { char head[24]; char guest[100]; RecordKind kind; u32 self_va; u64 hash, look_mark = 0; char rest[376]; };
static_assert(sizeof(ShaderRecord) <= 528 && sizeof(VertexDeclarationRecord) <= 528);
namespace state_census { enum Count { kShaderRecord, kShaderElsewhere, kBindRecord, kBindTable }; int g_n[4]; void Add(Count c) { ++g_n[c]; } }
constexpr u32 kBase = 0xA1230000u, kBytes = 1u << 18;
u8 *g_block;   // the records' block: its host pages end where it ends
std::map<u32, RecordKind> g_registry; std::map<u32, ShaderRecord *> g_in_place;
namespace records { bool IsKind(u32 va, RecordKind kind) { auto it = g_registry.find(va); return it != g_registry.end() && it->second == kind; }
bool HeapBlock(u32 *base, u32 *bytes, void **host) { *base = kBase; *bytes = kBytes; *host = g_block; return true; } }
template <class T> T *FindRecord(u32 va, RecordKind kind) { auto it = g_registry.find(va); return it != g_registry.end() && it->second == kind ? reinterpret_cast<T *>(g_block + (va - kBase)) : nullptr; }
template <class T> T *GuestPtr(u32 va) { return reinterpret_cast<T *>(g_block + (va - kBase)); }
ShaderRecord *Truth(u32 va, RecordKind kind) {
  if (auto *r = FindRecord<ShaderRecord>(va, kind)) return r;
  auto it = g_in_place.find(va); return it != g_in_place.end() && it->second->kind == kind ? it->second : nullptr;
}
bool g_late = false;  // the memo still says none for a shader just made
ShaderRecord *FindShaderInTables(u32 va, RecordKind kind) { return g_late ? nullptr : Truth(va, kind); }
bool g_binds = true, g_free = true;
bool RecordedBindsOnLatched() { return g_binds; } bool BindingsLockFree() { return g_free; }
int8_t BindingSwitchesNow() { return int8_t((g_binds ? 1 : 0) | (g_free ? 2 : 0)); }
void NoteDrawBindingsChanged() {}
std::atomic<uint32_t> g_last_binding_gen{0};
std::mutex g_bindings_mutex; std::unordered_map<u32, u32> g_last_binding; std::atomic<bool> g_last_binding_fast_full{false};
u64 LoadProbe(const std::atomic<u64> &s) { return s.load(std::memory_order_relaxed); }
'''

MAIN = r'''
}
using namespace renut::gpu;
int g_bad = 0;
void Want(bool holds, const char *what) { if (!holds && g_bad++ < 12) printf("WRONG %s\n", what); }
std::mt19937 rng(1640);
u32 Below(u32 n) { return u32(rng() % n); }
constexpr u32 kPlace = 576, kPlaces = kBytes / kPlace;  // (a record's 512 bytes and the allocator's)
u32 Address(u32 i) { return kBase + (kPlaces - 1 - i % kPlaces) * kPlace + 48; }
void Bind(u32 va, u32 id) { std::lock_guard lock(g_bindings_mutex); g_last_binding[va] = id; KeepLastBinding(va, id); NoteLastBindingFast(va, id); }
void Destroy(u32 va) {
  if (auto it = g_registry.find(va); it != g_registry.end()) {
    if (it->second == RecordKind::VertexDeclaration) GuestPtr<VertexDeclarationRecord>(va)->look_mark = 0;
    else if (it->second != RecordKind::Other) GuestPtr<ShaderRecord>(va)->look_mark = 0;  // (as the two Destroy*Record functions)
    g_registry.erase(it);  // (its bytes stay)
  }
}
void Make(u32 va, RecordKind kind) {
  Destroy(va);
  if (kind == RecordKind::VertexDeclaration) {
    auto *d = GuestPtr<VertexDeclarationRecord>(va);
    std::memset(d, 0, sizeof(*d));
    d->kind = kind, d->self_va = va, g_registry[va] = kind;
    d->look_mark = ShaderLookMark(d->self_va, u32(kind));  // (as D3DDevice_CreateVertexDeclaration_hook)
    StartRecordLook();
    return;
  }
  auto *r = reinterpret_cast<ShaderRecord *>(g_block + (va - kBase));
  std::memset(r, 0, sizeof(*r));
  r->kind = kind, r->self_va = va, r->look_mark = 0, r->last_binding = 0;
  g_registry[va] = kind;
  if (kind == RecordKind::Other) return;
  Want(ShaderRecordAt(va, kind) == nullptr, "a shader found before it is ready");
  ReadyShaderRecord(r);
}
RecordKind Kind(u32 i) { return RecordKind(i % 2); }
void Look(u32 va, RecordKind kind) {
  ShaderRecord *truth = Truth(va, kind);
  Want(FindShaderLocked(va, kind) == truth, "FindShaderLocked's answer is not the registry's");
  const auto in = g_registry.find(va);
  VertexDeclarationRecord *const decl = in != g_registry.end() && in->second == RecordKind::VertexDeclaration ? GuestPtr<VertexDeclarationRecord>(va) : nullptr;
  Want(FindRecord<VertexDeclarationRecord>(va, RecordKind::VertexDeclaration) == decl, "a declaration's answer is not the registry's");
  if (g_shader_look.granules) Want(LookAtRecord<VertexDeclarationRecord>(va, RecordKind::VertexDeclaration) == decl, "a live declaration not found by its mark");
  ShaderRecord *own = ShaderRecordAt(va, kind);
  Want(own == nullptr || own == FindRecord<ShaderRecord>(va, kind), "ShaderRecordAt's answer is not the registry's");
  if (g_shader_look.granules) Want(own == FindRecord<ShaderRecord>(va, kind), "a live record not found by its mark");
  const auto it = g_last_binding.find(va);
  const u32 bind = it != g_last_binding.end() ? it->second : 0;
  const bool relaxed = Below(4) != 0, only = Below(2); const int8_t known = Below(4) ? BindingSwitchesNow() : int8_t(-1);
  Want(LastBindingOfProbes(va, relaxed, known, only) == bind && LastBindingOf(va) == bind, "the last bind is not the map's");
}
int main(int, char **argv) {
  // the block at the end of what may be read: a read past it ends the test
  g_block = static_cast<u8 *>(MakeBlock(kBytes));
  for (u32 i = 0; i < kBytes; ++i) g_block[i] = u8(rng());
  g_check_key = std::atoi(argv[1]) != 0;
  Want(!ShaderLookInside(kBase, 0, 0) && ShaderRecordAt(kBase + 48, RecordKind::VertexShader) == nullptr, "a look before the first shader");
  static ShaderRecord own_ones[24];
  for (u32 i = 0; i < 24; ++i) {  // the game's own, in place: in memory outside the block, and an address inside it
    own_ones[i].kind = Kind(i); g_in_place[i & 1 ? 0x82000000u + i * 0x400u : Address(400 + i) + 16] = &own_ones[i];
  }
  u64 looks = 0;
  for (u32 i = 0; i < 3000000; ++i) {
    const u32 va = Below(8) ? Address(Below(i % 1000 < 500 ? 20 : 440)) : Below(2) ? std::next(g_in_place.begin(), Below(24))->first : kBase - 4096 + Below(kBytes + 8192) / 16 * 16 + (Below(9) ? 0 : Below(16));
    const u32 what = Below(1000);
    if (what < 20) { if ((va - kBase) % kPlace == 48 && va - kBase < kBytes) Make(va, RecordKind(Below(4))); }
    else if (what < 30) Destroy(va);
    else if (what < 50) Bind(va, 1 + Below(60000));
    else if (what == 50) { banjo::renut_gpu::g_ab_off_plain = Below(2) ? 1140 : 0; SyncShaderLook(); }
    else if (what == 51 && g_registry.size() > 1) {  // a record's bytes copied elsewhere are no shader
      const u32 from = std::next(g_registry.begin(), Below(u32(g_registry.size())))->first, to = Address(420 + Below(20));
      Destroy(to); if (from != to) std::memcpy(g_block + (to - kBase), g_block + (from - kBase), sizeof(ShaderRecord));
    }
    else Look(va, Kind(Below(2))), ++looks;
  }
  for (u32 va = kBase - 64; va != kBase + 64; ++va) Look(va, RecordKind::VertexShader);
  for (u32 va = kBase + kBytes - 1024; va != kBase + kBytes + 64; ++va) Look(va, RecordKind::PixelShader);
  for (u32 va : {0u, 16u, 0xFFFFFFF0u, 0x7FFFFFFFu}) Look(va, RecordKind::PixelShader);
  Want(FindShaderLocked(0, RecordKind::VertexShader) == nullptr, "no address, no shader");
  banjo::renut_gpu::g_ab_off_plain = 0; SyncShaderLook();
  if (g_check_key) {
    Want(g_shader_look.granules == 0 && state_census::g_n[state_census::kShaderRecord] == 0, "the check leaves the tables in charge");
    Want(g_warned == 0, "the check reports a difference");
    const u32 v = Address(3); Make(v, RecordKind::VertexShader); Bind(v, 7);
    g_late = true; FindShaderLocked(v, RecordKind::VertexShader); g_late = false; Want(g_warned == 1, "the check does not see an answer that differs");
    reinterpret_cast<ShaderRecord *>(g_block + (v - kBase))->last_binding = 8; LastBindingOfProbes(v, true, 3, true); Want(g_warned == 2, "the check does not see a bind that differs");
  } else {
    Want(state_census::g_n[state_census::kShaderRecord] > int(looks / 40) && state_census::g_n[state_census::kBindRecord] > int(looks / 40), "the short way is seldom taken");
    Make(Address(5), RecordKind::PixelShader);
    g_asked = nullptr; Want(AskShaderRecord(Address(5)) && g_asked == g_block + (Address(5) - kBase), "the record's line asked for");
    g_asked = nullptr; AskLastBinding(Address(5)); Want(g_asked == g_block + (Address(5) - kBase), "the record's line asked for a bind");
    g_asked = nullptr; AskLastBinding(0x82000400u); Want(g_asked == &g_last_binding_fast[LastBindingSlot(0x82000400u)], "the table's line for an address outside");
    g_key = false; SyncShaderLook(); g_asked = nullptr;
    Want(!g_shader_look.granules && !AskShaderRecord(Address(5)) && !g_asked && !ShaderRecordAt(Address(5), RecordKind::PixelShader), "the key off leaves a look");
    Look(Address(5), RecordKind::PixelShader);
  }
  printf(g_bad ? "FAILED: %d\n" : "OK (%llu looks)\n", g_bad ? (unsigned long long)g_bad : (unsigned long long)looks);
  return g_bad != 0;
}
'''

PAGES = r'''
#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
void *MakeBlock(size_t n) {  // no page before it and none after it
  char *p = static_cast<char *>(VirtualAlloc(nullptr, n + 131072, MEM_RESERVE, PAGE_NOACCESS));
  return VirtualAlloc(p + 65536, n, MEM_COMMIT, PAGE_READWRITE);
}
#else
#include <sys/mman.h>
void *MakeBlock(size_t n) {
  char *p = static_cast<char *>(mmap(nullptr, n + 131072, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0));
  mprotect(p + 65536, n, PROT_READ | PROT_WRITE);
  return p + 65536;
}
#endif
'''


def main():
    res, sh, cb = read('guest/resources.h'), read('d3d/hooks/shader.cpp'), read('guest/command_buffers.h')
    cxx = next((c for c in (os.environ.get('CXX'), shutil.which('clang++'), shutil.which('g++'), 'C:/devkitPro/msys2/clang64/bin/clang++.exe')
                if c and (os.path.exists(c) or shutil.which(c))), None)
    destroy = block(sh, 'void DestroyShaderRecord(ShaderRecord *shader) {')
    assert destroy.index('__atomic_store_n(&shader->look_mark, u64(0)') < destroy.index('DestroyRecord(shader);')
    make = block(sh, 'u32 CreateShaderRecord(const be_u32 *function, bool pixel) {')
    decl = block(sh, 'void DestroyVertexDeclarationRecord(VertexDeclarationRecord *declaration) {')
    assert decl.index('__atomic_store_n(&declaration->look_mark, u64(0)') < decl.index('DestroyRecord(declaration);')
    made = block(sh, 'u32 D3DDevice_CreateVertexDeclaration_hook(')
    assert made.index('guest_48') < made.index('__atomic_store_n(&declaration->look_mark, ShaderLookMark(declaration->self_va') < made.index('StartRecordLook();')
    assert make.index('shader->entry = ') < make.index('ReadyShaderRecord(shader);') < make.index('render_thread::Queue(')
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    parts = [PAGES, HEAD, 'ShaderLookSpan g_shader_look;\n',
             block(res, 'template <typename Record>\n[[gnu::always_inline]] inline Record *LookAtRecord('), block(res, '[[gnu::always_inline]] inline ShaderRecord *ShaderRecordAt('),
             line(res, 'inline constexpr u32 kLookRecordBytes'), 'VertexDeclarationRecord *FindDeclarationInRegistry(u32 va);\n',
             block(res, 'template <>\ninline VertexDeclarationRecord *FindRecord<VertexDeclarationRecord>('), block(res, '[[gnu::always_inline]] inline bool AskShaderRecord('),
             line(cb, 'inline constexpr u32 kLastBindingSlots'), line(cb, 'constexpr u32 LastBindingSlot('), 'std::atomic<u64> g_last_binding_fast[kLastBindingSlots];\n',
             block(cb, '[[gnu::always_inline]] inline void AskLastBinding('),
             line(sh, 'bool g_look_check = false;'), block(sh, '[[gnu::cold, gnu::noinline]] void CheckShaderLook('),
             block(sh, '[[gnu::cold, gnu::noinline]] ShaderRecord *CheckRecordAt('), block(sh, '[[gnu::cold, gnu::noinline]] void CheckLastBinding('),
             block(sh, 'void SyncShaderLook() {'), block(sh, 'void StartRecordLook() {'),
             block(sh, '[[gnu::noinline]] VertexDeclarationRecord *FindDeclarationInRegistry('), 'ShaderRecord *FindShaderElsewhereLocked(u32 shader_va, RecordKind kind);\n',
             block(res, '[[gnu::always_inline]] inline ShaderRecord *FindShaderLocked('), block(sh, 'ShaderRecord *FindShaderElsewhereLocked('),
             block(sh, 'void KeepLastBinding('), block(sh, 'void NoteLastBindingFast('), block(sh, 'void ReadyShaderRecord('),
             'static u32 LastBindingOfImpl(u32 shader_va, int8_t known);\nstatic u32 LastBindingInTable(u32 shader_va, bool relaxed, int8_t known, bool id_only);\n',
             'u32 LastBindingOf(u32 shader_va) { return LastBindingOfImpl(shader_va, -1); }\n',
             block(sh, 'u32 LastBindingOfProbes('), block(sh, '[[gnu::noinline]] static u32 LastBindingInTable('), block(sh, '\nstatic u32 LastBindingOfImpl('), MAIN]
    env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ.get('PATH', ''))
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        open(d + '/look.h', 'w', encoding='utf-8').write(read('guest/shader_look_rule.h'))
        open(d + '/test.cpp', 'w', encoding='utf-8').write('\n'.join(parts))
        r = subprocess.run([cxx, '-std=c++20', '-O1', '-w', '-static', '-o', d + '/test.exe', d + '/test.cpp'], capture_output=True, text=True, env=env)
        if r.returncode:
            print('does not compile:\n' + r.stderr[:3000])
            return 1
        for check in ('0', '1'):
            p = subprocess.run([d + '/test.exe', check], capture_output=True, text=True, timeout=120, env=env)
            print('%s: %s' % ('the check on' if check == '1' else 'the look', p.stdout.strip() or 'ended with %d' % p.returncode))
            bad += p.returncode != 0
    print('ALL OK' if not bad else 'BAD')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
