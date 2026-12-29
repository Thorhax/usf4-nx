#!/usr/bin/env python3
"""Port 1823 (renut_direct_batch): draws held and run in rows without a render thread (backend/direct_batch.h with direct_turn.h).

1. Six threads with the program's own two headers, in the form render_thread.cpp has (HoldDraw, DirectPush, RunWaiting, DirectSweep,
   DirectFinish, BeginDirect, DirectRunHeld). Every thread draws; now and then it pushes something else, makes a draw straight away, asks for all to
   be done, or hands a number to another thread, whose next push then has to find the draws of the first one done. Checked: every draw runs once,
   one at a time and under the renderer's lock, each thread's draws and items in their order, nothing that was pushed later runs before a held
   draw (port 1825: put there in a short hold of the turn, which looks at nothing behind it), what a draw pushes itself runs behind its row, the row's length (it changes as an A/B's halves do) is never passed, the lock is
   given back at least every 16 draws, each draw's lines are asked for before it runs, and at the end nothing is left.
2. The same with a holder that does not run the held draws first has to be noticed.
   Rounds of two threads: one puts a few draws into the list, the other pushes an item meanwhile, and both wait for it: nobody pushes any more,
   so it must be done already. Port 1871 (renut_direct_one_word): every thread's draws are put there under the drawing side's lock too, half of them with
   both locks by one exchange (Door::TryBoth), and now and then one has what is held run in the middle of that hold (FinishWithin); what that lock
   guards must come out whole. With an exchange that looks at one of the two alone it does not, and that shows. With a leaver that takes a short hold for a usual one (Try for TryPast), items are stranded, and that shows. In each round the other thread waits until the
   last draw's hold has begun, so that most pushes meet it and the others come just behind it.
3. The sources: every place that takes the turn to do something runs the held draws first, and which draws are held."""
import pathlib, re, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
GPU = ROOT / 'app/src/renut_engine/gpu'
CPP = r'''
#include "renut_engine/gpu/backend/direct_batch.h"
#include "renut_engine/gpu/backend/direct_turn.h"
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <thread>
using namespace renut::gpu::direct;
struct Item { std::function<void()> work; };
Turn<Item> turn;
Door door;                            // the drawing side's lock, and the turn's word beside it
HeldDraws held;
std::mutex state;                     // State().mutex
std::atomic<uint32_t> most{32};       // PushLook::hold
bool first = true;                    // (false: broken on purpose)
std::atomic<int> inside{0}, faults{0};
std::atomic<uint64_t> rows{0}, full{0}, in_rows{0};
int in_lock = 0;                      // draws in this hold of the lock (the holder's)
const void *asked[2] = {};            // the last two draws whose lines were asked for: this one's, and the next one's already
std::mutex said_lock; std::vector<const char *> said;
void Fault(const char *what) {  // (each kind once)
  ++faults;
  std::lock_guard lock(said_lock);
  if (std::find(said.begin(), said.end(), what) != said.end()) return;
  said.push_back(what); std::printf("FAIL: %s\n", what); std::fflush(stdout);
}

struct Draw { uint32_t thread; uint64_t number; uint32_t nested; };
constexpr int kThreads = 6, kSteps = 150000;
struct alignas(64) Lane { uint64_t next = 0; std::atomic<uint64_t> done{0}; std::atomic<uint64_t> told{0}; uint64_t nested_due = 0, nested_done = 0; };
Lane lanes[kThreads];
void Push(uintptr_t me, std::function<void()> f);
void Ran(uint32_t t, uint64_t n) {
  if (lanes[t].next != n) Fault("a thread's order");
  lanes[t].next = n + 1;
  lanes[t].done.store(n + 1, std::memory_order_release);
}
uintptr_t Holder() { for (uintptr_t k = 2; k <= 2 * kThreads; k += 2) if (turn.Mine(k)) return k; return 0; }
bool in_row = false;
void RunDraw(void *arg) {
  Draw *const d = static_cast<Draw *>(arg);
  if (inside.fetch_add(1) != 0) Fault("two at once");
  if (state.try_lock()) { state.unlock(); Fault("a draw without the renderer's lock"); }
  if (in_row && asked[0] != d && asked[1] != d) Fault("its lines were not asked for");
  if (++in_lock > int(HeldDraws::kAtOnce)) Fault("the lock held too long");
  Ran(d->thread, d->number);
  if (d->nested) {  // a draw that pushes: behind the row, not inside it
    ++lanes[d->thread].nested_due;
    const uint32_t t = d->thread;
    Push(Holder(), [t] { if (in_row) Fault("pushed by a draw, run inside its row"); ++lanes[t].nested_done; });
  }
  delete d;
  inside.fetch_sub(1);
}
void Run(Item &i) {
  std::lock_guard lock(state);
  in_lock = 0;
  i.work();
}
void RunHeld() {
  const uint32_t n = turn.spent.held;
  if (n > HeldDraws::kMost) Fault("more than fit");
  ++rows, in_rows += n;
  asked[0] = asked[1] = nullptr;
  in_row = true;
  held.Run(turn.spent.held, [] { in_lock = 0; return std::unique_lock(state); }, [](const HeldDraw &d) { asked[0] = std::exchange(asked[1], d.arg); });
  in_row = false;
}
void RunWaiting() {
  if (turn.spent.held && first) RunHeld();
  if (turn.LeftHere()) turn.RunLeft(Run);
}
int linger = 0;                       // (Rounds: a round's number: the other thread pushes during this short hold, or just behind it)
std::atomic<int> here{0};
bool past = true;                     // (false: broken on purpose, another way)
void Sweep(uintptr_t me) { while (turn.Left() && (past ? turn.TryPast(me) : turn.Try(me))) { RunWaiting(); turn.Done(); } }
void Leave(uintptr_t me, Item &&item) { turn.Leave(std::move(item)); if (!turn.Mine(me)) Sweep(me); }
void Push(uintptr_t me, std::function<void()> f) {
  Item item{std::move(f)};
  if (!turn.Try(me)) return Leave(me, std::move(item));
  if (turn.Waiting()) RunWaiting();
  Run(item);
  if (turn.LeftHere()) turn.RunLeft(Run);
  turn.Done();
  if (turn.Left()) Sweep(me);
}
void Hold(uintptr_t me, Draw *d) {
  if (!turn.TryShort(me)) return Leave(me, Item{[d] { RunDraw(d); }});
  const bool behind = turn.LeftHere();
  if (linger) {
    here.store(linger);
    for (volatile int k = linger % 199; k > 0; k = k - 1) {}
  }
  if (behind) { turn.Stay(me); RunWaiting(); }
  const uint32_t m = most.load(std::memory_order_relaxed);
  if (held.Put(turn.spent.held, {&RunDraw, d, nullptr, 0}, m)) { turn.Stay(me); ++full; if (first) RunWaiting(); else RunHeld(); }
  else {
    if (turn.spent.held >= m) Fault("a row longer than asked");
    if (!behind) {
      if (d->number % 3) return turn.DoneShort();
      std::atomic<Key> *const word = turn.ShortWord();  // port 1818: by whoever called
      renut::gpu::direct::BeforeRelease();
      return word->store(0, std::memory_order_relaxed);
    }
  }
  turn.Done();
  if (turn.Left()) Sweep(me);
}
// Port 1871: under the drawing side's lock, as queued.cpp's QueuePlainHeld (both at once) or QueueHeldApart (one after the other).
int one_word = 1;                     // (2: broken on purpose, a third way)
std::atomic<int> in_chain{0};
uint64_t chain_draws = 0;             // (plain words: the lock's)
std::atomic<uint64_t> at_once{0}, within{0}, asked_for{0}, undone{0};
void Chain() { if (in_chain.fetch_add(1) != 0) Fault("two with the drawing side's lock"); ++chain_draws; in_chain.fetch_sub(1); }
bool TryBoth(uintptr_t me) {
  if (one_word < 2) return door.TryBoth(Key(me));
  if (door.who.load(std::memory_order_relaxed) || door.flag.exchange(true, std::memory_order_acquire)) return false;
  door.who.store(Key(me) | kShort, std::memory_order_seq_cst);
  return true;
}
void HoldHere(uintptr_t me, Draw *d) {
  asked_for.fetch_add(1, std::memory_order_relaxed);
  if (d->number % 2 && TryBoth(me)) {
    Chain();
    if (!turn.LeftHere()) {
      at_once.fetch_add(1, std::memory_order_relaxed);
      if (d->number % 61 == 7) {  // FinishHeld, by the marks' check
        within.fetch_add(1, std::memory_order_relaxed);
        if (!turn.MineShort(me)) Fault("the turn is not this thread's any more");
        do { turn.Stay(me); RunWaiting(); turn.Shorten(me); } while (turn.Left());
      }
      if (linger) {
        here.store(linger);
        for (volatile int k = linger % 199; k > 0; k = k - 1) {}
      }
      const uint32_t m = most.load(std::memory_order_relaxed);
      if (held.Put(turn.spent.held, {&RunDraw, d, nullptr, 0}, m)) {
        turn.Stay(me); ++full;
        if (first) RunWaiting(); else RunHeld();
        turn.Done();
        if (turn.Left()) Sweep(me);
        return door.flag.store(false, std::memory_order_release);
      }
      if (turn.spent.held >= m) Fault("a row longer than asked");
      return door.LetBothGo();
    }
    door.LetBothGo();
    undone.fetch_add(1, std::memory_order_relaxed);
  }
  while (door.flag.exchange(true, std::memory_order_acquire))
    while (door.flag.load(std::memory_order_relaxed)) std::this_thread::yield();
  Chain();
  Hold(me, d);
  door.flag.store(false, std::memory_order_release);
}
bool AtOnce(uintptr_t me, Draw *d) {  // BeginDirect, the draw, EndDirect
  if (!turn.Try(me)) return false;
  if (turn.Waiting()) RunWaiting();
  { std::lock_guard lock(state); in_lock = 0; RunDraw(d); }
  if (turn.LeftHere()) turn.RunLeft(Run);
  turn.Done();
  if (turn.Left()) Sweep(me);
  return true;
}
void Finish(uintptr_t me) { turn.Take(me); RunWaiting(); turn.Done(); Sweep(me); }
std::atomic<int> hits{0};              // rounds in which the other thread's item met a short hold
void Early(uintptr_t me) { if (!turn.TryPast(me)) return; if (turn.Waiting()) RunWaiting(); turn.Done(); Sweep(me); }

int Rounds(std::atomic<int> rounds) {  // stranded items
  static std::atomic<int> at{0}, ran{0}, pushed{0};
  static std::atomic<uint64_t> numbers{0};
  std::atomic<int> stranded{0};
  most = 512;
  std::thread other([&] {
    for (int n = 1; n <= rounds; ++n) {
      while (at.load() < n) {}
      while (here.load() < n) {}
      for (volatile int k = n % 97; k > 0; k = k - 1) {}
      if (turn.Mine(2 | turn.kShort)) hits.fetch_add(1);
      Push(4, [n] { ran.store(n); });
      pushed.store(n);
      while (at.load() == n) {}
    }
  });
  lanes[0].next = 0;
  uint64_t number = 0;
  for (int n = 1; n <= rounds; ++n) {
    if (!past && stranded) rounds = n;  // (seen: enough; the other thread's count is the same)
    at.store(n);
    for (int k = 0; k < 3; ++k) {
      linger = k == 2 ? n : 0;
      HoldHere(2, new Draw{0, number++, 0});
    }
    here.store(n);
    // The push has returned and this thread's holds are over: an item that has not run now has nobody to run it (no clock in this).
    while (pushed.load() < n) {}
    if (ran.load() < n) { ++stranded; Finish(2); }
    at.store(-n);
    if (n == rounds) {
      here.store(1 << 30);  // (the other thread may have begun one more round)
      at.store(rounds + 1);
    }
  }
  other.join();
  Finish(2);
  return stranded;
}
int main(int argc, char **argv) {
  turn.Attach(door.who);
  if (argc > 1 && argv[1][0] == 'p') past = false;
  if (argc > 1 && argv[1][0] == 'o') one_word = 2, argc = 1;
  if (argc > 1 && (argv[1][0] == 'p' || argv[1][0] == 'r')) {
    const int n = Rounds(past ? 400000 : 3000000);
    std::printf("%d items stranded, %d faults, %d pushes met a short hold\n", n, faults.load(), hits.load());
    if (past && hits.load() < 80000) { std::printf("too few pushes met a short hold\n"); std::fflush(stdout); std::_Exit(1); }
    std::fflush(stdout);
    std::_Exit(n || faults.load());
  }
  first = argc < 2;
  static std::atomic<bool> over{false};
  std::thread halves([] { const uint32_t m[] = {32, 1, 12, 512, 32, 7}; for (int k = 0; !over; ++k) { most = m[k % 6]; std::this_thread::sleep_for(std::chrono::milliseconds(3)); } });
  std::vector<std::thread> threads;
  for (int t = 0; t < kThreads; ++t)
    threads.emplace_back([t] {
      const uintptr_t me = uintptr_t(t + 1) * 2;
      uint32_t r = 98765u * uint32_t(t + 1);
      uint64_t n = 0;
      for (int step = 0; step < (first ? kSteps : 20000); ++step) {
        r = r * 1664525u + 1013904223u;
        const uint32_t what = r >> 16 & 1023;
        if (what < 40) {  // something else
          const uint64_t mine = n++;
          Push(me, [t, mine] { Ran(uint32_t(t), mine); });
        } else if (what < 60) {
          Draw *const d = new Draw{uint32_t(t), n, 0};
          if (AtOnce(me, d)) ++n; else HoldHere(me, new Draw{uint32_t(t), n++, 0}), delete d;
        } else if (what < 64) {
          Finish(me);
          if (lanes[t].done.load() < n) Fault("not finished");
        } else if (what < 70) {
          Early(me);
        } else if (what < 100) {  // told another thread: its push behind that finds these done
          lanes[t].told.store(n, std::memory_order_release);
        } else if (what < 130) {
          const int other = int(r >> 8 & 0xFF) % kThreads;
          const uint64_t told = lanes[other].told.load(std::memory_order_acquire), mine = n++;
          Push(me, [t, other, told, mine] { if (lanes[other].next < told) Fault("before what was there first"); Ran(uint32_t(t), mine); });
        } else {
          HoldHere(me, new Draw{uint32_t(t), n++, (r & 63) == 5});
        }
        if ((r & 1023) == 3) std::this_thread::yield();
      }
      Finish(me);
      if (lanes[t].done.load() < n) Fault("the last ones");
    });
  for (auto &t : threads) t.join();
  over = true;
  halves.join();
  uint64_t due = 0, done = 0, draws = 0;
  for (auto &l : lanes) due += l.nested_due, done += l.nested_done, draws += l.next;
  if (due != done || !due) Fault("the draws' own pushes");
  if (turn.Left() || turn.spent.held) Fault("something is left");
  if (door.flag || door.who || chain_draws != asked_for + undone) Fault("the drawing side's lock");
  if (one_word < 2 && (at_once < 100000 || within < 2000)) Fault("too few with one exchange");
  std::printf("%d faults; %llu draws and items, %llu of them in %llu rows (%llu full), %llu pushed by draws\n", faults.load(), (unsigned long long)draws,
              (unsigned long long)in_rows.load(), (unsigned long long)rows.load(), (unsigned long long)full.load(), (unsigned long long)done);
  std::fflush(stdout);
  std::_Exit(faults.load() != 0);
}
'''


def body(text, start):
    t = text[text.index(start):]
    return t[:t.index('\n}\n')]


def in_order(what, text, *pieces):
    at = -1
    for p in pieces:
        n = text.find(p, at + 1)
        if n < 0:
            print('FAIL: %s: no %r there, or not in this place' % (what, p))
            return 1
        at = n
    return 0


def sources():
    bad = 0
    rt = (GPU / 'backend/render_thread.cpp').read_text(encoding='utf-8')
    q = (GPU / 'backend/queued.cpp').read_text(encoding='utf-8')
    bad += in_order('RunWaiting', body(rt, 'inline void RunWaiting() {'), 'if (g_turn.spent.held)', 'RunHeld();', 'g_turn.LeftHere()', 'g_turn.RunLeft(RunLeft);')
    bad += in_order('DirectSweep', body(rt, '[[gnu::noinline]] void DirectSweep(direct::Key me) {'), 'g_turn.TryPast(me)', 'RunWaiting();', 'g_turn.Done();')
    bad += in_order('DirectPush', body(rt, 'inline void DirectPush(const Fill &fill) {'), 'g_turn.Try(me)', 'g_turn.Waiting()', 'RunWaiting();', 'Execute(item);', 'g_turn.Done();')
    bad += in_order('DirectFinish', body(rt, 'void DirectFinish() {'), 'g_turn.Take(me', 'RunWaiting();', 'g_turn.Done();', 'DirectSweep(me);')
    bad += in_order('BeginDirect', body(rt, 'bool BeginDirect() {'), 'g_turn.Try(', 'g_turn.Waiting()', 'DirectRunWaiting();', 'ChangeLockWord(', 'LockForDirect();')  # (port 1814: the lock in line)
    bad += in_order('DirectRunWaiting', rt, 'void DirectRunWaiting() { RunWaiting(); }')
    bad += in_order('LockForDirect', body(rt, 'void LockForDirect() {'), 'rex::thread::Lock(State().mutex);')
    bad += in_order('HoldShort', body(rt, 'inline Held HoldShort('), 'g_turn.TryShort(me)', 'return Held::kNoTurn;', 'g_turn.LeftHere()',
                    'return Held::kBehind;', 'return g_held.Put(', '? Held::kFull : Held::kIn;')
    bad += in_order('HoldRest', body(rt, 'std::atomic<direct::Key> *HoldRest('), 'case Held::kNoTurn: HoldLeave(fn, arg, me); break;',
                    'case Held::kBehind: HoldBehind(prefetch1, fn, arg, lines, most, me); break;', 'case Held::kFull: HoldFull(me); break;', 'return nullptr;')
    bad += in_order('HoldDraw', body(rt, 'gnu::hot]] void HoldDraw('), '= HoldShort(', 'how != Held::kIn)', 'HoldRest(prefetch1, fn, arg, lines, most, me, how);\n    return;',
                    'g_turn.DoneShort();')
    # Port 1818: a plain draw's; the turn's word goes to the one caller that lets it go: behind the barrier, before its own lock, with nothing in between.
    bad += in_order('HoldPlain', body(rt, 'std::atomic<direct::Key> *HoldPlain('), 'if (!most || !UsualDirect(look))', 'return HoldPlainOther(', '= HoldShort(',
                    'how != Held::kIn)', 'return HoldRest(prefetch1, fn, arg, lines, most, me, how);', 'if (release)', 'return g_turn.ShortWord();', 'g_turn.DoneShort();',
                    'return nullptr;')
    # (the list has room for kMost: no row may be asked to be longer)
    if rt.count('look.hold = uint16_t(HeldMost());') != 1 or 'std::clamp<int32_t>(REXCVAR_GET(renut_direct_batch), 0, direct::HeldDraws::kMost)' not in rt:
        print('FAIL: the length of a row is set somewhere else'); bad += 1
    bad += in_order('HeldHold', body(q, 'inline ~HeldHold() {'), 'if (turn)', 'direct::BeforeRelease();', 'turn->store(0,', 'm_.door.flag.store(false,', 'm_.door.flag.store(false, std::memory_order_release);')
    bad += in_order('QueueHeldApart', body(q, 'void QueueHeldApart('), 'ChainMutex::HeldHold lock(c.mutex);', 'lock.turn = PutHeldDraw<true>(c, draw, 0, 0);\n        return;')
    bad += in_order('PutHeldDraw', body(q, 'inline std::atomic<direct::Key> *PutHeldDraw('), '= WriteHeldDraw<kPlain>(', 'if constexpr (kPlain)\n    return render_thread::HoldPlain(')
    bad += in_order('WriteHeldDraw', body(q, 'inline u32 WriteHeldDraw('), 'g_draw_stream.Commit(end);\n  return delta;')
    # Port 1871: both locks at once: looked at under them, nothing of the draw done when it goes the other way, and the turn given back with the lock, or by
    # whoever runs the full row.
    bad += in_order('QueuePlainHeld', body(q, 'void QueuePlainHeld('), 'LoadWord(look.hold_both)', 'c.mutex.door.TryBoth(me)', 'ChainMutex::BothHold lock(c.mutex);',
                    'LoadWord(c.usual_va) == device_va && HeldLooks(c) && sh.dev_va == device_va && render_thread::HeldMayFollow(look)', 'HeldPlaceFor<true>(', 'WriteHeldDraw<true>(',
                    'if (render_thread::PutHeld(', 'lock.turn_gone = true;', 'render_thread::RunFullRow(me);', 'return;', 'QueueHeldApart(')
    # tabletennis-nx (tt_begin_held; begin_held_test.py runs it): a draw begun in the stream goes into the list under both locks too, before what follows it.
    bad += in_order('PutBegun', body(q, 'Begun PutBegun('), 'EndBegun(slot);', 'if (!render_thread::PutHeld(', 'return Begun::kPut;', 'render_thread::RunFullRow(me);', 'return Begun::kTurnGone;')
    bad += in_order('QueueBegun', body(q, 'void QueueBegun('), 'g_delta.mutex.door.TryBoth(me)', 'ChainMutex::BothHold lock(g_delta.mutex);', 'render_thread::HeldMayFollow(',
                    'lock.turn_gone = PutBegun(', 'return;', 'QueueBegunOther(')
    bad += in_order('QueueBeginHeld', body(q, 'static u32 QueueBeginHeld('), 'LoadWord(look.hold_both)', 'c.mutex.door.TryBoth(me)', 'ChainMutex::BothHold lock(c.mutex);',
                    'render_thread::HeldMayFollow(look)', 'JoinBegun(', 'PutBegun(', 'lock.turn_gone = ', 'HeldPlaceFor<true>(', 'WriteHeldMarks(')
    bad += in_order('BothHold', body(q, 'inline ~BothHold() {'), 'if (turn_gone)', 'm_.door.flag.store(false, std::memory_order_release);', 'm_.door.LetBothGo();')
    bad += in_order('FinishWithin', body(rt, 'static void FinishWithin('), 'g_turn.Stay(me);', 'RunWaiting();', 'g_turn.Shorten(me);', 'while (g_turn.Left());')
    bad += in_order('FinishHeld', body(rt, 'void FinishHeld() {'), 'if (!g_direct || Rendering())', 'g_turn.MineShort(me)', 'return FinishWithin(me);', 'DirectFinish();')
    bad += in_order('RunFullRow', rt, 'void RunFullRow(direct::Key me) { HoldFull(me); }')
    bad += in_order('StartDirect', body(rt, 'void StartDirect() {'), 'g_turn.Attach(TurnBesideDrawLock());', 'SetGuestSuspendHook(', 'g_direct = true;')
    bad += in_order('the turn\'s word', q, 'std::atomic<uint32_t> &TurnBesideDrawLock() { return g_delta.mutex.door.who; }')
    bad += in_order('RefreshPushHot', body(rt, 'void RefreshPushHot() {'), 'look.hold_both.store(look.direct.load(std::memory_order_relaxed) && look.hold && look.hold_release && word_key &&',
                    '!= changes)', 'look.direct.store(false,', 'look.hold_both.store(false,')
    bad += in_order('DropUsualPush', body(rt, '\nvoid DropUsualPush() {'), 'g_push_look.direct.store(false,', 'g_push_look.hold_both.store(false,')
    p = (GPU / 'backend/held_push.h').read_text(encoding='utf-8')
    bad += in_order('HeldMayFollow', p, 'bool HeldMayFollow(', 'return NothingHeldBack(look) && LoadWord(g_turn_words.count) == 0;')
    if q.count('.TryBoth(') != 3 or q.count('render_thread::PutHeld(') != 2 or p.count('g_held.Put(') != 1:
        print('FAIL: both locks are taken somewhere else too'); bad += 1  # (QueuePlainHeld, QueueBegun, QueueBeginHeld; QueuePlainHeld, PutBegun)
    if q.count('render_thread::HoldPlain(') != 1 or q.count('PutHeldDraw<true>(') != 1 or rt.count('g_turn.ShortWord()') != 1:
        print('FAIL: the turn is handed to somebody else'); bad += 1
    bad += in_order('HoldLeave', body(rt, 'gnu::cold]] void HoldLeave('), 'item.plain = fn;', 'item.arg = arg;', 'DirectLeave(')
    bad += in_order('HoldBehind', body(rt, 'gnu::cold]] void HoldBehind('), 'g_turn.Stay(me);', 'RunWaiting();', 'g_held.Put(', 'return HoldFull(me);', 'g_turn.Done();',
                    'g_turn.Left()', 'DirectSweep(me);')
    if rt.count('g_turn.TryShort(') != 1 or rt.count('g_turn.DoneShort()') != 2:  # (HoldDraw, HoldPlain)
        print('FAIL: a short hold somewhere else'); bad += 1
    bad += in_order('HoldFull', body(rt, 'gnu::hot]] void HoldFull('), 'g_turn.Stay(me);', 'RunWaiting();', 'g_turn.Done();', 'g_turn.Left()', 'DirectSweep(me);')
    bad += in_order('HoldPass', body(rt, '\nvoid HoldPass('), 'if (!g_direct || !most)', 'return QueuePlain(fn, arg);', 'BeforePush();', 'HoldDraw(')  # port 1824
    # ... which clears and resolves alone take: what the game can see by itself (a fence, a callback, a kick, a frame) is made at once.
    if q.count('render_thread::HoldPass(') != 1 or 'return render_thread::HoldPass(run, record);' not in body(q, 'inline void PushRecord(') or \
            '&& !render_thread::g_push_look.hold_passes && render_thread::BeginDirect()' not in body(q, 'inline bool StraightBegins() {'):
        print('FAIL: what else is held'); bad += 1
    bad += in_order('the Swap', body(rt, 'static void DirectBeforeFrame(bool shown) {'), 'DirectRunHeld();', 'Clock::now()', 'Video::WaitForDisplay();')
    # Held draws are put in one place, by the plain draws' push alone; whoever else takes the turn is one of the functions above (or stops a thread).
    if rt.count('g_held.Put(') != 2 or rt.count('return HoldDraw(') != 2:
        print('FAIL: draws are held somewhere else too'); bad += 1
    takes = len(re.findall(r'g_turn\.(?:Try|TryPast|TryShort|Take)\(', rt))
    if takes != 8:  # DirectSweep, DirectPush, HoldShort, DirectRunHeld, DirectFinish, BeginDirect, StopOutside, KickHere
        print('FAIL: %d places take the turn, this test knows 8' % takes); bad += 1
    # Port 1885: a kick without an item, in DirectPush's order; the flush under the renderer's lock, its fence behind it and outside.
    bad += in_order('KickHere', body(rt, 'gnu::hot]] bool KickHere('), 'g_turn.Try(me)', 'return false;', 'const DirectWork work;', 'g_turn.spent.held', 'RunHeld();',
                    'g_turn.LeftHere()', 'KickLeftItems();', 'std::lock_guard lock(State().mutex);', 'FlushKick(true);\n    }', 'CompleteFence(',
                    'g_turn.LeftHere()', 'KickLeftItems();', 'g_turn.Done();', 'g_turn.Left()', 'DirectSweep(me);', 'return true;')
    bad += in_order('KickLeftItems', rt, 'static void KickLeftItems() { g_turn.RunLeft(RunLeft); }')
    calls = re.findall(r'render_thread::QueuePrefetchedPlain\([^;]*;', q)
    if not calls or any('&RunCaptureItem' not in c and '&RunAnyCapture' not in c and '&RunHeldDraw' not in c for c in calls):  # (port 1815: the last)
        print('FAIL: a plain push that is no draw:', [c for c in calls if '&RunCaptureItem' not in c]); bad += 1
    bad += in_order('KeepDrawWay', body(q, 'void KeepDrawWay(DeltaChain &c, bool stream) {'), 'held = on && render_thread::HoldsDraws();', 'holds = held && stream && HeldMarksOn();',
                    'direct = on && (!held || holds || c.stale == kStaleWhole);', 'TakeStreamSizes(', 'c.direct = direct;', 'c.holds = holds;')
    # A frame of held draws begins with a straight rebase only where their records do without the shadow (port 1815).
    if not re.search(r'g_delta\.direct && \(!render_thread::HoldsDraws\(\) \|\| HeldMarksOn\(\)\) &&\s*DirectRebase\(', q):
        print('FAIL: a frame of held draws begins with a straight rebase'); bad += 1
    return bad


def broken(exe, how):
    """the program with a fault on purpose: whatever it does then but end well is the fault noticed, a thread that waits for ever too"""
    try:
        return subprocess.run([str(exe), how], capture_output=True, text=True, timeout=40)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(how, 1, 'it came to a standstill', '')


def main():
    bad = sources()
    clang = shutil.which('clang++')
    if not clang:
        print('SKIP: no host C++ compiler')
        return bad != 0
    with tempfile.TemporaryDirectory() as d:
        c = pathlib.Path(d) / 't.cpp'; c.write_text(CPP); exe = pathlib.Path(d) / 't.exe'
        subprocess.run([clang, '-std=c++20', '-O2', '-static', '-I', str(ROOT / 'app/src'), str(c), '-o', str(exe)], check=True)
        for _ in range(3):
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=100); print(r.stdout.strip())
            bad += r.returncode != 0
        r = subprocess.run([str(exe), 'rounds'], capture_output=True, text=True, timeout=100)
        print('rounds of two:', r.stdout.strip())
        bad += r.returncode != 0
        r = broken(exe, 'past')
        print('a short hold taken for a usual one:', r.stdout.strip().split('\n')[-1])
        if r.returncode == 0:
            print('FAIL: an item left with a short hold was not noticed'); bad += 1
        r = broken(exe, 'broken')
        print('broken on purpose:', r.stdout.strip().split('\n')[-1])
        if r.returncode == 0:
            print('FAIL: held draws overtaken were not noticed'); bad += 1
        for _ in range(12):  # (threads: one run in some may be lucky; on a PC with much else to do five in a row were)
            r = broken(exe, 'one')
            if r.returncode:
                break
        print('the turn taken without a look:', r.stdout.strip().split('\n')[-1])
        if r.returncode == 0:
            print('FAIL: two with the turn were not noticed'); bad += 1
    print('ok' if not bad else '%d faults' % bad)
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
