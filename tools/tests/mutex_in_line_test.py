#!/usr/bin/env python3
"""Port 1464: rex/thread/mutex_in_line.h takes and gives back libnx's mutex with instructions of its own. Two checks:
 - ChangeLockWord's exclusive pair, run instruction by instruction from the header's own text (another thread's store before
   the store-exclusive included): the word changes only from `from` to `to`, and only then is the answer yes;
 - against libnx itself, where the toolchain is installed: mutexLock, mutexTryLock and mutexUnlock read the thread's tag where
   LockTag does (tpidrro_el0 + kLockTagAt), change the word with ldaxr / stlxr, and mark a waiter with bit 30.
The Switch build checks the same once more when it starts (threading_switch.cpp, MutexInLineWorks).

    python tools/tests/mutex_in_line_test.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from semaphore_word_asm_test import run  # noqa: E402  (the same small interpreter)

ROOT = os.path.dirname(os.path.dirname(HERE))
TEXT = open(os.path.join(ROOT, 'sdk/include/rex/thread/mutex_in_line.h'), encoding='utf-8').read()
WAITER = 0x40000000


def pair():
    body = TEXT[TEXT.index('inline bool ChangeLockWord('):]
    code = [s.strip() for s in re.findall(r'"([^"\n]*)\\n"', body[:body.index(': other);')])]
    assert len(code) == 5, code
    me, other = 0x1234, 0x5678
    words = [0, me, other, me | WAITER, other | WAITER]
    n = 0
    for source, target in ((0, me), (me, 0)):
        for word in words:
            for between in [[], [None]] + [[w] for w in words] + [[w, v] for w in words for v in words]:
                start = word
                for change in between + [None]:
                    done = start == source
                    if change is None or not done:
                        break
                    start = change
                after, answer = run(code, {'from': source, 'to': target}, word, between)
                assert (after, answer) == ((target, True) if done else (start, False)), (word, source, target, between)
                n += 1
    return n


def libnx():
    base = next((b for b in (os.environ.get('DEVKITPRO'), '/opt/devkitpro', 'C:/devkitPro')
                 if b and os.path.exists(os.path.join(b, 'libnx/lib/libnx.a'))), '')
    archive = os.path.join(base, 'libnx/lib/libnx.a')
    tools = os.path.join(base, 'devkitA64/bin/aarch64-none-elf-')
    exe = '.exe' if os.name == 'nt' else ''
    if not os.path.exists(archive) or not os.path.exists(tools + 'objdump' + exe):
        return 'libnx not installed: not compared'
    folder = tempfile.mkdtemp()
    try:
        subprocess.check_call([tools + 'ar' + exe, 'x', archive, 'mutex.o'], cwd=folder)
        text = subprocess.check_output([tools + 'objdump' + exe, '-d', '--no-show-raw-insn', os.path.join(folder, 'mutex.o')],
                                       text=True)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    at = int(re.search(r'kLockTagAt = (0x[0-9A-Fa-f]+);', TEXT)[1], 16)
    for name in ('mutexLock', 'mutexTryLock', 'mutexUnlock'):
        m = re.search(r'<%s>:\n(.*?)(?:\n\n|\Z)' % name, text, re.S)
        assert m, name + ' not found'
        code = m[1]
        tls = re.search(r'mrs\s+(x\d+), tpidrro_el0', code)
        assert tls, name + ': no tpidrro_el0'
        assert re.search(r'ldr\s+w\d+, \[x\d+, #%d\]' % at, code), name + ': the tag is not at %#x' % at
        assert re.search(r'ldaxr\s+w\d+, \[x0\]|ldaxr\s+w\d+, \[x\d+\]', code), name + ': no ldaxr'
        assert re.search(r'stlxr\s+w\d+, w\w+, \[x\d+\]', code), name + ': no stlxr'
    lock = re.search(r'<mutexLock>:\n(.*?)(?:\n\n|\Z)', text, re.S)[1]
    assert re.search(r'0x40000000|#30\b|#0xbfffffff', lock), 'mutexLock: no waiter bit 30'
    # A recursive mutex: the same word, then the count of levels (TryLockFirst, UnlockFirst).
    body = {name: re.search(r'<%s>:\n(.*?)(?:\n\n|\Z)' % name, text, re.S)[1] for name in ('rmutexTryLock', 'rmutexUnlock')}
    assert re.search(r'ldr\s+(w\d+), \[x\d+, #4\]\s*\n.*add\s+(w\d+), \1, #0x1\n.*str\s+\2, \[x\d+, #4\]', body['rmutexTryLock']), \
        'rmutexTryLock: the count is not the second word'
    assert re.search(r'(?:sub|subs)\s+(w\d+), w\d+, #0x1\n.*str\s+\1, \[x0, #4\]', body['rmutexUnlock']), 'rmutexUnlock: the count'
    return 'libnx: the same words, tag and pair'


if __name__ == '__main__':
    n = pair()
    print('mutex_in_line_test: %d cases ok; %s' % (n, libnx()))
