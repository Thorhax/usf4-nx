"""Port 471 (2026-12-01): the code generator's PCH template (sdk/resources/templates/codegen/pch_h.inja) keeps the
guest's "interrupts off" regions (mtmsrd, skip_msr off) per thread. This takes the template's per-thread macros as they
are, compiles them in a small harness and checks: a thread's mfmsr reads 0 inside its own regions and EE (0x8000)
outside; another thread is not blocked by them and reads EE meanwhile; nested regions count; an unmatched leave stays at
0 (the process-wide mutex of before unlocked a mutex the thread did not hold there).

  python tools/tests/msr_per_thread_test.py
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMPLATE = os.path.join(ROOT, 'sdk', 'resources', 'templates', 'codegen', 'pch_h.inja')
CLANG = os.environ.get('CLANGXX', r'C:\devkitPro\msys2\clang64\bin\clang++.exe')

HARNESS = r'''
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <thread>
using i32 = int32_t;
using u64 = uint64_t;
MACROS
int main() {
  int bad = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++bad; } };
  check(REX_CHECK_GLOBAL_LOCK() == 0x8000, "EE outside any region");
  REX_ENTER_GLOBAL_LOCK();
  check(REX_CHECK_GLOBAL_LOCK() == 0, "0 inside a region");
  std::atomic<int> other{-1};
  std::thread t([&] {
    u64 seen = REX_CHECK_GLOBAL_LOCK();  // must not wait for the main thread's region
    REX_ENTER_GLOBAL_LOCK();
    const bool inside = REX_CHECK_GLOBAL_LOCK() == 0;
    REX_LEAVE_GLOBAL_LOCK();
    other.store(seen == 0x8000 && inside && REX_CHECK_GLOBAL_LOCK() == 0x8000 ? 1 : 0);
  });
  const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(5);
  while (other.load() < 0 && std::chrono::steady_clock::now() < deadline) std::this_thread::yield();
  check(other.load() == 1, "another thread runs its own region while this one is in one, and reads EE outside it");
  REX_ENTER_GLOBAL_LOCK();
  REX_LEAVE_GLOBAL_LOCK();
  check(REX_CHECK_GLOBAL_LOCK() == 0, "a nested region's leave keeps the outer one");
  REX_LEAVE_GLOBAL_LOCK();
  check(REX_CHECK_GLOBAL_LOCK() == 0x8000, "EE after the last leave");
  REX_LEAVE_GLOBAL_LOCK();
  check(REX_CHECK_GLOBAL_LOCK() == 0x8000, "an unmatched leave stays at EE");
  if (t.joinable()) t.join();
  return bad ? 1 : 0;
}
'''


def main():
    text = open(TEMPLATE, encoding='utf-8').read().replace('\r\n', '\n')
    m = re.search(r'#else\n(inline i32& ppc_msr_off_depth_\(\).*?)#endif  // REX_MSR_GLOBAL_LOCK', text, re.S)
    if not m:
        print('msr_per_thread_test: FAIL (no per-thread block in the template)')
        return 1
    with tempfile.TemporaryDirectory() as t:
        cpp, exe = os.path.join(t, 't.cpp'), os.path.join(t, 't.exe')
        open(cpp, 'w').write(HARNESS.replace('MACROS', m.group(1)))
        r = subprocess.run([CLANG, '-O1', '-std=c++20', cpp, '-o', exe], capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[:2000])
            print('msr_per_thread_test: FAIL (does not compile)')
            return 1
        env = dict(os.environ)
        env['PATH'] = os.path.dirname(CLANG) + os.pathsep + env.get('PATH', '')
        run = subprocess.run([exe], capture_output=True, text=True, env=env, timeout=60)
        print(run.stdout.rstrip())
        ok = run.returncode == 0
    print('msr_per_thread_test:', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
