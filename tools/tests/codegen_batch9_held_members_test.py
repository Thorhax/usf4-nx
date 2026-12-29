"""Batch 9, agent PD, ideas 5711 and 5713 (tools/batch9/pd5713.py): random small copies, old and new text run side by side.

    python tools/tests/codegen_batch9_held_members_test.py            (some seconds; HELD_N=number of programs)

A program has registers in locals, hand-overs, reloads, loops, rare arms, members the registers are lent to (one inside another, with returns in the middle), and calls of small functions that read some context fields and write others. Both texts run with the same start and the
same ways taken; what every call reads, what stands in the context when the function returns (as far as the tree's table says that somebody reads it) and every turn's end must be the same. A field that the table calls unread
is filled with rubbish at the return in neither text: it may differ.
Every test runs both rules, 5711 and 5713.
RENUT_B9_RULES=<folder>: other rules than tools/batch9."""
import hashlib
import io
import json
import os
import random
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
RULES = os.environ.get('RENUT_B9_RULES') or os.path.join(os.path.dirname(HERE), 'batch9')
sys.path.insert(0, RULES)
import pd5713 as R  # noqa: E402

REGS = ['r%d' % i for i in range(3, 9)]
ROOT, MEMBER, INNER = '82000100', '82000300', '82000400'
HEAD = '#pragma once\nnamespace banjo::hot::n_%s {\n' % ROOT
FN = 'template <class S>\n[[gnu::always_inline]] static inline void f_sub_%s(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s%s) {\n'
TINY = {'82000200': (('r5',), ('r3',)), '82000204': (('r4', 'r6'), ('r3', 'r7')), '82000208': (('r8',), ('r8',)), '8200020C': (('r3', 'r5', 'r6'), ()), '82000210': (('r7',), ()), '82000214': (('r6',), ())}
# functions with a body of their own somewhere else: what they read and what they write; the table knows what the first two read. Whatever one writes is loaded back behind the call (the generator's own rule)
REAL = {'82000500': (('r5', 'r7'), ('r3',)), '82000504': ((), ('r3', 'r4', 'r8')), '82000508': (('r3', 'r4', 'r6'), ('r3', 'r5'))}
REAL_KNOWN = ('82000500', '82000504')
READ_BY_CALLER = ('r3', 'r4')
MASK = (1 << 64) - 1


class Prog:
    """a random copy: a root with loops and a member"""

    def __init__(p, rnd):
        p.r, p.label, p.hit = rnd, 0x82001000, 0

    def lab(p):
        p.label += 4
        return 'loc_%08X' % p.label

    def plain(p):
        a, b = p.r.choice(REGS), p.r.choice(REGS)
        return p.r.choice(['\tl_%s.s64 = l_%s.s64 + %d;\n' % (a, b, p.r.randrange(1, 99)), '\tl_%s.u64 = l_%s.u64;\n' % (a, b), '\tl_%s.s64 = %d;\n' % (a, p.r.randrange(99))])

    def real(p):
        a = p.r.choice(sorted(REAL))
        rd, wr = REAL[a]
        return ''.join('\tctx.%s = l_%s;\n' % (x, x) for x in rd if p.r.random() < .9) + '\tsub_%s(ctx, base);\n' % a + ''.join('\tl_%s = ctx.%s;\n' % (x, x) for x in wr)

    def call(p):
        if p.r.random() < .4:
            return p.real()
        a = p.r.choice(sorted(TINY))
        rd, wr = TINY[a]
        ld = ''.join('\tl_%s = ctx.%s;\n' % (x, x) for x in wr if p.r.random() < .8)      # (a result nobody asks for is not fetched: the local is out of date then)
        st = ''.join(('\tctx.%s = l_%s;\n' % (x, x)) for x in rd if p.r.random() < .75)      # (without: it reads what the last call or the caller left there)
        if p.r.random() < .15:
            st += '\tctx.%s = l_%s;\n' % (p.r.choice(REGS), p.r.choice(REGS))
        return st + '\tREX_TINY(sub_%s)(ctx, base);\n' % a + ld

    def arm(p, d, member):
        l = p.lab()
        s = '\tcr6.compare<int32_t>(l_%s.s32, %d, xer);\n' % (p.r.choice(REGS), p.r.randrange(99))
        c = p.r.choice(['cr6.eq', '!cr6.eq', 'cr6.lt'])
        w = p.r.choice(['0.950', '0.900', '0.500', '0.500'])
        p.hit += 1
        return s + '\tif (__builtin_expect_with_probability(%s, 1, %s)) goto %s;\n\ts.Hit(%d);\n' % (c, w, l, p.hit) + p.body(d - 1, member) + '%s:\n' % l

    def leave(p, own):
        """a return in the middle, more often than not"""
        if p.r.random() < .3:
            return ''
        p.hit += 1
        return '\tcr6.compare<int32_t>(l_%s.s32, %d, xer);\n\tif (__builtin_expect_with_probability(cr6.eq, 1, %s)) return;\n\ts.Hit(%d);\n' % (p.r.choice(own), p.r.randrange(99), p.r.choice(['0.950', '0.500']), p.hit)

    def loop(p, d, member):
        l = p.lab()
        p.hit += 1
        return '%s:\n\ts.Hit(%d);\n' % (l, p.hit) + p.body(d - 1, member) + '\tcr6.compare<int32_t>(l_%s.s32, %d, xer);\n\tif (%s) goto %s;\n' % (p.r.choice(REGS), p.r.randrange(99), p.r.choice(['cr6.lt', '!cr6.eq']), l)

    def body(p, d, member):
        s = ''
        for _ in range(p.r.randrange(1, 5)):
            x = p.r.random()
            if x < .35 or d <= 0 and x > .6:
                s += p.plain()
            elif x < .6:
                s += p.call()
            elif x < .8:
                s += p.arm(d, member)
            elif x < .93 or not member:
                s += p.loop(d, member)
            else:
                q = list(member)
                if p.r.random() < .3:
                    p.r.shuffle(q)      # (lent under other names)
                s += '\tf_sub_%s(ctx, base, s, %s);\n' % (MEMBER, ', '.join(('l_' + x) for x in q))
        return s

    def turn(p, lent):
        """a loop round the member: what it is lent is handed over behind it and fetched back behind a call"""
        l = p.lab()
        p.hit += 1
        x = p.r.sample(lent, p.r.randrange(1, len(lent) + 1))
        a = p.r.choice(sorted(TINY))
        return '%s:\n\ts.Hit(%d);\n\tf_sub_%s(ctx, base, s, %s);\n' % (l, p.hit, MEMBER, ', '.join('l_' + y for y in lent)) + ''.join('\tctx.%s = l_%s;\n' % (y, y) for y in x) + '\tREX_TINY(sub_%s)(ctx, base);\n' % a + \
            ''.join('\tl_%s = ctx.%s;\n' % (y, y) for y in sorted(set(x) | set(TINY[a][1]))) + p.body(1, None) + '\tcr6.compare<int32_t>(l_%s.s32, %d, xer);\n\tif (%s) goto %s;\n' % (p.r.choice(REGS), p.r.randrange(99), p.r.choice(['cr6.lt', '!cr6.eq']), l)

    def text(p):
        lent = p.r.sample(REGS, p.r.randrange(2, 5))
        loc = [x for x in REGS if x not in lent]
        m = FN % (MEMBER, ''.join(', PPCRegister& l_%s' % x for x in lent)) + '\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n' + ''.join('\tPPCRegister l_%s{};\n' % x for x in loc) + p.leave(lent)
        if p.r.random() < .5 and len(lent) > 2:
            sub = p.r.sample(lent, 2)
            m = FN % (INNER, ''.join(', PPCRegister& l_%s' % x for x in sub)) + '\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n' + ''.join('\tPPCRegister l_%s{};\n' % x for x in REGS if x not in sub) + \
                p.leave(sub) + p.body(1, None) + '\treturn;\n}\n\n' + m + '\tf_sub_%s(ctx, base, s, %s);\n' % (INNER, ', '.join('l_' + x for x in sub)) + p.leave(lent)
        m += p.body(1, None) + '\treturn;\n}\n\n'
        r = FN % (ROOT, '') + '\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n' + ''.join('\tPPCRegister l_%s = ctx.%s;\n' % (x, x) for x in REGS) + p.loop(3, lent) + (p.turn(lent) if p.r.random() < .5 else '') + p.body(2, lent) + \
            ''.join('\tctx.%s = l_%s;\n' % (x, x) for x in READ_BY_CALLER if p.r.random() < .7) + '\treturn;\n}\n}\n'
        return HEAD + m + r


class Stop(Exception):
    pass


def run(P, h, seed, turns=600):
    """what can be seen of one run: [(call, what it reads)], and the fields read behind the return"""
    ev, left = [], [turns]
    val = lambda *k: int.from_bytes(hashlib.md5(repr((seed,) + k).encode()).digest()[:8], 'little') % 100
    ctx = {x: val('ctx', x) for x in REGS}

    def go(f, L):
        nd = f.nodes[0]
        n = 0
        while nd is not f.X:
            left[0] -= 1
            if left[0] < 0:
                raise Stop
            t, nx = nd.t.strip(), nd.succ[0] if nd.succ else f.X
            if nd.k == 'C':
                m = re.search(r'(!?)cr6\.(\w+)', t)
                v = {'eq': L['cr'] == 0, 'lt': L['cr'] < 0}[m.group(2)] != bool(m.group(1))
                nx = nd.succ[0 if v else 1]
            elif nd.k == 'S' and t:
                a = re.match(r'(ctx\.|l_)(r\d+)(\.\w+)? = (?:(ctx\.|l_)(r\d+)(?:\.\w+)?(?: \+ (\d+))?|(\d+));$', t)
                if a:
                    v = int(a.group(7)) if a.group(7) else ((ctx[a.group(5)] if a.group(4) == 'ctx.' else L[a.group(5)][0]) + int(a.group(6) or 0)) & MASK
                    if a.group(1) == 'ctx.':
                        ctx[a.group(2)] = v
                    elif a.group(2) in L:
                        L[a.group(2)][0] = v
                    else:
                        L[a.group(2)] = [v]
                elif t.startswith('cr6.compare'):
                    a = re.match(r'cr6\.compare<int32_t>\(l_(r\d+)\.s32, (\d+), xer\);$', t)
                    L['cr'] = val('way', len(ev), left[0] * 0 + n, L[a.group(1)][0], int(a.group(2))) % 5 - 2      # (which way: by what has happened, the same in both texts)
                    n += 1
                elif t.startswith('REX_TINY(sub_'):
                    rd, wr = TINY[t[13:21]]
                    ev.append((t[13:21],) + tuple(ctx[x] for x in rd))
                    for x in wr:
                        ctx[x] = val('result', len(ev), x)
                elif re.match(r'sub_\w{8}\(ctx, base\);$', t):
                    rd, wr = REAL[t[4:12]]
                    ev.append((t[4:12],) + tuple(ctx[x] for x in rd))
                    for x in wr:
                        ctx[x] = val('result', len(ev), x)
                elif t.startswith('f_sub_'):
                    z = [x.strip()[2:] for x in t[t.index('(') + 1:t.rindex(')')].split(',')[3:]]
                    g = h.by[t[2:14]]
                    M = {a[2:]: L[b] for a, b in zip([('l_' + x) for x in g.refs] if not g.refs or not g.refs[0].startswith('l_') else g.refs, z)}
                    M['cr'] = 0
                    go(g, M)
                elif re.match(r's\.Hit|PPC\w*Register \w+\{\}', t):
                    a = re.match(r'PPCRegister l_(r\d+)\{\}', t)
                    if a:
                        L[a.group(1)] = [0]
                elif re.match(r'PPCRegister l_', t):
                    a = re.match(r'PPCRegister l_(r\d+) = ctx\.(r\d+);', t)
                    L[a.group(1)] = [ctx[a.group(2)]]
                else:
                    raise ValueError(t)
            nd = nx

    try:
        go(h.by['sub_' + ROOT], {'cr': 0})
    except Stop:
        return ev[:-1], None, h      # (cut off in both, not at the same statement: the last call is left out)
    return ev, tuple(ctx[x] for x in READ_BY_CALLER), h


class Held(unittest.TestCase):
    RULE = 'i5711_held_where_it_runs'

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='held_')
        self.gen = self.tmp + '/app/generated'
        os.makedirs(self.gen + '/hot')
        os.makedirs(self.tmp + '/out')
        R.HOT = R.EVERY = lambda root: [root + '/app/generated/hot/n_%s.h' % ROOT]
        w = lambda q, t: io.open(q, 'w', encoding='utf-8', newline='').write(t)
        w(self.gen + '/codegen.stamp', 'x')
        w(self.gen + '/hot/rex_tiny.h', ''.join('static inline void tiny_sub_%s(PPCContext& __restrict ctx, uint8_t* base) {\n%s\n}\n' % (
            a, '\n'.join(['\tuint64_t t = 0;'] + ['\tt += ctx.%s.u64;' % x for x in rd] + ['\tctx.%s.u64 = t;' % x for x in wr])) for a, (rd, wr) in TINY.items()))
        self.w = w
        P, Q = R.lib('p'), R.lib('p602')
        q = self.gen + '/codegen.stamp'
        out = sum(Q.reg_bit(x) for x in READ_BY_CALLER)
        J = {'live_out': {ROOT: '%x' % out}, 'entry': {a: '%x' % sum(Q.reg_bit(x) for x in REAL[a][0]) for a in REAL_KNOWN}, 'pointer_unread': '0', 'cr_ctr': True, 'xer': True, 'tree': '%s:%d' % (hashlib.sha256(open(q, 'rb').read()).hexdigest()[:20], int(os.stat(q).st_mtime))}
        w(self.tmp + '/out/reg_liveness.json', json.dumps(J))
        self.P, self.Q = P, Q

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def rule(self, s):
        q = R.HOT(self.tmp)[0]
        self.w(q, s)
        for m in (self.P, self.Q):
            getattr(m, '_LIVE', {}).clear()
        o = io.StringIO()
        with redirect_stdout(o):
            getattr(R, self.RULE)(self.tmp)
        return io.open(q, encoding='utf-8', newline='').read(), o.getvalue()

    def test_random(self):
        n = int(os.environ.get('HELD_N', '300'))
        changed = runs = calls = whole = 0
        for k in range(n):
            s = Prog(random.Random(k)).text()
            t, said = self.rule(s)
            if s == t:
                continue
            changed += 1
            a, b = self.P.Hdr(s), self.P.Hdr(t)
            for seed in range(12):
                x, y = run(self.P, a, (k, seed)), run(self.P, b, (k, seed))
                m = min(len(x[0]), len(y[0]))
                self.assertEqual(x[0][:m], y[0][:m], 'program %d, start %d: a call reads something else' % (k, seed))
                if x[1] is not None and y[1] is not None:
                    self.assertEqual((len(x[0]), x[1]), (len(y[0]), y[1]), 'program %d, start %d: the caller reads something else' % (k, seed))
                    whole += 1
                runs += 1
                calls += m
        print(self.RULE[:5], '%d programs, %d changed, %d runs (%d to the return), %d calls compared' % (n, changed, runs, whole, calls))
        self.assertGreater(changed, n // 20)
        self.assertGreater(calls, 5 * n)

    def test_loop(self):
        """the shape it is for: handed over every turn, changed and lost in a rare arm only"""
        s = HEAD + FN % (ROOT, '') + ('\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n' + ''.join('\tPPCRegister l_%s = ctx.%s;\n' % (x, x) for x in REGS) +
            'loc_82000110:\n\ts.Hit(1);\n\tctx.r5 = l_r5;\n\tcr6.compare<int32_t>(l_r3.s32, 7, xer);\n\tif (__builtin_expect_with_probability(cr6.eq, 1, 0.950)) goto loc_82000120;\n\ts.Hit(2);\n\tREX_TINY(sub_82000200)(ctx, base);\n\tl_r5.s64 = l_r5.s64 + 4;\n'
            'loc_82000120:\n\ts.Hit(3);\n\tl_r3.s64 = l_r3.s64 + 1;\n\tcr6.compare<int32_t>(l_r3.s32, 9, xer);\n\tif (cr6.lt) goto loc_82000110;\n\ts.Hit(4);\n'
            '\tctx.r3 = l_r3;\n\tctx.r4 = l_r4;\n\treturn;\n}\n}\n')
        t, said = self.rule(s)
        hot = t[t.index('loc_82000110:'):t.index('s.Hit(2)')] + t[t.index('loc_82000120:'):t.index('s.Hit(4)')]
        self.assertNotIn('ctx.r5 = l_r5;', hot, said + t)
        self.assertIn('ctx.r5 = l_r5;', t[t.index('s.Hit(2)'):t.index('loc_82000120:')], said + t)

    def same(self, s):
        """the rule over one text; old and new run alike from forty starts"""
        t, said = self.rule(s)
        a, b = self.P.Hdr(s), self.P.Hdr(t)
        for seed in range(40):
            x, y = run(self.P, a, seed), run(self.P, b, seed)
            m = min(len(x[0]), len(y[0]))
            self.assertEqual(x[0][:m], y[0][:m], said + t)
            if x[1] is not None and y[1] is not None:
                self.assertEqual(x[1], y[1], said + t)
        return t

    LOCALS = '\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n' + ''.join('\tPPCRegister l_%s = ctx.%s;\n' % (x, x) for x in REGS)
    IF = '\tcr6.compare<int32_t>(l_r%d.s32, %d, xer);\n\tif (__builtin_expect_with_probability(%s, 1, %s)) goto loc_820001%s;\n\ts.Hit(%d);\n'
    END = '\tl_r3.s64 = l_r3.s64 + 1;\n\tcr6.compare<int32_t>(l_r3.s32, 9, xer);\n\tif (cr6.lt) goto loc_82000110;\n\ts.Hit(9);\n\tctx.r3 = l_r3;\n\tctx.r4 = l_r4;\n\treturn;\n}\n}\n'

    def test_seen(self):
        """a call in the rare arm leaves its own r7, the local is out of date; a second call reads that r7 on one way of two: nothing may be stored in front of it"""
        s = HEAD + FN % (ROOT, '') + self.LOCALS + 'loc_82000110:\n\ts.Hit(1);\n\tctx.r7 = l_r7;\n' + self.IF % (3, 7, 'cr6.eq', '0.950', '20', 2) + \
            '\tREX_TINY(sub_82000204)(ctx, base);\n' + self.IF % (4, 5, 'cr6.eq', '0.500', '18', 3) + '\tREX_TINY(sub_82000210)(ctx, base);\nloc_82000118:\n\ts.Hit(4);\n\tl_r4.s64 = l_r4.s64 + 1;\nloc_82000120:\n\ts.Hit(5);\n' + self.END
        t = self.same(s)
        self.assertNotEqual(s, t)

    def test_other_name(self):
        """the member is lent r5 under the name of r6: what it does to its l_r6 is no matter of ctx.r6"""
        m = FN % (MEMBER, ', PPCRegister& l_r6') + '\tl_r6.s64 = l_r6.s64 + 4;\n\tctx.r6 = l_r6;\n\treturn;\n}\n\n'
        s = HEAD + m + FN % (ROOT, '') + self.LOCALS + 'loc_82000110:\n\ts.Hit(1);\n\tctx.r6 = l_r6;\n' + self.IF % (3, 7, 'cr6.eq', '0.950', '20', 2) + \
            '\tREX_TINY(sub_82000204)(ctx, base);\n\tf_sub_%s(ctx, base, s, l_r5);\nloc_82000120:\n\ts.Hit(5);\n' % MEMBER + self.IF % (4, 5, 'cr6.eq', '0.900', '30', 6) + '\tREX_TINY(sub_82000214)(ctx, base);\nloc_82000130:\n\ts.Hit(7);\n' + self.END
        self.same(s)

    def test_no_table(self):
        os.remove(self.tmp + '/out/reg_liveness.json')
        s = Prog(random.Random(1)).text()
        t, said = self.rule(s)
        self.assertEqual(s, t)
        self.assertIn('0 places', said)


class Members(Held):
    RULE = 'i5713_held_where_it_runs_through_members'

    def test_early_return(self):
        """the shape 5713 is for: a member that nearly always returns at once and otherwise changes the register; the store moves into the member, behind the change"""
        m = FN % (MEMBER, ', PPCRegister& l_r3, PPCRegister& l_r5') + '\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n\ts.Hit(20);\n\tcr6.compare<int32_t>(l_r3.s32, 0, xer);\n\tif (cr6.eq) return;\n\ts.Hit(21);\n\tl_r5.s64 = l_r3.s64 + 5;\n\treturn;\n}\n\n'
        s = HEAD + m + FN % (ROOT, '') + self.LOCALS + '\tctx.r5 = l_r5;\nloc_82000110:\n\ts.Hit(1);\n\tf_sub_%s(ctx, base, s, l_r3, l_r5);\n\tctx.r5 = l_r5;\n\tREX_TINY(sub_82000200)(ctx, base);\n\tl_r3 = ctx.r3;\n\tl_r5 = ctx.r5;\n' % MEMBER + self.END
        t = self.same(s)
        root = t.index('f_sub_%s(' % ROOT)
        self.assertNotIn('ctx.r5 = l_r5;', t[t.index('loc_82000110:'):], t)
        self.assertIn('ctx.r5 = l_r5;', t[t.index('s.Hit(21)'):root], t)


if __name__ == '__main__':
    unittest.main(warnings='ignore')
