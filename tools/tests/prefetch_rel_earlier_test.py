#!/usr/bin/env python3
"""pgr4-nx (2026-12-13): the two things tools/prefetch_tune.py learned on Project Gotham Racing 4, on a made-up trace: an array of
words that are no pointers until a base is added ("rel"; tools/prefetch_ahead.py, relative()), and a wait whose address an
earlier access in another function tells at a fixed distance (--earlier; tools/miss_replay.cpp, "mine"). Port 1557: or through
pointers in memory (--hops).
  python tools/tests/prefetch_rel_earlier_test.py      (devkitPro's clang++)"""
import os
import random
import re
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import prefetch_ahead as pa  # noqa: E402

CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
CODE = r'''static void look_into(PPCContext& ctx) {
	// lbz r9,5004(r23)
	r9.u64 = REX_LOAD_D_U8(r23.u32, 5004);
}
DEFINE_REX_FUNC(sub_82001000) {
	// lwz r11,20(r29)
	r11.u64 = REX_LOAD_D_U32(r29.u32, 20);
	// lwz r10,0(r28)
	ctx.r10.u64 = REX_LOAD_D_U32(r28.u32, 0);
	// add r3,r11,r10
	ctx.r3.u64 = r11.u64 + ctx.r10.u64;
	// lwz r11,4(r3)
	r11.u64 = REX_LOAD_D_U32(ctx.r3.u32, 4);
	// stw r11,0(r1)
	REX_STORE_D_U32(r1.u32, 0, r11.u32);
}
DEFINE_REX_FUNC(sub_82002000) {
	// lbz r5,0(r4)
	r5.u64 = REX_LOAD_D_U8(r4.u32, 0);
}
DEFINE_REX_FUNC(sub_82003000) {
	// lbz r6,5000(r4)
	r6.u64 = REX_LOAD_D_U8(r4.u32, 5000);
}
DEFINE_REX_FUNC(sub_82004000) {
	// lwz r7,8(r27)
	r7.u64 = REX_LOAD_D_U32(r27.u32, 8);
}
DEFINE_REX_FUNC(sub_82004100) {
	// lbz r7,24(r27)
	r7.u64 = REX_LOAD_D_U8(r27.u32, 24);
}
DEFINE_REX_FUNC(sub_82004200) {
	// lwz r8,12(r27)
	r8.u64 = REX_LOAD_D_U32(r27.u32, 12);
	// lwz r9,20(r8)
	r9.u64 = REX_LOAD_D_U32(r8.u32, 20);
	// lbz r10,40(r9)
	r10.u64 = REX_LOAD_D_U8(r9.u32, 40);
}
DEFINE_REX_FUNC(sub_82005000) {
	// lbz r7,4(r26)
	r7.u64 = REX_LOAD_D_U8(r26.u32, 4);
}
DEFINE_REX_FUNC(sub_82005100) {
	// lwz r12,8(r26)
	r12.u64 = REX_LOAD_D_U32(r26.u32, 8);
	// lwzx r3,r12,r31
	r3.u64 = REX_LOAD_U32(r12.u32 + r31.u32);
	// lbz r11,20(r3)
	r11.u64 = REX_LOAD_D_U8(r3.u32, 20);
}
DEFINE_REX_FUNC(sub_82006000) {
	// lbz r7,4(r25)
	r7.u64 = REX_LOAD_D_U8(r25.u32, 4);
}
DEFINE_REX_FUNC(sub_82006100) {
	// lwz r12,8(r25)
	r12.u64 = REX_LOAD_D_U32(r25.u32, 8);
	// lbz r11,20(r12)
	r11.u64 = REX_LOAD_D_U8(r12.u32, 20);
	// lwz r14,12(r25)
	r14.u64 = REX_LOAD_D_U32(r25.u32, 12);
	// lbz r11,24(r14)
	r11.u64 = REX_LOAD_D_U8(r14.u32, 24);
	// lwz r15,16(r25)
	r15.u64 = REX_LOAD_D_U32(r25.u32, 16);
	// lbz r11,28(r15)
	r11.u64 = REX_LOAD_D_U8(r15.u32, 28);
}
DEFINE_REX_FUNC(sub_82007000) {
	// lbz r7,8(r23)
	r7.u64 = REX_LOAD_D_U8(r23.u32, 8);
}
'''
LINES = CODE.split('\n')
SITES = ['REX_LOAD_D_U32(r29.u32, 20)', 'REX_LOAD_D_U32(r28.u32, 0)', 'REX_LOAD_D_U32(ctx.r3.u32, 4)', 'REX_STORE_D_U32(', 'REX_LOAD_D_U8(r4.u32, 0)', 'REX_LOAD_D_U8(r4.u32, 5000)',
         'REX_LOAD_D_U32(r27.u32, 8)', 'REX_LOAD_D_U8(r27.u32, 24)', 'REX_LOAD_D_U32(r27.u32, 12)', 'REX_LOAD_D_U32(r8.u32, 20)', 'REX_LOAD_D_U8(r9.u32, 40)',
         'REX_LOAD_D_U8(r26.u32, 4)', 'REX_LOAD_D_U32(r26.u32, 8)', 'REX_LOAD_U32(r12.u32 + r31.u32)', 'REX_LOAD_D_U8(r3.u32, 20)',
         'REX_LOAD_D_U8(r25.u32, 4)', 'REX_LOAD_D_U32(r25.u32, 8)', 'REX_LOAD_D_U8(r12.u32, 20)', 'REX_LOAD_D_U32(r25.u32, 12)', 'REX_LOAD_D_U8(r14.u32, 24)', 'REX_LOAD_D_U32(r25.u32, 16)', 'REX_LOAD_D_U8(r15.u32, 28)',
         'REX_LOAD_D_U8(r23.u32, 8)', 'REX_LOAD_D_U8(r23.u32, 5004)']
NAMES = ''.join('%d C:/x/app/generated/a_recomp.0.cpp %d\n' % (k + 1, 1 + next(n for n, l in enumerate(LINES) if s in l)) for k, s in enumerate(SITES))
N = 4000
bad = []


def check(name, ok, seen=''):
    print('%-86s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


def trace(path, seed, chains=False, fields=False):
    rnd, out = random.Random(seed), []

    def rec(ea, value, site, th=1):
        out.append(struct.pack('<III', ea & 0xFFFFFFFF, value & 0xFFFFFFFF, site | th << 24))

    def work(n, th=1):
        for k in range(n):
            rec(0x7000 + 4 * (k & 15), 0, 4, th)
    block = 0xB0000000
    off = [64 * rnd.randrange(1 << 20) for _ in range(N)]
    for i in range(N):      # a node's inputs: offsets into a block, eight bytes apart
        rec(0xA0700014, block, 1)
        rec(0xA0800000 + 8 * i, off[i], 2)
        rec(block + off[i] + 4, 7, 3)
        work(100)
    for i in range(N):      # an object looked at by one function, and 5,000 bytes on by another one later: no pointer loaded
        p = 0xC0000000 + 64 * rnd.randrange(1 << 20)
        rec(p, 0, 5, 2)
        work(60, 2)
        rec(p + 5000, 0, 6, 2)
        work(60, 2)
    for i in range(N if fields else 0):      # port 1557: three loads of their own behind an object's three fields, side by side; one earlier place knows the object
        o, what = 0xA0B00000 + 64 * (i & 7), [0xB9000000 + 128 * rnd.randrange(1 << 19) for _ in range(3)]
        rec(o + 4, 0, 16, 5)
        work(90, 5)
        for k in range(3):
            rec(o + 8 + 4 * k, what[k], 17 + 2 * k, 5)
            rec(what[k] + 20 + 4 * k, 0, 18 + 2 * k, 5)
        work(30, 5)
    for i in range(N if fields else 0):      # and a wait in a helper's body, which has no guest address; the earlier look at the object has one
        p = 0xC8000000 + 64 * rnd.randrange(1 << 20)
        rec(p + 8, 0, 23, 6)
        work(60, 6)
        rec(p + 5004, 0, 24, 6)
        work(60, 6)
    if not chains:
        open(path, 'wb').write(b''.join(out))
        return
    for i in range(N):      # port 1557: an object looked at twice, and later a line two pointers behind it: nothing before it holds either pointer
        h, p, q = (base + 128 * rnd.randrange(1 << 19) for base in (0xA1000000, 0xA6000000, 0xAB000000))
        rec(h + 8, 0, 7, 3)
        work(90, 3)
        rec(h + 24, 0, 8, 3)
        work(90, 3)
        rec(h + 12, p, 9, 3)
        rec(p + 20, q, 10, 3)
        rec(q + 40, 0, 11, 3)
        work(30, 3)
    for i in range(N):      # and an array of three pointers behind an object, its three objects read in a loop later
        o, array = 0xA0A00000 + 64 * (i & 7), 0xA0A01000 + 64 * (i & 7)
        what = [0xB1000000 + 128 * rnd.randrange(1 << 19) for _ in range(3)]
        rec(o + 4, 0, 12, 4)
        work(90, 4)
        rec(o + 8, array, 13, 4)
        for k in range(3):
            rec(array + 4 * k, what[k], 14, 4)
            rec(what[k] + 20, 0, 15, 4)
        work(30, 4)
    open(path, 'wb').write(b''.join(out))


with tempfile.TemporaryDirectory() as d:
    env = dict(os.environ, PATH=os.path.dirname(CLANG) + ';' + os.environ['PATH'])
    exe = os.path.join(d, 'miss_replay.exe')
    r = subprocess.run([CLANG, '-std=c++23', '-O2', '-static', '-I' + os.path.join(ROOT, 'app', 'src'), '-I' + os.path.join(ROOT, 'sdk', 'include'), os.path.join(ROOT, 'tools', 'miss_replay.cpp'), '-o', exe],
                       capture_output=True, text=True, env=env)
    if r.returncode:
        print(r.stderr[:3000])
        sys.exit('miss_replay does not compile')
    check('the word, where its sum is used, the base', pa.relative(LINES) == {0x82001004: (0x8200100C, 4, 0, 'r11')}, pa.relative(LINES))
    a, b = os.path.join(d, 'a.bin'), os.path.join(d, 'b.bin')
    trace(a, 1)
    trace(b, 2)
    for sub in ('gen', 'raw'):
        os.mkdir(os.path.join(d, sub))
        open(os.path.join(d, sub, 'a_recomp.0.cpp'), 'w', newline='\n').write(CODE)
    open(os.path.join(d, 'sites.txt'), 'w').write(NAMES)

    def tune(*more):
        out = os.path.join(d, 'rules.txt')
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'prefetch_tune.py'), a, b, '--sites', os.path.join(d, 'sites.txt'), '--gen', os.path.join(d, 'gen'),
                            '--raw', os.path.join(d, 'raw'), '--replay', exe, '--out', out] + list(more), capture_output=True, text=True)
        check('the tuner runs' + (' with ' + ' '.join(more) if more else ''), r.returncode == 0, r.stderr[-600:])
        return pa.load_rules(out) if r.returncode == 0 else {}
    plain, more = tune(), tune('--earlier', '20')
    rel = [n for k, n in plain.get(0x82001004, []) if k == 'rel']
    check('the offsets followed, some entries ahead, to the field read there', len(rel) == 1 and rel[0][0] % 8 == 0 and rel[0][0] > 0 and
          any((x[0] if isinstance(x, tuple) else x) // 64 == 0 for x in rel[0][1:]), plain)
    check('without --earlier nothing at the object', 0x82002000 not in plain and 0x82003000 not in plain, plain)
    far = [n for k, n in more.get(0x82002000, []) if k == 'ahead']
    check('--earlier: asked for where the object is first looked at', len(far) == 1 and (far[0][0][0] if isinstance(far[0][0], tuple) else far[0][0]) == 5000, more)
    trace(a, 1, True)
    trace(b, 2, True)
    plain, more = tune('--earlier', '20', '--hops', '0', '--all-threads'), tune('--earlier', '20', '--all-threads')
    kinds = lambda rules, *at: sorted((x, k) + tuple(n) for x in at for k, n in rules.get(x, []))
    check('--hops 0: nothing for the line two pointers on, nothing for the array\'s objects', not kinds(plain, 0x82004000, 0x82004100, 0x82005000), plain)
    check('the object behind a pointer at its first look, the line behind that one at the second',
          kinds(more, 0x82004000, 0x82004100) == [(0x82004000, 'array', 4, 20), (0x82004100, 'via', -12, 20, 40)], more)
    check('the three objects of the array, all from the one place', kinds(more, 0x82005000) == [(0x82005000, 'via', 4, f, 20) for f in (0, 4, 8)], more)
    trace(a, 1, fields=True)
    trace(b, 2, fields=True)
    more = tune('--earlier', '20', '--all-threads')
    check('three loads side by side behind three fields of one object: all three from the one place', kinds(more, 0x82006000) == [(0x82006000, 'array', 4 + 4 * k, 20 + 4 * k) for k in range(3)], more)
    check('a wait in code without a guest address: asked for at the place that has one', kinds(more, 0x82007000) == [(0x82007000, 'ahead', 4996)], more)
    trace(a, 1, True)
    trace(b, 2, True)
    # tools/miss_left.py knows the new kind: its rules count, and a word without one is named
    def left(*more):
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'miss_left.py'), a, '--sites', os.path.join(d, 'sites.txt'), '--gen', os.path.join(d, 'gen'),
                            '--raw', os.path.join(d, 'raw'), '--replay', exe] + list(more), capture_output=True, text=True)
        return r.stdout + r.stderr[-600:]
    open(os.path.join(d, 'one.txt'), 'w').write('82001004 rel 64 0\n')
    with_it = re.search(r'thread 1: .*with the rules \S+ \(-([\d.]+) %\)', left('--rules', os.path.join(d, 'one.txt')))
    check('miss_left: a rel rule counts', with_it and float(with_it.group(1)) > 20, with_it and with_it.group(0))
    check('miss_left: the word is named', '82001004 lwz r10,0(r28) base+word' in left(), left()[-900:])
    # a file of words the replay cannot use is refused, not read past its tables
    for wrong in ('0 3 4 0', '2 0 4 0', '2 3 4 32', '2 3 4 -1', '4000000000 3 4 0', '2 4000000000 4 0'):
        open(os.path.join(d, 'wrong.txt'), 'w').write(wrong + '\n')
        open(os.path.join(d, 'sets.txt'), 'w').write('set none\n')
        r = subprocess.run([exe, a, '--sets', os.path.join(d, 'sets.txt'), '--rel', os.path.join(d, 'wrong.txt')], capture_output=True, text=True)
        check('--rel refuses "%s"' % wrong, r.returncode == 1 and 'not a relative word' in r.stderr, (r.returncode, r.stderr[-200:]))
print('FAIL: ' + ', '.join(bad) if bad else 'PASS')
sys.exit(bool(bad))
