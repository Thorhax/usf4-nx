#!/usr/bin/env python3
"""Port 1917: a thread's alertable waits and sleeps, and the calls that others queue for it (guest APCs). AlertableWait, WaitAlertable,
WaitMultipleAlertable, AlertableSleep and the thread's own queue are taken as they are out of sdk/src/core/threading_posix.cpp and run on
this PC over a condition variable (alertable_wait_test_main.h). A call must run once, in its order, on the thread it is for, and wake that
thread at once: the safety look comes only every second here.
    python tools/tests/alertable_wait_test.py [mutant=N]     (mutant: break N of MUTANTS made on purpose; the test must fail)
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'

MUTANTS = [
    # what the thread parks on is not registered, or stays registered after the wait
    ('    if (parks_) thread_->SetWakeTarget(cond, point);\n', ''),
    ('    if (parks_) thread_->SetWakeTarget(nullptr, nullptr);\n', ''),
    # the state is not set, or stays set
    ('    own_->alertable = true;\n', ''),
    ('    own_->alertable = false;\n', ''),
    # the parked wait is not given the flag to watch
    ('return parks_ ? thread_->pending_user_callbacks_flag() : nullptr;', 'return nullptr;'),
    # a call that ran does not end the wait
    ('    return ran;\n', '    return false;\n'),
    # a thread that the host did not make has no condition yet
    ('    if (!own_->posix_condition) [[unlikely]] FirstOfThread();\n', ''),
]


def main():
    mutant = [int(a[7:]) for a in sys.argv[1:] if a.startswith('mutant=')]
    src = open(os.path.join(ROOT, 'sdk/src/core/threading_posix.cpp'), encoding='utf-8').read().replace('\r\n', '\n')

    # Port 2050: the look is a net, not a poll: 8 ms was 125 wakes a second for each thread that waits so.
    for name in ('threading_posix.cpp', 'threading_posix_horizon_waits.cpp'):
        text = open(os.path.join(ROOT, 'sdk/src/core', name), encoding='utf-8').read()
        slice_ms = int(text.split('REXCVAR_DEFINE_INT32(thread_alertable_slice_ms,')[1].split(',')[0])
        assert 50 <= slice_ms <= 100, '%s: %d ms' % (name, slice_ms)

    def cut(first, behind):
        a = src.index(first)
        return src[a:src.index(behind, a)]

    queue = cut('  void QueueUserCallback(std::function<void()> callback) {', '#if defined(__SWITCH__)\n    // Horizon does not') + '  }\n'
    queue += cut('  [[gnu::always_inline]] void SetWakeTarget(', '  bool Resume(uint32_t* out_previous_suspend_count')
    waits = cut('std::chrono::milliseconds AlertablePollSlice() {', '}  // namespace\n\n// This wraps a condition object')
    waits += cut('[[gnu::noinline]] static WaitResult WaitAlertable(', 'WaitResult SignalAndWait(')
    waits += cut('[[gnu::noinline]] static std::pair<WaitResult, size_t> WaitMultipleAlertable(', '[[gnu::always_inline]] static inline std::pair')
    waits += cut('SleepResult AlertableSleep(std::chrono::microseconds duration) {', '\n}\n') + '\n}\n'
    for m in mutant:
        assert waits.count(MUTANTS[m][0]) == 1, MUTANTS[m][0]
        waits = waits.replace(*MUTANTS[m])
    code = open(os.path.join(ROOT, 'tools/tests/alertable_wait_test_main.h'), encoding='utf-8').read()
    code = code.replace('//@QUEUE@', queue).replace('//@WAITS@', waits)
    with tempfile.TemporaryDirectory() as d:
        cpp, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(cpp, 'w', encoding='utf-8').write(code)
        r = subprocess.run([CLANG, '-O2', '-std=c++20', '-static', '-Wall', '-Wno-unused-function', '-I', os.path.join(ROOT, 'sdk/include'),
                            '-I', os.path.join(ROOT, 'sdk/src/core'), cpp, '-o', exe, '-lpthread', '-lsynchronization'], capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stdout + r.stderr)
        r = subprocess.run([exe], capture_output=True, text=True, timeout=160)
        print(r.stdout.strip())
        if r.returncode:
            sys.exit('alertable_wait_test: FAILED ' + r.stderr)
    print('alertable_wait_test: ok')


if __name__ == '__main__':
    main()
