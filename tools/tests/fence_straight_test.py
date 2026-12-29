#!/usr/bin/env python3
"""Port 1652 (host code round 2, 2026-12-27): fences completed without g_mutex (backend/render_thread.cpp, CompleteFence / FenceStraight / FenceWaits).

The program's own text of the fences, the callbacks and the deferred reads, driven by five threads: the render thread completes 400,000 fences,
some behind a callback that has not run yet, some behind reads it has just handed over; one thread runs the callbacks, one makes the
reads, two wait for fences (WaitForFenceProgress, with no time limit: one that sleeps on is the failure). Checked: the guest's word
takes the fences in their order and none is left out at the end; it never shows a fence whose callback or reads are still to come; both ways are taken.
Port 1659: a sixth thread waits for its frames as the Swap does (FrameWait), a frame every 16 fences. It goes on when its frame is done and not
before, and with nobody waiting for fences it is not woken by them (in the other half of A/B 1159 it is). A fence's waiter that does not
count itself as one must be found.
"""
import os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, '..', '..', 'app', 'src', 'renut_engine', 'gpu', 'backend', 'render_thread.cpp')

TEST = r'''
#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <mutex>
#include <random>
#include <thread>
#include <vector>
using u32 = uint32_t;
struct be_u32 { std::atomic<uint32_t> v{0}; void operator=(u32 x) { v.store(x, std::memory_order_release); } } g_word;
template <typename T> T *GuestPtr(u32) { return &g_word; }
namespace renut::gpu { void SettleExportsForFence() {} }
void KickCopiesWait(uint64_t) {}
void BeforePush() {} void FlushRunIfOwner() {} void WakeForWaitLocked() {}
bool g_notify_all = false;
bool DoneNotifyAll() { return g_notify_all; }
std::mutex g_mutex; std::condition_variable g_done_cv;
bool g_running = true, g_stopping = false;
constexpr bool g_direct = false;  // port 1800: direct_turn_test.py has that way
inline uintptr_t ThisThread() { return 0; }
inline void DirectRunHeld() {}
std::atomic<uint32_t> g_stops_wanted{0};  // port 1822: direct_stop_test.py has it
uint64_t g_frames_done = 0, g_frames_queued = 0;
namespace banjo::renut_gpu { int g_ab_off_plain = 0; }
namespace rex { template <class F> bool LatchedFlag(std::atomic<int8_t> &slot, F &&f) { if (!slot) slot = f() ? 1 : -1; return slot > 0; } }
constexpr uint64_t kMaxFramesAhead = 3, rr6_frames_ahead = 1; constexpr bool banjo_fence_waits_exports = false;
#define REXCVAR_GET(name) (name)
std::atomic<uint64_t> g_frame_wakes_vain{0};
std::atomic<uint64_t> g_straight{0}, g_behind{0};
@STATE@
@FENCES@
@WAITS@
@FRAMES@
constexpr uint32_t kFences = 400000;
std::vector<uint64_t> g_after, g_reads_of;  // by fence
std::atomic<uint64_t> g_callbacks_ran{0}, g_reads_made{0}, g_callbacks_asked{0}, g_reads_asked{0};
std::atomic<bool> g_bad{false}, g_over{false};
std::atomic<uint32_t> g_completed{0};
void No(const char *what, uint64_t a, uint64_t b) { if (!g_bad.exchange(true)) std::printf("FAIL: %s (%llu, %llu)\n", what, (unsigned long long)a, (unsigned long long)b); std::fflush(stdout); }
int main(int argc, char **argv) {
  g_notify_all = argc > 1 && std::atoi(argv[1]);
  const int fence_waiters = argc > 2 ? std::atoi(argv[2]) : 2;
  banjo::renut_gpu::g_ab_off_plain = argc > 3 ? std::atoi(argv[3]) : 0;
  g_after.resize(kFences + 1); g_reads_of.resize(kFences + 1);
  std::thread([] { uint32_t last = ~0u; for (;;) { std::this_thread::sleep_for(std::chrono::seconds(8)); const uint32_t now = g_word.v.load();
    if (now == last) { std::printf("FAIL: stands still at fence %u\n", now); std::fflush(stdout); std::_Exit(1); } last = now; } }).detach();
  std::thread callbacks([] { uint64_t ran = 0; std::minstd_rand r(5); while (!g_over) { const uint64_t want = g_callbacks_asked.load();
    if (ran == want) { std::this_thread::yield(); continue; }
    ran = r() % 2 ? want : ran + 1; for (volatile int k = int(r() % 3000); k > 0; k = k - 1) {}
    g_callbacks_ran.store(ran); CallbacksRun(ran); } });
  std::thread reads([] { uint64_t made = 0; std::minstd_rand r(6); while (!g_over) { const uint64_t want = g_reads_asked.load();
    if (made == want) { std::this_thread::yield(); continue; }
    ++made; for (volatile int k = int(r() % 2000); k > 0; k = k - 1) {}
    g_reads_made.store(made); DeferredReadsDone(made); } });
  std::vector<std::thread> waiters;
  std::atomic<uint64_t> waits{0};
  std::atomic<uint64_t> frames_pushed{0}, frames_told{0}; std::atomic<bool> frames_over{false}, game_over{false};
  const bool frames = argc <= 4;
  std::thread game([&] { for (uint64_t n = 1; frames && !frames_over; ++n) { ++frames_pushed; const uint64_t done = FrameWait();
    if (done + 1 < n || done > frames_told.load()) No("the Swap went on too early", n, done); } game_over = true; });
  for (int t = 0; t < fence_waiters; ++t) waiters.emplace_back([&, t] { std::minstd_rand r(70 + t); uint32_t seen = 0;
    while (seen < kFences) {
      const uint64_t progress = FenceProgress();
      const uint32_t now = g_word.v.load(std::memory_order_acquire);
      if (now < seen) No("the fences went back", seen, now);
      if (now && (g_callbacks_ran.load() < g_after[now] || g_reads_made.load() < g_reads_of[now])) No("a fence before its callback or its reads", now, g_after[now]);
      if (now > seen) { seen = now; if (r() % 4) continue; for (volatile int k = int(r() % 500); k > 0; k = k - 1) {} continue; }
      ++waits;
      WaitForFenceProgress(progress, std::chrono::milliseconds(3600000)); } });
  std::minstd_rand r(1);
  uint64_t asked = 0, wanted = 0;
  for (uint32_t f = 1; f <= kFences; ++f) {
    const uint32_t k = r();
    if (k % 50 == 0) ++asked;
    if (k % 61 == 0) { ++wanted; NoteDeferredReads(wanted); g_reads_asked.store(wanted); }
    g_after[f] = asked; g_reads_of[f] = wanted;
    if (k % 50 == 0) g_callbacks_asked.store(asked);
    CompleteFence(4, f, asked);
    if (f % 16 == 0 && frames_told < frames_pushed) { ++frames_told; FrameDone(); }
    if (k % 97 == 0) while (g_fences_waiting.load() || g_callbacks_ran.load() < asked) std::this_thread::yield();  // (caught up, as in a game)
    if (k % 7 == 0) for (volatile int p = int(k / 64 % 400); p > 0; p = p - 1) {}
  }
  for (auto &t : waiters) t.join();
  frames_over = true;
  while (!game_over) if (frames_told < frames_pushed) { ++frames_told; FrameDone(); } else std::this_thread::yield();
  game.join();
  g_over = true; callbacks.join(); reads.join();
  if (g_word.v.load() != kFences || !g_pending_fences.empty() || g_fences_waiting.load()) No("a fence left", g_word.v.load(), g_pending_fences.size());
  if (g_fences_done.load() != kFences) No("the progress is not the fences' number", g_fences_done.load(), kFences);
  if (!g_straight || !g_behind) No("one of the ways was not taken", g_straight, g_behind);
  std::printf("%llu frames, the Swap woken for nothing %llu times; ", (unsigned long long)g_frames_done, (unsigned long long)g_frame_wakes_vain.load());
  std::printf("%s: %u fences, %llu straight, %llu by the way behind g_mutex, %llu waits\n", g_bad ? "FAIL" : "ok", kFences, (unsigned long long)g_straight.load(), (unsigned long long)g_behind.load(), (unsigned long long)waits.load());
  std::fflush(stdout);
  std::_Exit(g_bad);
}
'''


def part(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i)]


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe',) if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    text = open(SOURCE, encoding='utf-8').read().replace('\r\n', '\n')
    fences = part(text, '// Port 1652: the usual fence, behind which nothing waits', '// Port 1885 (idea 9210')
    for a, b in (('  if (!FenceStraight(completion_va, fence, after_callback)) [[unlikely]]\n', '  if (FenceStraight(completion_va, fence, after_callback)) ++g_straight;\n  else ++g_behind;\n  if (0)\n'),):
        assert fences.count(a) == 1
        fences = fences.replace(a, '  const bool straight = FenceStraight(completion_va, fence, after_callback);\n  straight ? ++g_straight : ++g_behind;\n  if (!straight)\n')
    parts = {
        'STATE': part(text, 'struct alignas(64) FenceLine {', 'bool DoneNotifyAll() {') +
                 part(text, 'constexpr std::atomic<uint64_t> &g_fences_done', '// Render thread only: time spent running work'),
        'FRAMES': part(text, "// The frame's item is through (render thread).", '}  // namespace\n'),
        'FENCES': fences + part(text, 'void WritePendingFencesLocked() {', 'namespace {\n// \'seen\' null'),
        'WAITS': part(text, '// \'seen\' null: the count as the lock is taken', '// banjo-nx (2026-10-19, input latency, banjo_late_input)').replace('}  // namespace\n', ''),
    }
    program = TEST
    for k, v in parts.items():
        program = program.replace('@%s@' % k, v)
    count = '  ++g_work_waiters;\n  g_done_cv.wait_for('
    assert program.count(count) == 1
    uncounted = program.replace(count, '  g_done_cv.wait_for(').replace('  --g_work_waiters;\n', '')
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        def built(name, text):
            src, exe = os.path.join(d, name + '.cpp'), os.path.join(d, name + '.exe')
            open(src, 'w', encoding='utf-8').write(text)
            r = subprocess.run([cxx, '-std=c++20', '-O2', '-w', '-o', exe, src] + (['-static'] if os.name == 'nt' else ['-pthread']), capture_output=True, text=True)
            if r.returncode:
                print(r.stderr[:4000])
                sys.exit(1)
            return exe
        exe = built('t', program)
        vain = {}
        #             all signals, waiters for fences, the A/B's half
        for keys in ('0 2 0', '1 2 0', '0 2 1159', '0 0 0', '0 0 1159'):
            p = subprocess.run([exe, *keys.split()], capture_output=True, text=True, timeout=110)
            print('%-9s %s' % (keys, p.stdout.strip() or 'FAIL: exit %d' % p.returncode))
            bad += p.returncode != 0
            m = re.search(r'woken for nothing (\d+) times', p.stdout)
            vain[keys] = int(m[1]) if m else -1
        ok = 0 <= vain['0 0 0'] * 20 < vain['0 0 1159']  # (a system may wake a sleeper for no reason)
        print(('ok: ' if ok else 'FAIL: ') + 'the Swap woken for nothing %d times, %d in the other half' % (vain['0 0 0'], vain['0 0 1159']))
        bad += not ok
        exe = built('uncounted', uncounted)
        found = any(subprocess.run([exe, '0', '2', '0', 'alone'], capture_output=True, text=True, timeout=110).returncode for _ in range(3))
        print(('ok: ' if found else 'FAIL: ') + 'a fence\'s waiter that is not counted as one is found')
        bad += not found
    print('FAIL' if bad else 'all passed')
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
