#!/usr/bin/env python3
"""Port 1177 (mf2_nx, 2026-12-26): one kernel wake for one sleep of the render thread (backend/wake_once.h).

1. A model: a sleeper that takes positions in order and three pushes that publish positions 0 to 2 in any order, every step of
   every thread in every order (all of the header's accesses are sequentially consistent, so these are all the runs there
   are). Nobody may sleep for ever with an item published, and there is at most one signal a sleep. No time limit ends a
   sleep here. The same with the condition variable. Two orders that look as good are shown to lose a wake: the word read
   after the flag is set, and the flag set once for all sleeps.
2. The header itself, compiled: four threads push 200,000 items through a ring to a sleeper whose sleeps have no time
   limit and which is held up after each wake; every item is taken in order, and the signals are counted with and without.
"""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HEADER = os.path.join(HERE, '..', '..', 'app', 'src', 'renut_engine', 'gpu', 'backend')
N = 3


def model(kind, once=True):
    """kind: word (the header), late_word, set_once, cond. State: published bits, waiting, word, mutex owner, the sleeper
    (pc, pos, the word it read, asleep), the pushes' pcs, sleeps, signals."""
    start = (0, False, 0, -1, ('top', 0, 0), ('pub',) * N, 0, 0)
    seen, todo, stuck, most = {start}, [start], 0, 0
    while todo:
        s = todo.pop()
        pub, waiting, word, mutex, (pc, pos, w), push, sleeps, signals = s
        out = []

        def go(pub=pub, waiting=waiting, word=word, mutex=mutex, me=(pc, pos, w), push=push, sleeps=sleeps, signals=signals):
            out.append((pub, waiting, word, mutex, me, push, sleeps, signals))

        ready = pos < N and pub >> pos & 1
        first = {'word': 'word', 'late_word': 'set', 'set_once': 'set', 'cond': 'lock'}[kind]
        if pc == 'top':
            if pos == N:
                pass
            elif ready:
                go(me=('top', pos + 1, 0))
            else:
                go(me=(first, pos, 0))
        elif pc == 'lock' and mutex == -1:
            go(mutex=9, me=('set', pos, 0))
        elif pc == 'word':
            go(me=('set' if kind == 'word' else 'look', pos, word))
        elif pc == 'set':
            go(waiting=True, me=('look' if kind in ('word', 'cond') else 'word', pos, w))
        elif pc == 'look':
            if ready:
                go(me=('clear', pos, 0), mutex=-1 if kind == 'cond' else mutex)
            elif kind == 'cond':
                go(me=('asleep', pos, 0), mutex=-1, sleeps=sleeps + 1)
            else:
                go(me=('sleep', pos, w))
        elif pc == 'sleep':  # the kernel compares the word and sleeps in one step
            again = 'word' if kind != 'late_word' else 'set'
            if word == w:
                go(me=('asleep', pos, w), sleeps=sleeps + 1)
            else:
                go(me=(again, pos, 0))
        elif pc == 'woken':
            if kind == 'cond':
                if mutex == -1:
                    go(mutex=9, me=('set', pos, 0))
            else:
                go(me=('word' if kind != 'late_word' else 'set', pos, 0))
        elif pc == 'clear':
            go(waiting=False, me=('top', pos, 0))
        for i, p in enumerate(push):
            def step(q, **k):
                go(push=push[:i] + (q,) + push[i + 1:], **k)
            if p == 'pub':
                step('read', pub=pub | 1 << i)
            elif p == 'read':
                step('take' if waiting else 'end')
            elif p == 'take':
                if once:
                    step('bump' if waiting else 'end', waiting=False)
                else:
                    step('bump')
            elif p == 'bump':
                if kind != 'cond':
                    step('signal', word=word + 1)
                elif mutex == -1:  # taken and let go once
                    step('signal')
            elif p == 'signal':
                if pc == 'asleep':
                    step('end', signals=signals + 1, me=('woken', pos, 0))
                else:
                    step('end', signals=signals + 1)
        if not out and pos != N:
            stuck += 1
        if not out:
            most = max(most, signals - sleeps)
        for n in out:
            if n not in seen:
                seen.add(n)
                todo.append(n)
    return len(seen), stuck, most


STRESS = r'''
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <thread>
#include <vector>
#include "wake_once.h"
using namespace renut::gpu::render_thread;
constexpr uint64_t kSlots = 256;
struct alignas(64) Slot { std::atomic<uint64_t> seq; uint32_t thread; uint64_t number; };
Slot ring[kSlots];
alignas(64) std::atomic<uint64_t> enq{0};
alignas(64) std::atomic<bool> waiting{false};
alignas(64) std::atomic<uint32_t> word{0};
std::mutex kernel; std::condition_variable kernel_cv;  // the address wait: the word compared and the sleep in one step
uint64_t kernel_calls = 0;
std::mutex m; std::condition_variable cv;
std::atomic<uint64_t> signals{0};
uint64_t sleeps = 0;
bool address = true, once = true;
void Signal() {
  signals.fetch_add(1, std::memory_order_relaxed);
  if (address) {
    word.fetch_add(1, std::memory_order_seq_cst);
    { std::lock_guard lock(kernel); ++kernel_calls; }
    kernel_cv.notify_one();
  } else {
    { std::lock_guard lock(m); }
    cv.notify_one();
  }
}
void Push(uint32_t thread, uint64_t number) {
  uint64_t pos = enq.load(std::memory_order_relaxed);
  for (;;) {
    const int64_t d = int64_t(ring[pos % kSlots].seq.load(std::memory_order_acquire) - pos);
    if (d == 0) { if (enq.compare_exchange_weak(pos, pos + 1, std::memory_order_seq_cst, std::memory_order_relaxed)) break; }
    else {
      if (d < 0) { if (waiting.load(std::memory_order_seq_cst) && TakeWake(waiting, once)) Signal(); std::this_thread::yield(); }
      pos = enq.load(std::memory_order_relaxed);
    }
  }
  Slot &s = ring[pos % kSlots];
  s.thread = thread; s.number = number;
  if (number & 1) { s.seq.store(pos + 1, std::memory_order_relaxed); std::atomic_thread_fence(std::memory_order_seq_cst); }
  else s.seq.store(pos + 1, std::memory_order_seq_cst);
  if (waiting.load(std::memory_order_seq_cst) && TakeWake(waiting, once)) Signal();
}
int main(int argc, char **argv) {
  address = std::atoi(argv[1]); once = std::atoi(argv[2]);
  constexpr uint64_t kEach = 50000; constexpr int kThreads = 4;
  for (uint64_t i = 0; i < kSlots; ++i) ring[i].seq.store(i);
  std::atomic<uint64_t> taken{0};
  std::thread watchdog([&] {
    uint64_t last = ~0ull;
    for (;;) {
      std::this_thread::sleep_for(std::chrono::seconds(5));
      if (taken.load() == last) { std::printf("FAIL: nobody wakes the sleeper (%llu taken)\n", (unsigned long long)last); std::fflush(stdout); std::_Exit(1); }
      last = taken.load();
    }
  });
  watchdog.detach();
  std::vector<std::thread> t;
  for (int k = 0; k < kThreads; ++k)
    t.emplace_back([k] {
      uint32_t r = 77 + k;
      for (uint64_t i = 0; i < kEach; ++i) {
        Push(k, i);
        r = r * 1103515245 + 12345;
        if ((r >> 16) % 64 == 0) for (volatile int w = (r >> 8) % 4000; w > 0; w = w - 1) {}
        if ((r >> 16) % 1024 == 0) std::this_thread::yield();
      }
    });
  uint64_t next[kThreads] = {}, wrong = 0;
  for (uint64_t pos = 0; pos < kEach * kThreads; ++pos) {
    const auto ready = [pos] { return ring[pos % kSlots].seq.load(std::memory_order_seq_cst) == pos + 1; };
    if (!ready()) {
      waiting.store(true, std::memory_order_seq_cst);
      if (address) {
        SleepOnWord(waiting, word, ready, [](uint32_t w) {
          { std::unique_lock lock(kernel); if (word.load() != w) return; ++sleeps; const uint64_t c = kernel_calls; kernel_cv.wait(lock, [c] { return kernel_calls != c; }); }
          std::this_thread::yield();  // woken, and not running yet
        });
      } else {
        std::unique_lock lock(m);
        SleepOnCondition(waiting, ready, [&lock] { ++sleeps; cv.wait(lock); });
      }
      waiting.store(false, std::memory_order_relaxed);
    }
    Slot &s = ring[pos % kSlots];
    wrong += s.number != next[s.thread]++;
    s.seq.store(pos + kSlots, std::memory_order_release);
    taken.store(pos + 1, std::memory_order_relaxed);
  }
  for (auto &x : t) x.join();
  std::printf("%s: %s, %s: %llu sleeps, %llu signals, %llu out of order\n", wrong ? "FAIL" : "ok", address ? "address" : "condition",
              once ? "one wake a sleep" : "every push wakes", (unsigned long long)sleeps, (unsigned long long)signals.load(), (unsigned long long)wrong);
  std::fflush(stdout);
  std::_Exit(wrong != 0);
}
'''


def main():
    failed = 0
    for kind, once, want in (('word', True, 0), ('word', False, 0), ('cond', True, 0), ('cond', False, 0),
                             ('late_word', True, 1), ('set_once', True, 1)):
        n, stuck, extra = model(kind, once)
        ok = (stuck > 0) == bool(want)
        failed += not ok
        print(f'{"ok  " if ok else "FAIL"} model {kind}{"" if once else " (every push wakes)"}: {n} states, '
              f'{stuck} where the sleeper is left asleep{" (as it must find)" if want else ""}, at most {extra} signals more than sleeps')
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe',) if os.path.exists(p)), None)
    if not cxx:
        print('no host C++ compiler: the header itself not run')
        return failed != 0
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(src, 'w').write(STRESS)
        r = subprocess.run([cxx, '-std=c++20', '-O2', '-I', HEADER, '-o', exe, src] + (['-static'] if os.name == 'nt' else ['-pthread']),
                           capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[:3000])
            return 1
        for args in (('1', '1'), ('1', '0'), ('0', '1'), ('0', '0')):
            r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=100)
            print(r.stdout.strip() or f'FAIL: exit {r.returncode}')
            failed += r.returncode != 0
    print('FAIL' if failed else 'all passed')
    return failed != 0


if __name__ == '__main__':
    sys.exit(main())
