#!/usr/bin/env python3
"""Port 1672: the kernel imports' short ways on events and on objects in the game's own memory (NtSetEvent_raw, NtClearEvent_raw,
KeSetEvent_raw, KeResetEvent_raw, KeReleaseSemaphore_raw, KeWaitForSingleObject_raw; port 1674: TakeOrWait), taken out of
sdk/src/kernel/xboxkrnl (xboxkrnl_threading.cpp, event_words.h) and built around the real headers (handle_words.h, event_word.h, semaphore_word.h,
guest_block_hook.h) with a small context, memory and full call.

Every call is made in every state that matters (signalled or not, manual or auto reset, blocked threads, closed word, header not
met, other type, handle of another object, each reason of the gate, a hook, an observer) and compared with what the full way does:
either the short way answered as the full call does and left the object in the state it does, or the full call was made and
nothing had been changed before it.
    python tools/tests/event_imports_test.py
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'


def main():
    src = open(os.path.join(ROOT, 'sdk/src/kernel/xboxkrnl/xboxkrnl_threading.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
    a = src.index('// Port 1672 (host code round 2, 2026-12-27; ideas 7720 to 7727): the calls on an event')
    words = open(os.path.join(ROOT, 'sdk/src/kernel/xboxkrnl/event_words.h'), encoding='utf-8').read()
    shared = words[words.index('namespace rex::kernel::xboxkrnl {') + 33:words.index('}  // namespace rex::kernel::xboxkrnl')]
    w = src.index('// Port 1674 (host code round 2, 2026-12-27; ideas 7753')
    waits = src[w:src.index('// With a hook to run first', w)]  # NotSignalled, NoUnit, TakeOrWait
    r = src.index('// Port 1677 (idea 7783): threads sleep on the word')
    release = src[r:src.index('// Port 1670 (idea 7701)', r)] + src[src.index('// (handle r3, count r4, previous count r5)'):a]
    part = shared + waits + release + src[a:src.index('// port 59 (2026-11-10', a)]
    for name in ('KeSetEvent', 'KeResetEvent', 'NtSetEvent', 'NtClearEvent', 'KeReleaseSemaphore', 'KeWaitForSingleObject'):
        assert 'REX_HOOK_RAW(__imp__%s) {' % name in src and 'REX_EXPORT(__imp__%s,' % name not in src, name
    # an event is entered for the imports by its own set and reset, never when the game may reset it by hand
    event = open(os.path.join(ROOT, 'sdk/src/system/xevent.cpp'), encoding='utf-8').read()
    assert '(native_header_ && GuestResetOn())) return;' in event and event.count('  NoteUse();') == 2
    code = open(os.path.join(ROOT, 'tools/tests/event_imports_test_main.h'), encoding='utf-8').read().replace('//@PART@', part)
    with tempfile.TemporaryDirectory() as d:
        cpp, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(cpp, 'w', encoding='utf-8').write(code)
        r = subprocess.run([CLANG, '-O1', '-std=c++23', '-static', '-Wall', '-Wno-unknown-attributes', '-Wno-unused-function', '-I',
                            os.path.join(ROOT, 'sdk/include'), cpp, '-o', exe], capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stdout + r.stderr)
        r = subprocess.run([exe], capture_output=True, text=True, timeout=160)
        print(r.stdout.strip())
        if r.returncode:
            sys.exit('event_imports_test: FAILED ' + r.stderr)
    print('event_imports_test: ok')


if __name__ == '__main__':
    main()
