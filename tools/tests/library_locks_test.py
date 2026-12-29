#!/usr/bin/env python3
"""Port 1489: std::mutex, try_lock, timed and recursive locks, shared_mutex and condition variables through sdk/src/core/library_calls_switch.cpp.

library_locks_driver.cpp is compiled and linked with that file by the Switch's own compiler and libraries, --wrap as in the real link. The machine
code is then run here one instruction at a time (a64_run.py) by several threads on a model of the kernel's calls for locks, condition variables and
events and of the exclusive monitors. Two threads inside one lock, a lost count, a wait that ends early, a thread that nobody wakes, an
instruction the interpreter does not know: each fails. Two ways:

  - in a random order, with time (CASES): some seeds each, nothing is proven beyond the orders they made;
  - in EVERY order (ORDERS): two or three threads and one or two rounds each, all states there are. A step is a thread's next look at what the
    threads share; the kernel gives a lock or a signal to any of those that wait; an exclusive store may fail for no reason, a wait for an event be
    called off; a plain load of four bytes may give what the word held at any time since the thread's last load-acquire or system call, and what
    was stored without a release after it (so a missing acquire or release is found). Bounds: the threads and rounds of ORDERS; time stands still
    (no wait with an end); the stores of one thread are seen in their order by a load-acquire.

The same with the library's own way (the model must be right with it), and with broken copies of the file, which must fail. All copies are in one
object, each in a namespace of its own, and two processes run them, under 100 MB each.

    python tools/tests/library_locks_test.py [seeds] [another library_calls_switch.cpp, its broken copies left out] [--long: one case more, two minutes]
"""
import concurrent.futures, functools, os, random, re, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import a64_run
from a64_run import Image, Unknown, num

a64_run.operands = functools.lru_cache(None)(a64_run.operands)  # (nothing changes what it gives)

ROOT = os.path.dirname(os.path.dirname(HERE))
DKP = os.environ.get('DEVKITPRO_WIN') or 'C:/devkitPro'
EXE = '.exe' if os.name == 'nt' else ''
BIN = DKP + '/devkitA64/bin/aarch64-none-elf-'
WAITERS, TIMED_OUT, FREQ, HEAP = 0x40000000, 0xEA01, 19200000, 0x60000000


class Failed(Exception):
    pass


class Again(Exception):
    """a word that the threads share, not known as one; or a thread and a word that it has a plain load of"""


class Thread:
    def __init__(s, k, pc, arg, stack, region):
        s.k, s.pc, s.region, s.handle, s.name, s.stack = k, pc, region, 0x8000 + 0x25 * (k + 1), '', stack
        s.X, s.V, s.F = [0] * 32, [0] * 32, [0] * 4
        s.X[0], s.X[30], s.X[31] = arg, 0, stack
        s.mark = None                       # the exclusive monitor: an address
        s.until = None                      # asleep or in a timed wait: the time it ends
        s.asleep = False                    # waiting for a word (kernel) or a time
        s.key = s.word = None               # waits on this key; waits for this lock
        s.event = None                      # waits for this event (port 1698)
        s.tag = s.owner = s.wants = 0
        s.old = {}                          # every order: a word's address -> what it held since this thread's last load-acquire
        s.loose = set()                     # every order: words stored since this thread's last release

    def keep(s): return (s.pc, tuple(s.X), tuple(s.V), tuple(s.F), s.mark, s.asleep, s.key, s.word, s.event, s.tag, s.owner, s.wants,
                         tuple(sorted(s.old.items())), tuple(sorted(s.loose)))

    def back(s, k):
        s.pc, X, V, F, s.mark, s.asleep, s.key, s.word, s.event, s.tag, s.owner, s.wants, old, loose = k
        s.X, s.V, s.F, s.old, s.loose, s.until = list(X), list(V), list(F), dict(old), set(loose), None


class Machine(Image):
    keeps = True  # the kernel writes in a condition's word whether anybody waits (port 1698)

    calls = {}    # a function's address -> the copy's under test
    orders = False  # every order, not a random one
    racy = plain = frozenset()  # every order: the words that one thread writes and another (or the kernel) reads or writes; who loads which of them

    # Memory: pages of 64 bytes that never change, those written since the start in s.D (so a state is a copy of a short dictionary).
    def start(s, seed):
        s.D, s.rng, s.now, s.threads, s.t = {}, random.Random(seed), FREQ * 5000, [], None
        s.svcs, s.hit, s.script, s.at = {}, False, [], 0
        s.events = {0x5001: False, 0x5003: False}

    def fresh(s, a, n, v):
        for p in range(a >> 6, (a + n + 63) >> 6):
            s.P[p] = bytes([v]) * 64
            s.D.pop(p, None)

    def add(s, name, arg):
        k = len(s.threads)
        stack, region = 0x70000000 + 0x10000 * (k + 1), 0x7F000000 + 0x1000 * k
        s.fresh(stack - 0x1800, 0x1840, 0xCC)
        s.fresh(region, 0x1000, 0)  # with newlib's block of the thread (errno), its thread_locals
        t = Thread(k, s.sym[name], arg, stack, region)
        t.name = '%s#%d' % (name, k)
        s.poke(region + 0x1E0, 0x21545624)                           # libnx's ThreadVars: "!TV$", handle, Thread*, newlib's block, the pointer
        s.poke(region + 0x1E4, t.handle)
        s.poke(region + 0x1E8, region + 0xC00, 8)                    # (std::this_thread::get_id)
        s.poke(region + 0x1F0, region + 0x200, 8)
        s.poke(region + 0x1F8, region + 0xE00, 8)
        s.threads.append(t)

    def page(s, a):
        b = s.D.get(a >> 6) or s.P.get(a >> 6)
        if b is None: raise Unknown('outside its memory at %#x' % a)
        return b

    def peek(s, a, n=4):
        o = a & 63
        if o + n <= 64: return int.from_bytes(s.page(a)[o:o + n], 'little')
        return int.from_bytes(s.page(a)[o:] + s.page(a + 64)[:o + n - 64], 'little')

    def poke(s, a, v, n=4):
        if s.orders: s.note(a, n)
        o, d = a & 63, (v & ((1 << 8 * n) - 1)).to_bytes(n, 'little')
        b, k = s.page(a), min(n, 64 - o)
        s.D[a >> 6] = b[:o] + d[:k] + b[o + k:]
        if k < n: s.D[(a >> 6) + 1] = d[k:] + s.page(a + 64)[n - k:]
        for t in s.threads:
            if t.mark is not None and t.mark >> 4 == a >> 4: t.mark = None

    def met(s, a, n, by):
        """every order: 'by' (a bit each for a thread that reads, 16 bits up for one that writes) meets the words; whether one of them is racy"""
        hit = False
        for w in range(a & ~3, a + n, 4):
            if w in s.racy: hit = True
            else:
                s.by[w] = m = s.by.get(w, 0) | by
                if m >> 16 and (m | m >> 16) & 0xFFFF & ((m | m >> 16) & 0xFFFF) - 1: raise Again(w)
        return hit

    def rd(s, a, n, exclusive=False):
        if s.orders and s.met(a, n, 1 << s.t.k):
            s.hit = True
            if n == 4 and not exclusive and (s.t.k, a) not in s.plain: raise Again((s.t.k, a))
            if n == 4 and a in s.t.old:                                 # this value, or one that it held before
                old = s.t.old[a]
                k = s.pick(len(old) + 1)
                if k: v, s.t.old[a] = old[-k], old[-k:]
                else:
                    v = s.peek(a)
                    del s.t.old[a]
                return v
        return s.peek(a, n)

    def wr(s, a, n, v):
        if s.orders and s.met(a, n, 0x10000 << s.t.k): s.hit = True
        s.poke(a, v, n)

    # What another thread may still read in a word's place: until its next load-acquire, and after it if this store has no release behind it.
    def note(s, a, n):
        for w in range(a & ~3, a + n, 4):
            if w not in s.racy: continue
            v = s.peek(w)
            s.t.old.pop(w, None)                                        # (its own store is the least that it sees)
            for t in s.threads:
                if t is s.t or (t.k, w) not in s.plain: continue        # (who has no plain load of it cannot tell)
                s.t.loose.add(w)
                t.old[w] = tuple(x for x in t.old.get(w, ()) if x != v) + (v,)

    def acquire(s, me):
        if me.old: me.old = {w: v for w, v in me.old.items() if any(w in t.loose for t in s.threads if t is not me)}

    # Something that may go one way or another: by chance, or (every order) each way in turn.
    def pick(s, n):
        if s.at == len(s.script): s.script.append([0, n])
        s.at += 1
        return s.script[s.at - 1][0]

    def may(s, chance): return s.pick(2) == 1 if s.orders else s.rng.random() < chance

    def one_of(s, l): return l.pop(s.pick(len(l)) if s.orders and len(l) > 1 else 0)

    # ---- the kernel ----
    def waiters(s, word, owner=None): return [t for t in s.threads if t.word == word and (owner is None or t.owner == owner)]

    def wake(s, t, result):
        if t.event is not None: t.X[1] = 0
        s.acquire(t)
        t.asleep, t.until, t.key, t.word, t.event, t.X[0] = False, None, None, None, None, result

    def hand_over(s, word):
        """the lock's word to the next that waits for it, or 0"""
        w = s.waiters(word)
        if not w: return s.poke(word, 0)
        t = s.one_of(w)
        for o in w: o.owner = t.tag
        s.poke(word, t.tag | (WAITERS if w else 0))
        s.wake(t, 0)

    def svc(s, n):
        t, X = s.t, s.t.X
        s.svcs[n] = s.svcs.get(n, 0) + 1
        s.hit = True
        if s.orders:
            for a in ({0x1A: X[1:2], 0x1B: X[:1], 0x1C: X[:2], 0x1D: X[:1]}.get(n, ())): s.met(a, 4, 0x80000000 | 0x10000 << t.k)  # (the kernel: the 16th bit)
            t.loose.clear()
            s.acquire(t)
        if n == 0x0B:                                                   # sleep
            if not s.orders: t.asleep, t.until = True, s.now + max(1, X[0] * FREQ // 1000000000)
        elif n == 0x1A:                                                 # arbitrate lock: owner, word, my tag
            owner, word, tag = X[0] & 0xFFFFFFFF, X[1], X[2] & 0xFFFFFFFF
            if tag != t.handle: raise Failed('a lock is asked for with another thread\'s handle')
            if s.peek(word) != owner | WAITERS: X[0] = 0
            else:
                if owner not in [o.handle for o in s.threads]: raise Failed('a lock belongs to nobody: %#x' % owner)
                t.asleep, t.word, t.tag, t.owner = True, word, tag, owner
        elif n == 0x1B:                                                 # arbitrate unlock: word
            if s.peek(X[0]) & ~WAITERS != t.handle: raise Failed('a lock is given back by a thread that has it not')
            s.hand_over(X[0])
            X[0] = 0
        elif n == 0x1C:                                                 # wait: word, key, my tag, how long
            word, key, tag, how_long = X[0], X[1], X[2] & 0xFFFFFFFF, X[3]
            if s.peek(word) & ~WAITERS != t.handle: raise Failed('a condition wait without its lock')
            if s.keeps: s.poke(key, 1)                                  # (before the lock's word: port 1698 leans on it)
            s.hand_over(word)
            if how_long == 0: X[0] = TIMED_OUT
            else:
                t.asleep, t.key, t.tag, t.wants = True, key, tag, word
                t.until = None if how_long >> 63 else s.now + how_long * FREQ // 1000000000 + 1
        elif n == 0x1D:                                                 # signal: key, how many
            key, count = X[0], X[1] & 0xFFFFFFFF
            all_ = [o for o in s.threads if o.key == key]
            for _ in range(len(all_) if count >> 31 else min(count, len(all_))):
                o = s.one_of(all_)
                was = s.peek(o.wants)
                if was == 0:
                    s.poke(o.wants, o.tag)
                    s.wake(o, 0)
                else:                                                   # it waits for the lock now, its time does not run any more
                    s.poke(o.wants, was | WAITERS)
                    o.key, o.until, o.word, o.owner = None, None, o.wants, was & ~WAITERS
            if s.keeps and not [o for o in s.threads if o.key == key]: s.poke(key, 0)
            X[0] = 0
        elif n == 0x11:                                                 # signal an event (the end that is written)
            s.events[X[0] - 1] = True
            for o in s.threads:
                if o.event == X[0] - 1: s.wake(o, 0)
            X[0] = 0
        elif n == 0x17:                                                 # take the signal back; InvalidState: another thread did
            s.events[X[0]], X[0] = False, 0 if s.events[X[0]] else 0xFA01
        elif n == 0x18:                                                 # wait: handles, how many, how long
            handle, how_long = s.peek(X[1]), X[3]
            if X[2] & 0xFFFFFFFF != 1: raise Failed('waits for %d handles' % X[2])
            if s.events[handle]: X[0] = X[1] = 0
            elif how_long == 0: X[0] = TIMED_OUT
            elif s.may(0.25): X[0] = 0xEC01                    # called off
            else: t.asleep, t.event, t.until = True, handle, None if how_long >> 63 else s.now + how_long * FREQ // 1000000000 + 1
        else: raise Failed('system call %#x' % n)

    # ---- the instructions a64_run has not ----
    def step(s, pc, mn, o):
        nxt = pc + 4
        if mn in ('ldaxr', 'ldxr', 'ldar'):
            a = s.get(o[1][1:-1])
            if s.orders:
                if mn != 'ldxr': s.acquire(s.t)
                s.t.old.pop(a, None)                                    # (an exclusive load has the word as it is)
            s.put(o[0], s.rd(a, 8 if o[0][0] == 'x' else 4, True))
            if mn != 'ldar': s.t.mark = a
            return nxt
        if mn == 'stlr':
            s.t.loose.clear()
            s.wr(s.get(o[1][1:-1]), 8 if o[0][0] == 'x' else 4, s.get(o[0]))
            return nxt
        if mn in ('stlxr', 'stxr'):
            a, s.hit = s.get(o[2][1:-1]), True
            ok = s.t.mark == a and not s.may(0.03)                      # (it may fail for no reason)
            if ok:
                if mn == 'stlxr': s.t.loose.clear()
                s.wr(a, 8 if o[1][0] == 'x' else 4, s.get(o[1]))
                if mn == 'stlxr': s.t.loose.discard(a)
            s.t.mark = None
            s.put(o[0], int(not ok))
            return nxt
        if mn == 'clrex':
            s.t.mark = None
            return nxt
        if mn == 'mrs':
            what = {'tpidrro_el0': s.t.region, 'cntpct_el0': s.now, 'cntfrq_el0': FREQ, 'dczid_el0': 0x10}  # (no dc zva)
            if o[1] not in what: raise Unknown('mrs ' + o[1])
            s.put(o[0], what[o[1]])
            return nxt
        if mn == 'svc':
            s.svc(num(o[0]))
            s.t.loose.clear()                                           # (what the kernel wrote is there for whoever comes in or out of it)
            return nxt
        if mn in ('bl', 'blr'):
            to = int(o[0].split()[0], 16) if mn == 'bl' else s.get(o[0])
            s.X[30] = nxt
            return to
        if mn == 'br': return s.get(o[0])
        if mn == 'ret': return s.get(o[0]) if o else s.X[30]
        if mn == 'brk': raise Failed('a check of the driver')
        if mn in ('dmb', 'isb', 'dsb'): return nxt
        v = None
        g = lambda i: s.get(o[i])
        bits = 64 if o and o[0][0] == 'x' else 32
        sg = lambda x, b=bits: x - (1 << b) if x >> (b - 1) else x
        if mn == 'mul': v = g(1) * g(2)
        elif mn in ('madd', 'msub'): v = g(3) + (g(1) * g(2) if mn == 'madd' else -g(1) * g(2))
        elif mn == 'mneg': v = -g(1) * g(2)
        elif mn in ('umull', 'umaddl'): v = g(1) * g(2) + (g(3) if mn == 'umaddl' else 0)
        elif mn in ('smull', 'smaddl'): v = sg(g(1), 32) * sg(g(2), 32) + (g(3) if mn == 'smaddl' else 0)
        elif mn == 'umulh': v = g(1) * g(2) >> 64
        elif mn == 'smulh': v = sg(g(1)) * sg(g(2)) >> 64
        elif mn == 'udiv': v = g(1) // g(2) if g(2) else 0
        elif mn == 'sdiv': v = 0 if not g(2) else abs(sg(g(1))) // abs(sg(g(2))) * (1 if (sg(g(1)) < 0) == (sg(g(2)) < 0) else -1)
        elif mn == 'extr': v = (g(1) << bits | g(2)) >> num(o[3])
        elif mn == 'csetm': v = -int(s.cond(o[1]))
        elif mn in ('cinc', 'cinv', 'cneg'): v = {'cinc': g(1) + 1, 'cinv': ~g(1), 'cneg': -g(1)}[mn] if s.cond(o[2]) else g(1)
        elif mn == 'rbit': v = int(bin(g(1))[2:].zfill(bits)[::-1], 2)
        elif mn == 'clz': v = bits - g(1).bit_length()
        elif mn == 'ldpsw':
            a = s.address(o[2:])
            for k in (0, 1): s.put(o[k], sg(s.rd(a + 4 * k, 4), 32))
            return nxt
        if v is not None:
            s.put(o[0], v)
            return nxt
        return super().step(pc, mn, o)

    def quick(s, pc):
        """the commonest instructions, looked at once each: a function that makes this one and gives the next address; None: step() makes it"""
        mn, o = s.ins[pc]
        nxt, sp = pc + 4, {'sp': 31}
        reg = lambda t: sp.get(t) if t in sp else int(t[1:]) if re.match(r'[xw]\d+$', t) else None
        size = lambda t: 0xFFFFFFFF if t[0] == 'w' else a64_run.M64
        if mn in ('b', 'bl', 'cbz', 'cbnz') or mn[:2] == 'b.':
            to = int(o[-1].split()[0], 16)
            to = s.calls.get(to, to)
            if mn == 'b': return lambda: to
            if mn == 'bl':
                def call():
                    s.X[30] = nxt
                    return to
                return call
            if mn[:2] == 'b.': return lambda c=mn[2:]: to if s.cond(c) else nxt
            r, m, z = reg(o[0]), size(o[0]), mn == 'cbz'
            return lambda: to if (s.X[r] & m == 0) == z else nxt
        if mn == 'ret' and not o: return lambda: s.X[30]
        d = reg(o[0]) if o else None
        m = re.match(r'\[(x\d+|sp)(?:, #(-?\d+))?\]$', o[1]) if len(o) == 2 else None
        if m and mn in ('ldr', 'ldur', 'ldrb', 'str', 'stur', 'strb') and (d is not None and d < 31 or o[0] in ('xzr', 'wzr')):
            b, i, n = reg(m[1]), int(m[2] or 0), 1 if mn[-1] == 'b' else 8 if o[0][0] == 'x' else 4
            if mn[0] == 'l':
                if d is None: return None
                def load():
                    s.X[d] = s.rd(s.X[b] + i & a64_run.M64, n)
                    return nxt
                return load
            def store():
                s.wr(s.X[b] + i & a64_run.M64, n, s.X[d] if d is not None else 0)
                return nxt
            return store
        n, w = reg(o[-1]) if o else None, size(o[0]) if o else 0
        by = re.match(r'#(-?(?:0x)?[0-9a-f]+)$', o[-1]) if o else None
        by = int(by[1], 0) if by else None
        if mn == 'mov' and d is not None and (n is not None or by is not None):
            def move():
                s.X[d] = (s.X[n] if n is not None else by) & w
                return nxt
            return move
        if mn in ('add', 'sub') and len(o) == 3 and by is not None and d is not None and reg(o[1]) is not None:
            a, by = reg(o[1]), by if mn == 'add' else -by
            def add():
                s.X[d] = s.X[a] + by & w
                return nxt
            return add
        return None

    def turn(s, t, steps):
        s.t, s.X, s.V, s.F = t, t.X, t.V, t.F
        for _ in range(steps):
            if t.pc not in s.ins: raise Unknown('%s: no instruction at %#x' % (t.name, t.pc))
            if not s.orders: s.now += s.rng.random() < 0.1                               # ten instructions a tick of 52 ns or so
            try:
                if t.pc not in s.made: s.made[t.pc] = s.quick(t.pc)
                f = s.made[t.pc]
                pc = f() if f else s.step(t.pc, *s.ins[t.pc])
                t.pc = s.calls.get(pc, pc)
            except (Unknown, Failed) as e: raise type(e)('%s at %s: %s' % (t.name, s.where(t.pc), e))
            t.F = s.F
            if t.pc == 0 or t.asleep or (s.orders and s.hit): return

    def where(s, pc):
        n = max((a, k) for k, a in s.sym.items() if a <= pc)
        return '%s+%#x' % (n[1], pc - n[0])

    def go(s, limit=150000):  # (a case takes 16,000 at most)
        """all threads to their ends; the instructions made"""
        made = 0
        while made < limit:
            alive = [t for t in s.threads if t.pc != 0]
            if not alive: return made
            for t in alive:
                if t.asleep and t.until is not None and t.until <= s.now:
                    s.wake(t, TIMED_OUT if t.key is not None or t.event is not None else 0)    # (a condition's word stays 1 then, as Mesosphere has it)
            ready = [t for t in alive if not t.asleep]
            if not ready:
                ends = [t.until for t in alive if t.until is not None]
                if not ends: raise Failed('all wait: ' + ', '.join('%s (%s)' % (t.name, 'lock' if t.word else 'key') for t in alive))
                s.now = max(s.now, min(ends))
                continue
            n = s.rng.choice((1, 1, 2, 3, 5, 9, 40))
            s.turn(s.rng.choice(ready), n)
            made += n
        raise Failed('does not end: ' + ', '.join('%s at %s' % (t.name, s.where(t.pc)) for t in alive))

    def alone(s, name, arg=0):
        s.threads = []
        s.add(name, arg)
        s.go()
        s.threads = []

    FLAGS, SAVED = 1 << 31, sum(1 << r for r in range(19, 31))
    SETS, ASKS = ('cmp', 'cmn', 'tst', 'subs', 'adds', 'ands', 'negs', 'bics', 'fcmp', 'fcmpe'), ('csel', 'csinc', 'csinv', 'csneg', 'cset', 'csetm', 'cinc', 'cinv', 'cneg')
    PLAIN = {'mov', 'movz', 'movn', 'adr', 'adrp', 'add', 'sub', 'neg', 'and', 'orr', 'eor', 'bic', 'orn', 'mvn', 'lsl', 'lsr', 'asr', 'ubfx', 'sbfx', 'ubfiz', 'sbfiz', 'uxtb', 'uxth',
             'uxtw', 'sxtb', 'sxth', 'sxtw', 'mul', 'madd', 'msub', 'umull', 'umulh', 'smull', 'udiv', 'sdiv', 'clz', 'mrs', *SETS, *ASKS}

    def use(s, mn, o):
        """the registers (a bit each, bit 31 the flags) that an instruction reads and those that it writes; when in doubt it reads and writes nothing new"""
        regs = lambda t: sum({1 << int(r) for r in re.findall(r'\b[xw](\d+)\b', t)})
        every = 0
        for t in o: every |= regs(t)
        if mn[:2] == 'b.' or mn in s.ASKS or mn in ('ccmp', 'ccmn'): every |= s.FLAGS
        if mn in ('cmp', 'cmn', 'tst', 'fcmp', 'fcmpe'): return every, s.FLAGS
        if mn in s.PLAIN or re.match(r'ld(u?r|a?x?r)', mn) or mn in ('ldp', 'stxr', 'stlxr'):
            n = 2 if mn == 'ldp' else 1
            sets = reads = 0
            for t in o[:n]: sets |= regs(t)
            for t in o[n:]: reads |= regs(t)
            return reads | every & s.FLAGS, sets & ~reads | (s.FLAGS if mn in s.SETS else 0)
        return every, 0

    def live_at(s, starts):
        """address -> the registers that somebody may still read there (whole program: what a caller keeps over a call is live in the called)"""
        todo, after, code = list(starts), {}, {}
        while todo:
            pc = todo.pop()
            if pc in code or pc not in s.ins: continue
            mn, o = s.ins[pc]
            to = [int(t.split()[0], 16) for t in o[-1:]] if mn in ('b', 'bl', 'cbz', 'cbnz', 'tbz', 'tbnz') or mn[:2] == 'b.' else []
            to = [s.calls.get(t, t) for t in to]
            after[pc] = to if mn == 'b' else [] if mn in ('ret', 'br', 'brk') else [pc + 4] + (to if mn != 'bl' else [])
            code[pc] = s.use(mn, o)
            if mn in ('bl', 'blr', 'svc'): code[pc] = (code[pc][0] | 0x1FF, 1 << 30 if mn != 'svc' else 0)
            todo += to + after[pc]
        # A function's address taken (a call through a register): begun with everything live.
        live, back = dict.fromkeys(code, 0), 3 | s.SAVED
        while True:
            changed = True
            while changed:
                changed = False
                for pc in sorted(code, reverse=True):
                    out = back if s.ins[pc][0] == 'ret' else (1 << 32) - 1 if s.ins[pc][0] == 'br' else 0
                    for t in after[pc]: out |= live.get(t, (1 << 32) - 1)
                    v = code[pc][0] | out & ~code[pc][1]
                    if v != live[pc]: live[pc], changed = v, True
            kept = back
            for pc in code:
                if s.ins[pc][0] in ('bl', 'blr'): kept |= live.get(pc + 4, 0) & ~s.FLAGS
            if kept == back: return live
            back = kept

    def every_order(s, limit):
        """all states that the threads can come to; (states, steps). A state is kept as one number of 64 bits. A step is one look at a word that the
        threads share, or a system call, and what the thread does alone before it. Which words those are comes out on the way: begun anew with each."""
        s.live = s.live_at([t.pc for t in s.threads])
        s.orders, s.now, racy, first = True, FREQ * 6000, set(), (dict(s.D), dict(s.events), [t.keep() for t in s.threads])
        while True:
            s.racy, s.plain, s.by, s.D, s.events = frozenset(racy), racy, {}, dict(first[0]), dict(first[1])
            for t, w in zip(s.threads, first[2]): t.back(w)
            try: return s.every_order_of(limit)
            except Again as e: racy.add(e.args[0])

    def every_order_of(s, limit):
        keep = lambda: (dict(s.D), tuple(s.events.items()), [t.keep() for t in s.threads])
        first = keep()
        todo, seen, steps = [first], set(), 0
        while todo:
            D, events, was = todo.pop()
            ready = [k for k, t in enumerate(was) if t[0] != 0 and not t[5]]
            if not ready:
                if any(t[0] for t in was): raise Failed('all wait: ' + ', '.join('%s (%s)' % (s.threads[k].name, 'lock' if t[7] else 'key') for k, t in enumerate(was) if t[0]))
                s.D = D
                s.check()
            for k in ready:
                s.script = []
                while True:
                    s.D, s.events, s.at, s.hit = dict(D), dict(events), 0, False
                    for t, w in zip(s.threads, was): t.back(w)
                    t = s.threads[k]
                    s.turn(t, 20000)
                    steps += 1
                    low, sp = (t.stack - 0x1800) >> 6, (t.X[31] if t.pc else t.stack) >> 6
                    for p in [p for p in s.D if low <= p < sp]: del s.D[p]  # (below the stack pointer: nothing)
                    if not t.pc: t.X, t.V, t.F, t.old = [0] * 32, [0] * 32, [0] * 4, {}
                    dead = ~s.live.get(t.pc, (1 << 32) - 1)
                    if dead & s.FLAGS: t.F = [0] * 4
                    for r in range(31):
                        if dead >> r & 1: t.X[r] = 0
                    now = keep()
                    h = hash((frozenset(now[0].items()), now[1], tuple(now[2])))
                    if h not in seen:
                        if len(seen) >= limit: raise Unknown('more than %d states' % limit)
                        seen.add(h)
                        todo.append(now)
                    while s.script and s.script[-1][0] + 1 == s.script[-1][1]: s.script.pop()
                    if not s.script: break
                    s.script[-1][0] += 1
        return len(seen), steps


CASES = {  # name: threads (function, rounds), what the counts must be
    'lock, try_lock, the library beside': ([('t_plain', 14), ('t_plain', 14), ('t_try', 10), ('t_plain_library', 12)], {0: 50}),
    'recursive, and its condition wait': ([('t_recursive', 12), ('t_recursive', 12), ('t_recursive_wait', 6)], {1: 12 + 4 + 12 + 4 + 6}),
    'timed': ([('t_timed', 10), ('t_timed', 10), ('t_timed', 10)], {2: 30}),
    'timed recursive': ([('t_timed_recursive', 8), ('t_timed_recursive', 8)], {3: 16}),
    'shared': ([('t_shared', 10), ('t_shared', 10), ('t_shared', 9)], {4: 15}),
    'condition variables': ([('t_make', 20), ('t_make', 16), ('t_take', 21), ('t_take_timed', 15)], {5: 0, 6: 36, 7: 36}),
    'one event': ([('t_send', 13), ('t_receive', 7), ('t_receive', 6), ('t_plain', 6)], {0: 6, 14: 13}),
    'one notify for all': ([('t_open', 9), ('t_gate', 9), ('t_gate', 9), ('t_gate', 9)], {}),
    'ends of waits, clocks': ([('t_deadline', 5), ('t_clock', 60), ('t_plain', 8)], {0: 8, 10: 0}),
}

ORDERS = {  # the same, for every order; the short ones first
    'one event': ([('t_send', 1), ('t_receive_all', 1)], {14: 1}),
    'a lock and try_lock': ([('t_plain', 1), ('t_try', 1)], {0: 2}),
    'a lock, the library beside': ([('t_plain', 1), ('t_plain_library', 2)], {0: 3}),
    'a recursive lock': ([('t_recursive', 1), ('t_recursive', 1)], {1: 2}),
    'a queue': ([('t_make', 1), ('t_take', 1)], {5: 0, 6: 1, 7: 1}),
    'a lock, two threads twice': ([('t_plain', 2), ('t_plain', 2)], {0: 4}),
    'one notify for all, three threads': ([('t_open', 1), ('t_gate', 1), ('t_gate', 1)], {}),
    'one event, two that wait': ([('t_send', 2), ('t_receive_all', 1), ('t_receive_all', 1)], {14: 2}),
    'a lock, three threads': ([('t_short', 1), ('t_short', 1), ('t_short', 1)], {0: 3}),
    'a queue, two rounds': ([('t_put', 2), ('t_get', 2)], {5: 0}),
    'a queue, two that take': ([('t_put', 2), ('t_get', 1), ('t_get', 1)], {5: 0}),
}
LONG = ('a queue, two that take',)  # 280,000 states, two minutes: with --long


WRAPPED = ('pthread_mutex_lock', 'pthread_mutex_unlock', 'pthread_mutex_trylock', 'pthread_cond_signal', 'pthread_cond_broadcast', 'pthread_cond_wait', 'eventWait')
CLOCKS = {'_ZNSt6chrono3_V212steady_clock3nowEv': 'CLOCK_MONOTONIC', '_ZNSt6chrono3_V212system_clock3nowEv': 'CLOCK_REALTIME'}


def copy_of(text, k):
    """the file once more, in a namespace of its own, its functions with a number in their names"""
    text = re.sub(r'(?m)^#include.*$', '', text)
    text, n = re.subn(r'namespace std::chrono \{.*?\}  // namespace std::chrono', ''.join(
        'extern "C" uint64_t %s_%d() { return NowNs(%s); }\n' % (name, k, clock) for name, clock in CLOCKS.items()), text, flags=re.S)
    if n != 1: raise SystemExit('the clocks are not where they were, mend this test')
    text = re.sub(r'__wrap_(\w+)', r'__wrap_\1_%d' % k, text).replace('RexLibraryCallsWaits', 'RexLibraryCallsWaits_%d' % k)
    return 'namespace c%d {\n%s\n}  // namespace c%d\n' % (k, text, k)


def compile_(tmp, text, copies):
    """the driver with library_calls_switch.cpp as `text`, linked, its broken copies beside it"""
    wrapped = [w for w in WRAPPED if '__wrap_%s(' % w in text]  # (an older file has fewer; a call without its wrap would go nowhere)
    open(tmp + '/library_calls_switch.cpp', 'w', encoding='utf-8').write(text + ''.join(copy_of(t, k) for k, t in enumerate(copies, 1)))
    flags = ['-std=c++23', '-O2', '-march=armv8-a+crc+crypto', '-mtune=cortex-a57', '-mtp=soft', '-fPIE', '-ffunction-sections', '-fno-exceptions', '-D__SWITCH__',
             '-fno-ipa-icf', '-I' + DKP + '/libnx/include', '-I' + ROOT + '/sdk/src/core', '-I' + ROOT + '/sdk/include', '-w']
    for f, o in ((tmp + '/library_calls_switch.cpp', tmp + '/calls.o'), (HERE + '/library_locks_driver.cpp', tmp + '/driver.o')):
        subprocess.run([BIN + 'g++' + EXE, *flags, '-c', f, '-o', o], check=True)
    out = tmp + '/a.elf'
    keep = [f for f in re.findall(r'\bt_\w+(?=\(uint32_t)', open(HERE + '/library_locks_driver.cpp', encoding='utf-8').read())] + ['kRoom', 'kCounts', '__libnx_init_time']
    keep += ['%s_%d' % (n, k) for k in range(1, len(copies) + 1) for n in ['__wrap_' + w for w in wrapped] + list(CLOCKS)]
    r = subprocess.run([BIN + 'g++' + EXE, '-nostartfiles', '-no-pie', '-Wl,-Ttext=0x100000,-e,t_setup,--gc-sections,--unresolved-symbols=ignore-all',
                        '-Wl,' + ','.join('--wrap=' + w for w in wrapped), '-Wl,-u,' + ',-u,'.join(keep), '-Wl,--no-warn-rwx-segments', tmp + '/calls.o', tmp + '/driver.o',
                        '-L' + DKP + '/libnx/lib', '-lnx', '-o', out], capture_output=True, text=True)
    if r.returncode: raise SystemExit('the driver does not link: ' + r.stderr[-3000:])
    return out


def look(elf):
    m = Machine(elf, BIN + 'objdump' + EXE)
    # .bss is memory too.
    names = subprocess.run([BIN + 'nm' + EXE, elf], capture_output=True, text=True).stdout
    m.data = {n: int(a, 16) for a, n in re.findall(r'(?m)^([0-9a-f]+) [A-Za-z] (\S+)$', names)}
    sec = subprocess.run([BIN + 'objdump' + EXE, '-h', elf], capture_output=True, text=True).stdout
    for size, at in re.findall(r'\.bss\s+([0-9a-f]+)\s+([0-9a-f]+)', sec):
        for i in range(int(size, 16)): m.mem.setdefault(int(at, 16) + i, 0)
    m.P = {}
    for p in {a >> 6 for a in m.mem}: m.P[p] = bytes(m.mem.get((p << 6) + i, 0) for i in range(64))
    for p in range(HEAP >> 6, (HEAP + 0x20000) >> 6): m.P[p] = b'\xCC' * 64
    m.mem = {}
    return m


class Copy:
    """one copy of the file: where its functions are"""
    def __init__(s, m, k):
        def at(name):
            got = [v for n, v in m.data.items() if n.endswith(name) and (n.startswith('_ZN%dc%d' % (len('c%d' % k), k)) if k else not n.startswith('_ZN%dc' % 2) and not n.startswith('_ZN%dc' % 3))]
            if len(got) != 1: raise SystemExit('%s of copy %d is not found' % (name, k))
            return got[0]
        s.look, s.known = at('4Lookv' if not k else 'L4LookEv'), at('L7g_knownE')
        s.calls = {m.data[n]: m.data['%s_%d' % (n, k)] for n in ['__wrap_' + w for w in WRAPPED] + list(CLOCKS)} if k else {}


def ready(m, copy, seed, library_only):
    """the copy's start and the driver's"""
    m.start(seed)
    m.orders, m.calls, m.made = False, copy.calls, {}
    # What libnx's start leaves behind: a second and the counter at it (__libnx_init_time), a heap (__libnx_initheap).
    for n, v in (('__boottime', 1798330000), ('__bootticks', m.now - 12345), ('fake_heap_start', HEAP), ('fake_heap_end', HEAP + 0x20000)):
        m.poke(m.data[n], v, 8)
    if not library_only:
        m.sym['the look'] = copy.look
        m.alone('the look')
        known = copy.known
        if m.peek(known + 17, 1) != m.keeps: raise Failed('Look() is wrong about the conditions\' word: %d' % m.peek(known + 17, 1))
        if not m.peek(known, 8) or not m.peek(known + 16, 1): raise Failed('Look() did not find the library as expected: %#x, %d' % (m.peek(known, 8), m.peek(known + 16, 1)))
    m.alone('t_setup')
    m.svcs = {}


def counts(m, want):
    room, at = m.peek(m.data['kRoom'], 8), m.data['kCounts']
    for k, v in want.items():
        got = m.peek(room + m.peek(at + 4 * k))
        if got != v: raise Failed('count %d is %d, not %d' % (k, got, v))


def run(m, copy, name, seed, library_only=False):
    """(None, or what is wrong; the instructions; the system calls)"""
    threads, want = CASES[name]
    try:
        ready(m, copy, seed, library_only)
        for f, n in threads: m.add(f, n)
        made = m.go()
        counts(m, want)
        return None, made, m.svcs
    except (Failed, Unknown, RecursionError) as e:
        return '%s: %s' % (type(e).__name__, e), 0, {}


def run_orders(m, copy, name, library_only=False, limit=600000):
    """(None, or what is wrong; the states; the steps)"""
    threads, want = ORDERS[name]
    try:
        ready(m, copy, 0, library_only)
        for f, n in threads: m.add(f, n)
        m.t, m.check = None, lambda: counts(m, want)
        return None, *m.every_order(limit)
    except (Failed, Unknown, RecursionError) as e:
        return '%s: %s' % (type(e).__name__, e), 0, 0
    finally:
        m.orders = False


BROKEN = {
    'a waiter is forgotten': [('if (!Change(WordOf(mutex), ThisThread(), 0)) [[unlikely]] mutexUnlock(WordOf(mutex));', '*WordOf(mutex) = 0;')],
    'a taken lock is taken all the same': [('[[unlikely]] mutexLock(WordOf(mutex));', '{}')],
    'a broadcast wakes one': [('Notify(cond, -1)', 'Notify(cond, 1)')],
    'a wait takes the condition for the lock': [('WordOf(mutex), WordOf(cond), ThisThread()', 'WordOf(cond), WordOf(mutex), ThisThread()')],
    'the lock is not exclusive': [('"   stlxr %w[seen], %w[to], [%[word]]\\n"\n      "   cbnz  %w[seen], 1b\\n"', '"   str   %w[to], [%[word]]\\n"')],
    'a level too few': [('  r->counter = r->counter + 1;\n  return true;', '  r->counter = 1;\n  return true;')],
    'a level is always the last': [('if (r->counter != 1) {', 'if (false) {')],
    'the last recursive unlock forgets': [('if (!Change(&r->lock, ThisThread(), 0)) [[unlikely]] mutexUnlock(&r->lock);', 'Change(&r->lock, ThisThread(), 0);')],
    'try_lock says yes': [('return Change(WordOf(mutex), 0, ThisThread()) ? 0 : EBUSY;', 'return Change(WordOf(mutex), 0, ThisThread()), 0;')],
    'a signal taken by another is taken for ours': [('if (R_VALUE(cleared) != KERNELRESULT(InvalidState)) [[likely]] return cleared;', 'return 0;')],
    'an event is not cleared': [('if (!clears) return 0;', 'return 0;')],
    'a wait called off is a wait ended': [('} else if (R_VALUE(waited) != KERNELRESULT(Cancelled)) {', '} else {')],
    'a notify sees nobody': [('if (__atomic_load_n(WordOf(c), __ATOMIC_RELAXED) == 0)', 'if (true)')],
    'the word is trusted unseen': [('  g_known.waits = g_known.waits_found = keeps;', '  g_known.waits = true;')],
    'the clock is early': [('return start + rex::library::NsOfTicks(armGetSystemTick(), per_tick);', 'return start + 30000 + rex::library::NsOfTicks(armGetSystemTick(), per_tick);')],
}

ACQUIRE = {  # broken copies that only the search over every order can find: the interpreter runs one instruction after another
    'the lock without its acquire': [('"1: ldaxr %w[seen], [%[word]]\\n"', '"1: ldxr %w[seen], [%[word]]\\n"')],
    'the lock without its release': [('"   stlxr %w[seen], %w[to], [%[word]]\\n"', '"   stxr %w[seen], %w[to], [%[word]]\\n"')],
}
SVC = {0x0B: 'sleep', 0x1A: 'lock', 0x1B: 'unlock', 0x1C: 'wait', 0x1D: 'signal', 0x11: 'event', 0x17: 'reset', 0x18: 'wait for an event'}


def job(elf, kind, name, k, seeds, library_only):
    """one line of the test, in one of the two processes: (is it as it should be, what is told)"""
    global image
    if image is None: image = look(elf)
    m = image
    copy = Copy(m, k)
    m.keeps = kind != 'keeps no word' and 'unseen' not in name
    if kind == 'orders':
        e, states, steps = run_orders(m, copy, name, library_only)
        return not e, e or '%d states, %d steps' % (states, steps)
    if kind != 'broken':
        made, svcs = 0, {}
        for case in CASES:
            for seed in range(seeds):
                e, n, calls = run(m, copy, case, seed, library_only)
                if e: return False, '%s, seed %d: %s' % (case, seed, e)
                made += n
                for c, v in calls.items(): svcs[c] = svcs.get(c, 0) + v
        return True, '%d instructions, system calls: %s' % (made, ', '.join('%s %d' % (SVC.get(n, hex(n)), c) for n, c in sorted(svcs.items())))
    for seed in range(min(seeds, 4)) if name in BROKEN else []:             # to the first that finds it
        for case in CASES:
            e = run(m, copy, case, seed)[0]
            if e: return 'Unknown' not in e, 'a random order, %s: %s' % (case, e)
    m.keeps = True
    for case in [c for c in ORDERS if c not in LONG]:
        e = run_orders(m, copy, case)[0]
        if e: return 'Unknown' not in e, 'every order, %s: %s' % (case, e)
    return False, 'NOT FOUND'


image = None

if __name__ == '__main__':
    if not os.path.exists(BIN + 'g++' + EXE):
        print('no devkitA64 here: skipped')
        sys.exit(0)
    args = [a for a in sys.argv[1:] if a != '--long']
    count, wrong, began = int(args[0]) if args else 6, 0, time.time()
    text = open(args[1] if len(args) > 1 else ROOT + '/sdk/src/core/library_calls_switch.cpp', encoding='utf-8').read()
    broken = {}
    for k, edits in ({**BROKEN, **ACQUIRE} if len(args) < 2 else {}).items():
        t = text
        for a, b in edits:
            if t.count(a) != 1: raise SystemExit('the text to break is gone, mend this test: ' + a)
            t = t.replace(a, b)
        broken[k] = t
    with tempfile.TemporaryDirectory() as tmp, concurrent.futures.ProcessPoolExecutor(2) as pool:
        elf = compile_(tmp, text, list(broken.values()))
        jobs = {'as it is': ('random', '', 0, count, False), 'the library alone': ('random', '', 0, count, True), 'a kernel that keeps no word': ('keeps no word', '', 0, count, False)}
        jobs |= {'every order: ' + c: ('orders', c, 0, 0, False) for c in ORDERS if c not in LONG or '--long' in sys.argv}
        jobs |= {'every order, the library alone: ' + c: ('orders', c, 0, 0, True) for c, (threads, _) in ORDERS.items() if len(threads) < 3}
        jobs |= {'broken: ' + c: ('broken', c, k, count, False) for k, c in enumerate(broken, 1)}
        for what, got in [(what, pool.submit(job, elf, *j)) for what, j in jobs.items()]:
            ok, more = got.result()
            wrong += not ok
            print('%-5s %-58s %s' % ('ok' if ok else 'WRONG', what, more[:220]), flush=True)
    print('library_locks_test: %s (%.0f s)' % ('FAIL' if wrong else 'OK', time.time() - began))
    sys.exit(wrong != 0)
