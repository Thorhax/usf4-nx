#!/usr/bin/env python3
"""Port 1821: backend/direct_frame.h and the frame's end in the direct mode (renut_direct_wait_outside).

1. The slack: what the Swap's thread waited, once each: before the present, in it when it made the present itself, and behind its push.
2. A model of the Swap with backend/direct_turn.h: the display gives its image only after another thread has had its work done
   (DirectFinish). With the wait before the turn both go on; with the wait inside the item, as it was, the other thread can never finish: the
   model has to notice that.
3. The sources: the wait comes before the frame's item, not for a frame without a picture, without State().mutex, without handing over another
   thread's commands; the present still asks for the image itself."""
import pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
GPU = ROOT / 'app/src/renut_engine/gpu'
CPP = r'''
#include "renut_engine/gpu/backend/direct_frame.h"
#include "renut_engine/gpu/backend/direct_turn.h"
#include <condition_variable>
#include <cstdio>
#include <functional>
using namespace renut::gpu::direct;
using namespace std::chrono_literals;
struct Item { std::function<void()> work; };
Turn<Item> turn;
void Run(Item &i) { i.work(); }
void Sweep(uintptr_t me) { while (turn.Left() && turn.Try(me)) { turn.RunLeft(Run); turn.Done(); } }
void Push(uintptr_t me, std::function<void()> f) {
  Item item{std::move(f)};
  if (!turn.Try(me)) { turn.Leave(std::move(item)); if (!turn.Mine(me)) Sweep(me); return; }
  turn.RunLeft(Run); Run(item); turn.RunLeft(Run); turn.Done(); Sweep(me);
}
void Finish(uintptr_t me) { turn.Take(me); turn.RunLeft(Run); turn.Done(); Sweep(me); }
struct Display {
  std::mutex m; std::condition_variable cv; int images = 0;
  void Give() { { std::lock_guard l(m); ++images; } cv.notify_all(); }
  bool Wait() { std::unique_lock l(m); return cv.wait_for(l, 700ms, [&] { return images > 0; }); }       // takes none
  bool Take() { std::unique_lock l(m); if (!cv.wait_for(l, 700ms, [&] { return images > 0; })) return false; --images; return true; }
};
int Frames(bool outside, int frames) {  // how many frames got their image in time
  Display d; int in_time = 0;
  std::atomic<int> swaps{0}, finished{0};
  std::thread other([&] {
    for (int n = 0; n < frames; ++n) {
      while (swaps.load() <= n) std::this_thread::yield();
      std::this_thread::sleep_for(3ms);  // the Swap stands in its wait
      bool done = false;
      Push(2, [&] { done = true; });
      Finish(2);
      if (!done) std::puts("FAULT: a finish returned early");
      d.Give();
      finished = n + 1;
    }
  });
  for (int n = 0; n < frames; ++n) {
    ++swaps;
    bool ok = !outside || d.Wait();
    Push(1, [&] { ok = d.Take() && ok; });
    in_time += ok;
    while (finished.load() <= n) std::this_thread::yield();
  }
  other.join();
  return in_time;
}
#define CHECK(x) do { if (!(x)) { std::printf("FAULT line %d: %s\n", __LINE__, #x); return 1; } } while (0)
int main() {
  FrameWaits w;
  w.before = 5ms; w.inside = 2ms; w.by = 7;
  CHECK(w.Slack(7, 1ms) == 8ms);   // it made the present itself
  CHECK(w.Slack(8, 4ms) == 9ms);   // another did, while it waited: that wait has the other's in it
  w.before = {}; CHECK(w.Slack(7, 0ms) == 2ms);
  CHECK(FrameWaits{}.Slack(7, 0ms) == 0ms);
  CHECK(Frames(true, 40) == 40);
  CHECK(Frames(false, 2) < 2);     // the old order has to fail here (the image that came too late is the next frame's)
  std::puts("ok");
}
'''

def fail(why):
    print('FAIL:', why)
    sys.exit(1)

rt = (GPU / 'backend/render_thread.cpp').read_text(encoding='utf-8')
pr = (GPU / 'backend/present.cpp').read_text(encoding='utf-8')
rec = (GPU / 'banjo_renut_record.cpp').read_text(encoding='utf-8')
dev = (GPU / 'd3d/hooks/device.cpp').read_text(encoding='utf-8')
q = rt[rt.index('uint64_t QueueFrame('):]
q = q[:q.index('\n}\n')]
if not 0 < q.index('DirectBeforeFrame(shown)') < q.index('QueueWords('):
    fail('the wait for the display is not before the frame\'s item')
b = rt[rt.index('static void DirectBeforeFrame('):]
b = b[:b.index('\n}\n')]
if '!shown' not in b or 'Rendering()' not in b:
    fail('a frame without a picture, or a Swap inside the turn, would wait')
if 'QueueFrame([](void *) {}, nullptr, false)' not in dev:
    fail('the unseen step (port 1765) waits for the display')
w = pr[pr.index('void Video::WaitForDisplay('):]
w = w[:w.index('\n}\n')]
hold = w.index('std::lock_guard lock(s.mutex);')
if not hold < w.index('call = g_last_present_call;') < w.index('\n  }\n', hold) < w.index('WaitHandedStageCall(call)') < w.index('RexSwitchPerfPresentAhead()'):
    fail('WaitForDisplay waits under the lock, or in another order than the present')
h = rec[rec.index('void WaitHandedStageCall('):]
if 'HandNow' in h[:h.index('\n}\n')]:
    fail('WaitHandedStageCall hands over what another thread records')
if not re.search(r'const bool acquired = early \|\| acquire_image\(\);', pr):
    fail('the present no longer asks for its image itself')
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d)
    (d / 't.cpp').write_text(CPP)
    exe = d / 't.exe'
    c = subprocess.run(['clang++', '-std=c++20', '-O1', '-static', '-I', str(ROOT / 'app/src'), str(d / 't.cpp'), '-o', str(exe)],
                       capture_output=True, text=True)
    if c.returncode:
        fail(c.stderr[:3000])
    r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
    if r.returncode or 'FAULT' in r.stdout or 'ok' not in r.stdout:
        fail(r.stdout + r.stderr)
print('ok: the frame\'s waits and its slack (port 1821)')
