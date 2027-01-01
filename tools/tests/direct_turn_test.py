#!/usr/bin/env python3
"""Port 1800: app/src/renut_engine/gpu/backend/direct_turn.h, the renderer's turn without a render thread.

Eight threads push numbered items the way backend/render_thread.cpp's DirectPush does; some items push more themselves, some threads
ask for everything to be done (DirectFinish). Checked: every item runs once, one at a time, each thread's in its order, an item's own
pushes behind it, and all that a thread pushed before a finish has run when that returns; at the end nothing is left. The same with a
broken turn (Done without the look behind it) has to be noticed: items stay behind.
Also: render_thread.cpp's pushes still have this form (the pieces the model copies)."""
import pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
CPP = r'''
#include "renut_engine/gpu/backend/direct_turn.h"
#include <cstdio>
#include <cstdlib>
#include <functional>
using namespace renut::gpu::direct;
struct Item { std::function<void()> work; };
Turn<Item> turn;
bool look_behind = true;
std::atomic<int> inside{0};
std::atomic<int> faults{0};
void Run(Item &i) {
  if (inside.fetch_add(1) != 0) ++faults;
  i.work();
  inside.fetch_sub(1);
}
void Sweep(uintptr_t me) {
  while (turn.Left() && turn.Try(me)) { turn.RunLeft(Run); turn.Done(); }
}
void Push(uintptr_t me, std::function<void()> f) {
  Item item{std::move(f)};
  if (!turn.Try(me)) {
    turn.Leave(std::move(item));
    if (!turn.Mine(me) && look_behind) Sweep(me);
    return;
  }
  if (turn.Left()) turn.RunLeft(Run);
  Run(item);
  if (turn.Left()) turn.RunLeft(Run);
  turn.Done();
  if (look_behind && turn.Left()) Sweep(me);
}
void Finish(uintptr_t me) {
  turn.Take(me); turn.RunLeft(Run); turn.Done(); Sweep(me);
}
int main(int argc, char **argv) {
  look_behind = argc < 2;
  constexpr int kThreads = 8, kItems = 60000;
  struct alignas(64) Lane { uint64_t next = 0, nested = 0; std::atomic<uint64_t> done{0}; };
  static Lane lanes[kThreads];
  std::vector<std::thread> threads;
  for (int t = 0; t < kThreads; ++t)
    threads.emplace_back([t] {
      const uintptr_t me = uintptr_t(t + 1);
      Lane &lane = lanes[t];
      uint32_t r = 12345u * uint32_t(t + 1);
      for (uint64_t n = 0; n < kItems; ++n) {
        r = r * 1664525u + 1013904223u;
        const bool nest = (r >> 24) < 12;
        Push(me, [&lane, n, nest] {
          if (lane.next != n) ++faults;       // its thread's order
          ++lane.next;
          if (nest) {                         // work made by work: by whoever runs it now, so its holder's number is not 'me'
            bool *ran = new bool(false);
            for (uintptr_t k = 1; k <= kThreads; ++k)
              if (turn.Mine(k)) {
                Push(k, [&lane, ran] { *ran = true; ++lane.nested; delete ran; });
                break;
              }
            if (*ran) ++faults;               // behind this one, not inside it
          }
          for (int spin = 0; spin < 20; ++spin) std::atomic_signal_fence(std::memory_order_seq_cst);
          lane.done.fetch_add(1, std::memory_order_relaxed);
        });
        if (nest) lane.done.fetch_add(0);
        if ((r >> 16 & 1023) == 7) {
          Finish(me);
          if (lane.done.load() < n + 1) ++faults;
        }
        if ((r & 255) == 3) std::this_thread::yield();
      }
    });
  for (auto &t : threads) t.join();
  // Rounds: four threads push one item each at once, then all look: nothing may stay behind with nobody to do it.
  constexpr int kRounds = 40000, kFour = 4;
  static std::atomic<int> arrived{0}, round{0}, ran{0};
  static std::atomic<uint64_t> stranded{0};
  threads.clear();
  for (int t = 0; t < kFour; ++t)
    threads.emplace_back([t] {
      for (int n = 0; n < kRounds; ++n) {
        Push(uintptr_t(t + 1), [] { ran.fetch_add(1); });
        if (arrived.fetch_add(1) + 1 == kFour) {
          if (ran.load() != kFour) { ++stranded; Finish(uintptr_t(t + 1)); }
          ran = 0; arrived = 0; round.fetch_add(1);
        } else {
          for (int looks = 0; round.load() == n;) if (++looks > 200) std::this_thread::yield();
        }
      }
    });
  for (auto &t : threads) t.join();
  faults += int(stranded.load());
  uint64_t missing = 0;
  for (auto &l : lanes) missing += kItems - l.done.load();
  std::printf("faults %d (%llu left behind), missing %llu, left now %d, left in all %llu, waits %llu\n", faults.load(), (unsigned long long)stranded.load(), (unsigned long long)missing,
              int(turn.Left()), (unsigned long long)turn.LeftSoFar(), (unsigned long long)turn.TakenAfterWait());
  return faults.load() || missing || turn.Left() ? 1 : 0;
}
'''


def main():
    bad = 0
    src = (ROOT / 'app/src/renut_engine/gpu/backend/render_thread.cpp').read_text(encoding='utf-8')
    for piece in (r'while \(g_turn\.Left\(\) && g_turn\.TryPast\(me\)\)', r'g_turn\.Leave\(std::move\(item\)\);\n  if \(!g_turn\.Mine\(me\)\)\n    DirectSweep\(me\);',
                  r'g_turn\.Done\(\);\n  if \(g_turn\.Left\(\)\) \[\[unlikely\]\]\n    DirectSweep\(me\);',
                  r'g_turn\.Take\(me, LendToHolder\);\n  \{\n    const DirectWork work;\n    RunWaiting\(\);\n  \}\n  g_turn\.Done\(\);\n  DirectSweep\(me\);'):
        if not re.search(piece, src):
            print('render_thread.cpp no longer has:', piece); bad += 1
    if len(re.findall(r'\bt_render_thread\b', re.sub(r'//.*', '', src))) != 5:  # its line, Rendering's, Run's, SubmitRouted's and RingFullWait's (no ring with it)
        print('render_thread.cpp asks t_render_thread where Rendering() is meant'); bad += 1
    with tempfile.TemporaryDirectory() as d:
        c = pathlib.Path(d) / 't.cpp'; c.write_text(CPP); exe = pathlib.Path(d) / 't.exe'
        subprocess.run(['clang++', '-std=c++20', '-O2', '-static', '-I', str(ROOT / 'app/src'), str(c), '-o', str(exe)], check=True)
        for k in range(3):
            r = subprocess.run([str(exe)], capture_output=True, text=True); print(r.stdout.strip())
            bad += r.returncode != 0
        broken = [subprocess.run([str(exe), 'broken'], capture_output=True, text=True) for _ in range(3)]
        print('broken on purpose:', broken[0].stdout.strip())
        if all(r.returncode == 0 for r in broken):
            print('the broken turn was not noticed'); bad += 1
    print('ok' if not bad else '%d faults' % bad)
    return bool(bad)


sys.exit(main())
