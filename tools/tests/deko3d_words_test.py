#!/usr/bin/env python3
"""The words plume's deko3d back end writes (app/thirdparty/plume/plume_deko3d_commands.cpp), whole and on this PC: the file compiled
against a deko3d that only writes down what it is asked (deko3d_words/dkmock.h: every command with everything it points at), and random
command lists of every kind over random pipelines, textures, sets and options (deko3d_words/driver.cpp). One number a list: the commands,
the marks left on every texture, the epochs, the counters and the cache cleans (what only the hardware misses). Then every ordered triple
of some fifty operations on a fresh list and every pair of layouts at every stage (deko3d_words/cross.h).
  python tools/tests/deko3d_words_test.py                  the lists write what expected.txt says
  python tools/tests/deko3d_words_test.py --against TREE   what the file of another tree writes, the same for each of 400 longer lists, and once
                                                           more with every allocation and local filled with old data (the console's memory is
                                                           not zero): for a change of the code that is to change no word (port 1450)
  python tools/tests/deko3d_words_test.py --write          expected.txt again, after a change that is meant to change them"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PARTS = os.path.join(HERE, 'deko3d_words')
EXPECTED = os.path.join(PARTS, 'expected.txt')
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
ENV = dict(os.environ, PATH=os.path.dirname(CLANG) + os.pathsep + os.environ['PATH'])


def opaque(tmp, name):  # port 1532: the measurement without blending leaves every other pipeline its colour state
    r = subprocess.run([os.path.join(tmp, name + '.exe'), 'opaque'], capture_output=True, text=True, env=ENV)
    if r.returncode:
        sys.exit('deko3d_words_test: the blending left out for a measurement: %s' % (r.stdout.strip() or r.returncode))
    r = subprocess.run([os.path.join(tmp, name + '.exe'), 'behind'], capture_output=True, text=True, env=ENV)  # port 1538
    if r.returncode:
        sys.exit('deko3d_words_test: a draw tested against the depth bound: %s' % (r.stdout.strip() or r.returncode))
    r = subprocess.run([os.path.join(tmp, name + '.exe'), 'indirect'], capture_output=True, text=True, env=ENV)  # port 2060
    if r.returncode:
        sys.exit('deko3d_words_test: a draw that takes its numbers from memory: %s' % (r.stdout.strip() or r.returncode))


def shortOfMemory(tmp, name, enough, steps):  # port 2026: blocks of the lists' own memory that cannot be made change no command
    exe, got = os.path.join(tmp, name + '.exe'), []
    for at in range(1, 41, 20):
        r = subprocess.run([exe, str(at), str(at + 19), str(steps)], capture_output=True, text=True, env=dict(ENV, PLUME_TEST_SHORT='1'))
        if r.returncode:
            sys.exit('deko3d_words_test: short of memory: %s' % (r.stderr.strip() or r.returncode))
        got += r.stdout.split('\n')[:-1]
        print(r.stderr.split(';')[0])
    if [x.split()[:2] for x in got] != [x.split()[:2] for x in enough[:40]]:
        sys.exit('deko3d_words_test: short of memory, a list has other commands')
    if not subprocess.run([exe, '1', '20', str(steps)], capture_output=True, env=dict(ENV, PLUME_TEST_SHORT='0')).returncode:
        sys.exit('deko3d_words_test: without the spare blocks a list gets through as well: this proves nothing')


def words(tree, tmp, name, lists, steps, crosses, more=()):
    plume = os.path.join(tree, 'app', 'thirdparty', 'plume').replace('\\', '/')
    exe = os.path.join(tmp, name + '.exe')
    r = subprocess.run([CLANG, '-std=c++23', '-O1', '-static', '-w', '-D__SWITCH__', '-DPLUME_COMMANDS="%s/plume_deko3d_commands.cpp"' % plume,
                        '-I', PARTS, '-I', plume, '-idirafter', 'C:/devkitPro/libnx/include', os.path.join(PARTS, 'driver.cpp'), *more, '-o', exe],
                       capture_output=True, text=True, env=ENV)
    if r.returncode:
        sys.exit('deko3d_words_test: %s does not compile:\n%s' % (tree, r.stderr[:3000]))
    out, notes = [], []
    # Twenty lists a process: a list's world and its command memory are kept until the process ends (400 in one took 11 GB).
    runs = [[str(at), str(min(at + 19, lists)), str(steps)] for at in range(1, lists + 1, 20)]
    for args in (*runs, *(['cross', str(at), str(at)] for at in range(1, crosses + 1))):
        r = subprocess.run([exe, *args], capture_output=True, text=True, env=ENV)
        if r.returncode:
            sys.exit('deko3d_words_test: the lists of %s (%s) end with %d' % (tree, ' '.join(args), r.returncode))
        out += r.stdout.split('\n')[:-1]
        notes.append(' '.join(r.stderr.split()))
    return out, '%d runs, the last: %s' % (len(notes), notes[-1])


with tempfile.TemporaryDirectory() as tmp:
    if '--against' in sys.argv:
        other = sys.argv[sys.argv.index('--against') + 1]
        a, b = [], []
        for name, lists, more in (('zero', 400, ()), ('old', 60, ('-DPLUME_TEST_POISON=0xA5', '-ftrivial-auto-var-init=pattern'))):
            (x, nx), (y, ny) = words(other, tmp, name + '0', lists, 3000, 6, more), words(ROOT, tmp, name + '1', lists, 3000, 6, more)
            print('%s there, %s here' % (nx, ny))
            a, b = a + x, b + y
    elif '--write' in sys.argv:
        got, n = words(ROOT, tmp, 'this', 60, 1500, 2)
        open(EXPECTED, 'w', newline='\n').write('\n'.join(got) + '\n')
        sys.exit('deko3d_words_test: expected.txt written (%s)' % n)
    else:
        a, (b, n) = open(EXPECTED).read().split('\n')[:-1], words(ROOT, tmp, 'this', 60, 1500, 2)
        opaque(tmp, 'this')
        shortOfMemory(tmp, 'this', b, 1500)
        print(n)
wrong = [y for x, y in zip(a, b) if x != y]
ok = not wrong and len(a) == len(b)
print('deko3d_words_test: %s' % ('ok, %d numbers' % len(b) if ok else 'WRONG: %d of %d lists, the first: %s' % (len(wrong), len(b), wrong[:1])))
sys.exit(0 if ok else 1)
