"""Idea 5720: `ctx.X = l_X;` changes no register, also where l_X is the context's own field (a lent register can be). What the value readers of Q's rules (_touched), R's and CB's (rw) and CC's
say about a line is compared with what the line does, over random lines and every way the names can share a place."""
import importlib.util
import os
import random
import re
import sys
import unittest

sys.dont_write_bytecode = True
D = os.environ.get('RENUT_B9_RULES') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'batch9')
sys.path.insert(0, os.path.dirname(D))
import line_reader  # noqa: E402

NAMES = ['l_r6', 'l_r7', 'll_r6', 'll_r7']


def load(m):
    s = importlib.util.spec_from_file_location('b9_5720_' + m, os.path.join(D, m + '.py'))
    g = importlib.util.module_from_spec(s)
    g.IDEAS = {}        # (the driver's)
    s.loader.exec_module(g)
    return g


def changed(stmts, own, start):
    """the registers a run of the statements changes; own: the registers that ARE the context's field of their number"""
    place = {n: 'ctx.' + n.split('_')[1] if n in own else n for n in NAMES}
    mem = dict(start)
    for n in own:
        mem[place[n]] = start[place[n]]
    before = {n: mem[place[n]] for n in NAMES}
    for a, b in stmts:
        v = b if isinstance(b, int) else mem[place.get(b, b)]
        mem[place.get(a, a)] = v
    return {n for n in NAMES if mem[place[n]] != before[n]}


def lines(rnd):
    ctx = ['ctx.r6', 'ctx.r7']
    out = []
    for _ in range(rnd.randint(1, 3)):
        k = rnd.random()
        if k < .55:
            r = rnd.choice(['r6', 'r7'])
            out.append(('ctx.' + r, 'l_' + r))
        elif k < .8:
            out.append((rnd.choice(ctx), rnd.choice(NAMES + ctx)))
        else:
            out.append((rnd.choice(ctx), rnd.randint(1, 9)))
    t = ' '.join('%s = %s;' % (a, 'PPCRegister{%d}' % b if isinstance(b, int) else b) for a, b in out)
    return out, rnd.choice(['\t%s', '\tif (cr0.lt) { %s return; }', '\t{ %s REX_CARD_FLUSH(); return; }']) % t


class Reads(unittest.TestCase):
    def ask(self, says, lets):
        """says(line) = the registers the reader takes for changed. It must name all that any run changes, and must let a plain hand-over go"""
        rnd = random.Random(5720)
        for _ in range(4000):
            st, l = lines(rnd)
            said = set(says(l))
            for own in ([], ['l_r6'], ['l_r7'], ['l_r6', 'l_r7'], ['ll_r6'], ['ll_r7'], ['ll_r6', 'l_r7'], ['l_r6', 'll_r7']):
                start = {n: rnd.randint(10, 99) for n in NAMES + ['ctx.r6', 'ctx.r7']}
                w = changed(st, own, start)
                self.assertLessEqual(w, said, (l, own))
        if lets:
            self.assertNotIn('l_r6', says('\tif (cr0.lt) { ctx.r6 = l_r6; ctx.r7 = l_r7; return; }'))
        for l in ('\tctx.r6 = l_r7;', '\tctx.r6.u64 = l_r7.u64;', '\tctx.r6 = l_r6; ctx.r6 = l_r7;', '\tl_r6 = ctx.r6;', '\t{ ctx.r6 = l_r6; f_sub_82000000(ctx, base, s); }', '\t{ ctx.r6 = l_r6; sub_82000000(ctx, base); }'):
            self.assertIn('l_r6', says(l), l)

    def test_q(self):
        for m in ('q', 'q808', 'q842', 'q896'):
            g = load(m)
            g._SH[0] = frozenset(NAMES)
            self.ask(lambda l: set(g._touched(l)) | set(g._writes(l)), True)
            # what is known of the registers behind a line: all of it behind a way out that only hands registers over, none of what the line changes behind any other
            known = {n: (('k',), 16 + i) for i, n in enumerate(NAMES)}
            left = lambda l: {n for n, v in {**known, **g._cstep(l, 7, dict(known), None)}.items() if v == known.get(n)}
            g._AR[0] = None
            for l in ('\tif (cr0.lt) return;', '\tif (cr0.lt) { ctx.r6 = l_r6; return; }', '\tif (cr0.lt) { ctx.r6 = l_r6; ctx.r7 = l_r7; return; }'):
                self.assertEqual({n for n in left(l) if n[:2] == 'l_'}, {'l_r6', 'l_r7'}, (m, l))
            rnd = random.Random(5713)
            for _ in range(4000):
                st, l = lines(rnd)
                for own in ([], ['l_r6'], ['l_r7'], ['l_r6', 'l_r7'], ['ll_r6'], ['ll_r7'], ['ll_r6', 'l_r7'], ['l_r6', 'll_r7']):
                    w = changed(st, own, {n: rnd.randint(10, 99) for n in NAMES + ['ctx.r6', 'ctx.r7']})
                    self.assertFalse(w & left(l), (m, l, own))

    def test_r(self):
        for m in ('r', 'rn', 'cb'):
            g = load(m)
            g.SHARED = frozenset(NAMES)
            for _ in line_reader.Bodies([(0, 1, 'f', '')], ['']):  # (a body without a register of the context's own: what the file says by itself)
                self.ask(lambda l: g.rw(l)[2], True)
                self.assertIn('l_r6', g.rw('\tctx.r6 = l_r6;')[0], 'a hand-over reads the register')

    def test_cc(self):
        with open(os.path.join(D, 'cc.py'), encoding='utf-8') as f:
            s = f.read()
        m = re.search(r"for r in re\.findall\(r'(\S+ = \S*)', l\): S\[0\]\.pop\('l_' \+ r, None\)", s)
        self.assertTrue(m)
        x = re.compile(m.group(1))
        self.assertEqual(x.findall('ctx.r6 = l_r6; ctx.r7 = l_r6; ctx.r8.u64 = l_r8.u64; ctx.r9 = l_r90;'), ['r7', 'r8', 'r9'])


if __name__ == '__main__':
    unittest.main()
