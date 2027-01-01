#!/usr/bin/env python3
"""The direct mode (port 1800, renut_direct) and the command stage: who counts as the recording thread (banjo_renut_record.cpp, Recording).

In the direct mode it is the thread that has the renderer's turn. Two places record under the renderer's lock (State().mutex) without the
turn: the overlay's own present while the game stands still (Video::PresentOverlayOnly, the UI's thread) and a file read that waits for
memexports (BeforeGuestFileRead). There the image tables' updates have to go into the stage's stream as well, behind those that wait in it,
and a destroyed object lets the stage play first. WithoutTurnScope says so.

1. The source's own Recording, scope and hooks, built with a stand-in for the turn, the recorder and the queue: the turn's thread, the
   overlay's thread with and without the scope, another thread meanwhile, a scope in a scope, and the mode with a render thread as it was.
2. The sources: both places have the scope, behind the lock.
Needs a host C++ compiler (CXX, or clang++/g++); the first part is skipped without. Exit 0 pass, 1 fail."""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu')

TEST = r'''
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <thread>
#include <vector>
static thread_local bool t_turn = false;
static bool g_work = false;
namespace renut::gpu::render_thread { bool OnRenderThread() { return t_turn; } bool Started() { return g_work; } }
namespace plume { struct Deko3DImageTrack { int id; }; }
struct { std::vector<int> stream; int drains = 0; bool pending = true;
         bool Pending() const { return pending; } void Drain() { ++drains; }
         void D3ImageTrack(const plume::Deko3DImageTrack &t) { stream.push_back(t.id); } } g_recorder;
struct { uint64_t Played() const { return 1; } uint64_t Handed() const { return 2; } } g_queue;
@HEADER@
namespace {
@STATE@
bool g_stage_list = true;
std::atomic<uint64_t> g_image_tracks{0}, g_image_tracks_direct{0}, g_image_tracks_other_thread{0};
@HOOKS@
}
@SCOPE@
static int bad = 0;
static void Is(bool ok, const char *what) { if (!ok) { ++bad; std::printf("FAIL: %s\n", what); } }
static bool Taken(int id) { return ImageTrackHook(plume::Deko3DImageTrack{id}); }
static int Drained() { const int was = g_recorder.drains; BeforeDestroyHook(1); return g_recorder.drains - was; }
int main() {
  g_direct = true;
  t_turn = true;
  Is(Taken(1) && Drained() == 1, "the thread with the turn records");
  t_turn = false;
  Is(!Taken(2) && Drained() == 0, "a thread without turn and scope does not");
  std::thread([] {  // the overlay's thread
    {
      const WithoutTurnScope records;
      Is(Taken(3), "the overlay's image goes into the stream");
      Is(Drained() == 1, "the stage plays before the overlay's object goes");
      std::thread([] { Is(!Taken(4) && Drained() == 0, "the scope is its thread's alone"); }).join();
      { const WithoutTurnScope again; Is(Taken(5), "a scope in a scope"); }
      Is(Taken(6), "the outer scope still holds");
    }
    Is(!Taken(7) && Drained() == 0, "behind the scope as before it");
  }).join();
  Is(g_recorder.stream == std::vector<int>{1, 3, 5, 6}, "the stream's order");
  // With a render thread (t_turn: this is it). Port 2004: a thread that wrapped a list does not count for ever.
  g_direct = false;
  Is(!Taken(8), "with a render thread: another thread does not record");
  t_recording_thread = true;
  Is(Taken(9) && Drained() == 1, "with a render thread: the bring-up's thread does, before there is one");
  g_work = true;
  Is(!Taken(10) && Drained() == 0, "with a render thread at work: the bring-up's thread leaves its stream alone");
  { const WithoutTurnScope records; Is(Taken(11) && Drained() == 1, "with a render thread: the overlay's present does"); }
  t_recording_thread = false;
  t_turn = true;
  Is(Taken(12) && Drained() == 1, "with a render thread: the render thread does");
  std::printf("%s\n", bad ? "record_without_turn_test: FAIL" : "record_without_turn_test: the hooks ok");
  return bad != 0;
}
'''


def read(*names):
    return open(os.path.join(GPU, *names), encoding='utf-8').read().replace('\r\n', '\n')


def part(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i)]


def body(text, start):  # a function by its first line, to the brace in the first column
    return part(text, start, '\n}\n') + '\n}\n'


def hooks(fails):
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe', r'C:\Program Files\LLVM\bin\clang++.exe') if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return
    cpp, header = read('banjo_renut_record.cpp'), read('banjo_renut_record.h')
    if 'struct WithoutTurnScope {' not in header:
        fails.append('banjo_renut_record.h: no WithoutTurnScope: a thread without the turn cannot say that it records')
        return
    source = TEST.replace('@HEADER@', part(header, 'struct WithoutTurnScope {', '\n};') + '\n};') \
        .replace('@STATE@', part(cpp, 'thread_local bool t_recording_thread = false;', 'StageLate g_stage_late[2];')) \
        .replace('@HOOKS@', part(cpp, 'std::atomic<uint64_t> g_destroy_drains{0};', '#endif\n')) \
        .replace('@SCOPE@', body(cpp, 'WithoutTurnScope::WithoutTurnScope()') + body(cpp, 'WithoutTurnScope::~WithoutTurnScope()'))
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(src, 'w', encoding='utf-8').write(source)
        extra = ['-static'] if os.name == 'nt' else ['-pthread']
        r = subprocess.run([cxx, '-std=c++20', '-O2', '-Wall', '-Wno-unused', '-o', exe, src, *extra], capture_output=True, text=True)
        if r.returncode:
            fails.append('does not build\n' + r.stderr[:4000])
            return
        p = subprocess.run([exe], capture_output=True, text=True, timeout=60)
        print(p.stdout.strip() or 'exit %d' % p.returncode)
        if p.returncode:
            fails.append('the hooks')


def places(fails):
    for names, start, lock, work in (
            (('backend', 'present.cpp'), 'void Video::PresentOverlayOnly() {', 'std::unique_lock lock(s.mutex, std::try_to_lock);', 'FrontBufferImageLocked('),
            (('render', 'draw.cpp'), 'void BeforeGuestFileRead(uint32_t guest_buffer, uint32_t bytes) {', 'std::lock_guard lock(State().mutex);', 'WaitForExportsLocked(')):
        text = re.sub(r'//[^\n]*', '', body(read(*names), start))
        scope = re.search(r'const banjo::renut_gpu::record::WithoutTurnScope \w+;', text)
        if not scope or not text.index(lock) < scope.start() < text.index(work):
            fails.append(f'{names[-1]}: {start[5:start.index("(")]} records without the turn and does not say so (WithoutTurnScope behind the lock)')


def main():
    fails = []
    hooks(fails)
    places(fails)
    for f in fails:
        print('FAIL:', f)
    print('record_without_turn_test:', 'FAIL' if fails else 'PASS')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
