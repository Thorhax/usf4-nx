#!/usr/bin/env python3
"""Port 1594: which lines of its stream the command stage asks for. The real code (record_ahead.h, PeekPrefetch and the cursor's parts of Play in
banjo_renut_record.cpp) is compiled for this PC with every prefetch and every read of a header written down, and plays made-up chunks: every line
of the chunk is asked for before it is read and once by the window, none before its start or past its end, the next header always a command
ahead; the commands and the objects asked for are the same with the window on and off, and off the lines are the two a command of before.
Port 1655 (stage_names.h): the same with the chain of the commands that name an object instead of the cursor: every line once, each named
command found, in its order, before it is played and after its line was asked for.

    python tools/tests/stream_window_test.py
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


def cut(t, a, b):
    assert t.count(a) == 1, (t.count(a), a)
    i = t.index(a)
    return t[i:t.index(b, i)]


HEAD = r'''
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <map>
#include <set>
#include <vector>
#include "record_ahead.h"
#include "stage_names.h"
using namespace banjo::renut_gpu::record;
struct Note { char kind; uint64_t at; };           // 'a' asked, 'h' header read by the cursor, 'n' by the chain, 'p' played, 'd' its payload
static std::vector<Note> notes;
static void Asked(const void *p) { notes.push_back({'a', uint64_t(uintptr_t(p))}); }
#define __builtin_prefetch(...) Asked(__VA_ARGS__)
enum Op : uint16_t { kNone, kSetPipeline = 6, kSetIndexBuffer = 15, kSetFramebuffer = 19, kD3BindMemExport = 40, kOther = 50 };
struct Header { uint16_t op, way; uint32_t size; };
constexpr size_t kChunkStart = sizeof(Header);
constexpr uint64_t OpBit(Op op) { return uint64_t(1) << op; }
constexpr uint64_t kOpsNamingObjects = OpBit(kSetPipeline) | OpBit(kSetFramebuffer) | OpBit(kD3BindMemExport) | OpBit(kSetIndexBuffer);
static char g_reader = 'h';
static uint64_t HeadAt(const uint8_t *p) { uint64_t h; std::memcpy(&h, p, 8); notes.push_back({g_reader, uint64_t(uintptr_t(p))}); return h; }
'''
MAIN = r'''
static int g_way; static uint32_t g_peek;  // 0: before port 1594, 1: its window, 2: port 1655's chain
static void PlayAll(const uint8_t *p, const uint8_t *end) {
  constexpr uint32_t kPeekLead = 384, kPeekLeadFar = 768;
  const uint32_t ahead_max = g_peek;
  const bool peek_lead = ahead_max, peek_lead_far = peek_lead;
  const int half = g_way == 2 ? 0 : g_way ? 1154 : 648;
  const uint32_t pf = 0;
  struct { bool window = true; } keys;
//START
  while (p < end) {
    g_reader = 'p'; const uint64_t head = HeadAt(p); g_reader = 'h';
    const uint8_t *const next = p + (head >> 32);
//MOVE
    notes.push_back({'d', uint64_t(uintptr_t(p))});
    p = next;
  }
}
int main() {
  std::srand(3);
  long lines = 0, asks_chain = 0, asks_new = 0, asks_old = 0, late_old = 0; int wrong = 0;
  const auto no = [&](int round, const char *what) { if (++wrong < 12) std::printf("wrong in round %d: %s\n", round, what); };
  for (int round = 0; round < 400; ++round) {
    const int kind = round % 4, n = kind == 3 ? 1 + std::rand() % 9 : 384;
    std::vector<uint8_t> buffer(1 << 20);
    uint8_t *p = reinterpret_cast<uint8_t *>((uintptr_t(buffer.data()) + 4095) & ~uintptr_t(63)) + (round % 8) * 8, *at = p;
    std::vector<uint64_t> starts, named;
    uint8_t *before = at;  // (the chunk's start: port 1655)
    { const Header h{0, 0, 8}; std::memcpy(at, &h, 8); at += 8; }
    static uint8_t objects[64][256];
    for (int i = 0; i < n; ++i) {
      const bool names = std::rand() % 4 == 0;
      const uint16_t ops[] = {kSetPipeline, kSetIndexBuffer, kSetFramebuffer, kD3BindMemExport};
      Header h{names ? ops[std::rand() % 4] : uint16_t(kOther), 0, 0};
      const int payload = names ? 8 + 8 * (std::rand() % 3) : kind == 0 ? 8 * (std::rand() % 6) : kind == 1 ? 8 * (std::rand() % 70) : 8 * (std::rand() % 450);
      h.size = uint32_t(sizeof(h) + payload);
      std::memcpy(at, &h, 8);
      const void *object = names && std::rand() % 5 ? objects[std::rand() % 64] : nullptr;
      if (names) std::memcpy(at + 8, &object, 8);
      if (names) { const uint16_t way = uint16_t((at - before) >> 3); std::memcpy(before + 2, &way, 2); before = at; named.push_back(uint64_t(uintptr_t(at))); }
      starts.push_back(uint64_t(uintptr_t(at)));
      at += h.size;
    }
    const uint64_t from = uint64_t(uintptr_t(p)) & ~63ull, to = uint64_t(uintptr_t(at));
    const auto inside = [&](uint64_t a) { return a + 8192 >= from && a < to + 8192; };
    std::vector<uint64_t> objects_of[3], played_of[3];
    for (int w = 0; w < 3; ++w) {
      g_way = w; g_peek = round % 5 == 4 ? 1 : 8; notes.clear();
      PlayAll(p, at);
      std::set<uint64_t> asked; std::map<uint64_t, int> times; size_t cursor = 0, headers_since = 0, chained = 0; bool first_after = true; std::map<uint64_t, size_t> when;
      for (const Note &x : notes) {
        if (x.kind == 'a') {
          if (!inside(x.at)) { objects_of[w].push_back(x.at); continue; }
          ++(w == 2 ? asks_chain : w ? asks_new : asks_old);
          if (w == 1 && first_after && cursor < starts.size() && x.at != starts[cursor]) no(round, "something else asked for before the next header");
          first_after = false;
          if (w && (x.at < from || x.at >= to)) no(round, "a line outside the chunk's played part asked for");
          if (w == 1 && cursor && x.at >= starts[std::min(cursor, starts.size() - 1)] + 384 && cursor < starts.size()) no(round, "a line too far ahead");
          asked.insert(x.at & ~63ull); ++times[x.at & ~63ull]; when.emplace(x.at & ~63ull, headers_since);
        } else if (x.kind == 'h') {
          if (cursor >= starts.size() || x.at != starts[cursor]) no(round, "the cursor's next header is another");
          ++cursor; ++headers_since; first_after = true;
          if (!asked.count(x.at & ~63ull)) { if (w) no(round, "a header read with nothing asked for it"); else ++late_old; }
        } else if (x.kind == 'n') {
          if (chained >= named.size() || x.at != named[chained]) no(round, "the chain's next is another");
          ++chained;
          if (!asked.count(x.at & ~63ull)) no(round, "a named command read with nothing asked for it");
          if (x.at < played_of[w].back()) no(round, "a named command looked at after it was played");
        } else if (x.kind == 'p') {
          played_of[w].push_back(x.at);
          if (w && !asked.count(x.at & ~63ull)) no(round, "a command's head read with nothing asked for it");
        } else {
          if (w) {
            const size_t i = played_of[w].size() - 1; const uint64_t stop = i + 1 < starts.size() ? starts[i + 1] : to;
            for (uint64_t l = x.at & ~63ull; l < stop; l += 64) if (!asked.count(l)) no(round, "a line played that was not asked for");
          }
        }
      }
      if (played_of[w] != starts || cursor != (w < 2 ? starts.size() : 0) || chained != (w < 2 ? 0 : named.size())) no(round, "not every command played once in its order");
      if (w) {
        size_t extra = 0;
        for (uint64_t l = from; l < to; l += 64) { lines += w == 1; if (!times[l]) { if (l >= (starts[0] & ~63ull)) no(round, "a line never asked for"); } else extra += size_t(times[l] - 1); }
        if (extra > (w == 2 ? 0 : starts.size())) no(round, "the window asks for a line twice (more than the headers' own asks)");
      }
    }
    if (objects_of[0] != objects_of[1] || objects_of[0] != objects_of[2]) no(round, "other objects asked for");
  }
  // off: the two lines a command of before, in their order
  { alignas(64) static uint8_t b[4096]; uint64_t h = kOther | (uint64_t(200) << 32); for (int i = 0; i < 15; ++i) std::memcpy(b + 8 + 200 * i, &h, 8);
    g_way = 0; g_peek = 8; notes.clear(); PlayAll(b, b + 3008); std::vector<uint64_t> got; for (auto &x : notes) if (x.kind == 'a') got.push_back(x.at - uint64_t(uintptr_t(b)));
    std::vector<uint64_t> want; for (int i = 1; i <= 15; ++i) { want.push_back(200 * i + 392); want.push_back(200 * i + 776); }
    if (got != want) no(-1, "off: not the lines of before"); }
  std::printf("lines %ld asks %ld, with the cursor %ld, before %ld with %ld headers never asked for\n", lines, asks_chain, asks_new, asks_old, late_old);
  return wrong ? 1 : 0;
}
'''

t = read('banjo_renut_record.cpp')
start = cut(t, '  const uint8_t *const chunk = p;\n', '#if defined(PLUME_DEKO3D)\n  // Port 1415: the stage')
move = cut(t, '    if (chain) [[likely]] {\n', '    p += sizeof(Header);\n').replace(
    'PrefetchNamed)', "[](uint32_t op, const uint8_t *payload) { notes.push_back({'n', uint64_t(uintptr_t(payload)) - 8}); PrefetchNamed(op, payload); })")
peek = cut(t, '[[gnu::always_inline]] inline void PrefetchNamed(', '// pgr4-nx (2026-12-08, renut_proxy_op_census)')
start = start.replace('std::memory_order_relaxed', '0')
cxx = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
if not cxx:
    print('SKIPPED: no compiler for this PC')
    sys.exit(0)
env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ.get('PATH', ''))
d = tempfile.mkdtemp()
try:
    shutil.copy(os.path.join(GPU, 'record_ahead.h'), d)
    shutil.copy(os.path.join(GPU, 'stage_names.h'), d)
    open(os.path.join(d, 't.cpp'), 'w', encoding='utf-8').write(HEAD + peek + MAIN.replace('//START', start).replace('//MOVE', move))
    exe = os.path.join(d, 't.exe')
    r = subprocess.run([cxx, '-std=c++20', '-O1', '-w', '-static', '-o', exe, os.path.join(d, 't.cpp')], capture_output=True, text=True, env=env)
    check('the real code compiles', r.returncode == 0)
    if r.returncode:
        print(r.stderr[:3000])
    else:
        r = subprocess.run([exe], capture_output=True, text=True, env=env, timeout=100)
        print(r.stdout.strip())
        check('every line asked for before it is read, once, none outside; the same commands and objects; off as before', r.returncode == 0)
finally:
    shutil.rmtree(d, ignore_errors=True)
check('the key is on by default, and the switch and the A/B are asked once a chunk',
      re.search(r'renut_stage_stream_window, true', t) is not None and
      'const bool window_on = peek_lead && keys.window && half != 648;' in t and 'k.window = REXCVAR_GET(renut_stage_stream_window);' in t)
check('the A/B has its line', 'case 648:' in read('banjo_renut_tuning.cpp'))
print('ALL OK' if not bad else '%d FAILED' % bad)
sys.exit(bool(bad))
