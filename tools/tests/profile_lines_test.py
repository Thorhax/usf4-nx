#!/usr/bin/env python3
"""Port 1854: tools/profile_lines.py. The parts by themselves, then the whole way with a made-up NRO, map and profile: a
small file is compiled twice, the "NRO" holds the code of one text, the objects come from a text with one statement more, and
every load of the first must be booked to its own line of the second. Needs devkitA64 for the second part (left out without).
Two builds against each other: made-up NROs with functions whose code is the same, differs in addresses only, or differs; a planted
gain of the changed code and a planted drift of the whole run have to come out apart."""
import collections
import io
import os
import re
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for d in (os.path.join(HERE, '..'), HERE):
    if os.path.isfile(os.path.join(d, 'profile_lines.py')):
        sys.path.insert(0, d)
        break
import profile_lines as P  # noqa: E402

FAILS = []


def check(cond, what):
    if not cond:
        FAILS.append(what)


# ---- words -----------------------------------------------------------------------------------------------------------
for word, want in ((0xB9400C20, 'load guest'), (0xB9400F60, 'load context'), (0xB9400FE0, 'load frame'), (0xF9000420, 'store guest'),
                   (0xA9BF7BFD, 'store frame'), (0xA9400440, 'load guest'), (0x3DC00020, 'load guest'), (0x3D800020, 'store guest'),
                   (0xF9800020, 'prefetch'), (0xF8A26820, 'prefetch'), (0x885F7C20, 'exclusive'), (0x8B020020, 'add'), (0x91000420, 'add'),
                   (0xD2800020, 'constant'), (0x54000040, 'b.cond'), (0x34000040, 'cbz'), (0x36000040, 'tbz'), (0x94000001, 'bl'),
                   (0x14000001, 'b'), (0xD65F03C0, 'ret'), (0xD63F0020, 'blr'), (0xD503201F, 'nop'), (0x90000000, 'address'),
                   (0x9B027C20, 'multiply'), (0x5AC00820, 'byte swap, shift'), (0x1E222820, 'float, vector'), (0x58000040, 'load constant'),
                   (0x9A821020, 'select'), (0xB8408420, 'load guest'), (0x39C00020, 'load guest')):
    check(P.kind(word) == want, 'kind of %08x: %s, not %s' % (word, P.kind(word), want))
check(P.exact(0x94000001) == P.exact(0x94000777) and P.exact(0xB9400C20) != P.exact(0xB9400C21), 'exact leaves only the jump distance out')
check(P.coarse(0xB9400C20) == P.coarse(0xB9400C41) and P.coarse(0xB9400C20) != P.coarse(0xB9401020), 'coarse leaves registers out and keeps displacements')
check(P.coarse(0xB9400FE0) == P.coarse(0xB94013E1), 'coarse leaves frame offsets out')

# ---- code beside code ------------------------------------------------------------------------------------------------
a = [0xB9400020 | (i % 900) << 10 for i in range(400)]
b = a[:100] + [0xD503201F] * 3 + a[100:250] + a[260:]
m = P.align(a, b)
check(all(m.get(i) == i for i in range(100)), 'align: the part before the change')
check(all(m.get(i) == i + 3 for i in range(100, 250)), 'align: behind the added words')
check(all(m.get(i) == i - 7 for i in range(260, 400)), 'align: behind the words that are gone')
check(not any(i in m for i in range(250, 260)), 'align: a word that is gone has no partner')
other = [w ^ 1 for w in a]
check(P.align(a, other) == {i: i for i in range(400)}, 'align: other registers')
v = [m[i] for i in sorted(m)]
check(v == sorted(set(v)), 'align: increasing')
check(P.align([], a) == {} and P.align(a, []) == {}, 'align: an empty side')

# ---- texts -----------------------------------------------------------------------------------------------------------
h = P.hits(['// head', 'void f() {', '\tx;', '\ts.Hit(4);', '\ty;', '\ts.Hit(4);', '}', '\tz;'])
check(h[3] is None and h[5] == (4, 1) and h[6] == (4, 2) and h[7] is None and h[8] is None, 'hits: %s' % h)
s = P.shares({(1, 'a'): 30, (1, 'b'): 28, (1, 'c'): 2, (2, 'a'): 30})
check(s == {(1, 'a'): .25, (1, 'b'): .25, (1, 'c'): .5, (2, 'a'): .5}, 'shares: %s' % s)

LOG = '''==== 0.0 s | mode: startup | game 134400000.0 fps | CPU total 0%
-- thread 9 "Main XThread": CPU 50.0% | priority 0x3B
        9.0%  pc image+0x100 x99
==== 10.0 s | mode: normal | game 60.0 fps | CPU total 9%
     clocks: CPU 1000.0 MHz, GPU 1.0 MHz
-- thread 9 "Main XThread": CPU 50.0% | priority 0x3B
        9.0%  pc image+0x100 x99
==== 20.0 s | mode: normal | game 50.0 fps | CPU total 9%
     clocks: CPU 1000.0 MHz, GPU 1.0 MHz
-- thread 9 "Main XThread": CPU 40.0% | priority 0x3B
@@
-- thread 8 "Draw": CPU 90.0% | priority 0x3B
        9.0%  pc image+0x100 x50
'''
MAP = '''
 .text          0x0000000000000000        0x0 crtbegin.o
 .text.a_section_with_a_long_name
                0x0000000000000080       0x20 a.o
                0x0000000000000080                a
 .text.hot.sub_82000000
                0x0000000000000100      @@ b.o
 .data          0x0000000000001000       0x10 b.o
'''
SOURCE = '''#include "../helper.h"
template <class S> void game(S& s, u32* p, u32* q, volatile u32* w) {
\ts.Hit(0);
\tu32 a = p[3];
@@\tu32 b = p[a & 7];
\ts.Hit(1);
\tu32 c = q[b & 7] + q[9];
\tw[0] = b;
\tw[1] = c * 3;
\tif (c) w[2] = help(p, 5);  // p[5]
\tw[3] = q[11];
}
'''


def compiler():
    for d in (os.environ.get('DEVKITPRO', ''), 'C:/devkitPro'):
        for x in ('.exe', ''):
            p = os.path.join(d, 'devkitA64', 'bin', 'aarch64-none-elf-g++' + x)
            if os.path.isfile(p):
                return p
    return None


def expression(w):
    """what a load of SOURCE reads: p comes in x0, q in x1"""
    base = 'pq'[(w >> 5) & 31]
    return '%s[%s & 7]' % (base, 'ab'[base == 'q']) if (w >> 21) & 1 and not (w >> 24) & 1 else '%s[%d]' % (base, (w >> 10) & 4095)


def whole_way(cxx):
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(t + '/gen/hot')
        os.makedirs(t + '/obj')

        def build(name, extra, out):
            text = SOURCE.replace('@@', extra)
            with open(t + '/gen/hot/n_82000000.h', 'w', newline='\n') as f:
                f.write(text)
            with open(t + '/%s.cpp' % name, 'w', newline='\n') as f:
                f.write('#include "gen/hot/n_82000000.h"\nstruct S { void Hit(int) {} };\n__attribute__((section(".text.hot.sub_82000000")))\n'
                        'void sub_82000000(u32* p, u32* q, volatile u32* w) { S s; game(s, p, q, w); }\n')
            with open(t + '/gen/helper.h', 'w', newline='\n') as f:
                f.write('typedef unsigned u32;\nstatic inline u32 help(u32* p, int i) {\n\treturn p[i];\n}\n')
            subprocess.run([cxx, '-O2', '-g1', '-ffunction-sections', '-c', name + '.cpp', '-o', out], cwd=t, check=True)
            return text.split('\n')
        build('old', '', 'old.o')
        new_text = build('new', '\tw[7] = a ^ 0x55;\n', 'obj/new.o')
        section = '.text.hot.sub_82000000'
        code = P.code_sections(t + '/old.o')[section]
        words = struct.unpack('<%dI' % (len(code) // 4), code)
        nro = bytearray(0x100) + code
        struct.pack_into('<4s', nro, 16, b'NRO0')
        struct.pack_into('<II', nro, 0x20, 0, len(nro))
        open(t + '/a.nro', 'wb').write(nro)
        open(t + '/a.map', 'w').write(MAP.replace('@@', '0x%x' % len(code)))
        loads = [i for i, w in enumerate(words) if P.kind(w) == 'load guest']
        check(len(loads) >= 5, 'the small file has its loads (%d)' % len(loads))
        open(t + '/p.log', 'w').write(LOG.replace('@@', '\n'.join('        9.0%%  pc image+0x%x x%d' % (0x100 + 4 * i, 10 + k) for k, i in enumerate(loads))
                                                  + '\n        1.0%  pc image+0x84 x7\n        1.0%  pc image+0x5000 x5'))
        samples, cycles, used = P.read_profiles([t + '/p.log'], '^Main', 1, 0)
        n = sum(10 + k for k in range(len(loads)))
        check(used == 1 and sum(samples.values()) == n + 12, 'the profile: thread and reports (%d, %d)' % (used, sum(samples.values())))
        check(abs(cycles - 0.4 * 1e9 / 50) < 1, 'cycles a frame %s' % cycles)
        sections = P.read_map(t + '/a.map')
        check([x[2] for x in sections] == ['.text.a_section_with_a_long_name', section], 'the map: %s' % sections)
        counts = {('sub_82000000', 0): 200, ('sub_82000000', 1): 400}
        rows, outside = P.place(samples, P.read_nro(t + '/a.nro'), sections, [t + '/obj/new.o'], t + '/gen', counts, 100)
        check(outside == 7, 'a sample in code without an object: %d' % outside)
        check(len(rows) == len(loads) and all(x.file == 'n_82000000.h' for x in rows), 'every load is placed: %s' % [(x.file, x.line) for x in rows])
        for x in rows:
            want = expression(x.word)  # from the instruction itself, not from a line table
            check(want in x.text and x.text == new_text[x.line - 1].strip(), 'the load of %s is booked to "%s"' % (want, x.text))
            check(x.runs == (2 if x.line <= 6 else 4), 'runs a frame of line %d: %s' % (x.line, x.runs))
        out = []
        P.report(rows, outside, samples, cycles, 5, out.append)
        check('on a line %d' % n in out[0] and any('100.0 %  load guest' in l for l in out), 'the report: %s' % out[:4])
        r = subprocess.run([sys.executable, P.__file__, t + '/p.log', '--nro', t + '/a.nro', '--map', t + '/a.map', '--objects', t + '/obj',
                            '--text', t + '/gen', '--from-report', '1', '--out', t + '/r.txt'], capture_output=True, text=True)
        check(r.returncode == 0 and 'n_82000000.h' in r.stdout and io.open(t + '/r.txt', encoding='utf-8').read().replace('\r', '') == r.stdout.replace('\r', ''),
              'the command line: %s' % (r.stderr[-300:]))
        r = subprocess.run([sys.executable, P.__file__, t + '/p.log', '--nro', t + '/a.nro', '--map', t + '/a.map', '--objects', t + '/obj',
                            '--thread', 'Nobody'], capture_output=True, text=True)
        check(r.returncode != 0 and 'no sample' in r.stderr, 'a thread that is not there is said so')


# ---- two builds ------------------------------------------------------------------------------------------------------
W = P.without_addresses
ADRP, ADDLO, LDRLO, LDR = 0x90000001, 0x91000021, 0xF9400022, 0xF9400062      # adrp x1; add x1, x1, #lo; ldr x2, [x1, #lo]; ldr x2, [x3]
check(W([ADRP | 5 << 5, LDRLO | 7 << 10]) == W([ADRP | 9 << 5, LDRLO | 3 << 10]), 'an address is none of the code')
check(W([LDRLO | 7 << 10]) != W([LDRLO | 3 << 10]), 'a displacement from another register is code')
check(W([ADRP, ADDLO | 1 << 10, LDRLO | 7 << 10]) == W([ADRP, ADDLO | 1 << 10, LDRLO | 3 << 10]), 'a displacement from a static object is where it lies')
check(W([ADRP, 0xAA0103E3, LDR | 7 << 10]) == W([ADRP, 0xAA0103E3, LDR | 3 << 10]), 'also through a copy of its address')
check(W([ADRP, 0xF9400023, LDR | 7 << 10]) != W([ADRP, 0xF9400023, LDR | 3 << 10]), 'not from a pointer that was loaded there')
check(W([ADRP, 0xF9400041, LDRLO | 7 << 10]) != W([ADRP, 0xF9400041, LDRLO | 3 << 10]), 'not when the register holds something else by then')
check(W([0x94000010]) == W([0x94000999]) and W([0x54000040, 0xD503201F, 0xD503201F]) != W([0x54000020, 0xD503201F, 0xD503201F]), 'calls and branches')
check(W([0x14000001, 0xD503201F, 0xD503201F]) != W([0x14000002, 0xD503201F, 0xD503201F]) and W([0x14000100]) == W([0x14000200]), 'a jump inside, a jump out')


def two_builds():
    import random
    nop = 0xD503201F

    def build(words, gap, names):      # -> the code and the map's sections
        code, at, sections = [nop] * gap, gap * 4, []
        for w, (name, obj) in zip(words, names):
            sections.append((at, 4 * len(w), name, obj))
            code += w + [nop] * gap
            at += 4 * (len(w) + gap)
        return struct.pack('<%dI' % len(code), *code), sections
    far = lambda n: [ADRP | n << 5, LDRLO | n << 10, 0x94000000 | 40 * n, 0xD65F03C0]
    names = [('.text.host', 'a.cpp.obj'), ('.text', 'x.o'), ('.text', 'y.o'), ('.text.hot.sub_82000000', 'g.o'), ('.text.hot.sub_82000004', 'g.o')]
    A = build([far(3), [nop, LDR, nop], [nop, LDR, LDR], [LDR, LDR, nop], [LDR, nop, nop]], 4, names)
    B = build([far(5), [nop, LDR, nop], [nop, LDR, LDR], [LDR, nop, nop], [LDR | 1 << 10, nop, nop]], 7, names)
    dice = random.Random(1854)

    def reports(sections, weights, n):
        out = []
        for _ in range(n):
            each = 1 + dice.uniform(-0.08, 0.08)      # the scene: every function alike
            c = collections.Counter({at + 4: round(w * each + dice.gauss(0, w ** .5)) for (at, _, _, _), w in zip(sections, weights)})
            out.append((c, 1e6 * sum(c.values()) / 1000))
        return out
    base = [150, 60, 40, 500, 250]
    for name, code, drift in (('nothing', 1.0, 1.0), ('a drift of 5 %', 1.0, 1.05), ('a gain of 10 %', .9, 1.0), ('a gain of 10 % under a drift of 5 %', .9, 1.05)):
        x = (reports(A[1], base, 60), A[0], A[1])
        y = (reports(B[1], [w * drift * (code if n[0].startswith('.text.hot') else 1) for w, n in zip(base, names)], 60), B[0], B[1])
        r = P.compare(x, y)
        check({k[0] for k in r['control']} == {('.text.host', ''), ('.text', 'x.o'), ('.text', 'y.o')}, '%s: the control: %s' % (name, r['control']))
        check(abs(r['effect'] - (code - 1)) < 3 * r['error'] and .005 < r['error'] < .025, '%s: %.3f +- %.3f, not %.3f' % (name, r['effect'], r['error'], code - 1))
        out = []
        P.report_pair(x, y, r, 3, out.append)
        check(any("the code's effect" in l for l in out) and any('25' in l and 'control:' in l for l in out), 'the report of a pair: %s' % out[:4])
    check({k[0][1] for k in P.compare(x, y, 'host')['control']} == {'x.o', 'y.o'}, 'a helper is no control')
    check(all(re.search(P.HELPERS, n) for n in ('.text.unlikely.rex_call_target_kept', '.text._Z13RexCallTargetR10PPCContextPhj', '.text.unlikely.rex_quiet.RexKeptCallGo')) and not re.search(P.HELPERS, '.text._ZN3rex11reset_guard3RunE'), 'the names of the helpers')
    check(len(P.compare(x, y, None, 'sub_82000004')['control']) == 4, 'control by name')
    # the second build has the host function and a changed one in other objects, and a dropped copy at address 0; two plain .text sections stay apart
    moved = [(0, 16, '.text.host', 'gone.o')] + [(a, z, k, {'a.cpp.obj': 'b.cpp.obj', 'g.o': 'h.o'}.get(o, o)) for a, z, k, o in B[1]]
    r = P.compare((reports(A[1], base, 20), A[0], A[1]), (reports(B[1], base, 20), B[0], moved))
    check([k[0][0] for k in r['control']] == ['.text.host', '.text', '.text'] and len(r['rest']) == 2 and all(k[1] and k[2] for k in r['control'] + r['rest']), 'functions that moved to another object: %s' % (r['control'] + r['rest'],))
    r = P.compare((reports(A[1], base, 20), A[0], A[1]), (reports(B[1], base, 20), B[0], B[1] + [(B[1][0][0] + 8, 4, '.text.host', 'c.o')]))
    check(('.text.host', 'a.cpp.obj') in [k[0] for k in r['control'] + r['rest']], 'a name in two objects is told apart by the object')
    # a change of one function only, in the middle of the run: the scatter between the reports has to be in the error
    x = (reports(A[1], base, 20), A[0], A[1])
    y = (reports(B[1], base, 10) + reports(B[1], [150, 60, 40, 1000, 250], 10), B[0], B[1])
    r = P.compare(x, y)
    check(r['error'] > 1.5 * r['counts'], 'reports that differ among themselves widen the error: %.3f, counts %.3f' % (r['error'], r['counts']))
    # through the files
    with tempfile.TemporaryDirectory() as t:
        logs = []
        for n, (code, sections) in enumerate((A, B)):
            nro = bytearray(0x80) + code
            struct.pack_into('<4s', nro, 16, b'NRO0')
            struct.pack_into('<II', nro, 0x20, 0, len(nro))
            open(t + '/%d.nro' % n, 'wb').write(nro)
            open(t + '/%d.map' % n, 'w').write(''.join(' %s\n                0x%016x       0x%x C:/build%d/lib%s\n' % (k, a + 0x80, z, n, '/x.a(%s)' % o if o != 'g.o' else '/' + o) for a, z, k, o in sections))
            lines = '\n'.join('        9.0%%  pc image+0x%x x%d' % (a + 0x84, w) for (a, _, _, _), w in zip(sections, base))
            open(t + '/%d.log' % n, 'w').write(LOG.replace('@@', lines))
            logs.append(P.read_map(t + '/%d.map' % n, True))
        check([x[3] for x in logs[0]] == [o for _, o in names] and [len(x) for x in P.read_map(t + '/0.map')] == [3] * 5, 'the map with files: %s' % logs[0])
        run = lambda *x: subprocess.run([sys.executable, P.__file__, t + '/0.log', '--nro', t + '/0.nro', '--map', t + '/0.map', '--from-report', '1', *x], capture_output=True, text=True)
        r = run('--against', t + '/1.log', '--nro2', t + '/1.nro', '--map2', t + '/1.map')
        check(r.returncode == 0 and '1 and 1 reports, 1000 and 1000 samples' in r.stdout and '25.0 %' in r.stdout and '+0.0 % +-' in r.stdout, 'the command line for two builds: %s' % (r.stderr[-300:] + r.stdout[:400]))
        check(run('--against', t + '/1.log').returncode != 0 and run().returncode != 0, 'what is missing is said')


two_builds()
cxx = compiler()
if cxx:
    whole_way(cxx)
for f in FAILS:
    print('FAIL', f)
print('profile_lines_test: %s%s' % ('%d failed' % len(FAILS) if FAILS else 'OK', '' if cxx else ' (no devkitA64: the whole way left out)'))
sys.exit(bool(FAILS))
