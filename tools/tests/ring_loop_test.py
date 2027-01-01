#!/usr/bin/env python3
"""Ports 1413 and 1417 (host code round, 2026-12-27): the render thread's loop over its ring, the program's own text.

RunRing, RingIdle, RingDoneOther and Execute, the claim and publish of a push with its wake, the draw runs, Drain's wait and
Stop (backend/render_thread.cpp) are compiled with stand-ins for the renderer's lock, its clock's users and the Switch's address
wait, and driven by three threads that push draws, locked and unlocked plain items and closures in bursts and pauses, wait for
what they pushed, and stop the loop at the end. A ring of 64 slots: it is full often, and empty often. Checked: every item runs
once and in its thread's order, the locked ones under the renderer's lock (two threads take it as well), every closure is
destroyed before its slot is given back, a wait ends only when its items are done, nobody sleeps for ever, and the count of the
items done is the count pushed. Each run has other keys: the address wait or the condition variable, runs of draws, the lock held
from item to item, the wake batch, the clock, the count without the lock.

    python tools/tests/ring_loop_test.py [render_thread.cpp]        (needs a host C++ compiler; skipped without)
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, '..', '..', 'app', 'src')
SOURCE = os.path.join(APP, 'renut_engine', 'gpu', 'backend', 'render_thread.cpp')

TEST = r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <memory>
#include <mutex>
#include <random>
#include <string>
#include <thread>
#include <vector>
#include "renut_engine/gpu/backend/load_word.h"
#include "renut_engine/gpu/backend/wake_once.h"
using renut::gpu::LoadWord;
using namespace renut::gpu::render_thread;
using Clock = std::chrono::steady_clock;
using u32 = uint32_t;
int g_keys[16];
enum { kAddress, kRuns, kHold, kBatch, kBatchClock, kLockfreeDone, kWaiters, kTurns };
int KeyValue(const char *name) {
  const std::string n(name);
  if (n == "blur_renut_render_address_wait") return g_keys[kAddress];
  if (n == "renut_render_hold_state_lock") return g_keys[kHold];
  if (n == "banjo_renut_wake_batch") return g_keys[kBatch];
  if (n == "banjo_renut_batch_clock") return g_keys[kBatchClock];
  if (n == "blur_renut_done_lockfree") return g_keys[kLockfreeDone];
  if (n == "banjo_renut_done_notify_waiters") return g_keys[kWaiters];
  if (n == "renut_ring_run_owner_turns") return g_keys[kTurns];
  if (n == "banjo_renut_ring_spin_us") return 0;
  return n == "banjo_renut_prefetch_next" || n == "renut_wake_once" ? 1 : 16;
}
#define REXCVAR_GET(name) KeyValue(#name)
struct Chain { Chain &range(int, int) { return *this; } Chain &lifecycle(int) { return *this; } };
namespace rex::cvar { struct Lifecycle { static constexpr int kInitOnly = 0; }; }
#define REXCVAR_DEFINE_INT32(name, value, ...) [[maybe_unused]] static Chain reg_##name = Chain()
#define REXCVAR_DEFINE_BOOL(name, value, ...) [[maybe_unused]] static Chain reg_##name = Chain()
#define RGPU_WARN(...) ((void)0)
namespace rex { template <typename F> bool LatchedFlag(std::atomic<int8_t> &, F ask) { static const bool on = ask(); return on; } }
namespace banjo::renut_gpu { int g_ab_off_plain = 0; }
namespace ssasr::host50 { constexpr int N(int n) { return n; } bool On(int) { return true; } }
namespace renut::gpu::census { enum { kRunItem }; struct Scope { explicit Scope(int) {} }; }
namespace renut::gpu::host_batch {
enum { kWakeBatchAll, kWakesDraw, kWakesOther, kWakeTicks };
bool On(int) { return false; } bool CensusOn() { return false; } uint64_t Ticks() { return 0; } void Add(int, uint64_t = 1) {}
}
struct Renderer { std::mutex mutex; } g_state;
Renderer &State() { return g_state; }

// the Switch's address wait: a wake only for a thread that waits, no time limit but the 2 ms slices the wake batch counts on
std::mutex g_address_mutex; std::condition_variable g_address_cv; uint64_t g_address_wakes = 0; int g_address_sleepers = 0;
std::atomic<uint64_t> g_sleeps{0};
void RexSwitchWaitIfEqual(volatile uint32_t *word, uint32_t value, int64_t ns) {
  std::unique_lock lock(g_address_mutex);
  if (reinterpret_cast<std::atomic<uint32_t> *>(const_cast<uint32_t *>(word))->load() != value) return;
  ++g_sleeps; ++g_address_sleepers;
  const uint64_t wakes = g_address_wakes;
  const auto woken = [wakes] { return g_address_wakes != wakes; };
  if (ns <= 2'000'000 || g_keys[kRuns])  // (with draw runs the render thread itself closes one opened as it went to sleep)
    g_address_cv.wait_for(lock, std::chrono::nanoseconds(ns), woken); else g_address_cv.wait(lock, woken);
  --g_address_sleepers;
}
void RexSwitchWakeAddress(volatile uint32_t *, int) {
  std::lock_guard lock(g_address_mutex);
  if (g_address_sleepers) { ++g_address_wakes; g_address_cv.notify_all(); }
}
using Work = std::unique_ptr<std::function<void()>>;
struct Item { Work work; bool locked = true; bool submit_draw = false; uint16_t prefetch1_lines = 0; const void *prefetch[2] = {};
              void (*plain)(void *) = nullptr; void *arg = nullptr; };
void PrefetchItem(const Item &) {}
std::mutex g_mutex; std::condition_variable g_work_cv, g_done_cv;
bool g_render_waiting = false, g_running = true, g_stopping = false;
std::atomic<uint64_t> g_items_done{0};
thread_local bool t_render_thread = false;
constexpr bool g_direct = false;  // port 1800: direct_turn_test.py has that way
template <typename... A> void DirectPlain(A...) {}
template <typename F> void DirectPush(F &&) {}
Clock::duration g_busy{}; Clock::time_point g_item_start{};
constexpr uint32_t kRingRunDraws = 12;
inline uint32_t RingRunLimit() { return 12; }
void WakeSubmitForWait() {}
struct PushHot { bool on = false; uint32_t run_limit = 12; } g_push_hot;
struct PushLook { bool count_apart = true; std::atomic<uintptr_t> run_owner{0}; } g_push_look;  // (ports 1654, 1637)
void DropUsualPush() {}
namespace cold_start { void SetLoopFrame(const void *) {} void AfterWait(long long) {} }  // (port 1562: asks for lines, no more)
inline bool RingRunsReady() { return true; }
@QUEUE@
void PublishRingSlot(RingSlot *slot, uint64_t pos, bool draw);
@STATE@
@LOOP@
void WakeForWaitLocked() {
@WAIT@
@PUSH@
@OWNER@
void RunRingDraws(void *arg) {
  const RingDrawRun &run = *static_cast<const RingDrawRun *>(arg);
  const uint32_t n = uint32_t(run.state.load(std::memory_order_acquire) & kRunCount);
  for (uint32_t i = 0; i < n; ++i) run.fn(run.draw[i].arg);
}
@RUNS@

constexpr int kThreads = 3;
uint64_t g_count = 12000;
uint64_t g_next[kThreads] = {}, g_wrong = 0, g_unlocked = 0;   // the render thread's
std::atomic<int64_t> g_closures{0};
uint64_t g_under_lock = 0;                                      // under State().mutex: any thread's
std::atomic<uint64_t> g_seen[kThreads];
struct Work1 { uint32_t thread; uint64_t number; bool locked; };
void RunOne(void *arg) {
  const Work1 &w = *static_cast<Work1 *>(arg);
  g_wrong += w.number != g_next[w.thread];
  g_next[w.thread] = w.number + 1;
  if (w.locked) { if (g_state.mutex.try_lock()) { ++g_unlocked; g_state.mutex.unlock(); } ++g_under_lock; }
  g_seen[w.thread].store(w.number + 1, std::memory_order_release);
}
// Port 1652: the program's own plain pushes (QueuePlain, QueueWords: an item with its two words in the slot).
std::atomic<bool> g_started{true};
void BeforePush() {}
void Start() {}
void Push(std::function<void()>, bool) { ++g_wrong; }
bool PushRing(Item &&, bool) { ++g_wrong; return false; }
@PLAIN@
void RunWords(void *words) {
  const auto [w, number] = WordsOf(words);
  g_wrong += reinterpret_cast<Work1 *>(uintptr_t(w))->number != number;
  RunOne(reinterpret_cast<Work1 *>(uintptr_t(w)));
}
struct Alive { Alive() { ++g_closures; } Alive(const Alive &) { ++g_closures; } ~Alive() { --g_closures; } };
void PushIt(Work1 *w, int kind) {
  if (kind == 0 && g_ring_runs) {  // a draw, into the open run or a new one (QueuePlainOther's order)
    if (RingRunAppendOpen(&RunOne, w, nullptr, 0, 12) || RingRunAppend(&RunOne, w, nullptr, 0)) return;
  }
  if (kind == 1) return QueuePlain(&RunOne, w);
  if (kind == 3) return QueueWords(&RunWords, uint64_t(uintptr_t(w)), w->number);
  uint64_t pos;
  RingSlot *const slot = ClaimRingSlot(pos);
  if (!slot) { ++g_wrong; return; }
  CloseEarlierRun(pos);
  Item &item = slot->item;
  if (item.work || item.plain) ++g_wrong;  // (the slot was given back with an item in it)
  item.locked = w->locked;
  if (kind == 2) item.work = std::make_unique<std::function<void()>>([w, alive = Alive()] { RunOne(w); });
  else { item.plain = &RunOne; item.arg = w; }
  PublishRingSlot(slot, pos, kind == 0);
}

int main(int argc, char **argv) {
  for (int i = 1; i < argc && i <= 16; ++i) g_keys[i - 1] = std::atoi(argv[i]);
  g_ring = new RingSlot[kRingSlots];
  for (uint64_t i = 0; i < kRingSlots; ++i) g_ring[i].seq.store(i);
  if (g_keys[kRuns]) g_ring_runs = new RingDrawRun[kRingSlots];
  g_push_config.lockfree = true;
  g_accepting = true;  // (Start's)
  g_push_config.wake_batch = WakeBatch();
  g_push_config.batch_look = g_keys[kBatch] > 1;
  g_push_config.store_barrier = g_keys[kBatch] > 1;
  std::thread render([] { t_render_thread = true; RunRing(); });
  std::vector<std::vector<Work1>> work(kThreads, std::vector<Work1>(g_count));
  std::atomic<uint64_t> early{0}; std::atomic<bool> over{false};
  std::vector<std::thread> threads;
  for (int t = 0; t < kThreads; ++t)
    threads.emplace_back([&, t] {
      std::minstd_rand r(91 + t);
      for (uint64_t i = 0; i < g_count;) {
        const uint64_t burst = std::min<uint64_t>(g_count - i, 1 + r() % (r() % 6 ? 12 : 200));
        const int kinds = 1 + int(r() % 4);
        for (uint64_t k = 0; k < burst; ++k, ++i) {
          const int kind = int(r() % kinds) % 4;  // 0 a draw, 1 plain, 2 a closure, 3 plain without the lock
          work[t][i] = {uint32_t(t), i, kind == 0 || kind == 1 || (kind == 2 && r() % 2)};
          PushIt(&work[t][i], kind);
        }
        const uint32_t then = r() % 8;
        if (then == 0) std::this_thread::sleep_for(std::chrono::microseconds(r() % 400));
        else if (then == 1) { std::lock_guard lock(g_state.mutex); ++g_under_lock; }
        else if (then == 2) {  // Drain's wait: for everything claimed so far
          std::unique_lock lock(g_mutex);
          const uint64_t target = g_enqueue.load(std::memory_order_seq_cst);
          WakeForWaitLocked();
          ++g_done_waiters; ++g_work_waiters;
          g_done_cv.wait(lock, [target] { return g_items_done.load() >= target || !g_running; });
          --g_work_waiters; --g_done_waiters;
          lock.unlock();
          if (g_seen[t].load(std::memory_order_acquire) != i) ++early;
        }
      }
    });
  std::thread watch([&] {
    for (int i = 0; i < 400 && !over; ++i) std::this_thread::sleep_for(std::chrono::milliseconds(100));
    if (!over) {
      std::printf("FAIL: stands still: %llu taken of %llu claimed\n", (unsigned long long)g_dequeue.load(), (unsigned long long)g_enqueue.load());
      std::fflush(stdout); std::_Exit(3);
    }
  });
  for (auto &t : threads) t.join();
  { std::lock_guard lock(g_mutex); g_stopping = true; g_stop_flag.store(true, std::memory_order_release); }  // Stop's steps
  g_accepting.store(false, std::memory_order_seq_cst);
  if (AddressWakeOn()) WakeRenderAddress();
  g_work_cv.notify_all(); g_done_cv.notify_all();
  render.join();
  over = true; watch.join();
  uint64_t run = 0;
  for (int t = 0; t < kThreads; ++t) run += g_next[t];
  const bool ok = run == kThreads * g_count && !g_wrong && !g_unlocked && !early && !g_closures && !g_running &&
                  g_items_done.load() == g_enqueue.load() && g_dequeue.load() == g_enqueue.load();
  std::printf("%s: %llu of %llu run, %llu out of order, %llu without the lock, %llu waits over too early, %lld closures left, %llu items in "
              "%llu groups, %llu sleeps\n", ok ? "ok" : "FAIL", (unsigned long long)run, (unsigned long long)(kThreads * g_count),
              (unsigned long long)g_wrong, (unsigned long long)g_unlocked, (unsigned long long)early.load(), (long long)g_closures.load(),
              (unsigned long long)g_items_done.load(), (unsigned long long)g_backlog_runs, (unsigned long long)g_sleeps.load());
  return ok ? 0 : 1;
}
'''


def part(text, start, *ends):
    i = text.index(start)
    return text[i:min(text.index(e, i + len(start)) for e in ends if text.find(e, i + len(start)) >= 0)]


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe', r'C:\Program Files\LLVM\bin\clang++.exe') if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    text = open(sys.argv[1] if len(sys.argv) > 1 else SOURCE, encoding='utf-8').read().replace('\r\n', '\n')
    header = open(os.path.join(os.path.dirname(SOURCE), 'render_thread.h'), encoding='utf-8').read().replace('\r\n', '\n')
    switch = lambda s: s.replace('#if defined(__SWITCH__)\n', '#if 1  // (the Switch\'s way, with the stand-ins above)\n')
    queue = switch(part(text, 'struct alignas(64) FenceLine {', '// ---------------------------------------------------------------------------\n'))
    queue = queue.replace('constexpr uint64_t kRingSlots = uint64_t(1) << 14;', 'constexpr uint64_t kRingSlots = 64;')
    assert 'kRingSlots = 64;' in queue
    loop = switch(part(text, 'void Execute(Item &item) {', '// The queue under g_mutex (dishonored_renut_lockfree_queue off). Port 1417', '\nvoid Run() {'))
    parts = {
        'QUEUE': queue,
        'STATE': part(text, 'constexpr uint64_t kRunClosed', 'std::once_flag g_start_once;').replace('REXCVAR_GET(renut_ring_draw_runs)', '1'),
        'LOOP': loop,
        'WAIT': part(text, 'void WakeForWaitLocked() {\n', '\n}\n')[len('void WakeForWaitLocked() {\n'):] + '\n}\n',
        'PUSH': part(text, '[[gnu::cold, gnu::noinline]] bool RingFullWait() {', '// pgr4-nx (2026-12-08, A/B 530): see renut_ring_draw_runs.\ninline uintptr_t'),
        'OWNER': part(text, 'inline uintptr_t ThreadKey()', "// A run's draws, run as one item"),
        'RUNS': part(text, 'void RunRingNothing(', 'template <typename Fill>\n[[gnu::hot]] bool PushRingWith'),
        'PLAIN': 'constexpr uint16_t kItemWords = 0xFFFE;\n' + part(header, 'struct TwoWords {', '// What a push queues first') +
                 part(text, 'template <typename Fill>\n[[gnu::always_inline]] inline bool PushSlotWith', '\n}\n') + '\n}\n' +
                 part(text, 'template <typename Fill>\n[[gnu::cold, gnu::noinline]] void RunHere', '\n}\n') + '\n}\n' +
                 part(text, '// (With the submit worker: PushItem\'s way.)', '\nvoid QueueHeld()'),
    }
    program = TEST
    for k, v in parts.items():
        program = program.replace('@%s@' % k, v)
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(src, 'w', encoding='utf-8').write(program)
        extra = ['-static'] if os.name == 'nt' else ['-pthread']
        env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
        r = subprocess.run([cxx, '-std=c++20', '-O2', '-w', '-I', APP, '-o', exe, src, *extra], capture_output=True, text=True, env=env)
        if r.returncode:
            print(r.stderr[:5000])
            return 1
        #        address runs hold batch clock lockfree waiters turns
        # (the drawing thread changes while it is held up: port 1296, which ring_draw_runs_test.py tests, makes that right)
        for keys in ('1 1 1 16 1 1 1 16', '1 0 1 1 1 1 1 16', '0 1 1 16 1 1 1 16', '0 0 1 1 1 1 1 16', '1 1 0 16 0 0 0 0', '0 0 0 16 0 0 1 1',
                     '1 1 1 1 1 1 1 1', '1 0 1 16 1 1 0 16'):
            p = subprocess.run([exe, *keys.split()], capture_output=True, text=True, timeout=120, env=env)
            print('%-18s %s' % (keys, p.stdout.strip() or 'exit %d' % p.returncode))
            bad += p.returncode != 0
    print('FAIL' if bad else 'PASS')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
