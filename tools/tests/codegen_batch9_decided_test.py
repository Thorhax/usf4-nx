#!/usr/bin/env python3
"""i1225_test_already_answered (tools/batch9/rn.py, decided()): a jump may only go where every way to it has answered its test (28 December 2026).
Four faults: what one branch knew of `r3 >> 5` was taken for true wherever `r3 >> 5` is made again; the registers that `if (c) { r3 = ..; goto L; }` writes were not seen as written;
an arm in braces that goes on behind itself was read as one that leaves; a loop with a second way in kept what only the first way knew.
Bodies written out, then random ones: a small interpreter runs each, and every test that decided() calls answered has to come out as it says.
  python tools/tests/codegen_batch9_decided_test.py [FIRST COUNT]"""
import collections
import os
import random
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(ROOT, 'tools')]
FILE = os.environ.get('RN_PY') or os.path.join(ROOT, 'tools', 'batch9', 'rn.py')
rn = types.ModuleType('rn')
rn.__file__, rn.IDEAS = os.path.join(ROOT, 'tools', 'batch9', 'rn.py'), {}
with open(FILE, encoding='utf-8') as f:
    exec(compile(f.read(), FILE, 'exec'), vars(rn))
HEAD = ['static void f_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, HotStores& s, PPCRegister r3, PPCRegister r4) {',
        '\tPPCRegister r5{}; PPCRegister l_r6{}; PPCRegister r7{}; PPCRegister ctr{}; PPCCRRegister cr0{}; PPCCRRegister cr6{}; PPCXERRegister xer{};']
M32, M64 = (1 << 32) - 1, (1 << 64) - 1
bad = []


def answers(lines):
    """[(index into lines, the answer)]"""
    text = HEAD + lines + ['}']
    for a, b, name, par in rn.bodies(text):
        return [(i - len(HEAD), t) for i, t in rn.decided(text, a, b, par, vars(rn)) or []]


def check(name, ok, seen=''):
    print('%-86s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


CMP3 = '\tcr6.compare<uint32_t>(%s.u32, %d, xer);'
END = ['\tREX_STORE_U32(r4.u32 + 4, r5.u32);', 'loc_82000020:', '\treturn;']
STAY = {
    'a count known not to be 0 in one branch, made again behind both': [
        CMP3 % ('r3', 32), '\tif (cr6.lt) goto loc_82000010;', '\tr5.u64 = r3.u32 >> 5;', 'loc_82000010:', '\tl_r6.u64 = r3.u32 >> 5;', CMP3 % ('l_r6', 0), '\tif (cr6.eq) goto loc_82000020;'],
    'an arm in braces that goes on, and its test once more': [
        CMP3 % ('r3', 4), '\tif (cr6.gt) { r5.u64 = 7; }', CMP3 % ('r3', 4), '\tif (cr6.gt) goto loc_82000020;'],
    'an arm that writes the register and leaves': [
        '\tr3.u64 = 1;', CMP3 % ('r4', 4), '\tif (cr6.eq) { r3.u64 = 7; goto loc_82000010; }', 'loc_82000010:', CMP3 % ('r3', 1), '\tif (!cr6.eq) goto loc_82000020;'],
    'a loop whose register only such an arm writes': [
        '\tr3.u64 = 1;', 'loc_82000010:', CMP3 % ('r3', 1), '\tif (!cr6.eq) goto loc_82000020;', CMP3 % ('r4', 4), '\tif (cr6.eq) { r3.u64 = 7; goto loc_82000010; }'],
    'a loop with a second way in': [
        '\tcr0.compare<uint32_t>(r4.u32, 16, xer);', '\tif (cr0.eq) goto loc_82000014;', 'loc_82000010:', '\tif (!cr0.eq) goto loc_82000020;', 'loc_82000014:', '\tif (cr0.eq) goto loc_82000010;'],
}
GO = {
    'the count of a loop behind the test of its bounds': ([
        '\tcr6.compare<uint32_t>(r3.u32, r4.u32, xer);', '\tif (!cr6.lt) goto loc_82000020;', '\tr5.u64 = r4.u64 - r3.u64;', CMP3 % ('r5', 0), '\tif (cr6.eq) goto loc_82000020;'], [(4, False)]),
    'a count made in the branch that knows it is not 0': ([
        CMP3 % ('r3', 32), '\tif (cr6.lt) goto loc_82000020;', '\tr5.u64 = r3.u32 >> 5;', CMP3 % ('r5', 0), '\tif (cr6.eq) goto loc_82000020;'], [(4, False)]),
}


# ---- random bodies: (text, kind, what it does, where it goes)
REGS, CRS = ['r3', 'r4', 'r5', 'l_r6', 'r7'], ['cr0', 'cr6']
EDGE = [0, 1, 2, 3, 4, 5, 7, 8, 15, 16, 17, 31, 32, 33, 63, 64, 255, 256, 4096, 0x7FFFFFFF, 0x80000000, 0xFFFFFFF0, 0xFFFFFFFF]


def signed(v, w):
    v &= (1 << w) - 1
    return v - (1 << w) if v >> (w - 1) else v


def put(a, f):
    def do(e):
        e[a] = f(e) & M64
    return do


def rol(v, k):
    v &= M32
    return (v << k | v >> (32 - k)) & M32


def setter(R):
    a, b, c = (R.choice(REGS) for _ in range(3))
    k, big = R.choice([1, 2, 5, 31, R.randrange(1, 32)]), R.choice(EDGE)
    step, mask, w = R.choice([-32, -8, -4, -1, 1, 2, 4, 8, 32]), R.choice([1, 3, 0xF, 0xF0, 0xFF, 0x3FFFFFFF, 0xFFFFFFFC, 0xFFFF0000, M32]), R.choice([8, 16, 32])
    return R.choice([
        ('%s.s64 = %d;' % (a, signed(big, 32)), put(a, lambda e: signed(big, 32))),
        ('%s.u64 = %s.u64;' % (a, b), put(a, lambda e: e[b])),
        ('%s.s64 = %s.s64 + %d;' % (a, b, step), put(a, lambda e: e[b] + step)),
        ('%s.s64 = %s.s64 + %d;' % (a, a, step), put(a, lambda e: e[a] + step)),
        ('%s.u64 = %s.u64 + %s.u64;' % (a, b, c), put(a, lambda e: e[b] + e[c])),
        ('%s.s64 = %s.s64 - %s.s64;' % (a, b, c), put(a, lambda e: e[b] - e[c])),
        ('%s.s64 = %s.s64 * %d;' % (a, b, 1 << k % 4), put(a, lambda e: e[b] << k % 4)),
        ('%s.u64 = %s.u32 >> %d;' % (a, b, k), put(a, lambda e: (e[b] & M32) >> k)),
        ('%s.u64 = r3.u32 >> 5;' % a, put(a, lambda e: (e['r3'] & M32) >> 5)),
        ('%s.s64 = %s.s32 >> %d;' % (a, b, k), put(a, lambda e: signed(e[b], 32) >> k)),
        ('%s.u64 = %s.u64 & %s.u64;' % (a, b, c), put(a, lambda e: e[b] & e[c])),
        ('%s.u64 = %s.u64 | %s.u64;' % (a, b, c), put(a, lambda e: e[b] | e[c])),
        ('%s.u64 = %s.u64 ^ %s.u64;' % (a, b, c), put(a, lambda e: e[b] ^ e[c])),
        ('%s.u64 = %s.u32 & 0x%X;' % (a, b, mask), put(a, lambda e: e[b] & mask)),
        ('%s.u64 = __builtin_rotateleft32(%s.u32, %d) & 0x%X;' % (a, b, k, mask), put(a, lambda e: rol(e[b], k) & mask)),
        ('%s.s64 = %s.s%d;' % (a, b, w), put(a, lambda e: signed(e[b], w))),
        ('%s.u64 = %s.u%d;' % (a, b, w), put(a, lambda e: e[b] & ((1 << w) - 1))),
        ('%s.u64 = REX_LOAD_U%d(%s.u32);' % (a, w, b), put(a, lambda e: e['R'].choice(EDGE) & ((1 << w) - 1))),
    ])


def compare(R):
    c, a, b, s = R.choice(CRS), R.choice(REGS), R.choice(REGS), R.random() < .5
    view = (lambda v: signed(v, 32)) if s else (lambda v: v & M32)
    n = view(R.choice(EDGE)) if R.random() < .7 else None

    def do(e):
        x, y = view(e[a]), view(e[b]) if n is None else n
        e[c] = 'lt' if x < y else 'gt' if x > y else 'eq'
    w = 's32' if s else 'u32'
    return '%s.compare<%sint32_t>(%s.%s, %s, xer);' % (c, '' if s else 'u', a, w, '%s.%s' % (b, w) if n is None else n), do


def condition(R):
    no = R.random() < .5
    if R.random() < .12:
        return 'ctr.u32 %s= 0' % ('!' if no else '='), lambda e: ((e['ctr'] & M32) == 0) != no
    c, f = R.choice(CRS), R.choice(['lt', 'gt', 'eq'])
    return '%s%s.%s' % ('!' if no else '', c, f), lambda e: (e[c] == f) != no


def random_body(R):
    n, out = R.randrange(3, 9), []
    for k in range(n):
        if k:
            out.append(('loc_%08X:' % (0x82000000 + 16 * k), 'label', None, k))
        for t, f in [setter(R) if R.random() < .7 else compare(R) for _ in range(R.randrange(1, 5))] + [compare(R)]:
            out.append(('\t' + t, 'do', f, None))
        if R.random() < .1:
            out.append(('\t--ctr.u64;', 'do', put('ctr', lambda e: e['ctr'] - 1), None))
        (c, cf), (t, f), z = condition(R), setter(R), R.random()
        g = R.randrange(1, n) if R.random() < .35 else min(n - 1, k + R.randrange(1, 4))
        go = 'goto loc_%08X;' % (0x82000000 + 16 * g)
        if z < .7:
            out.append(('\tif (%s) %s' % (c, go), 'if', cf, g))
        elif z < .8:
            out.append(('\tif (%s) { %s %s }' % (c, t, go), 'if', (cf, f), g))
        elif z < .9:
            out.append(('\tif (%s) { %s }' % (c, t), 'if', (cf, f), None))
        elif z < .95:
            out.append(('\tif (%s) return;' % c, 'if', cf, -1))
        else:
            out.append(('\t' + go, 'goto', None, g))
    return out + [('\treturn;', 'goto', None, -1)]


def first_wrong(seed, body, said, ran):
    """(line, what was said of it, the run) or None"""
    at = {b[3]: k for k, b in enumerate(body) if b[1] == 'label'}
    for run in range(100):
        R = random.Random(seed * 1000 + run)
        e = {r: 0 for r in REGS + ['ctr']}
        e.update(r3=R.choice(EDGE + [R.getrandbits(32), R.getrandbits(64)]), r4=R.choice(EDGE + [R.getrandbits(32)]), cr0=None, cr6=None, R=R)
        k = 0
        for _ in range(300):
            _, kind, f, to = body[k]
            if kind == 'do':
                f(e)
            elif kind == 'if':
                test, arm = f if isinstance(f, tuple) else (f, None)
                yes = test(e)
                if k in said:
                    ran.add((seed, k))
                    if said[k] != yes:
                        return k, said[k], run
                if yes and arm:
                    arm(e)
                if not yes:
                    to = None
            if kind in ('if', 'goto') and to is not None:
                if to < 0:
                    break
                k = at[to]
                continue
            k += 1
    return None


def main():
    for name, body in STAY.items():
        got = answers(body + END)
        check('stays: ' + name, got == [], got)
    for name, (body, want) in GO.items():
        got = answers(body + END)
        check('goes: ' + name, got == want, got)
    first, count = (int(x) for x in sys.argv[1:3]) if len(sys.argv) > 2 else (0, 1200)
    n, ran, wrong = collections.Counter(), set(), []
    for seed in range(first, first + count):
        body = random_body(random.Random(seed))
        said = dict(answers([b[0] for b in body]))
        n['decided'] += len(said)
        w = first_wrong(seed, body, said, ran) if said else None
        if w:
            wrong.append(seed)
            if len(wrong) == 1:
                print('seed %d: line %d said %s, not so in run %d' % (seed, *w), *('%3d %s' % (k, b[0]) for k, b in enumerate(body)), sep='\n')
    check('%d random bodies: %d tests answered, %d of them met in a run, all as said' % (count, n['decided'], len(ran)), not wrong and len(ran) > count // 5, wrong)
    print('codegen_batch9_decided_test: %s' % ('WRONG: ' + ', '.join(bad) if bad else 'all ok'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
