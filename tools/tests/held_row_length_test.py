#!/usr/bin/env python3
"""Port 1875 (renut_direct_batch, 128): how long a row of held draws gets with no render thread.

The program's own HeldPlaceFor (backend/queued.cpp), its list and its turn's line (backend/held_push.h), the draw stream (backend/draw_stream.h) and the frame's
length of a row (render_thread.cpp HeldMost) hold draws of every size, small ones, large ones and both in turn, a row run when it is full or because of something
else: every draw is run once, in order, with the bytes it was written with; no row is longer than asked; a row is full before that only with 32 draws or more
and when its records have taken more of the ring than 64 KB, and then it does not go on; rows of small draws are full with 128 alone.

    python tools/tests/held_row_length_test.py [queued.cpp]        (needs a host C++ compiler; skipped without)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu/backend/'

TEST = r'''
#define RENUT_DRAW_STREAM_TEST 1
#include <cstdio>
#include <cstring>
#include <deque>
#include <random>
#include "renut_engine/gpu/backend/draw_stream.h"
#include "renut_engine/gpu/backend/held_push.h"
using u8 = uint8_t;
using u32 = uint32_t;
namespace renut::gpu {
namespace render_thread {
direct::TurnWords g_turn_words;
direct::HeldDraws g_held;
PushLook g_push_look;
}  // namespace render_thread
DrawStream g_draw_stream;
std::atomic<bool> g_ring_rows{true}, g_twin_holding{false};
bool StackSurfaceBound(const u8 *) { return false; }
struct StreamDraw { uint64_t end; u32 number, bytes, seed, none; };
@PLACE@
}  // namespace renut::gpu
using namespace renut::gpu;
using render_thread::g_turn_words;
int g_fail = 0;
void Check(bool ok, const char *what) {
  if (!ok && g_fail++ < 10)
    std::printf("WRONG %s\n", what);
}
u32 g_number = 0, g_run = 0;
uint64_t g_row_bytes = 0;  // (of the records in this row)
void RunDraw(void *arg) {
  const StreamDraw &d = *static_cast<const StreamDraw *>(arg);
  bool same = d.number == g_run + 1;
  for (u32 i = sizeof(d); i < d.bytes; i += 61)
    same &= static_cast<const u8 *>(arg)[i] == u8(d.seed + i);
  Check(same, "a draw's record as it was written, in order");
  g_run = d.number;
  g_draw_stream.Done(d.number, d.end);
}
struct Lock {};
void RunRow() {  // (render_thread.cpp RunHeld)
@NEXT@
  render_thread::g_held.Run(g_turn_words.spent.held, [] { return Lock(); }, [](const direct::HeldDraw &) {});
  g_draw_stream.RowDone();
  g_row_bytes = 0;
}
int main() {
  Check(g_draw_stream.Make(2048 << 10), "the ring's memory");
  g_draw_stream.Use(true, true, StreamReadyWhen::kAsk, StreamRows::kTold);
  std::mt19937 rng(1875);
  u32 longest[3] = {}, full = 0, early = 0;
  uint64_t most_bytes = 0;
  for (u32 frame = 0; frame < 3000; ++frame) {
    const u32 kind = frame % 3, hold = frame % 7 ? 128 : 32, before = render_thread::g_push_look.hold;
    render_thread::g_push_look.hold = uint16_t(hold);
    for (u32 i = 0, first = 1, n = rng() % 700; i < n; ++i) {
      const u32 bytes = kind == 0 ? 200 + rng() % 200 : kind == 1 ? 4000 + rng() % 9000 : rng() % 40 ? 700 : 30000;
      StreamDraw *const d = HeldPlaceFor<true>(nullptr);
      if (!d) {
        Check(false, "a place in the ring");
        return 1;
      }
      const u32 seed = rng();
      *d = {g_draw_stream.EndOf(bytes), ++g_number, bytes, seed, 0};
      for (u32 k = sizeof(*d); k < bytes; k += 61)
        reinterpret_cast<u8 *>(d)[k] = u8(seed + k);
      const uint64_t from = g_draw_stream.head(), end = g_draw_stream.EndOf(bytes);
      const uint64_t so_far = g_row_bytes;  // (before this one)
      g_draw_stream.Commit(end);
      g_row_bytes += end - from;
      if (render_thread::PutHeld(nullptr, &RunDraw, d)) {
        const u32 held = g_turn_words.spent.held;
        const bool stale = first && held <= before;  // (the first row of a frame of another length)
        if (held != hold && g_number != 1 && !stale) {
          Check(held >= 32 && held < hold && so_far > 60 * 1024, "full before its length only with 32 draws and much written");
          ++early;
        }
        if (first != 1 || before == hold)
          longest[kind] = held > longest[kind] ? held : longest[kind];
        most_bytes = g_row_bytes > most_bytes ? g_row_bytes : most_bytes;
        ++full, first = 0;
        RunRow();
      } else {
        const u32 held = g_turn_words.spent.held;
        Check(held < 128 && !(held >= 32 && so_far > 64 * 1024 + 32768 + 32768), "a row that has written much does not go on");
        if (rng() % 300 == 0)
          RunRow(), first = 0;  // (something else is pushed)
      }
    }
    if (g_turn_words.spent.held)
      RunRow();
    Check(g_run == g_number, "nothing left behind a frame");
  }
  std::printf("%u draws, %u full rows, %u of them before their length; the longest of small draws %u, of large ones %u, of both %u; the most bytes %llu\n", g_number, full, early,
              longest[0], longest[1], longest[2], (unsigned long long)most_bytes);
  Check(longest[0] == 128 && longest[1] == 32 && longest[2] > 32 && early > 1000, "each kind has the rows it should");
  Check(most_bytes < 64 * 1024 + 33 * 32768, "no row writes more than 32 draws can beyond 64 KB");
  std::printf(g_fail ? "%d WRONG\n" : "ALL OK\n", g_fail);
  return g_fail != 0;
}
'''


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', 'C:/Program Files/LLVM/bin/clang++.exe') if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    text = open(sys.argv[1] if len(sys.argv) > 1 else GPU + 'queued.cpp', encoding='utf-8').read()
    turns = open(GPU + 'render_thread.cpp', encoding='utf-8').read()
    at = text.index('template <bool kTurn>\n[[gnu::always_inline]] inline StreamDraw *HeldPlaceFor(')
    place = text[at:text.index('\n}\n', at) + 3]
    run = turns[turns.index('[[gnu::noinline, gnu::hot]] void RunHeld() {'):]
    run = run[:run.index('\n}\n')]
    after = re.search(r'\n(  g_turn\.spent\.most = g_push_look\.hold;)[^\n]*\n  g_held\.Run\(', run)
    if not after or not re.search(r'case 1284: return std::min\(HeldKey\(\), 32u\);', turns) or not re.search(r'REXCVAR_DEFINE_INT32\(renut_direct_batch, 128, ', turns) or \
            text.count('HeldPlaceFor<true>(') != 2 or 'HeldPlaceFor<true>(' not in text[text.index('void QueuePlainHeld('):text.index('void QueuePlainUsual(')] or \
            'HeldPlaceFor<true>(' not in text[text.index('u32 QueueBeginHeld('):text.index('u32 QueueBeginUsual(')]:  # (tt_begin_held)
        print('WRONG a row\'s length is set or looked at in another way')
        return 1
    source = TEST.replace('@PLACE@', place).replace('@NEXT@', after[1].replace('g_turn.', 'g_turn_words.').replace('g_push_look', 'render_thread::g_push_look'))
    with tempfile.TemporaryDirectory() as tmp:
        path, exe = os.path.join(tmp, 't.cpp'), os.path.join(tmp, 't.exe')
        open(path, 'w', encoding='utf-8').write(source)
        r = subprocess.run([cxx, '-std=c++20', '-O2', '-w', '-I', ROOT + '/app/src', path, '-o', exe], capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[-3000:] + '\nWRONG does not compile')
            return 1
        r = subprocess.run([exe], capture_output=True, text=True, timeout=100)
        print(r.stdout, end='')
        return r.returncode


if __name__ == '__main__':
    sys.exit(main())
