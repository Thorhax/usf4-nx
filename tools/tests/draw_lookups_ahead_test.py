#!/usr/bin/env python3
"""Port 1591: what the drawing thread asks for ahead of a draw. The real code (CapturePool::TakeOne and AskCapture, AskDeferredDraw, records::Fast and
Ask, the bind table's store and first probe) is compiled for this PC with every prefetch written down: each line asked for is the one the look-up reads
afterwards, the captures come out in the same order, emptied, and outside the pool's lock, and with the switches off nothing is asked for.

    python tools/tests/draw_lookups_ahead_test.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
GPU = os.path.join(BASE, 'app', 'src', 'renut_engine', 'gpu')
bad = 0


def check(what, ok):
    global bad
    print('%s %s' % ('ok   ' if ok else 'FAIL ', what))
    bad += not ok


def read(*p):
    return open(os.path.join(GPU, *p), encoding='utf-8').read()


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


q, rec, sh, cb, hooks, nat = read('backend', 'queued.cpp'), read('guest', 'guest_records.cpp'), read('d3d', 'hooks', 'shader.cpp'), \
    read('guest', 'command_buffers.h'), read('d3d', 'hooks', 'draw.cpp'), read('d3d', 'd3d_native.h')
# the bind table: how a bind is stored, and the reader's loop
store = sh[sh.index('  const uint64_t entry = (uint64_t(shader_va) << 32) | id;'):]
store = store[:store.index('\n}\n')]

CODE = r'''
#include <algorithm>
#include <atomic>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <mutex>
#include <vector>
using u8 = uint8_t; using u32 = uint32_t; using u64 = uint64_t;
static std::vector<std::pair<const char *, bool>> g_asked;
static void Asked(const void *p, int w = 0, int = 0) { g_asked.push_back({static_cast<const char *>(p), w != 0}); }
#define __builtin_prefetch(...) Asked(__VA_ARGS__)
static bool AskedFor(const void *p) { for (auto &a : g_asked) if (uintptr_t(a.first) / 64 == uintptr_t(p) / 64) return true; return false; }
#include "record_table_rule.h"
namespace renut::gpu::records {
constexpr u32 kPages = kTableHeapSize >> kTablePageShift; constexpr u32 kPageEntries = 1u << (kTablePageShift - kTableGranuleShift);
std::atomic<std::atomic<u8> *> g_pages[kPages] = {}; std::atomic<u32> g_fast_base{kNoTableBase}; std::atomic<u32> g_outside{1};
''' + block(rec, '[[gnu::always_inline]] inline int Fast(u32 guest_va) {') + block(rec, 'void Ask(u32 guest_va) {') + r'''
}  // namespace records
namespace records = renut::gpu::records;
using records::TableGranule, records::TablePage, records::TableEntry;
''' + line(cb, 'inline constexpr u32 kLastBindingSlots') + 'alignas(64) std::atomic<uint64_t> g_last_binding_fast[kLastBindingSlots];\nstd::atomic<bool> g_last_binding_fast_full{false}; std::atomic<uint32_t> g_last_binding_gen{0}; static void NoteDrawBindingsChanged() {}\n' + \
    'static bool AskShaderRecord(u32) { return false; }  // (port 1640 off: its own asks are in shader_look_test.py)\n' + \
    line(cb, 'constexpr u32 LastBindingSlot(') + block(cb, '[[gnu::always_inline]] inline void AskLastBinding(') + '\n' + 'static void StoreBinding(u32 shader_va, u32 id) {\n' + store + '\n}\n' + r'''
static u8 *g_guest; template <class T> T *GuestPtr(u32 va) { return va ? reinterpret_cast<T *>(g_guest + va) : nullptr; }
namespace d3d { constexpr u32 kDeviceOffsetVertexShader = 12688, kDeviceOffsetPixelShader = 12684; }
struct ShaderRecord { char head[104]; const void *entry; char rest[400]; };
namespace native { ''' + line(nat, 'constexpr uint8_t kRound4ListLines') + line(nat, 'constexpr uint8_t kRound4AskDraw') + r''' struct { uint8_t round4 = 0; } g_setter_hot; }
''' + block(q, 'void AskDeferredDraw(u32 device_va) {') + r'''
struct { bool next_ahead = false; } g_host_round;
struct alignas(64) DrawCapture { char line[4][64]; bool fresh = false; };
static bool g_locked = false, g_fresh_locked = false;
struct PoolMutex { void lock() { g_locked = true; } void unlock() { g_locked = false; } };
struct CapturePool {
  PoolMutex mutex_; std::vector<DrawCapture *> free_; int free_held_ = 0, dropped = 0, made = 0;
  void DropHeldLocked(int &held, int n) { held -= n; dropped += n; if (!g_locked) std::printf("BAD: counted outside the lock\n"); }
  static void Fresh(DrawCapture &c) { c.fresh = true; g_fresh_locked |= g_locked; }
  DrawCapture *NewCapture() { ++made; auto *c = new DrawCapture; c->fresh = true; return c; }
''' + block(q, '  [[gnu::always_inline]] static void AskCapture(const DrawCapture *capture) {') + block(q, '  [[gnu::noinline]] DrawCapture *TakeOne() {') + r'''
};
static int bad = 0;
static void Check(const char *what, bool ok) { std::printf("%s %s\n", ok ? "ok   " : "FAIL ", what); bad += !ok; }
int main() {
  {  // the pool
    static DrawCapture c[8]; bool order = true, asked = true, once = true, quiet = true, writes = true;
    for (int on = 0; on < 2; ++on) {
      CapturePool pool; for (auto &x : c) { x.fresh = false; pool.free_.push_back(&x); } pool.free_held_ = 8;
      g_host_round.next_ahead = on;
      for (int i = 7; i >= 0; --i) {
        g_asked.clear(); DrawCapture *got = pool.TakeOne(); order &= got == &c[i] && got->fresh && pool.free_held_ == i;
        if (!on) quiet &= g_asked.empty();
        else if (i) { asked &= AskedFor(c[i - 1].line[0]) && AskedFor(c[i - 1].line[1]) && AskedFor(c[i - 1].line[2]); once &= g_asked.size() == 3; for (auto &a : g_asked) writes &= a.second; }
        else once &= g_asked.empty();
      }
      g_asked.clear(); DrawCapture *made = pool.TakeOne(); order &= pool.made == 1 && made->fresh && pool.dropped == 8; quiet &= g_asked.empty();
    }
    Check("the captures come out in the same order, emptied, a new one after the last", order);
    Check("the next one's three lines are asked for, for writing", asked && writes);
    Check("and nothing else, nothing for the last", once);
    Check("nothing with the switch off or from an empty list", quiet);
    Check("a capture is emptied outside the pool's lock", !g_fresh_locked);
  }
  {  // a Begin*Vertices draw's look-ups
    std::vector<u8> memory(size_t(8) << 20); g_guest = reinterpret_cast<u8 *>((reinterpret_cast<uintptr_t>(memory.data()) + 65535) & ~uintptr_t(65535));
    const u32 base = 0x100000, device = 0x10000; records::g_fast_base = base; records::g_outside = 0;
    for (int i = 0; i < 64; ++i) records::g_pages[i] = new std::atomic<u8>[records::kPageEntries]();
    bool entry = true, kind = true, probe = true, few = true, off = true; u32 seed = 1;
    auto rnd = [&] { return seed = seed * 1664525u + 1013904223u, seed >> 8; };
    for (int i = 0; i < 20000; ++i) {
      const u32 vs = base + rnd() % 0x300000 / 16 * 16, ps = base + rnd() % 0x300000 / 16 * 16;
      auto put = [&](u32 at, u32 v) { v = __builtin_bswap32(v); std::memcpy(g_guest + device + at, &v, 4); };
      put(d3d::kDeviceOffsetVertexShader, vs); put(d3d::kDeviceOffsetPixelShader, i % 5 ? ps : 0);
      native::g_setter_hot.round4 = 0xFF & ~native::kRound4AskDraw; g_asked.clear(); AskDeferredDraw(device); off &= g_asked.empty();
      native::g_setter_hot.round4 = native::kRound4AskDraw; AskDeferredDraw(device);
      const size_t n = i % 5 ? 5 : 3; few &= g_asked.size() == n;
      for (u32 va : {vs, ps}) {
        if (va == ps && !(i % 5)) continue;
        entry &= AskedFor(&reinterpret_cast<ShaderRecord *>(g_guest + va)->entry);
        // the byte Fast reads: the one that changes its answer
        const u32 g = TableGranule(va, base); auto &b = records::g_pages[TablePage(g)].load()[TableEntry(g)];
        const u8 was = b.load(); b = 0x5A; kind &= records::Fast(va) == 0x5A && AskedFor(&b); b = was;
      }
      for (auto &s : g_last_binding_fast) if (i < 1) s = 0;
      if (i < 4000) {  // where a bind's store puts it when its first place is free: where the reader looks first
        for (int k = 0; k < 3; ++k) { const u32 at = (LastBindingSlot(vs) + k) % kLastBindingSlots; g_last_binding_fast[at] = 0; }
        StoreBinding(vs, i + 1); size_t at = 0; for (; at < kLastBindingSlots && g_last_binding_fast[at] != ((uint64_t(vs) << 32) | u32(i + 1)); ++at) {}
        probe &= at < kLastBindingSlots && AskedFor(&g_last_binding_fast[at]); g_last_binding_fast[at] = 0;
      }
    }
    Check("both shaders' entry fields", entry); Check("the registry's bytes Fast reads", kind); Check("the vertex shader's place in the table of binds", probe);
    Check("five lines, three without a pixel shader", few); Check("nothing with A/B 646's half off, the other bits on", off);
    g_asked.clear(); AskDeferredDraw(0); Check("nothing for no device", g_asked.empty());
    g_asked.clear(); records::Ask(0x7FFFFFFF); records::Ask(base - 16); records::Ask(base + 7); records::Ask(base + 0x3FF0000); Check("an address the registry cannot hold, or in a page never made, asks for nothing", g_asked.empty());
  }
  std::printf("%d bad\n", bad); return bad != 0;
}
'''
cxx = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
if not cxx:
    print('no host compiler: only the sources are looked at')
else:
    env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, 'a.cpp'), 'w', encoding='utf-8').write(CODE)
        exe = os.path.join(d, 'a.exe')
        p = subprocess.run([cxx, '-std=c++20', '-O1', '-w', '-static', '-I', os.path.join(GPU, 'guest'), '-o', exe, os.path.join(d, 'a.cpp')], capture_output=True, text=True, env=env)
        check('the real code compiles with its prefetches written down', p.returncode == 0)
        if p.returncode:
            print(p.stderr[:3500])
            sys.exit(1)
        r = subprocess.run([exe], capture_output=True, text=True, env=env, timeout=100)
        print(r.stdout, end='')
        bad += r.returncode != 0
check('one hash for the table of binds: the store, the reader and the ask', sh.count('LastBindingSlot(shader_va)') == 3 and '2654435761u) >> 18' not in sh and cb.count('2654435761u) >> 18') == 1)
v = hooks[hooks.index('RENUT_QUICK_HOOK(D3DDevice_SetVertexShader_hook,'):hooks.index('RENUT_QUICK_HOOK(D3DDevice_SetPixelShader_hook,')]
check("the setter's ask stands behind the store and its mark, on its own bit", re.search(
    r'd\.ChangeW\(.*?kVertexShader, ctx\.r4\.u32\);\s*d\.SetB\(.*?0x7F\);\s*if \(.*?round4 & .*?kRound4AskBinding\)[^\n]*\n\s*::renut::gpu::AskLastBinding\(ctx\.r4\.u32\);\s*(?:if \(other && [^\n]*AsksForRecords\(\)\)[^\n]*\n[^\n]*ask_ahead::Shader\(ctx\.r4\.u32\);\s*)?return true;', v, re.S) is not None)
b = block(q, 'static void QueueDeferredOther(')
check('a Begin*Vertices draw of the general way asks first (port 1635: BeginImage asks for the two records itself)',
      re.match(r'[^{]*\{\s*AskDeferredDraw\(device_va\);', b) is not None and q.count('AskDeferredDraw(device_va);') == 1 and 'AskDeferredDraw' not in hooks)
bits = dict(re.findall(r'(kRound4\w+) = (\d+)', nat))
check('the bits of the setter line are apart (%s)' % bits, len(bits) == 6 and len(set(bits.values())) == 6 and all(int(x).bit_count() == 1 and int(x) < 256 for x in bits.values()))
h = q[q.index('r.next_ahead = '):]
check('each A/B turns its own part off', re.match(r'r\.next_ahead = ahead && ab != 646;', h) is not None and
      re.search(r'ahead && ab != 646 \? native::kRound4AskDraw : 0\) \| \(ahead && ab != 647 \? native::kRound4AskBinding : 0', h) is not None)
check('port 1841: and so do its two', re.search(r'\(ab != 1271 \? native::kRound4AskStream : 0\) \| \(ab != 1272 \? native::kRound4AskGroups : 0\)', h) is not None)
print('ALL OK' if not bad else '%d BAD' % bad)
sys.exit(bool(bad))
