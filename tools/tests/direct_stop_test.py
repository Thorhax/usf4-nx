#!/usr/bin/env python3
"""Port 1822: a game's thread suspends another one in the direct mode (backend/render_thread.cpp, StopOutside; rex::system::XThread::Suspend's hook).

1. A model with real threads that Windows stops at any instruction (SuspendThread): five threads draw (the turn, then the renderer's lock),
   leave items with each other and take the lock without the turn; a sixth stops one of them, does work of its own that must be finished
   (DirectFinish), and lets it go on. With the turn and the locks taken around the stop it never waits for the stopped thread; stopped at
   once, as it was, it has to be seen to hang. Counted apart: nobody is stopped yet and the turn is not got although the others draw on
   (Turn::Take was starved so); and nobody is stopped and nothing moves at all, which is the PC's load and no fault.
   Port 1876: the drawing side's locks too. StopOutside, ChainMutex and TryHoldDrawLocks are the program's own text; the threads draw under the draws'
   lock with every way it is taken (alone, with the turn in one word, let go with it), hold clears, keep waiting draws and a twin, and now and then wait
   for the turn with the draws' lock in hand; the sixth draws itself while the other one stands. With the one-word locks, with the library's (host50 #13
   off), with a render thread (no turn, no renderer's lock), and by a caller that has the draws' lock itself; without the draws' locks it must hang.
2. The console's own trap: a kernel lock is handed to a waiting thread although it is stopped. RexSwitchPausedInLockWait knows such a wait by the
   svc instruction behind which the thread stands: the numbers, the registers and the places are read out of libnx.
3. The sources: what the hook takes and in which order, that nothing is counted twice when a stop is tried again, and that Suspend without a
   hook is what it was."""
import pathlib, re, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
CPP = r'''
#include "renut_engine/gpu/backend/direct_turn.h"
#include <windows.h>
#include <timeapi.h>
#include <cstdio>
#include <cstring>
#include <functional>
using namespace renut::gpu;
using namespace renut::gpu::direct;
using Clock = std::chrono::steady_clock;
using u32 = uint32_t;
bool g_one_word = true;  // (ssasr_renut_host50's #13)
namespace ssasr::host50 { bool On(int) { return g_one_word; } }
@CHAIN@
struct { ChainMutex mutex{0}; } g_delta;
ChainMutex g_held_clears_mutex{1}, g_deferred_mutex{2};
std::mutex g_twin_mutex;
bool g_draw_locks = true;  // (false: as before port 1876)
namespace program {
@HOLD@
}
bool TryHoldDrawLocks() { return !g_draw_locks || program::TryHoldDrawLocks(); }
void LetDrawLocksGo() { if (g_draw_locks) program::LetDrawLocksGo(); }
struct Item { std::function<void()> work; };
Turn<Item> turn;
struct { std::mutex mutex; } g_state;
auto &State() { return g_state; }
std::mutex &state = g_state.mutex, g_mutex;
Turn<Item> &g_turn = turn;
bool g_direct = true;
Key ThisThread() { return ThisThreadKey(); }
std::atomic<uint64_t> steps{0};  // of the one that stops the others
std::atomic<bool> stopped{false};
void Run(Item &i) { std::lock_guard lock(state); i.work(); }
void Sweep(Key me) { while (turn.Left() && turn.Try(me)) { turn.RunLeft(Run); turn.Done(); } }
void Push(Key me, std::function<void()> f) {
  Item item{std::move(f)};
  if (!turn.Try(me)) { turn.Leave(std::move(item)); if (!turn.Mine(me)) Sweep(me); return; }
  if (turn.Left()) turn.RunLeft(Run);
  Run(item);
  if (turn.Left()) turn.RunLeft(Run);
  turn.Done();
  if (turn.Left()) Sweep(me);
}
[[gnu::noinline]] void DirectSweep(Key me);
@STOP@
void DirectSweep(Key me) { Sweep(me); }
void Finish(Key me) { turn.Take(me, LendToHolder); turn.RunLeft(Run); turn.Done(); Sweep(me); }
uint64_t late = 0;  // threads stopped as they stood, after kStopTime
bool was_late = false;
void Stop(HANDLE h) {  // threading_win.cpp's Suspend
  stopped = true;
  SuspendThread(h);
  CONTEXT c; c.ContextFlags = CONTEXT_CONTROL; GetThreadContext(h, &c);
}
void StopSafely(HANDLE h) {
  was_late = false;
  StopOutside([](void *arg, bool last, const void *taken) {
    if ((taken != nullptr) != g_direct) std::abort();  // (the fences' lock is named where it is held)
    Stop(static_cast<HANDLE>(arg));
    late += last, was_late = last;
    return true;
  }, h);
}
void Spin(uint32_t n) { for (uint32_t i = 0; i < n; ++i) std::atomic_signal_fence(std::memory_order_seq_cst); }
// Port 1876: each lock held by another thread in turn: not got, and none of the others is kept; got when all are free, and free again behind it.
uint32_t OneTaken() {
  uint32_t wrong = 0;
  ChainMutex *const chain[3] = {&g_delta.mutex, &g_held_clears_mutex, &g_deferred_mutex};
  const auto free = [&](int i) { const bool got = i < 3 ? chain[i]->TryLock() : g_twin_mutex.try_lock(); if (got) i < 3 ? chain[i]->unlock() : g_twin_mutex.unlock(); return got; };
  for (int taken = 0; taken < 5; ++taken) {  // (4: none)
    std::atomic<int> step{0};
    std::thread holder([&] {
      if (taken < 3) chain[taken]->lock(); else if (taken == 3) g_twin_mutex.lock();
      step = 1;
      while (step != 2) std::this_thread::yield();
      if (taken < 3) chain[taken]->unlock(); else if (taken == 3) g_twin_mutex.unlock();
    });
    while (step != 1) std::this_thread::yield();
    const bool got = program::TryHoldDrawLocks();
    wrong += got != (taken == 4);
    std::thread([&] { for (int i = 0; i < 4; ++i) wrong += free(i) != (!got && i != taken); }).join();
    if (got) program::LetDrawLocksGo();
    step = 2;
    holder.join();
    for (int i = 0; i < 4; ++i) wrong += !free(i);
  }
  return wrong;
}
int main(int argc, char **argv) {
  const char *const how = argc < 2 ? "" : argv[1];
  const bool safe = std::strcmp(how, "at once") != 0;
  g_one_word = std::strcmp(how, "library") != 0;
  g_direct = std::strcmp(how, "render thread") != 0;
  g_draw_locks = std::strcmp(how, "without") != 0;
  const bool fails = !safe || !g_draw_locks;  // (it has to hang)
  constexpr int kThreads = 5;
  const int rounds = fails ? 400 : 700;
  for (ChainMutex *m : {&g_delta.mutex, &g_held_clears_mutex, &g_deferred_mutex}) m->fast_ = g_one_word;
  turn.Attach(g_delta.mutex.door.who);
  if (const uint32_t wrong = OneTaken()) { std::printf("%u wrong with one lock taken\n", wrong); return 1; }
  timeBeginPeriod(1);  // (a sleep of 50 us is one of 15 ms otherwise)
  static std::atomic<bool> over{false};
  static std::atomic<uint64_t> done{0};
  uint64_t pushed[kThreads] = {};
  static std::atomic<DWORD> ids[kThreads];
  HANDLE handles[kThreads];
  std::thread threads[kThreads];
  // Nothing of the heap in the workers' loop: a thread stopped inside malloc is another matter (as in the mode with a render thread).
  for (int t = 0; t < kThreads; ++t) {
    ids[t] = 0;
    threads[t] = std::thread([t, &pushed] {
      ids[t] = GetCurrentThreadId();
      const Key me = ThisThread();
      uint32_t r = 77u * uint32_t(t + 1);
      Door &door = g_delta.mutex.door;
      while (!over.load(std::memory_order_relaxed)) {
        r = r * 1664525u + 1013904223u;
        const uint32_t way = r >> 20 & 15;
        if (way < 6) {  // port 1876: a held draw: its record under the draws' lock, then the list under the turn
          if (way < 2 && g_one_word && g_direct) {
            if (door.TryBoth(me)) { ChainMutex::BothHold lock(g_delta.mutex); Spin(r >> 24); ++pushed[t]; done.fetch_add(1, std::memory_order_relaxed); }
          } else if (way < 4 && g_one_word) {
            ChainMutex::HeldHold lock(g_delta.mutex);
            Spin(r >> 24);
            if (g_direct && turn.TryShort(me)) lock.turn = turn.ShortWord();
          } else {
            const ChainMutex::Hold lock(g_delta.mutex, way == 5);
            Spin(r >> 24);
            if (way == 4) { const ChainMutex::Hold waiting(g_deferred_mutex); Spin(r >> 26); }
            if (way == 5 && (r >> 10 & 15) == 0 && g_direct) { turn.Take(me, LendToHolder); Spin(64); turn.Done(); }  // (FinishHeld)
          }
        } else if (way < 8) {  // a clear, with a twin that was held, or the other way round
          if (way == 6) { const ChainMutex::Hold lock(g_held_clears_mutex, true); std::lock_guard twin(g_twin_mutex); Spin(r >> 24); }
          else { std::lock_guard twin(g_twin_mutex); Spin(r >> 24); }
        } else if (g_direct && turn.Try(me)) {  // a draw (BeginDirect, EndDirect)
          if (turn.Left()) turn.RunLeft(Run);
          { std::lock_guard lock(state); Spin(r >> 24); done.fetch_add(1, std::memory_order_relaxed); }
          turn.Done();
          if (turn.Left()) Sweep(me);
          ++pushed[t];
        } else if (g_direct && (r >> 8 & 7) == 0) {
          std::lock_guard lock(state);  // a texture made
          Spin(r >> 26);
        }
        Spin((r >> 12 & 4095) * 3);  // (the game's own code: the turn is free most of the time)
      }
    });
    while (!ids[t].load()) std::this_thread::yield();
    handles[t] = OpenThread(THREAD_ALL_ACCESS, FALSE, ids[t].load());
  }
  std::atomic<int> stopped_one{-1};
  uint64_t hangs = 0, starved = 0, loaded = 0;
  std::atomic<bool> finished{false};
  std::thread watch([&] {  // whoever stands still for 200 ms: the stopped thread is let go, and that is a fault
    uint64_t seen = steps.load(), drawn = done.load();
    auto since = Clock::now();
    while (!finished.load()) {
      std::this_thread::sleep_for(std::chrono::milliseconds(5));
      const uint64_t now = steps.load();
      if (now != seen) { seen = now; since = Clock::now(); drawn = done.load(); continue; }
      if (Clock::now() - since > std::chrono::milliseconds(200)) {
        ++(stopped ? hangs : done.load() - drawn > 1000 ? starved : loaded);
        if (const int t = stopped_one.load(); t >= 0 && stopped) ResumeThread(handles[t]);
        since = Clock::now();
        drawn = done.load();
      }
    }
  });
  const Key me = ThisThread();
  uint32_t r = 5, wrong = 0;
  if (safe && g_draw_locks) {  // a caller that has the draws' lock itself: later, but it comes back
    const std::unique_lock<ChainMutex> mine(g_delta.mutex);
    stopped_one = 0;
    const auto from = Clock::now();
    StopSafely(handles[0]);
    if (!was_late || Clock::now() - from < kStopTime) ++wrong;
    late = 0, stopped_one = -1, stopped = false;
    ResumeThread(handles[0]);
    ++steps;
  }
  for (int n = 0; n < rounds; ++n) {
    r = r * 1664525u + 1013904223u;
    const int t = int((r >> 16) % kThreads);
    Spin(r >> 20);
    stopped_one = t;
    if (safe) StopSafely(handles[t]); else Stop(handles[t]);
    if (!safe || !was_late) {  // (one stopped as it stood may have anything: this PC's load)
      { std::lock_guard lock(g_delta.mutex); std::lock_guard waiting(g_deferred_mutex); }
      { std::lock_guard clears(g_held_clears_mutex); std::lock_guard twin(g_twin_mutex); }
      if (g_direct) {
        bool ran = false;
        Push(me, [&ran] { ran = true; });
        Finish(me);
        { std::lock_guard lock(state); }
        if (!ran) ++wrong;
      }
    }
    stopped_one = -1;
    stopped = false;
    ResumeThread(handles[t]);
    ++steps;
    if (fails && hangs >= 3) break;
  }
  finished = true;
  watch.join();
  over = true;
  for (int t = 0; t < kThreads; ++t) while (ResumeThread(handles[t]) > 1) {}
  for (auto &t : threads) t.join();
  uint64_t all = 0;
  for (uint64_t p : pushed) all += p;
  std::printf("%s: %llu hangs, %llu times starved, %llu times nothing moved, %u not finished, %llu draws (%llu done), %llu tries again, %llu stopped as they stood\n",
              *how ? how : "with the turn and the locks", (unsigned long long)hangs, (unsigned long long)starved,
              (unsigned long long)loaded, wrong, (unsigned long long)all, (unsigned long long)done.load(), (unsigned long long)g_stops_again.load(), (unsigned long long)late);
  // (late: with the library's locks Windows wakes a waiter at a raised priority, which on a loaded PC puts the lock's holder off its core for 20 ms and more)
  return hangs || starved || wrong || all != done.load() || (g_one_word && late > uint64_t(rounds / 20)) ? 1 : 0;
}
'''


def fail(why):
    print('FAIL:', why)
    sys.exit(1)


def body(text, start):
    t = text[text.index(start):]
    return t[:t.index('\n}\n')]


def in_order(what, text, *pieces):
    at = -1
    for p in pieces:
        n = text.find(p, at + 1)
        if n < 0:
            fail('%s: no %r there, or not in this place' % (what, p))
        at = n


def sources():
    rt = (ROOT / 'app/src/renut_engine/gpu/backend/render_thread.cpp').read_text(encoding='utf-8')
    xt = (ROOT / 'sdk/src/system/xthread.cpp').read_text(encoding='utf-8')
    win = (ROOT / 'sdk/src/core/threading_win.cpp').read_text(encoding='utf-8')
    in_order('StopOutside', body(rt, '[[gnu::cold]] void StopOutside('), 'g_turn.Mine(me)', 'g_turn.Take(me, LendToHolder);', '= TryHoldDrawLocks();', 'if (draws || last) {',
             'state(State().mutex, std::defer_lock);', 'fences(g_mutex, std::defer_lock);', 'if (direct) {', 'state.lock();', 'fences.lock();', 'g_turn.HoldLeft();', 'stop(arg, last,',
             '\n    }\n    if (draws)\n      LetDrawLocksGo();\n    g_turn.Done();\n    DirectSweep(me);')
    in_order('Start', body(rt, '\nvoid Start() {'), 'StartDirect();', 'return;', 'if (REXCVAR_GET(renut_direct_safe_suspend))', 'SetGuestSuspendHook(&StopOutside);', 'g_running = true;')
    # (port 1876: every lock of the draws' side there is; one more has to go into TryHoldDrawLocks)
    q = (ROOT / 'app/src/renut_engine/gpu/backend/queued.cpp').read_text(encoding='utf-8')
    if len(re.findall(r'^\s*(?:constinit )?ChainMutex \w+\{\d\};', q, re.M)) != 3 or body(q, 'bool TryHoldDrawLocks() {').count('.TryLock()') != 3:
        fail('the draws\' locks are others than TryHoldDrawLocks takes')
    in_order('StartDirect', body(rt, '[[gnu::cold]] void StartDirect('), 'renut_direct_safe_suspend', 'SetGuestSuspendHook(&StopOutside)', 'g_direct = true;')
    in_order('the fence waits', body(rt, 'bool WaitForFenceProgressFrom('), 'g_stops_wanted', 'lock.unlock();', 'sleep_for', 'return true;', 'g_done_cv.wait_for')
    if rt.count('g_stops_wanted.fetch_add') != 1 or rt.count('g_stops_wanted.fetch_sub') != 1:
        fail('g_stops_wanted has to go up and down once each')
    in_order('StopHooked', body(xt, 'bool StopHooked('), 'if (!s.counted)', 's.counted = true;', 'CountSuspend(', 'else if (!s.thread->SuspendStands())', 's.host->Suspend(',
             '!last && !s.again', 'RexSwitchPausedInLockWait(', 's.host->Resume(', 'return false;', 'return true;')
    if body(xt, 'bool StopHooked(').count('CountSuspend(') != 1:
        fail('the guest\'s count goes up once a Suspend')
    in_order('Suspend', body(xt, 'X_STATUS XThread::Suspend('), 'hook && Current() != this', 'hook(&StopHooked', 'CountSuspend(out_suspend_count, &status)', 'thread_->Suspend(')
    in_order('Windows', win[win.index('bool Suspend(uint32_t* out_previous_suspend_count = nullptr) override'):], 'SuspendThread(handle_)', 'GetThreadContext(handle_')


def libnx():
    sw = (ROOT / 'sdk/src/core/threading_switch.cpp').read_text(encoding='utf-8')
    b = body(sw, 'int RexSwitchPausedInLockWait(')
    if '0x1Au << 5' not in b or '0x1Cu << 5' not in b or 'cpu_gprs[0].x' not in b or '0xD4000001u' not in b:
        fail('RexSwitchPausedInLockWait has other numbers than this test')
    objdump = pathlib.Path('C:/devkitPro/devkitA64/bin/aarch64-none-elf-objdump.exe')
    lib = pathlib.Path('C:/devkitPro/libnx/lib/libnx.a')
    if not objdump.exists() or not lib.exists():
        print('(no devkitPro here: libnx not read)')
        return
    out = subprocess.run([str(objdump), '-d', '--no-show-raw-insn', str(lib)], capture_output=True, text=True).stdout
    raw = subprocess.run([str(objdump), '-d', str(lib)], capture_output=True, text=True).stdout
    for name, number in (('svcArbitrateLock', 0x1A), ('svcWaitProcessWideKeyAtomic', 0x1C)):
        t = out[out.index('<%s>:' % name):].split('\n')
        first = t[1].split(':', 1)[1].split()
        if first[0] != 'svc' or int(first[1].strip('#'), 16) != number:
            fail('%s no longer begins with its svc: %s' % (name, t[1]))  # (so the registers are the function's own arguments)
        r = raw[raw.index('<%s>:' % name):].split('\n')[1].split(':', 1)[1].split()[0]
        if int(r, 16) != (0xD4000001 | number << 5):
            fail('%s: the word is %s' % (name, r))
    m = out[out.index('<mutexLock>:'):]
    if 'svcArbitrateLock' not in m[:m.index('\n\n')]:
        fail('mutexLock waits another way')
    print('libnx: a taken lock and a condition wait as RexSwitchPausedInLockWait expects them')


def main():
    sources()
    libnx()
    if sys.platform != 'win32' or not shutil.which('clang++'):
        print('ok (the model needs Windows and clang++)')
        return
    q = (ROOT / 'app/src/renut_engine/gpu/backend/queued.cpp').read_text(encoding='utf-8')
    rt = (ROOT / 'app/src/renut_engine/gpu/backend/render_thread.cpp').read_text(encoding='utf-8')
    chain = q[q.index('std::mutex g_lock_fallbacks[3];'):q.index('\nstruct DeferredDraw {')]
    hold = body(q, 'bool TryHoldDrawLocks() {') + '\n}\n' + body(q, 'void LetDrawLocksGo() {') + '\n}\n'
    stop = rt[rt.index('constexpr std::chrono::milliseconds kStopTime'):rt.index('[[gnu::cold]] void StartDirect() {')]
    text = CPP.replace('@CHAIN@', chain).replace('@HOLD@', hold).replace('@STOP@', stop)
    with tempfile.TemporaryDirectory() as d:
        c = pathlib.Path(d) / 't.cpp'; c.write_text(text, encoding='utf-8'); exe = pathlib.Path(d) / 't.exe'
        subprocess.run(['clang++', '-std=c++20', '-O2', '-static', '-I', str(ROOT / 'app/src'), str(c), '-o', str(exe), '-lwinmm'], check=True)
        for how in ([], ['library'], ['render thread']):
            r = subprocess.run([str(exe)] + how, capture_output=True, text=True, timeout=120)
            print(r.stdout.strip())
            if r.returncode:
                fail('a stopped thread held the others up, or the turn was not got')
        for how in ('at once', 'without'):
            b = subprocess.run([str(exe), how], capture_output=True, text=True, timeout=120)
            print(b.stdout.strip())
            if not re.search(r': [1-9]\d* hangs', b.stdout):
                fail('the way without the hook, or without the draws\' locks, was not seen to hang')
    print('ok')


main()
