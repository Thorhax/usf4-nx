#!/usr/bin/env python3
"""Port 1677: a semaphore whose waiting threads sleep on its own word (rex/thread/semaphore_word.h, unheld_wait.h), driven with
threads through the code of sdk/src/core/threading_posix.cpp as it stands: ConditionHold, PosixConditionBase and
PosixCondition<Semaphore> in the Switch's form, on this PC with Windows' WaitOnAddress for svcWaitForAddress (one thread woken for
each unit, as the console does it). The look a second after going to sleep is a minute here: a lost wake-up stops the test.
    python tools/tests/semaphore_sleep_test.py [seconds=8] [mutant=N]    (mutant: break N of MUTANTS made on purpose; the test must fail)
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'

MUTANTS = [
    # a release that finds threads blocked does not change what they compare
    ('      if (Blocked(s) != 0) next += kWakeOne;\n', ''),
    # the last thread to leave does not clear the number: an idle semaphore's give is never short again
    ('      if (Blocked(next) == 0) next &= kWakeOne - 1;', '      ;'),
    # a blocked thread takes a unit while a wait on several objects has its look
    ('if (!held && (s & (kRetired - kSlowOne)) != 0)', 'if (false)'),
    # an interrupt does not change what they compare
    ('compare_exchange_weak(s, s + kWakeOne,', 'compare_exchange_weak(s, s,'),
    # one wake for several units
    ('*wake = int32_t(std::min(n, Blocked(s)));', '*wake = Blocked(s) != 0;'),
    # a flag raised before the thread was counted is not seen
    ('bool leave = interrupt && interrupt->load(std::memory_order_seq_cst);', 'bool leave = false;'),
    # a thread that leaves with its time over does not look for a unit
    ('      if (uint32_t(s) != 0) {\n        if (!held && (s', '      if (uint32_t(s) != 0 && !leave) {\n        if (!held && (s'),
]


def main():
    mutant = [int(a[7:]) for a in sys.argv[1:] if a.startswith('mutant=')]
    args = [a for a in sys.argv[1:] if not a.startswith('mutant=')]
    read = lambda p: open(os.path.join(ROOT, p), encoding='utf-8').read().replace('\r\n', '\n')
    src = read('sdk/src/core/threading_posix.cpp')
    hold = src[src.index('class ConditionHold {'):src.index('// A wait\'s lock, found taken')]
    hold = hold[:hold.rindex('#if defined(__SWITCH__)')]
    a = src.index('class PosixConditionBase {')
    base = src[a:src.index('// There really is no native POSIX handle', a)]
    in_time = src[src.index('[[gnu::noinline]] static bool LockTakenInTime('):src.index('// A mutex that is held already, as a lock')]
    a = src.index('template <>\nclass PosixCondition<Semaphore> : public PosixConditionBase {')
    semaphore = src[a:src.index('\n};\n', a) + 4]
    keys = ''.join('constexpr bool %s = %s;\n' % k for k in (('thread_semaphore_fast', 'true'), ('thread_semaphore_open_word', 'true'),
                                                             ('thread_semaphore_wake_one', 'true'), ('thread_event_address_wait', 'true'),
                                                             ('thread_semaphore_address_wait', 'false')))
    part = (hold + in_time + base + keys + 'constexpr int64_t kTestSafetyNs = 60\'000\'000\'000;\n'
            'class Semaphore;\ntemplate <typename T>\nclass PosixCondition;\n' + semaphore)
    part = part.replace('defined(__SWITCH__)', '1').replace('kSemaphoreSafetyNs', 'kTestSafetyNs')
    word = read('sdk/include/rex/thread/semaphore_word.h')
    for m in mutant:
        assert word.count(MUTANTS[m][0]) == 1, MUTANTS[m][0]
        word = word.replace(*MUTANTS[m])
    head = read('tools/tests/multi_wait_test_main.h')
    head = head[:head.index('//@PART@')]
    whole = 'static void Wake(std::atomic<uint32_t>* word, int32_t) { WakeByAddressAll(reinterpret_cast<void*>(word)); }'
    assert head.count(whole) == 1
    head = head.replace(whole, """static void Wake(std::atomic<uint32_t>* word, int32_t count) {
    if (count < 0) return WakeByAddressAll(reinterpret_cast<void*>(word));
    while (count-- > 0) WakeByAddressSingle(reinterpret_cast<void*>(word));
  }""")
    look = '    uint32_t v = value;\n'
    assert head.count(look) == 1
    head = head.replace(look, '    StandStill();\n' + look)
    code = head + part + read('tools/tests/semaphore_sleep_test_main.h')
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, 'rex/thread'))
        open(os.path.join(d, 'rex/thread/semaphore_word.h'), 'w', encoding='utf-8').write(word)
        cpp, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(cpp, 'w', encoding='utf-8').write(code)
        r = subprocess.run([CLANG, '-O2', '-std=c++20', '-static', '-Wall', '-Wno-unused-function', '-include', 'rex/thread/unheld_wait.h',
                            '-include', 'rex/thread/lasting_words.h', '-include', 'address_event_core.h', '-I', d, '-I', os.path.join(ROOT, 'sdk/include'),
                            '-I', os.path.join(ROOT, 'sdk/src/core'), cpp, '-o', exe, '-lsynchronization'], capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stdout + r.stderr)
        r = subprocess.run([exe] + args[:1], capture_output=True, text=True, timeout=160)
        print(r.stdout.strip())
        if r.returncode:
            sys.exit('semaphore_sleep_test: FAILED ' + r.stderr)
    print('semaphore_sleep_test: ok')


if __name__ == '__main__':
    main()
