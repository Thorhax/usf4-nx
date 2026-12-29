#!/usr/bin/env python3
"""Port 1566 (memory round 3, 2026-12-27): no thread's loop in .text.unlikely because its set-up is a [[gnu::cold]] function.

1. tools/cold_callers.py on small pieces: finds the call at a body's start, behind declarations, inside a first if's condition and behind #if lines;
   leaves one behind a condition, a loop, a return or in a rare caller.
2. The Switch's compiler does what the tool says it does: a loop behind a cold call lies in .text.unlikely, behind a noinline one it does not.
3. The sources have none.

    python tools/tests/cold_callers_test.py
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import cold_callers  # noqa: E402

DKP = os.environ.get('DEVKITPRO', 'C:/devkitPro')
if not os.path.isdir(DKP + '/devkitA64'):
    DKP = 'C:/devkitPro'
FOUND = ('void Loop() { SetUp(); for (;;) Work(); }', 'void Loop(int a) { Event own{}; int b = 0; SetUp(); for (;;) Work(); }',
         'void Loop() {\n#if X\n  Event own{};\n  if (!SetUp(own)) return;\n#endif\n  for (;;) Work(); }', 'bool Loop() const { return SetUp(); }',
         'void Loop() { const bool ok = SetUp(1); while (ok) Work(); }')
LEFT = ('void Loop() { if (a) SetUp(); for (;;) Work(); }', 'void Loop() { if (a) return; SetUp(); }', 'void Loop() { for (;;) { SetUp(); } }',
        '[[gnu::cold]] void Loop() { SetUp(); }', 'void Loop() { a ? SetUp() : Work(); SetUp(); }', 'void Loop() { { if (a) return; } SetUp(); }',
        'void Loop() { Work(); /* SetUp(); */ Log("SetUp();"); }', 'void Other_slow_() { SetUp(); }')
PROGRAM = '''
int Work(int); extern volatile int g_go; void Keep(void (*)());
[[gnu::noinline%s]] static void SetUp() { g_go = Work(1); }
static void Loop() { SetUp(); for (;;) { int s = 0; for (int i = 0; i < g_go; ++i) s += Work(i); if (s) g_go = s; } }
void Start() { Keep(&Loop); }
'''


def main():
    bad = []

    def want(what, good):
        print('%s %s' % ('ok   ' if good else 'WRONG', what))
        if not good:
            bad.append(what)

    for t in FOUND:
        want('found: ' + ' '.join(t.split()), [x[1:] for x in cold_callers.callers(cold_callers.plain(t), {'SetUp'})] == [('Loop', 'SetUp')])
    for t in LEFT:
        want('left: ' + ' '.join(t.split()), cold_callers.callers(cold_callers.plain(t), {'SetUp'}) == [])
    want('cold functions by name', cold_callers.cold_names('[[gnu::noinline, gnu::cold]] static bool A(int);\n[[gnu::noinline]] void B();\n[[gnu::cold]] C::D() {}') >= {'A'}
         and 'B' not in cold_callers.cold_names('[[gnu::noinline]] void B();'))
    with tempfile.TemporaryDirectory() as d:
        where = {}
        for cold in (', gnu::cold', ''):
            src = os.path.join(d, 'a.cpp')
            with open(src, 'w') as f:
                f.write(PROGRAM % cold)
            p = subprocess.run([DKP + '/devkitA64/bin/aarch64-none-elf-g++', '-std=c++20', '-O2', '-ffunction-sections', '-c', src, '-o', src + '.o'], capture_output=True, text=True)
            if p.returncode:
                sys.exit(p.stderr)
            t = subprocess.run([DKP + '/devkitA64/bin/aarch64-none-elf-objdump', '-t', src + '.o'], capture_output=True, text=True).stdout
            where[cold] = [l.split()[3] if len(l.split()) > 5 else l.split()[-3] for l in t.split('\n') if 'Loop' in l and ' F ' in l]
        want('the compiler: a loop behind a cold call is in %s, behind the other in %s' % (where[', gnu::cold'], where['']),
             all('unlikely' in x for x in where[', gnu::cold']) and not any('unlikely' in x for x in where['']) and where[''])
    found = cold_callers.sources(os.path.join(HERE, '..', '..'))
    want('the sources: %s' % (found or 'none'), not found)
    print('ALL OK' if not bad else '%d WRONG' % len(bad))
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
