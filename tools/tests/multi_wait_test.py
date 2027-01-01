#!/usr/bin/env python3
"""Port 1675: WaitForMultipleObjects' loop and its list of waiting threads, taken as they are out of sdk/src/core/threading_posix.cpp
(ConditionHold and the whole of PosixConditionBase, in the Switch's form) and run on this PC with Windows' WaitOnAddress for
svcWaitForAddress (multi_wait_test_main.h). The safety look every 20 ms comes after 200 here, and one that finds what it waits for though nobody
poked the thread is a lost wake-up. (28 December 2026: it was the clock that said so, 20 s without a hand-over; under load the parts before the
first hand-over took longer than that, and the test failed though no wake-up was lost: --crowded shows both.)
Port 1916: then for a fifth of the time with the way out as it is elsewhere, in a destructor (a cancelled thread's stack is unwound).
    python tools/tests/multi_wait_test.py [seconds=10] [mutant=N] [--crowded]     (mutant: break N of MUTANTS made on purpose; the test must fail.
                                                                                   --crowded: on one processor, with six busy loops beside it)
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'

MUTANTS = [
    # the second look after entering the lists
    ('for (i = 0; i < count && handles[i]->signaled() == wait_all;) ++i;', ''),
    # the last node's leaving does not move the list's end
    ('      multi_end_ = node.link;\n', '      ;\n'),
    # a poke that does not count
    ('if (wake->Bump()) at_[count_++] = &wake->seq;', 'if (wake->parked.load() != 0) at_[count_++] = &wake->seq;'),
    # the count goes up only after the look
    ('multi_count_.store(multi_count_.load(std::memory_order_relaxed) + 1, std::memory_order_seq_cst);', ''),
    # leaving forgets the neighbour's link
    ('      node.next->link = node.link;\n', '      ;\n'),
    # port 1916: the one way out forgets the mutexes of a call that never slept, a slow section, or that it holds them
    ('        if (nodes || locked) Unlock(h->mutex_);\n', '        if (nodes) Unlock(h->mutex_);\n'),
    ('        if (h->slow_hooks_) [[unlikely]] h->SlowLeave();\n', ''),
    ('          if (!locked) LockCondition(h->mutex_);\n', ''),
    # the look is not told that its mutexes are gone
    ('      for (size_t k = 0; k < count; ++k) Unlock(handles[k]->mutex_);\n      held = 0;\n',
     '      for (size_t k = 0; k < count; ++k) Unlock(handles[k]->mutex_);\n'),
]


# port 1916: the places where the way out differs off the Switch
ELSEWHERE = [
    ('#if defined(__SWITCH__)\n        const bool locked', '#if 0\n        const bool locked'),
    ('#if !defined(__SWITCH__)\n    // (Thread::Terminate cancels', '#if 1\n    // (Thread::Terminate cancels'),
    ('#if defined(__SWITCH__)\n    way_out();', '#if 0\n    way_out();'),
]


def run(command, crowded):
    """(exit code, output); crowded: on the last processor, with six busy loops on it."""
    busy = []
    def pin(p):
        import ctypes
        ctypes.windll.kernel32.SetProcessAffinityMask(ctypes.c_void_p(int(p._handle)), ctypes.c_size_t(1 << (os.cpu_count() - 1)))
    try:
        for _ in range(6 if crowded else 0):
            busy.append(subprocess.Popen([sys.executable, '-c', 'import time\nend = time.time() + 600\nwhile time.time() < end: pass']))
            pin(busy[-1])
        p = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if crowded:
            pin(p)
        try:
            out = p.communicate(timeout=600)[0]
            return p.returncode, out
        except subprocess.TimeoutExpired:
            p.kill()
            return 1, p.communicate()[0] + 'not at its end after 600 s'
    finally:
        for b in busy:
            b.kill()


def main(elsewhere):
    mutant = [int(a[7:]) for a in sys.argv[1:] if a.startswith('mutant=')]
    seconds = float(([a for a in sys.argv[1:] if not a.startswith(('mutant=', '--'))] or ['10'])[0])
    src = open(os.path.join(ROOT, 'sdk/src/core/threading_posix.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
    hold = src[src.index('class ConditionHold {'):src.index('// A wait\'s lock, found taken')]
    hold = hold[:hold.rindex('#if defined(__SWITCH__)')]
    a = src.index('class PosixConditionBase {')
    base = src[a:src.index('// There really is no native POSIX handle', a)]
    in_time = src[src.index('[[gnu::noinline]] static bool LockTakenInTime('):src.index('// A mutex that is held already, as a lock')]
    for text, other in ELSEWHERE:
        assert base.count(text) == 1, text
        base = base.replace(text, other) if elsewhere else base
    part = (hold + in_time + base).replace('defined(__SWITCH__)', '1')
    # now and then a thread stands still where another's release must not be missed: before it enters the lists
    # (and before it sleeps: REX_SYS_COUNT in the program)
    enter = '        for (size_t k = 0; k < count; ++k) handles[k]->EnterMulti(nodes[k], wake);\n'
    assert part.count(enter) == 1
    part = part.replace(enter, '        StandStill();\n' + enter +
                        '        for (size_t k = 0; k < count; ++k) g_in_gap += handles[k]->signaled();\n')
    # a success after a sleep that nobody ended: lost, if nobody poked the thread since (Found in the program)
    success, park = '        result.first = WaitResult::kSuccess;\n', '      const bool woke = wake->ParkFor(ns, [&] {\n'
    assert part.count(success) == 1 and part.count(park) == 1
    part = part.replace(success, '        Found(wake ? &wake->seq : nullptr);\n' + success).replace(park, '      t_slept_on = seen;\n' + park)
    part = part.replace('    if (count == 0) [[unlikely]] return WaitForNothing(', '    t_unwoken = false;\n    if (count == 0) [[unlikely]] return WaitForNothing(')
    for m in mutant:
        assert part.count(MUTANTS[m][0]) == 1, MUTANTS[m][0]
        part = part.replace(*MUTANTS[m])
    # the two usual signallers poke under the hold that changes the state
    assert src.count('PokeMultiLocked(multi);  // port 1675') == 2 and src.count('multi.Send();') == 2
    code = open(os.path.join(ROOT, 'tools/tests/multi_wait_test_main.h'), encoding='utf-8').read().replace('//@PART@', part)
    with tempfile.TemporaryDirectory() as d:
        cpp, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(cpp, 'w', encoding='utf-8').write(code)
        r = subprocess.run([CLANG, '-O2', '-std=c++20', '-static', '-Wall', '-Wno-unused-function', '-I', os.path.join(ROOT, 'sdk/include'),
                            '-I', os.path.join(ROOT, 'sdk/src/core'), cpp, '-o', exe, '-lsynchronization'], capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stdout + r.stderr)
        code, out = run([exe, str(seconds / 5 if elsewhere else seconds)], '--crowded' in sys.argv)
        print(out.strip())
        if code:
            sys.exit('multi_wait_test: FAILED')


if __name__ == '__main__':
    main(False)
    main(True)
    print('multi_wait_test: ok')
