#!/usr/bin/env python3
"""The busy variables' list from a profile to the linked block (port 1561): tools/hot_data_carry.py, hot_data.py, hot_data_ld.py, hot_data_check.py,
run on a small program compiled and linked twice with the Switch's compiler: once as it was profiled, once with a function changed, a variable
renamed and a function gone. What is checked: samples land on the same access in the new code, the renamed variable is found, one two threads write
stays out, an earlier list's names are kept only where the build has them, the link holds the block, and the check says so when it is lost.

    python tools/tests/hot_data_test.py
"""
import collections
import os
import pickle
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, '..')
sys.path.insert(0, TOOLS)
import hot_data  # noqa: E402

BIN = os.environ.get('DEVKITA64_BIN', 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-')
SCRIPT = '''ENTRY(_start)
SECTIONS {
  . = 0x1000;
  .text : { *(.text .text.*) }
  .rodata : { *(.rodata .rodata.*) }
  . = ALIGN(0x1000);
  .data : { *(.data .data.* .gnu.linkonce.d.*) }
  .bss : { *(.bss .bss.* COMMON) }
}
'''
SOURCE = '''
#define V __attribute__((used)) volatile
V int g_setting = 7; char pad0[300] = {1}; V int %(counter)s; char pad1[300]; V int g_seldom = 3; char pad2[300] = {2};
V int g_both; char pad3[300]; V int g_other = 5; char pad4[300]; V long g_draw_only = 1;
extern "C" {
__attribute__((noinline)) int Draw(int x) { %(more)s x += g_setting; %(counter)s = x; x ^= x << 3; g_both = x; return x * g_seldom; }
__attribute__((noinline)) int Stage(int x) { x -= g_setting; g_both = x + 1; return x + g_other; }
%(gone)s
__attribute__((noinline)) int Never(int x) { return x + (int)g_draw_only; }
void _start() { for (int i = 0;; ++i) { Draw(i); Stage(i); Never(i); %(call)s } }
}
'''


def run(*a, ok=True):
    p = subprocess.run([str(x) for x in a], capture_output=True, text=True)
    if ok and p.returncode:
        sys.exit('hot_data_test: %s\n%s%s' % (' '.join(map(str, a))[:300], p.stdout, p.stderr))
    return p


def build(d, name, script, **kw):
    src, elf, mp = d + name + '.cpp', d + name + '.elf', d + name + '.map'
    open(src, 'w').write(SOURCE % kw)
    run(BIN + 'g++', '-O2', '-ffunction-sections', '-fdata-sections', '-fPIE', '-nostdlib', '-static', '-T', script, '-Wl,-Map,' + mp, src, '-o', elf)
    return elf, mp


def main():
    bad = []

    def want(what, good):
        print('%s %s' % ('ok   ' if good else 'WRONG', what))
        if not good:
            bad.append(what)

    # Port 1587: whose a variable is (samples near its uses, kinds of its uses, samples near its writes).
    G = hot_data.group_for
    for what, heat, uses, writes, group in (
            ('read by two', dict(a=5, b=5), dict(a='r', b='r'), {}, 'read'),
            ('one thread\'s, its write not seen', dict(a=50), dict(a='rw'), {}, 'a'),
            ('busy, a first-use write in two busy functions', dict(a=60, b=50), dict(a='rw', b='rwp'), {}, 'read'),
            ('the same with few samples', dict(a=2, b=2), dict(a='rw', b='r'), {}, None),
            ('written by one, read by both', dict(a=60, b=50), dict(a='rw', b='r'), dict(a=4), None),
            ('written by one, the other hardly there', dict(a=111, b=2), dict(a='rw', b='rw'), dict(a=25, b=2), 'a'),
            ('written by both', dict(a=111, b=2), dict(a='rw', b='rw'), dict(a=5, b=2), None),
            ('counted by two with an atomic', dict(a=30, b=1), dict(a='a', b='a'), dict(a=20, b=6), None)):
        want('%s: %s' % (what, group), G(collections.Counter(heat), {k: set(v) for k, v in uses.items()}, collections.Counter(writes)) == group)
    seldom = collections.Counter(a=20, b=20), dict(a={'w'}, b={'w'}), collections.Counter()
    want('a switch both threads may set in one function: read', G(*seldom, dict(a={1, 2}, b={2})) == 'read')
    want('a queue, written by each thread in a function of its own: None', G(*seldom, dict(a={1}, b={2})) is None)
    walk = [(4 * i,) + x for i, x in enumerate((
        ('adrp', 'x0, 1000'), ('add', 'x0, x0, #0x40'), ('ldr', 'x1, [x0]'), ('bl', '2000'),          # read, then only left in its register
        ('adrp', 'x0, 1000'), ('add', 'x0, x0, #0x80'), ('bl', '2000'),                               # passed
        ('adrp', 'x1, 1000'), ('add', 'x1, x1, #0xc0'), ('ldarb', 'w0, [x1]'), ('stlr', 'w0, [x1]'),  # an acquire load, a release store
        ('adrp', 'x2, 1000'), ('add', 'x2, x2, #0x100'), ('ldaxr', 'w0, [x2]')))]
    want('a load, a passed address, an acquire load, a release store, an exclusive pair',
         [(a - 0x1000, k) for _, a, k in hot_data.accesses(walk)] == [(0x40, 'r'), (0x80, 'p'), (0xc0, 'r'), (0xc0, 'w'), (0x100, 'a')])

    with tempfile.TemporaryDirectory() as t:
        d = t.replace('\\', '/') + '/'
        open(d + 'plain.ld', 'w').write(SCRIPT)
        old, old_map = build(d, 'old', d + 'plain.ld', counter='g_count_old', more='',
                             gone='V long g_gone = 9; __attribute__((noinline)) int Gone(int x) { return x + (int)g_gone; }', call='Gone(i);')
        changed = dict(counter='g_count_new', more='if (x > 100000) { g_other = x; x = x / 3 + 1; }', gone='', call='')
        new, new_map = build(d, 'new', d + 'plain.ld', **changed)
        nm = d + 'old.nm'
        open(nm, 'w').write(run(BIN + 'nm', '-S', '--defined-only', old).stdout)
        code = {f[2]: f for f in hot_data.functions(nm)}
        dis = hot_data.disassemble(BIN + 'objdump', old, [(code[f][0], code[f][0] + code[f][1]) for f in ('Draw', 'Stage', 'Gone')])
        log = d + 'profile.log'
        with open(log, 'w') as f:
            for thread, name in (('render#1', 'Draw'), ('stage#2', 'Stage'), ('render#1', 'Gone')):
                f.write('-- thread 1 "%s": CPU 10.0%%\n' % thread)
                for pc, mn, _ in dis[code[name][0]]:
                    if mn.startswith(('ld', 'st')):
                        f.write('  1.0%%  pc image+0x%x x10\n' % pc)
        py = sys.executable
        for src in ('old.nm', 'old.map'):  # (either says where the old build's functions are)
            out = run(py, TOOLS + '/hot_data_carry.py', '--old-elf', old, '--old-map', d + src, '--log', log, '--elf', new, '--map', new_map,
                      '--pkl', d + 'c.pkl', '--nm', d + 'new.nm').stdout
            want('%s: a function that is gone is counted as gone' % src, re.search(r'render .*their function gone +[1-9]', out) is not None)
        c = pickle.load(open(d + 'c.pkl', 'rb'))
        F = {f[2]: f for f in hot_data.functions(d + 'new.nm')}
        at = hot_data.disassemble(BIN + 'objdump', new, [(F['Draw'][0], F['Draw'][0] + F['Draw'][1])])[F['Draw'][0]]
        kinds = {pc: mn[:2] for pc, mn, _ in at}
        want('the samples of loads and stores are on loads and stores', c['render'] and all(kinds.get(p) in ('ld', 'st') for p in c['render']))
        want('none is lost in the functions both have', sum(c['render'].values()) == 10 * sum(
            mn.startswith(('ld', 'st')) for _, mn, _ in dis[code['Draw'][0]]))
        run(py, TOOLS + '/hot_data.py', '--elf', old, '--map', old_map, '--nm', nm, '--log', log, '--out', d + 'old.txt', '--objdump', BIN + 'objdump')
        open(d + 'base.txt', 'w').write('[read]\n.data.g_gone 8 50\n.data.g_draw_only 8 40\n.data.pad0 300 40\n.data.g_light 4 1\n')
        run(py, TOOLS + '/hot_data.py', '--elf', new, '--map', new_map, '--nm', d + 'new.nm', '--pkl', d + 'c.pkl', '--keep', d + 'old.txt',
            '--keep', d + 'base.txt:3', '--out', d + 'new.txt', '--objdump', BIN + 'objdump')
        L = {n: (g, w) for g, w, n in hot_data.listed(d + 'new.txt')}
        want('the setting both threads read is in [read]', L.get('.data.g_setting', ('',))[0] == 'read')
        want("the renamed counter is the render thread's", L.get('.bss.g_count_new', ('',))[0] == 'render')
        want('what two threads write is in no group', not any('g_both' in n for n in L))
        want("an earlier list's variable stays where the build has it, last", L.get('.data.g_draw_only') == ('read', 1))
        want('one the build does not have, or too large, goes', not any('g_gone' in n or 'pad' in n or 'g_light' in n for n in L))
        run(py, TOOLS + '/hot_data_ld.py', '--ld', d + 'plain.ld', '--list', d + 'new.txt', '--out', d + 'hot.ld')
        _, hot_map = build(d, 'hot', d + 'hot.ld', **changed)
        p = run(py, TOOLS + '/hot_data_check.py', hot_map, d + 'new.txt', ok=False)
        want('the linked block passes the check: ' + p.stdout.strip()[:120], p.returncode == 0)
        p = run(py, TOOLS + '/hot_data_check.py', new_map, d + 'new.txt', ok=False)
        want('a build that lost the block fails it', p.returncode == 1 and 'NO BLOCK' in p.stdout)
        text = open(d + 'hot.ld').read()
        i = text.index('*(.data.g_setting ')
        open(d + 'cut.ld', 'w').write(text[:i] + text[text.index('\n', i):])
        _, cut_map = build(d, 'cut', d + 'cut.ld', **changed)
        p = run(py, TOOLS + '/hot_data_check.py', cut_map, d + 'new.txt', ok=False)
        want('a listed variable outside the block fails it', p.returncode == 1 and 'g_setting at' in p.stdout)
        open(d + 'mix.ld', 'w').write(re.sub(r'\n\s*\. = ALIGN\(64\); /\* (?!read)[^\n]*', '', text))
        _, mix_map = build(d, 'mix', d + 'mix.ld', **changed)
        p = run(py, TOOLS + '/hot_data_check.py', mix_map, d + 'new.txt', ok=False)
        want('two groups on one line fail it', p.returncode == 1 and 'belongs to' in p.stdout)
    print('ALL OK' if not bad else '%d WRONG' % len(bad))
    return bool(bad)


if __name__ == '__main__':
    sys.exit(main())
