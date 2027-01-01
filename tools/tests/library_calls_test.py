#!/usr/bin/env python3
"""Port 1489: sdk/src/core/library_calls_switch.cpp makes the usual case of std::mutex and the clocks itself. This reads what it knows of libnx and
devkitPro's library out of the installed ones: the place of the thread's handle, the bit that says somebody waits, how a recursive lock counts, the
clock's steps, and that the link sends the calls there. (The program looks for itself at its start as well: a library that differs there keeps its own way.)

    python tools/tests/library_calls_test.py
"""
import os, re, subprocess, sys

DKP = os.environ.get('DEVKITPRO_WIN') or 'C:/devkitPro'
LIBNX = DKP + '/libnx/lib/libnx.a'
SYSBASE = DKP + '/devkitA64/aarch64-none-elf/lib/pic/libsysbase.a'
OBJDUMP = DKP + '/devkitA64/bin/aarch64-none-elf-objdump' + ('.exe' if os.name == 'nt' else '')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
bad = 0


def check(ok, what):
    global bad
    print('ok  ' if ok else 'FAIL', what)
    bad += not ok


def read(*p):
    return open(os.path.join(ROOT, *p), encoding='utf-8').read()


def functions(lib):
    text = subprocess.run([OBJDUMP, '-d', '-r', '--no-show-raw-insn', lib], capture_output=True, text=True, errors='replace').stdout
    out = {}
    for name, body in re.findall(r'^[0-9a-f]+ <([^>]+)>:\n((?:.+\n)+)', text, re.M):
        out[name] = [re.sub(r'\s+', ' ', re.sub(r'\s*//.*', '', l.split(':', 1)[1])).strip() for l in body.split('\n') if ':' in l]
    return out


src = read('sdk', 'src', 'core', 'library_calls_switch.cpp')
region = re.search(r'region \+ (0x[0-9A-Fa-f]+)\)', src)
cmake = read('sdk', 'cmake', 'rexglue_switch.cmake')
for f in ('lock', 'unlock', 'trylock'):
    check('__wrap_pthread_mutex_%s(' % f in src and '--wrap=pthread_mutex_%s' % f in cmake, 'the link sends pthread_mutex_%s there' % f)
for f in ('signal', 'broadcast'):  # port 1698
    check('__wrap_pthread_cond_%s(' % f in src and '--wrap=pthread_cond_%s' % f in cmake, 'the link sends pthread_cond_%s there' % f)
check('__wrap_pthread_cond_wait(' in src and '--wrap=pthread_cond_wait' in cmake, 'the link sends pthread_cond_wait there')  # port 1699
check('__wrap_eventWait(' in src and '--wrap=eventWait' in cmake, 'the link sends eventWait there')
check('library_calls_switch.cpp' in read('sdk', 'src', 'core', 'CMakeLists.txt') and 'library_calls_switch.cpp' in read('app', 'CMakeLists.txt'),
      'compiled, and left out of the link-time optimisation')
check('now() noexcept' in src and src.count('::now() noexcept') == 2, 'both clocks (the library has them in one object: one alone would come twice)')
if not (os.path.exists(LIBNX) and os.path.exists(OBJDUMP)):
    print('no devkitA64 and libnx here: the rest skipped')
    sys.exit(bad != 0)
nx = functions(LIBNX)
at = '#%d]' % int(region.group(1), 16)
for f in ('mutexLock', 'mutexUnlock', 'mutexTryLock', 'mutexIsLockedByCurrentThread'):
    c = nx.get(f, [])
    check(any('tpidrro_el0' in i for i in c) and any(i.startswith('ldr w') and i.endswith(at) for i in c), '%s reads the handle at %s' % (f, region.group(1)))
check(any('#0xbfffffff' in i for i in nx.get('mutexIsLockedByCurrentThread', [])) and 'kWaiters = 0x40000000u' in src, 'the bit of a waiter')
check(any(i.startswith('ldaxr') for i in nx['mutexLock']) and any(i.startswith('stlxr') for i in nx['mutexUnlock']), 'the pair it uses')
unlock = nx.get('rmutexUnlock', [])
check(unlock[:4] and re.match(r'ldr w\d+, \[x0, #4\]', unlock[0]) is not None and re.match(r'sub w\d+, w\d+, #0x1', unlock[1]) is not None,
      'a recursive lock counts its levels behind its word')
# Port 1698: a condition is one word, which a notify hands to the kernel as it is (the kernel writes in it whether anybody waits).
for f in ('signal', 'broadcast'):
    c = ' '.join(nx.get('__syscall_cond_' + f, []))
    check('svcSignalProcessWideKey' in c and 'x0' not in c.split('svcSignalProcessWideKey')[0], 'cond_%s hands its word to the kernel' % f)
c = ' '.join(nx.get('condvarWaitTimeout', []))
check('svcWaitProcessWideKeyAtomic' in c, 'a wait gives the lock back in the kernel, which writes the word first')
# Port 1699: the steps between are one jump each, and a wait is that one system call: the lock, the condition, the thread's handle, the time.
for f, to in (('lock_acquire', 'mutexLock'), ('lock_release', 'mutexUnlock'), ('lock_acquire_recursive', 'rmutexLock')):
    i = ' '.join(nx.get('__syscall_' + f, []))
    check(re.match(r'b 0? ?<?', i) is not None and re.search(r'\b%s\b' % to, i) is not None and 'bl ' not in i, '__syscall_%s is %s' % (f, to))
before = c.split('svcWaitProcessWideKeyAtomic')[0]
check(re.search(r'mov (x\d+), x1 .*mov x1, x0 mov x0, \1 ', before) is not None and at in before, 'the wait hands over the lock, the condition and the handle')
check('condvarWaitTimeout' in ' '.join(nx.get('__syscall_cond_wait', [])), 'pthread_cond_wait ends there')
# Port 1698: eventWait hands one handle, to be cleared or not, to the general wait, which goes on after Cancelled and after a signal taken by another.
c = nx.get('eventWait', [])
check(any('waitObjects' in i or 'waitSingle' in i for i in c) and any(re.match(r'ldrb w\d+, \[x\d+, #8\]', i) for i in c), 'eventWait is the general wait')
c = nx.get('waitObjects', [])
check(any('svcResetSignal' in i for i in c) and any('#0xfa01' in i for i in c) and any('#0xec01' in i for i in c),
      'the general wait clears once, and goes on after InvalidState and Cancelled')
clock = ' '.join(nx.get('__syscall_clock_gettime', []))
check('cntpct_el0' in clock and '#0x4' in clock and '#0x1' in clock, 'one clock for the steady and the real time')
print('library_calls_test: %s' % ('FAIL' if bad else 'OK'))
sys.exit(bad != 0)
