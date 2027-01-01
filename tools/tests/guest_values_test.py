#!/usr/bin/env python3
"""tools/guest_values.py against an interpreter: random functions in the generator's statement forms (moves, sums, loads,
calls, gotos both ways, inner blocks, if / else, #if parts, loop and leaf locals), run along random paths; at every statement
two registers the analysis gives one root must differ by exactly its difference, and a constant must be the value.
  python tools/tests/guest_values_test.py [functions]"""
import collections
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import guest_values as gv  # noqa: E402

RND = random.Random(1213)
M = 0xFFFFFFFF
REGS = ['ctx.r1', 'ctx.r3', 'ctx.r4', 'r11', 'r30', 'r31', 'l_r9', 'll_r10', 'l_r10', 'temp', 'ea']
CTX = [r for r in REGS if r.startswith('ctx.')]
USED = list(REGS)       # the registers the function being made uses: few, so that they meet again


class Registers(dict):
    """The registers' values. The loop and leaf locals are references to their registers or copies of them (two builds of
    the same text, generated/renut_pch.h): as references a write of either is one of both, and IN / OUT / STORE do nothing."""
    PAIRS = {'ll_r10': 'l_r10', 'l_r10': 'll_r10', 'l_r9': 'ctx.r3', 'ctx.r3': 'l_r9'}

    def __init__(self, shared):
        super().__init__({r: RND.getrandbits(32) for r in REGS})
        self.shared = shared

    def __setitem__(self, r, v):
        super().__setitem__(r, v)
        if self.shared and r in self.PAIRS:
            super().__setitem__(self.PAIRS[r], v)

    def update(self, d):
        for r, v in d.items():
            self[r] = v


def w(r):
    return r if r == 'ea' else r + '.' + RND.choice(['u64', 's64', 'u32'])


def rd(r):
    return r if r == 'ea' else r + '.u32'


def statement():
    """(text, what it does): what: a function of the registers' dict."""
    k = RND.random()
    a, b, c = (RND.choice(USED) for _ in range(3))
    n = RND.choice([0, 4, 8, 16, 32, 576, -8, -112])
    nb = [r for r in USED if r != 'ea']
    if k < 0.06:
        return f'{w(a)} = {n};', lambda R: R.__setitem__(a, n & M)
    if k < 0.26:
        return f'{w(a)} = {rd(b)};', lambda R: R.__setitem__(a, R[b])
    if k < 0.46:
        b = RND.choice(nb)
        return f'{w(a)} = {rd(b)} + {n};', lambda R: R.__setitem__(a, (R[b] + n) & M)
    if k < 0.52:
        b = RND.choice(nb)
        return f'{w(a)} = {n} + {rd(b)};', lambda R: R.__setitem__(a, (R[b] + n) & M)
    if k < 0.60:
        b, c = RND.choice(nb), RND.choice(nb)
        return f'{w(a)} = {rd(b)} + {rd(c)};', lambda R: R.__setitem__(a, (R[b] + R[c]) & M)
    if k < 0.70:
        return f'{w(a)} = REX_LOAD_D_U32({rd(b)}, {n});', lambda R: R.__setitem__(a, RND.getrandbits(32))
    if k < 0.76:
        return f'REX_STORE_D_U32_C({rd(a)}, {n}, {rd(b)});', lambda R: None
    if k < 0.80:
        return 'sub_82000100(ctx, base);', lambda R: R.update({r: RND.getrandbits(32) for r in CTX})
    if k < 0.84:
        a = RND.choice(nb)
        return f'{a}.u32 += {rd(b)};', lambda R: R.__setitem__(a, (R[a] + R[b]) & M)
    if k < 0.87:
        a = RND.choice(nb)
        return f'f_sub_82000200(ctx, base, s, {a});', lambda R: R.update({r: RND.getrandbits(32) for r in CTX + [a]})
    if k < 0.90:
        return 'REX_LOOP_IN(ll_r10, l_r10);', lambda R: R.__setitem__('ll_r10', R['l_r10'])
    if k < 0.93:
        return 'REX_LOOP_OUT(ll_r10, l_r10);', lambda R: R.__setitem__('l_r10', R['ll_r10'])
    if k < 0.95:
        return 'REX_LEAF_STORE(l_r9, r3);', lambda R: R.__setitem__('ctx.r3', R['l_r9'])
    if k < 0.97:
        return f'REX_UNKNOWN({rd(b)});', (lambda R: R.__setitem__(b, RND.getrandbits(32)))
    return f'cr6.compare<uint32_t>({rd(a)}, 0, xer);', lambda R: None


def program(n):
    """Lines and, for each, (kind, data) for the interpreter."""
    L, A = ['DEFINE_REX_FUNC(sub_82000000) {'], [('nop', None)]
    USED[:] = RND.sample(REGS, RND.randint(3, len(REGS)))
    if set(USED) <= {'ea'}:
        USED[:] = REGS

    def add(t, kind, data=None):
        L.append('\t' + t)
        A.append((kind, data))

    labels = ['loc_8200%04X' % (4 * k) for k in range(RND.randint(1, 5))]
    at = sorted(RND.sample(range(n), len(labels)))
    for k in range(n):
        if k in at:
            L.append(labels[at.index(k)] + ':')
            A.append(('nop', None))
        q = RND.random()
        if q < 0.13:
            add(f'if (cr6.eq) goto {RND.choice(labels)};', 'maybe goto', L)
            A[-1] = ('maybe goto', L[-1])
        elif q < 0.16:
            t, f = statement()
            add(f'if (cr6.eq) {{ {t} goto {RND.choice(labels)}; }}', 'nop')
            A[-1] = ('maybe do goto', (f, L[-1]))
        elif q < 0.18:
            add(f'goto {RND.choice(labels)};', 'nop')
            A[-1] = ('goto', L[-1])
        elif q < 0.24:          # a block
            add('if (r11.u32) {', 'if', None)
            start = len(L) - 1
            for _ in range(RND.randint(1, 3)):
                t, f = statement()
                add(t, 'do', f)
            if RND.random() < 0.4:
                add('} else {', 'nop')
                mid = len(L) - 1
                for _ in range(RND.randint(1, 3)):
                    t, f = statement()
                    add(t, 'do', f)
                add('}', 'nop')
                A[start] = ('if', mid)
                A[mid] = ('jump', len(L) - 1)
            else:
                add('}', 'nop')
                A[start] = ('if', len(L) - 1)
        elif q < 0.28:          # if statement, else, #endif, statement: as the merged loads are written
            t, f = statement()
            u, g = statement()
            arm = RND.random() < 0.5
            L.append('#if !defined(X)')
            A.append(('nop', None))
            add(f'if (mlk_0) [[likely]] {t}', 'nop')
            here = len(L) - 1
            add('else', 'nop')
            L.append('#endif')
            A.append(('nop', None))
            add(u, 'do', g)
            A[here] = ('either', (f, len(L) - 1)) if arm else ('nop', None)
        else:
            t, f = statement()
            add(t, 'do', f)
    L.append('}')
    A.append(('end', None))
    return L, A


def execute(L, A, seen, steps=400):
    where = {m.group(1): x for x, l in enumerate(L) for m in [gv.LABEL.match(l)] if m}
    R = Registers(RND.random() < 0.5)
    if R.shared:
        R['ll_r10'], R['l_r9'] = R['l_r10'], R['ctx.r3']
    x = 0
    bad = 0
    for _ in range(steps):
        kind, d = A[x]
        if kind == 'end':
            break
        if x in seen:
            roots = {}
            for r, (root, k) in seen[x].items():
                if root is None:
                    bad += R[r] != k
                elif root in roots:
                    q, kq = roots[root]
                    bad += (R[r] - R[q]) & M != (k - kq) & M
                else:
                    roots[root] = (r, k)
            if bad:
                return x, R
        nxt = x + 1
        if kind == 'do':
            d(R)
        elif kind == 'maybe goto':
            if RND.random() < 0.5:
                nxt = where[gv.GOTO.search(d).group(1)]
        elif kind == 'maybe do goto':
            if RND.random() < 0.5:
                d[0](R)
                nxt = where[gv.GOTO.search(d[1]).group(1)]
        elif kind == 'goto':
            nxt = where[gv.GOTO.search(d).group(1)]
        elif kind == 'if':
            if RND.random() < 0.5:
                nxt = d + 1
        elif kind == 'jump':
            nxt = d
        elif kind == 'either':
            if RND.random() < 0.5:
                d[0](R)
                nxt = d[1] + 1
        x = nxt
    return None


def broken():
    """The test itself: with a rule of the analysis taken out, it must find a wrong relation."""
    rules = [('a call writes ctx', gv, 'CTX', re.compile('(?!)')),
             ('two names of one register', gv, 'ALIAS', re.compile('(?!)()()()()()')),
             ('a join forgets what differs', gv, 'join', lambda a, b, x: (b.copy(), a is None)),
             ('an inner block may not have run', gv.State, 'put', lambda self, r, v, x: None if v is None else dict.__setitem__(self, r, v))]
    ok = True
    for name, where, what, new in rules:
        old = getattr(where, what)
        setattr(where, what, new)
        try:
            found = check(6000, quiet=True)
        finally:
            setattr(where, what, old)
        print('without "%s": %s' % (name, 'caught' if found else 'NOT CAUGHT'))
        ok &= bool(found)
    return ok


def check(n, quiet=False):
    refused = relations = runs = 0
    for k in range(n):
        L, A = program(RND.randint(6, 12 if k % 3 else 26))
        L[1:1] = ['\tREX_LOOP_LOCAL(PPCRegister, ll_r10, l_r10);', '\tREX_LEAF_LOCAL(PPCRegister, l_r9, r3);']
        A[1:1] = [('do', lambda R: None if R.shared else R.__setitem__('ll_r10', RND.getrandbits(32))), ('do', lambda R: R.__setitem__('l_r9', R['ctx.r3']))]
        A = [(a, d + 2 if a in ('if', 'jump') else (d[0], d[1] + 2) if a == 'either' else d) for a, d in A]
        seen = {}
        if not gv.run(L, 0, len(L) - 1, lambda x, l, s, maybe: seen.__setitem__(x, {r: s.at(r) for r in REGS})):
            refused += 1
            continue
        for v in seen.values():
            c = collections.Counter(root for root, _ in v.values())
            relations += sum(m - 1 for m in c.values())
        for _ in range(16):
            r = execute(L, A, seen)
            if r:
                if quiet:
                    return 1
                x, R = r
                print('WRONG at line %d: %s\n%s' % (x, L[x], '\n'.join('%3d %s' % q for q in enumerate(L))))
                print({q: (seen[x][q], '%08X' % R[q]) for q in REGS})
                return 1
        runs += 16
    if not quiet:
        print('%d functions (%d refused), %d runs, %d relations checked at each pass' % (n, refused, runs, relations))
    return refused >= max(1, n // 20)


def main():
    bad = check(int(sys.argv[1]) if len(sys.argv) > 1 else 6000)
    bad = bad or not broken()
    print('FAIL' if bad else 'PASS')
    return bad


if __name__ == '__main__':
    sys.exit(main())
