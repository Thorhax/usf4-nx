#!/usr/bin/env python3
"""Port 1111 (nfsmw-nx's issue 38, tekken6-nx, 2026-12-26): a dequeue made ahead that failed is not handed to deko3d.

The wrapper in sdk/src/ui/switch_perf.cpp (from "Port 1111" to RexSwitchPerfPresentQuiesce) is compiled as it is, with small
stand-ins for libnx, and driven: a buffer dequeued ahead is given as it was; a refusal kept from before asks the window again
(switch_dequeue_retry) and that answer counts; with the key off, the refusal is returned as before.

    python tools/tests/dequeue_retry_test.py        (needs clang++: devkitPro's msys2 clang64, or on PATH)
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOURCE = os.path.join(ROOT, 'sdk', 'src', 'ui', 'switch_perf.cpp')

HEAD = r"""
#include <atomic>
#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <string>
#include <string_view>
using u32 = uint32_t; using u64 = uint64_t; using s32 = int32_t; using Result = uint32_t;
using Mutex = int; using CondVar = int;
#define R_FAILED(r) ((r) != 0)
#define R_SUCCEEDED(r) ((r) == 0)
#define R_MODULE(r) ((r) & 0x1FF)
#define R_DESCRIPTION(r) (((r) >> 9) & 0x1FFF)
struct NvMultiFence { int id = 0; };
struct NWindow { u32 width = 1280, height = 720, format = 5, usage = 0; s32 cur_slot = -1; u64 slots_configured = 7, slots_requested = 0; bool is_connected = true; };
static int g_locks = 0;
static void mutexLock(Mutex*) { ++g_locks; }
static void mutexUnlock(Mutex*) { --g_locks; }
static void condvarWait(CondVar*, Mutex*) {}
struct AsyncPresent { Mutex mutex = 0; CondVar done = 0; std::atomic<int> state{0}; bool queue_pending = false; NWindow* nw = nullptr;
  bool held = false; Result held_rc = 0; s32 held_slot = -1; NvMultiFence held_fence{}; };
static AsyncPresent g_async;
static int g_waits_queued = 0;
static void WaitQueued(AsyncPresent& a) { if (!g_locks) std::puts("FAIL: waited without the helper's mutex"); ++g_waits_queued; a.queue_pending = false; }  // port 1821
static std::string g_key;
namespace rex::cvar { std::string GetFlagByName(std::string_view) { return g_key; } }
static int g_real_calls = 0; static Result g_real_rc = 0;
static Result __real_nwindowDequeueBuffer(NWindow*, s32* slot, NvMultiFence* fence) {
  ++g_real_calls;
  if (g_locks) { std::puts("the window asked with the helper's mutex held"); }
  if (g_real_rc == 0) { *slot = 2; fence->id = 22; }
  return g_real_rc;
}
"""

MAIN = r"""
int main(int argc, char** argv) {
  g_key = argc > 1 ? argv[1] : "";
  const bool on = g_key != "false";
  int bad = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++bad; } };
  NWindow w; s32 slot = -1; NvMultiFence fence;
  // The helper not running: the window itself.
  check(__wrap_nwindowDequeueBuffer(&w, &slot, &fence) == 0 && slot == 2 && g_real_calls == 1, "no helper: the window's answer");
  g_async.state = 1; g_async.nw = &w;
  // A buffer dequeued ahead: given, the window not asked.
  g_async.held = true; g_async.held_rc = 0; g_async.held_slot = 1; g_async.held_fence.id = 11; g_real_calls = 0;
  check(__wrap_nwindowDequeueBuffer(&w, &slot, &fence) == 0 && slot == 1 && fence.id == 11 && g_real_calls == 0, "the one dequeued ahead");
  check(!g_async.held, "taken once");
  // A refusal kept from before.
  g_async.held = true; g_async.held_rc = 0xB59; g_real_calls = 0; slot = -1;
  const Result rc = __wrap_nwindowDequeueBuffer(&w, &slot, &fence);
  if (on) check(rc == 0 && slot == 2 && fence.id == 22 && g_real_calls == 1, "asked again: the window's answer now");
  else check(rc == 0xB59 && g_real_calls == 0, "key off: the refusal, as before");
  check(!g_async.held && g_locks == 0, "nothing kept, no lock left");
  // Refused again: that answer, once.
  g_async.held = true; g_async.held_rc = 0xB59; g_real_rc = 0x101; g_real_calls = 0;
  const Result again = __wrap_nwindowDequeueBuffer(&w, &slot, &fence);
  check(on ? again == 0x101 && g_real_calls == 1 : again == 0xB59, "refused twice: the last answer, no loop");
  // Port 1821: waited for ahead, not taken; the dequeue behind it gets it. Without the helper: nothing to wait for.
  g_async.held = true; g_async.held_rc = 0; g_async.held_slot = 0; g_async.held_fence.id = 7; g_real_rc = 0; g_real_calls = 0; g_waits_queued = 0;
  check(RexSwitchPerfPresentAhead() && g_async.held && g_waits_queued == 1 && g_real_calls == 0 && g_locks == 0, "ahead: waited for, still held");
  check(__wrap_nwindowDequeueBuffer(&w, &slot, &fence) == 0 && slot == 0 && fence.id == 7 && g_real_calls == 0, "ahead: the dequeue gets it");
  g_async.state = 0; g_waits_queued = 0;
  check(!RexSwitchPerfPresentAhead() && g_waits_queued == 0 && g_locks == 0, "ahead: no helper, no wait");
  std::printf("dequeue_retry_test (key %s): %s\n", g_key.empty() ? "unset" : g_key.c_str(), bad ? "FAIL" : "PASS");
  return bad != 0;
}
"""


def main():
    text = open(SOURCE, encoding='utf-8').read()
    a = text.index('// Port 1111 (nfsmw-nx')
    b = text.index('void RexSwitchPerfPresentQuiesce(NWindow* nw) {', a)
    ahead = text[text.index('bool RexSwitchPerfPresentAhead(void) {'):]
    ahead = ahead[:ahead.index('\n}\n') + 3]  # port 1821
    clang = shutil.which('clang++') or r'C:\devkitPro\msys2\clang64\bin\clang++.exe'
    env = dict(os.environ)
    env['PATH'] = os.path.dirname(clang) + os.pathsep + env.get('PATH', '')
    with tempfile.TemporaryDirectory() as tmp:
        cpp, exe = os.path.join(tmp, 't.cpp'), os.path.join(tmp, 't.exe')
        with open(cpp, 'w', encoding='utf-8') as f:
            f.write(HEAD + text[a:b] + ahead + MAIN)
        subprocess.run([clang, '-std=c++20', '-O1', '-static', '-w', cpp, '-o', exe], check=True, env=env)
        for key in ([], ['true'], ['false']):
            if subprocess.run([exe] + key, stderr=subprocess.DEVNULL).returncode:
                return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
