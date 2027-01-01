#!/usr/bin/env python3
"""Port 1567 (memory round 3, 2026-12-27): the generated copy behind a hand-written native that declines in play is not compiled as cold code.

1. tools/localize_native.py: hand.txt's word runs is read (and a misspelt one still stops the tool), and gives [[gnu::noinline]] alone; every
   other native's copy stays [[gnu::noinline, gnu::cold]]; the one place that declares the copies asks for the form.
2. Every later step of tools/post_codegen.py that finds the copies by their first line finds this form too.
3. The Switch's compiler: a copy of the new form behind an always_inline native lies in .text, one of the old form in .text.unlikely, and the
   native's path in the caller has as many stores to the stack with either.
4. tools/cold_callers.py --hand: which copies run, from samples; the word goes into their lines once, comments and other words kept.
5. The game's own hand.txt parses.

    python tools/tests/hand_runs_test.py
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import cold_callers  # noqa: E402
import localize_native as ln  # noqa: E402

DKP = os.environ.get('DEVKITPRO', 'C:/devkitPro')
if not os.path.isdir(DKP + '/devkitA64'):
    DKP = 'C:/devkitPro'
BIN = DKP + '/devkitA64/bin/aarch64-none-elf-'
HAND = '''# a comment 82000300
82000100 exact=r3   # one that answers every call
82000200 id=S82000200 exact=r3,r4 runs # one whose copy runs
82000300 prefetch
sub_82000400 runs
'''
PROGRAM = '''
struct C { unsigned long r[32]; };
void other(C&, unsigned char*);
extern volatile unsigned long g_n;
%s void f_copy(C& __restrict c, unsigned char* b) { for (unsigned long i = 0; i < c.r[5]; ++i) { c.r[6] += b[c.r[4] + i]; if (c.r[6] == g_n) other(c, b); } }
[[gnu::always_inline]] static inline bool Native(C& __restrict c, unsigned char* b) {
  if (c.r[3] == c.r[4]) [[unlikely]] return false;
  for (unsigned long i = 0; i < 64; i += 8) *(unsigned long*)(b + c.r[3] + i) = *(unsigned long*)(b + c.r[4] + i);
  return true;
}
void root(C& __restrict c, unsigned char* b) { if (!Native(c, b)) { f_copy(c, b); if (c.r[9]) return; } c.r[3] += c.r[4]; }
'''


def main():
    bad = []

    def want(what, good):
        print('%s %s' % ('ok   ' if good else 'WRONG', what))
        if not good:
            bad.append(what)

    new, old = '[[gnu::noinline]] static', '[[gnu::noinline, gnu::cold]] static'
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, 'hand.txt')
        open(p, 'w').write(HAND)
        h = ln.hand_entries(p)
        want('the word is read', [n for n in h if h[n].get('runs')] == ['sub_82000200', 'sub_82000400'] and h['sub_82000200']['exact'] == {'r3', 'r4'} and
             h['sub_82000200']['id'] == 'S82000200')
        want('the forms', [ln.native_copy_form(h['sub_82000%d00' % k]) for k in (1, 2, 4)] == [old, new, new])
        for wrong in ('run', 'runs=1', 'cold'):
            open(p, 'w').write('82000100 %s\n' % wrong)
            stop = subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import localize_native as l; l.hand_entries(sys.argv[2])',
                                   os.path.join(ROOT, 'tools'), p], capture_output=True, text=True)
            want('%s stops the tool' % wrong, stop.returncode != 0 and 'hand.txt' in stop.stderr)
        text = open(os.path.join(ROOT, 'tools', 'localize_native.py'), encoding='utf-8').read()
        want('one place declares the copies, and asks', text.count('native_copy_form(hand[name])') == 1 and text.count(old) == 1 and
             "native_copy_form(hand[name]) if name in hand and not hand[name].get('prefetch')" in text)
        # 2: the patterns of the later steps
        line = ' void f_sub_82000200(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s) {'
        n = 0
        for f in sorted(os.listdir(os.path.join(ROOT, 'tools'))):
            if not f.endswith('.py') or f in ('localize_native.py', 'cold_callers.py'):
                continue
            for m in re.finditer(r"re\.compile\(((?:\s*r'[^'\n]*')+)\)", open(os.path.join(ROOT, 'tools', f), encoding='utf-8').read()):
                pat = ''.join(re.findall(r"r'([^'\n]*)'", m[1]))
                if 'void' in pat and re.search(pat, old + line):
                    n += 1
                    want('%s finds the new form' % f, bool(re.search(pat, new + line)))
        want('%d patterns looked at' % n, n >= 5)
        # 3
        got = {}
        for form in (old, new):
            src = os.path.join(t, 'a.cpp')
            open(src, 'w').write(PROGRAM % form)
            c = subprocess.run([BIN + 'g++', '-std=c++20', '-O2', '-ffunction-sections', '-c', src, '-o', src + '.o'], capture_output=True, text=True)
            if c.returncode:
                sys.exit(c.stderr)
            syms = subprocess.run([BIN + 'objdump', '-t', src + '.o'], capture_output=True, text=True).stdout
            code = subprocess.run([BIN + 'objdump', '-d', '--no-show-raw-insn', src + '.o'], capture_output=True, text=True).stdout
            root = code[code.index('<_Z4root'):]
            way = root[:root.index('ret')]  # the native's path: up to the first return
            got[form] = (next(l for l in syms.split('\n') if 'f_copy' in l and ' F ' in l).split()[3], len(re.findall(r'\bst[pr]\b[^\n]*\[sp', way)))
        want('the old form lies in %s, the new in %s' % (got[old][0], got[new][0]), 'unlikely' in got[old][0] and 'unlikely' not in got[new][0])
        want("stores to the stack on the native's path: %d and %d" % (got[old][1], got[new][1]), got[new][1] <= got[old][1])
    # 4
    name = '_ZN5banjo3hot10n_%sL14f_sub_%sINS0_4FastEEEvR10PPCContextPhRT_.isra.0'
    s = {'unlikely.' + name % ('82000900', '82000100'): 7, name % ('82000900', '82000300'): 6, 'unlikely.' + name % ('82000A00', '82000100'): 4,
         'unlikely.' + name % ('82000A00', '82000500'): 4, '__imp__sub_82000900': 2000, 'mutexLock': 900000}
    run, total = cold_callers.copies_that_run(s)
    want('which copies run: %s of %d' % (run, total), run == {'sub_82000100': 11, 'sub_82000300': 6} and total == 2021)
    want('a share too small', cold_callers.copies_that_run({**s, '__imp__sub_82000900': 9000})[0] == {'sub_82000100': 11})
    after, seen = cold_callers.hand_lines(HAND, {'sub_82000100': 11, 'sub_82000200': 9, 'sub_82000300': 6, 'sub_82000700': 5})
    want('the word is written once', after == HAND.replace('82000100 exact=r3   #', '82000100 exact=r3 runs   #') and
         seen == [('sub_82000100', False), ('sub_82000200', True)] and cold_callers.hand_lines(after, {'sub_82000100': 11})[0] == after)
    want('a line without a comment, one with nothing before it', cold_callers.hand_lines('82000100\r\n82000200#x', {'sub_82000100': 1, 'sub_82000200': 1})[0] ==
         '82000100 runs\r\n82000200 runs   #x')
    # 5
    mine = ln.hand_entries()
    want("the game's hand.txt: %d natives, %d whose copy runs" % (len(mine), sum(bool(e.get('runs')) for e in mine.values())), len(mine) > 0)
    print('ALL OK' if not bad else '%d WRONG' % len(bad))
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
