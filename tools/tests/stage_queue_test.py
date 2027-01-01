#!/usr/bin/env python3
"""Port 1650 (host code round 2, 2026-12-27): the chunks' way from the render thread to the command stage and both waits (gpu/stage_queue.h).

1. A model of the waits for something played (WaitUntil, NextPlayed, WakeWaiting): the stage plays three chunks, two threads wait for one of
   them each, every step of every thread in every order (all accesses are sequentially consistent, so these are all the runs there are).
   Nobody may sleep for ever, and a wait that is not over is woken only when another one is. Two forms that look as good are shown to lose a
   wake: no second look after the target is written, a target written once for all sleeps, the word read behind the look, and the word changed before
   the target is cleared. (Port 1658: both sleep on a word. The stage's own sleep is wake_once.h's: wake_once_test.py has its model.)
2. The header itself with the program's own recorder (Publish, Drain, TakeChunk ...) and the stage's own loop around it, compiled: 300,000 chunks
   handed over with pauses of every length, buffers used again, calls waited for by the render thread and by another one, with no time
   limit on any sleep. Every chunk is played once, in its order, with its bytes; no wait returns early; the stage's sleeps and wakes are counted;
   with the looks for ever (renut_stage_idle_looks 0) nobody is woken.
"""
import os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', '..', 'app', 'src')
GPU = os.path.join(SRC, 'renut_engine', 'gpu')
NONE = 99


def model(kind, wants=(2, 3), plays=3):
    """kind: real, one_look (the target written, then asleep without a look), set_once (written before the first sleep alone), word_late (the
    word read behind the look), word_first (the stage changes the word before it clears the target). The sleep looks at the word itself."""
    start = (0, NONE, 0, ('store', 1), tuple(('word', 0, 0) for _ in wants))
    seen, todo, stuck, idle = {start}, [start], 0, 0
    while todo:
        s = todo.pop()
        played, target, word, (pc, n), waits = s
        out = []

        def go(played=played, target=target, word=word, me=(pc, n), waits=waits):
            out.append((played, target, word, me, waits))

        first, second = ('change', 'clear') if kind == 'word_first' else ('clear', 'change')
        after = {first: second, second: 'signal'}
        if pc == 'store' and n <= plays:
            go(played=n, me=('read', n))
        elif pc == 'read':
            go(me=(first, n) if target <= n else ('store', n + 1))
        elif pc == 'clear':
            go(target=NONE, me=(after[pc], n))
        elif pc == 'change':
            go(word=word + 1, me=(after[pc], n))
        elif pc == 'signal':
            go(me=('store', n + 1), waits=tuple(('ask', k + 1, w) if p == 'asleep' else (p, k, w) for p, k, w in waits))
        for i, (p, k, w) in enumerate(waits):
            def step(q, times=k, was=w, **a):
                go(waits=waits[:i] + ((q, times, was),) + waits[i + 1:], **a)
            reached = played >= wants[i]
            if p == 'ask':  # (the loop's own look)
                step('done' if reached else 'word')
            elif p == 'word':
                step('sleep' if kind == 'set_once' and k else 'set', was=word)
            elif p == 'set':
                step('sleep' if kind == 'one_look' else 'look', target=min(target, wants[i]))
            elif p == 'look':
                step('done' if reached else 'reread' if kind == 'word_late' else 'sleep')
            elif p == 'reread':
                step('sleep', was=word)
            elif p == 'sleep':  # (the kernel compares and puts to sleep in one step)
                step('asleep' if word == w else 'ask', times=k + (word != w))
        if not out:
            stuck += any(p != 'done' for p, _, _ in waits)
            idle = max(idle, max(k for _, k, _ in waits))
        for o in out:
            if o not in seen:
                seen.add(o)
                todo.append(o)
    return len(seen), stuck, idle


GAPS = r'''
#include <cstdio>
#include "renut_engine/gpu/stage_queue.h"
using banjo::renut_gpu::record::StageGaps;
int main() {
  const int a = 0, b = 0, c[6] = {};
  bool ok = true;
  StageGaps g;
  for (uint32_t i = 0; i < StageGaps::kSure; ++i) { ok &= !g.Long(&a); g.Note(&a, true); g.Note(&b, i & 1); g.Note(nullptr, false); }
  ok &= g.Long(&a) && !g.Long(&b) && !g.Long(nullptr);
  for (int i = 0; i < 100; ++i) g.Note(&a, true);
  for (int i = 0; i < 5; ++i) g.Note(&c[i], true);  // eight kinds in all: every row has one
  ok &= g.Long(&a);
  g.Note(&a, false);                                  // one short gap: it looks again, and is sure after as many as before
  for (uint32_t i = 0; i < StageGaps::kSure; ++i) { ok &= !g.Long(&a); g.Note(&a, true); }
  ok &= g.Long(&a);
  for (int i = 0; i < 100; ++i) g.Note(&c[i % 6], true);  // more kinds than rows: never sure without kSure gaps of its own
  StageGaps h;
  for (uint32_t i = 0; i < StageGaps::kSure; ++i) h.Note(nullptr, true);
  ok &= h.Long(nullptr) && !h.Long(&a);
  std::puts(ok ? "ok   the gaps: sure after four long ones, not after a short one" : "FAIL the gaps");
  return !ok;
}
'''

MAIN = r'''
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <thread>
#include <utility>
#include <vector>
#include "renut_engine/gpu/banjo_renut_record.h"
#include "renut_engine/gpu/stage_queue.h"
int g_waits = 0;
namespace renut::gpu::render_thread { bool RenderWakeOnce() { return true; } struct WaitScope { explicit WaitScope(const char *) { ++g_waits; } }; }
namespace banjo::renut_gpu::record { EmitCursor g_emit; }
using namespace banjo::renut_gpu::record;
constexpr size_t kChunkBytes = 256u << 10, kPublishBytes = 64u << 10;
struct Header { uint16_t op, way; uint32_t size; };  // (port 1655)
constexpr uint32_t kPublishCommands = 384;
constexpr size_t PublishBytes(uint32_t) { return kPublishBytes; }
constexpr size_t kChunkStart = sizeof(Header);
@STATE@
struct Recorder {
  plume::RenderCommandList *real = nullptr;
@RECORDER@
} g_recorder;
@WAITCALL@
int g_poll = 1, g_idle = 4;
std::atomic<bool> g_bad{false};
std::atomic<uint64_t> g_progress{0};
void No(const char *what, uint64_t a, uint64_t b) {
  if (!g_bad.exchange(true)) { std::printf("FAIL: %s (%llu, %llu)\n", what, (unsigned long long)a, (unsigned long long)b); std::fflush(stdout); }
}
// The stage's loop: the program's order of its steps; a sleep of 'poll_us' is a few yields here.
void Worker() {
  uint64_t next = 0, r = 7;
  for (;;) {
    const Chunk *c;
    for (int looks = 0; !(c = g_queue.Next()); ++looks) {
      if (g_queue.Stopping()) { g_queue.Left(); return; }
      if (g_poll && (looks < g_idle || !g_idle)) { std::this_thread::yield(); g_worker_looks.Add(1); continue; }
      g_queue.Sleep();
      g_worker_sleeps.Add(1);
    }
    // a chunk: its number, its length in words, the call it makes (0: none), then the number again and again
    const uint64_t *const w = reinterpret_cast<const uint64_t *>(c->bytes + kChunkStart);
    if (w[0] != next || c->used != w[1] * 8 + kChunkStart || uint64_t(uintptr_t(c->target)) != next + 1) No("not the next chunk", w[0], next);
    r = r * 6364136223846793005ull + 1442695040888963407ull;
    if ((r >> 40) % 8 == 0) for (volatile int k = int((r >> 44) % 2000); k > 0; k = k - 1) {}
    for (uint64_t i = 3; i < w[1]; ++i) if (w[i] != next) { No("a chunk written over while it is played", next, i); break; }
    if (w[2]) g_queue.CallMade(w[2]);
    g_queue.NextPlayed(false);
    ++next;
    g_progress.fetch_add(1, std::memory_order_relaxed);
  }
}
int main(int argc, char **argv) {
  g_poll = std::atoi(argv[1]); g_idle = std::atoi(argv[2]);
  const uint64_t kChunks = uint64_t(std::atoi(argv[3]));
  std::thread([] { uint64_t last = ~0ull; for (;;) { std::this_thread::sleep_for(std::chrono::seconds(6)); const uint64_t now = g_progress.load();
    if (now == last) { std::printf("FAIL: nothing goes on after %llu chunks: a wake lost\n", (unsigned long long)now); std::fflush(stdout); std::_Exit(1); } last = now; } }).detach();
  std::thread stage(Worker);
  std::atomic<uint64_t> asked{0};
  std::atomic<bool> over{false};
  uint64_t other_waits = 0;
  std::thread other([&] {  // waits for calls too (the keyboard's pause does)
    uint64_t done = 0;
    while (!over.load()) {
      const uint64_t s = asked.load();
      if (s == done) { std::this_thread::yield(); continue; }
      g_queue.WaitCall(s);
      if (g_queue.CallsMade() < s) No("a call's wait came back early", s, g_queue.CallsMade());
      done = s; ++other_waits;
    }
  });
  uint64_t r = 99, calls = 0;
  for (uint64_t n = 0; n < kChunks; ++n) {
    r = r * 6364136223846793005ull + 1442695040888963407ull;
    const uint32_t k = uint32_t(r >> 33);
    if (!g_emit.wp) g_recorder.Start(384);
    uint64_t *const w = reinterpret_cast<uint64_t *>(g_emit.wp);
    const uint64_t words = 3 + k % 200, call = k % 5 == 0 ? ++calls : 0;
    w[0] = n; w[1] = words; w[2] = call;
    for (uint64_t i = 3; i < words; ++i) w[i] = n;
    g_emit.wp += words * 8;
    g_recorder.real = reinterpret_cast<plume::RenderCommandList *>(uintptr_t(n + 1));
    g_recorder.Publish(true);
    if (call) {
      asked.store(call);
      if (k % 3 == 0) { WaitStageCall(call); if (g_queue.CallsMade() < call) No("a call's wait came back early", call, g_queue.CallsMade()); }
    }
    if ((k >> 8) % 97 == 0) { g_recorder.Drain(); if (g_queue.Played() != n + 1) No("a drain came back early", n, g_queue.Played()); }
    if ((k >> 8) % 11 == 0) for (volatile int p = int((k >> 12) % 6000); p > 0; p = p - 1) {}
    if ((k >> 8) % 301 == 0) std::this_thread::sleep_for(std::chrono::microseconds(50));
  }
  over.store(true);
  other.join();
  g_recorder.Drain();
  g_queue.Stop();
  stage.join();
  const uint64_t sleeps = g_worker_sleeps.Take(), wakes = g_wakes.Take();
  if (g_queue.Played() != kChunks || g_chunks.Take() != kChunks) No("chunks lost", g_queue.Played(), kChunks);
  if (wakes > sleeps + sleeps / 100 + 1) No("more wakes than sleeps", wakes, sleeps);
  if (g_poll && !g_idle && (wakes || sleeps)) No("woken although it looks for ever", wakes, sleeps);
  std::printf("%s: poll %d, idle looks %d: %llu chunks in %zu buffers, %llu looks in vain, %llu sleeps, %llu wakes; %d waits here, %llu there\n", g_bad ? "FAIL" : "ok",
              g_poll, g_idle, (unsigned long long)kChunks, g_recorder.Buffers(), (unsigned long long)g_worker_looks.Take(), (unsigned long long)sleeps,
              (unsigned long long)wakes, g_waits, (unsigned long long)other_waits);
  std::fflush(stdout);
  std::_Exit(g_bad);
}
'''


def part(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i)]


def main():
    failed = 0
    for kind, want in (('real', 0), ('one_look', 1), ('set_once', 1), ('word_late', 1), ('word_first', 1)):
        for wants in ((2, 3), (1, 1), (3, 1)):
            n, stuck, times = model(kind, wants)
            if want and wants != (3, 1):
                continue
            ok = (stuck > 0) == bool(want)
            failed += not ok
            print(f'{"ok  " if ok else "FAIL"} model {kind}, waits for {wants[0]} and {wants[1]}: {n} states, {stuck} with a thread left asleep'
                  f'{" (as it must find)" if want else ""}, at most {times} sleeps a wait')
    text = open(os.path.join(GPU, 'banjo_renut_record.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
    loop = part(text, 'void Worker() {', '\n}\n')
    for what, ok in (
            ('the loop looks, stops, looks again or sleeps', re.search(
                r'for \(int looks = first_look; !\(c = g_queue\.Next\(\)\); \+\+looks\) \{\s*if \(g_queue\.Stopping\(\)\).*?g_queue\.Left\(\);.*?return;', loop, re.S) and
             re.search(r'if \(g_deko3d_stage && poll_us > 0 && half != 186 && \(looks < idle_looks \|\| !idle_looks \|\| half == 1150\)\) \{', loop) and
             loop.index('g_queue.Sleep()') > loop.index('continue;')),
            ('a chunk is played, then counted', re.search(r'Play\(c->target, c->bytes, c->bytes \+ c->used\);.*?g_queue\.NextPlayed\(!notify_waiters_only\);', loop, re.S)),
            ('the looks are left out only by the gaps, and never for ever', 'const int first_look = gaps.Long(g_stage_last_call) && g_ab_off.load(std::memory_order_relaxed) != 1157 ? idle_looks : 0;' in loop),
            ('no mutex is left on the way', 'g_mutex' not in text)):
        failed += not ok
        print(f'{"ok  " if ok else "FAIL"} {what}')
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe',) if os.path.exists(p)), None)
    if not cxx:
        print('no host C++ compiler: the program itself not run')
        return failed != 0
    recorder = part(text, '  [[gnu::noinline]] void Publish(bool full) {', '  void begin() override {') + part(text, '  bool Pending() const', '  uint64_t calls_') + \
        part(text, '  void HandNow() {', '  void HandEnough()') + part(text, '  uint8_t *cur_ = nullptr;', '  void PutPtr(') + \
        '  size_t Buffers() const { size_t n = 1 + size_t(g_queue.Handed() - back_); for (uint8_t *c = free_; c; std::memcpy(&c, c, sizeof(c))) ++n; return n; }\n'
    source = MAIN.replace('@STATE@', part(text, 'struct Chunk {', '// pgr4-nx (2026-12-08, renut_proxy_op_census')).replace('@RECORDER@', recorder) \
        .replace('@WAITCALL@', 'namespace banjo::renut_gpu::record {\n' + part(text, 'bool StageCallDone(', '// banjo-nx (2026-11-21, batch 2)') + '}\n')
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 'g.cpp'), os.path.join(d, 'g.exe')
        open(src, 'w', encoding='utf-8').write(GAPS)
        r = subprocess.run([cxx, '-std=c++20', '-O2', '-Wall', '-I', SRC, '-o', exe, src] + (['-static'] if os.name == 'nt' else ['-pthread']), capture_output=True, text=True)
        r = subprocess.run([exe], capture_output=True, text=True) if not r.returncode else r
        print((r.stdout or r.stderr or 'FAIL the gaps').strip()[:2000])
        failed += r.returncode != 0
        src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(src, 'w', encoding='utf-8').write(source)
        r = subprocess.run([cxx, '-std=c++20', '-O2', '-Wall', '-Wno-unused', '-I', SRC, '-o', exe, src] + (['-static'] if os.name == 'nt' else ['-pthread']),
                           capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[:4000])
            return 1
        for args in (('1', '4', '300000'), ('1', '1', '100000'), ('0', '4', '100000'), ('1', '0', '100000')):
            r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=100)
            print(r.stdout.strip() or f'FAIL: exit {r.returncode}')
            failed += r.returncode != 0
    print('FAIL' if failed else 'all passed')
    return failed != 0


if __name__ == '__main__':
    sys.exit(main())
