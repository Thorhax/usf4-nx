#!/usr/bin/env python3
"""Port 1659 (host code round 2, 2026-12-27): a small closure given to render_thread::Queue goes along in the ring's slot (backend/render_thread.h).

The header's own templates and render_thread.cpp's own QueueWordsAs are compiled with a small ring that keeps items where they were pushed and
runs them later: closures of every kind the renderer queues (none captured, an address, a number and a flag, two addresses, a mutable one)
must run once, in their order, with what they caught, under the lock Queue's have and QueueUnlocked's have not; one that owns something, is
larger or is a std::function must go the way it went. A form that forgets the second word must be found.
"""
import os, re, shutil, subprocess, sys, tempfile

BACKEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'app', 'src', 'renut_engine', 'gpu', 'backend')
MAIN = r'''
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <functional>
#include <memory>
#include <new>
#include <type_traits>
#include <vector>
#include <deque>
struct Item { bool locked = true; uint16_t prefetch1_lines = 0; const void *prefetch[2] = {}; void (*plain)(void *) = nullptr; void *arg = nullptr; std::function<void()> work; };
static std::deque<Item> g_ring; static bool g_lock = false; static int g_functions = 0, g_slots = 0, g_here = 0, g_hooks = 0;
constexpr uint16_t kItemWords = 0xFFFE;
static std::atomic<bool> g_started{true}, g_accepting{true};
struct { bool submit = false; } g_push_config;
static bool g_lockfree = true;
static bool LockfreeOn() { return g_lockfree; }
static void Start() {}
static void BeforePush() { ++g_hooks; }
static void Execute(Item &i) { const bool was = g_lock; g_lock = i.locked; if (i.plain) i.plain(i.arg); else i.work(); g_lock = was; }
template <class Fill> static bool PushSlotWith(const Fill &fill, bool) { g_ring.emplace_back(); fill(g_ring.back()); ++g_slots; return true; }
template <class Fill> static void RunHere(const Fill &fill) { Item i; fill(i); ++g_here; Execute(i); }
static bool g_direct = false, g_moved = false; static int g_directs = 0;  // port 1800: run at once, where it was written or (left with another thread) moved
template <class Fill> static void DirectPush(const Fill &fill) {
  Item i; fill(i); ++g_directs;
  if (!g_moved) return Execute(i);
  Item j = i; i = Item();
  if (j.prefetch1_lines == kItemWords) j.arg = j.prefetch;
  Execute(j);
}
static void Push(std::function<void()> work, bool locked) { ++g_functions; g_ring.emplace_back(); g_ring.back().work = std::move(work); g_ring.back().locked = locked; }
static void Queue(std::function<void()> work) { BeforePush(); Push(std::move(work), true); }
static void QueueUnlocked(std::function<void()> work) { BeforePush(); Push(std::move(work), false); }
void QueueWords(void (*fn)(void *), uint64_t a, uint64_t b);
void QueueWordsLocked(void (*fn)(void *), uint64_t a, uint64_t b);
@HEAD@
@PUSH@
static std::vector<uint64_t> g_said, g_want;
static void Say(uint64_t v, bool lock) { g_said.push_back(v * 2 + (g_lock == lock)); }
static void Run() { while (!g_ring.empty()) { Execute(g_ring.front()); g_ring.pop_front(); } }
int main() {
  static_assert(!FitsSlot<std::function<void()>> && !FitsSlot<void (*)()>);
  uint64_t r = 99;
  const auto roll = [&r](uint64_t n) { r = r * 6364136223846793005ull + 1442695040888963407ull; return (r >> 33) % n; };
  int functions = 0, slots = 0, directs = 0;
  for (int step = 0; step < 200000; ++step) {
    g_lockfree = roll(50) != 0; g_push_config.submit = roll(50) == 0; g_accepting = roll(50) != 0;
    const bool in_slot = g_lockfree && !g_push_config.submit;
    g_direct = roll(10) == 0; g_moved = roll(2) == 0;
    if (!g_accepting || g_direct) Run();  // (a stopped ring is empty: the item runs at once)
    const uint64_t v = r; const uint32_t n = uint32_t(r >> 20); const bool flag = r >> 40 & 1; uint64_t *const at = &r; const uint8_t byte = uint8_t(r >> 50);
    const auto want = [&](uint64_t w) { g_want.push_back(w * 2 + 1); };
    bool small = true;
    switch (roll(9)) {
    case 0: Queue([] { Say(7, true); }); want(7); break;
    case 1: Queue([v] { Say(v, true); }); want(v); break;
    case 2: Queue([n, flag] { Say(n * 2ull + flag, true); }); want(n * 2ull + flag); break;
    case 3: Queue([v, at] { Say(v ^ uintptr_t(at), true); }); want(v ^ uintptr_t(at)); break;
    case 4: QueueUnlocked([at, n, flag] { Say(uintptr_t(at) + n + flag, false); }); want(uintptr_t(at) + n + flag); break;
    case 5: Queue([m = uint32_t(n), byte]() mutable { m += byte; Say(m, true); }); want(uint32_t(n + byte)); break;
    case 6: { auto p = std::make_shared<uint64_t>(v); Queue([p] { Say(*p, true); }); want(v); small = false; break; }
    case 7: Queue([v, n, at] { Say(v + n + uintptr_t(at), true); }); want(v + n + uintptr_t(at)); small = false; break;
    default: { std::function<void()> f = [v] { Say(v, false); }; QueueUnlocked(f); want(v); small = false; break; }
    }
    if (small && g_direct) ++directs; else if (small && in_slot) slots += g_accepting; else ++functions;
    if (!g_accepting || g_direct || roll(20) == 0) Run();
    if (g_hooks != step + 1) { std::puts("FAIL: held work is not queued first, once"); return 1; }
  }
  Run();
  if (g_said != g_want) { std::puts("FAIL: a closure lost what it caught, its place or its lock"); return 1; }
  if (functions != g_functions || slots != g_slots || directs != g_directs || !g_here || !g_directs) { std::printf("FAIL: %d and %d functions, %d and %d slots\n", functions, g_functions, slots, g_slots); return 1; }
  std::printf("ok: %d closures in the slot, %d as functions, %d run at once, %d with no render thread\n", g_slots, g_functions, g_here, g_directs);
  return 0;
}
'''


def main():
    read = lambda n: open(os.path.join(BACKEND, n), encoding='utf-8').read().replace('\r\n', '\n')
    h, c = read('render_thread.h'), read('render_thread.cpp')
    i = h.index('struct TwoWords {')
    j = h.index('void QueueUnlocked(F work) {')
    head = h[i:h.index('\n}\n', j) + 3]
    i = c.index('template <bool kLocked>\n[[gnu::always_inline]] static inline void QueueWordsAs(')
    push = c[i:c.index('\n', c.index('void QueueWordsLocked(')) + 1]
    failed = 0
    ok = "item.prefetch1_lines == kItemWords" in c and 'item.arg = item.prefetch;' in push and 'item.prefetch1_lines = kItemWords;' in push
    failed += not ok
    print(('ok   ' if ok else 'FAIL ') + 'the look-ahead asks for no address out of a closure\'s bytes')
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe',) if os.path.exists(p)), None)
    if not cxx:
        print('no host C++ compiler: the program itself not run')
        return failed != 0
    lost = head.replace('QueueWordsLocked(&RunFromSlot<F>, w.a, w.b);', 'QueueWordsLocked(&RunFromSlot<F>, w.a, 0);')
    unlocked = head.replace('QueueWordsLocked(&RunFromSlot<F>, w.a, w.b);', 'QueueWords(&RunFromSlot<F>, w.a, w.b);')
    assert lost != head and unlocked != head
    with tempfile.TemporaryDirectory() as d:
        for name, text, want in (('the program\'s', head, 0), ('without the second word', lost, 1), ('without the lock', unlocked, 1)):
            src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
            open(src, 'w', encoding='utf-8').write(MAIN.replace('@HEAD@', text).replace('@PUSH@', push))
            r = subprocess.run([cxx, '-std=c++20', '-O2', '-Wno-unused', '-o', exe, src] + (['-static'] if os.name == 'nt' else []), capture_output=True, text=True)
            if r.returncode:
                print(r.stderr[:3000])
                return 1
            r = subprocess.run([exe], capture_output=True, text=True, timeout=100)
            good = (r.returncode != 0) == bool(want)
            failed += not good
            print(f'{"ok  " if good else "FAIL"} {name}: {r.stdout.strip()}{" (as it must)" if want else ""}')
    print('FAIL' if failed else 'ALL OK')
    return failed != 0


if __name__ == '__main__':
    sys.exit(main())
