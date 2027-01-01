#!/usr/bin/env python3
"""Ports 1989-1991 (FSR 3.1 in 16-bit numbers, 2026-12-28): what the passes' forms in halves work out, against the forms in 32 bits.

    python tools/tests/fsr3_half_test.py

The shaders' own lines are run here (their macros written out, dk_h2op as the GPU does it: every result rounded to a half, ties to
the even one), and beside them the formulas of the other forms in 64 bits:
 - fsr3_sharpen_half_ps: 4,000 pixels with their four neighbours, of ten bits as the history has them, dark, bright, flat, at the rim.
   A pixel may differ by no more than the formula itself does when its inputs move by half a step of their ten bits, and one of 255;
 - fsr3_change_half_ps: the sorting and the walk over two lists of five, against AMD's (fsr3_change_ps): the same gap, the same sign, but
   where a luma of now is one of before (change_far says why);
 - fsr3_state_half_ps: the range of nine colours of ten bits comes back within one step, nearly always whole;
 - outside these parts the files are the other forms' text, and what both say in numbers is equal;
 - each of the three checks finds a broken line (its own text with one thing changed).
Without numpy: skipped."""
import os
import re
import sys
import unittest

try:
    import numpy as np
except ImportError:
    print('SKIPPED: no numpy')
    sys.exit(0)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOST = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'shaders', 'host')
np.seterr(all='ignore')


def text(stem):
    with open(os.path.join(HOST, stem + '.deko3d.glsl'), encoding='utf-8') as f:
        return f.read()


# ---- the GPU's two 16-bit numbers in a word (uam patch 15), many pixels at once

class Word:
    """a register: two halves, or one 32-bit number"""
    def __init__(self, x=None, y=None, f=None):
        self.x, self.y, self.f = x, y, f

    def lanes(self, swizzle):
        if swizzle == 1:  # a 32-bit number for both
            return self.f, self.f
        return {0: (self.x, self.y), 2: (self.x, self.x), 3: (self.y, self.y)}[swizzle]


def constant(u):
    h = [np.frombuffer(np.uint16(v).tobytes(), np.float16).astype(np.float64)[0] for v in (u & 0xFFFF, u >> 16)]
    return Word(h[0], h[1], float(np.frombuffer(np.uint32(u).tobytes(), np.float32)[0]))


def half(v):
    return np.asarray(v, np.float64).astype(np.float16).astype(np.float64)


def h2op(ctl, a, b, c):
    a, b, c = [constant(v) if isinstance(v, int) else v for v in (a, b, c)]
    if ctl == 0x8000:
        return Word(half(a.f), half(b.f))
    kind, x, y = ctl & 3, a.lanes(ctl >> 2 & 3), b.lanes(ctl >> 4 & 3)
    assert kind < 3
    out = []
    for n in (0, 1):
        p, q = x[n], y[n]
        if kind != 2:
            p, q = abs(p) if ctl & 0x100 else p, abs(q) if ctl & 0x200 else q
        p, q = -p if ctl & 0x40 else p, -q if ctl & 0x80 else q
        r = p + q if kind == 0 else p * q
        if kind == 2:
            z = c.lanes(ctl >> 10 & 3)[n]
            r = r - z if ctl & 0x1000 else r + z
        if ctl & 0x10000:
            r = np.where(np.isnan(r), 0.0, np.clip(r, 0.0, 1.0))
        out.append(half(r))
    return Word(f=out[0]) if ctl & 0x4000 else Word(*out)


# ---- a small part of GLSL to Python: macros written out, statements as they stand

def macros(t):
    t = re.sub(r'\\\n', ' ', re.sub(r'//[^\n]*', '', t))
    found = {}
    for name, args, body in re.findall(r'^\s*#define (\w+)\(([^)]*)\) ([^\n]*)$', t, re.M):
        found[name] = ([x.strip() for x in args.split(',')], body.strip())
    return found, re.sub(r'^\s*#define [^\n]*$', '', t, flags=re.M)


def split(s):
    """the arguments of a call, s from behind its bracket: (list, the place behind it)"""
    depth, out, at = 0, [], 0
    for i, c in enumerate(s):
        if c == '(':
            depth += 1
        elif c == ')' and not depth:
            return out + [s[at:i].strip()], i + 1
        elif c == ')':
            depth -= 1
        elif c == ',' and not depth:
            out.append(s[at:i].strip())
            at = i + 1
    raise ValueError(s)


def written_out(s, found, skip=()):
    again = True
    while again:
        again = False
        for m in re.finditer(r'\b(\w+)\(', s):
            if m[1] in found and m[1] not in skip:
                names, body = found[m[1]]
                given, end = split(s[m.end():])
                assert len(given) == len(names), m[0]
                to = dict(zip(names, given))  # (all of them at once: an argument may be called as another parameter)
                body = re.sub(r'\w+(?:##\w+)*', lambda q: ''.join(to.get(w, w) for w in q[0].split('##')), body)
                s = s[:m.start()] + body + s[m.end() + end:]
                again = True
                break
    return s


def python(s):
    """statements of GLSL as Python (floats and words, no loops, no branches)"""
    s = re.sub(r'\b(0x[0-9A-Fa-f]+|\d+)u\b', r'\1', s).replace('{', ' ').replace('}', ' ')
    out = []
    for x in s.split(';'):
        x = re.sub(r'^(?:const )?(?:uint|float|vec2|vec4) ', '', ' '.join(x.split()))
        parts, depth, at = [], 0, 0
        for i, c in enumerate(x):
            depth += (c == '(') - (c == ')')
            if c == ',' and not depth:
                parts.append(x[at:i].strip())
                at = i + 1
        for p in parts + [x[at:].strip()]:
            m = re.match(r'^([\w.]+) ([-+*])= (.*)$', p)
            if m:
                p = '%s = %s %s (%s)' % (m[1], m[1], m[2], m[3])
            if '=' in p:
                out.append(p)
    return '\n'.join(out)


class Four:
    def __init__(self, *v):
        self.x, self.y, self.z, self.w = v
        self.a = v[3]


def number(v):
    return Word(f=v)


NAMES = dict(dk_h2op=h2op, floatBitsToUint=number, uintBitsToFloat=lambda w: w.f, abs=np.abs, max=np.fmax,
             min=np.fmin, clamp=lambda v, a, b: np.fmin(np.fmax(v, a), b), fma=lambda a, b, c: a * b + c, vec2=lambda x, y: (x, y),
             vec4=lambda *v: v, float=lambda v: np.asarray(v, np.float64), exp2=np.exp2)
# (clamp: of what is no number the least, as the GPU's)


def body_of(t, head):
    i = t.index(head)
    i = t.index('{', i)
    depth = 0
    for k in range(i, len(t)):
        depth += (t[k] == '{') - (t[k] == '}')
        if not depth:
            return t[i + 1:k]
    raise ValueError(head)


def tens(v):
    return np.round(np.clip(v, 0, 1) * 1023) / 1023


# ---- the sharpening

def sharpen_formula(e, n, weight):
    """fsr3_sharpen_ps: e and n[0..3] = (Y, Co + 0.5, Cg + 0.5, a)"""
    L = np.stack([x[0] for x in n])
    co, cg = np.abs(np.stack([x[1] for x in n]) - 0.5), np.stack([x[2] for x in n]) - 0.5
    rb = L - cg
    bright, dark = np.maximum(L + cg, rb + co), np.minimum(L + cg, rb - co)
    l, mn, mx = e[0], L.min(0), L.max(0)
    lobe = np.fmin(dark.min(0) / dark.max(0), (1 - bright.max(0)) / (1 - bright.min(0))) * 0.25
    lobe = np.where(np.isnan(lobe), 0, np.clip(lobe, 0, 0.1875)) * np.minimum(weight * (1 + 0.3143 * e[3]), 1.1)
    g, s = np.abs(L - l), L.sum(0)
    v, w = g[0] + g[1], g[2] + g[3]
    noise = np.abs(0.25 * s - l) / (np.maximum(mx, l) - np.minimum(mn, l))
    lobe = lobe * (1 - 0.5 * np.where(np.isnan(noise), 0, np.clip(noise, 0, 1)))
    keep = np.clip((v - w) / (v + w + 1e-6) * 4, 0, 1)
    y = l + (4 * l - s) * lobe / (1 - 4 * lobe) * (1 - keep)
    a, c = y - (e[2] - 0.5), e[1] - 0.5
    return np.stack([a + c, y + e[2] - 0.5, a - c])


def sharpen_half(t, e, n, weight):
    found, t = macros(t)
    s = written_out(body_of(t, 'void main()'), found)
    for name, value in re.findall(r'const uint (\w+) = (0x\w+)u;', t):
        s = re.sub(r'\b%s\b' % name, value, s)
    here = dict(NAMES, given={'p.x, p.y': e, 'p.x, p.y - hr.w': n[0], 'p.x, p.y + hr.w': n[1], 'p.x - hr.z, p.y': n[2], 'p.x + hr.z, p.y': n[3]}, Four=Four)
    s = s.replace('vec2 p = gl_FragCoord.xy * hr.zw;', '').replace('textureLod(t_c, p, 0.0)', "Four(*given['p.x, p.y'])").replace('k1.y', 'weight')
    s = re.sub(r'textureLod\(t_c, vec2\(([^()]*)\), 0\.0\)', r"Four(*given['\1'])", s)
    here['weight'] = weight
    exec(python(s), here)
    return np.stack(here['o'][:3])


def sharpen_cases(rng, count):
    """a pixel and its neighbours of Y Co Cg made from colours a picture may have, ten bits a number; two bits of motion"""
    base = rng.random((3, count)) ** rng.choice([1.0, 3.0, 0.3], count)
    amount = rng.choice([0.0, 0.004, 0.05, 0.4], count)
    out = []
    for _ in range(5):
        c = np.clip(base + (rng.random((3, count)) - 0.5) * amount * rng.choice([1.0, 0.0], count, p=[0.8, 0.2]), 0, 1)
        r, g, b = c
        out.append(np.stack([tens(0.25 * r + 0.5 * g + 0.25 * b), tens(0.5 * r - 0.5 * b + 0.5), tens(-0.25 * r + 0.5 * g - 0.25 * b + 0.5),
                             rng.integers(0, 4, count) / 3]))
    rim = rng.random(count) < 0.05
    out[1] = np.where(rim, 0.0, out[1])
    return out[0], out[1:], rim


def sharpen_far(t, rng, count=4000, weight=0.8324):
    """the most by which a pixel is outside what the formula gives for inputs within half a step of ten bits, in 1/255; how many differ at all by one; the rim's"""
    e, n, rim = sharpen_cases(rng, count)
    got = sharpen_half(t, e, n, weight)
    want = sharpen_formula(e, n, weight)
    lo, hi = want.copy(), want.copy()
    for _ in range(24):
        move = lambda x: np.concatenate([x[:3] + (rng.random((3, count)) - 0.5) / 1023, x[3:]])
        w = sharpen_formula(move(e), [np.where(rim, 0.0, move(n[0])) if i == 0 else move(n[i]) for i in range(4)], weight)
        lo, hi = np.minimum(lo, w), np.maximum(hi, w)
    out = np.maximum(np.maximum(lo - got, got - hi), 0) * 255
    return out.max(), float((np.abs(got - want).max(0) * 255 > 1).mean()), np.abs(got - want)[:, rim].max() * 255


# ---- the change of light

TONE = re.compile(r'log2\(max\(l, 6\.1e-5\)\) \* \(-1\.0 / ([\d.]+)\) - ([\d.]+)\);')

def walk_formula(a, b):
    """AMD's, on logarithms: the gaps (now less before) of the pairs met; its result is the least of them"""
    a, b = sorted(a), sorted(b)
    i = j = 0
    met = [a[0] - b[0]]
    for _ in range(4):
        i += a[i] < b[j]
        j += a[i] >= b[j]
        met.append(a[i] - b[j])
    return np.array(met)


def walk_half(t, step, a, b):
    """a, b: five words each"""
    found, t = macros(t)
    network = body_of(t, 'void sort5(')
    s = body_of(t, 'uint walk(').replace('NEXT', step)
    for x in 'ab':
        names = dict(zip('ylrud', ['%s%d' % (x, i) for i in range(5)]))
        s = s.replace('sort5(%s0, %s1, %s2, %s3, %s4);' % ((x,) * 5),
                      re.sub(r'ORDER\((\w), (\w)\)', lambda m: 'ORDER(%s, %s)' % (names[m[1]], names[m[2]]), network))
    s = written_out(s.replace('return least;', ''), found)
    here = dict(NAMES)
    here.update({'a%d' % i: v for i, v in enumerate(a)})
    here.update({'b%d' % i: v for i, v in enumerate(b)})
    exec(python(s), here)
    return here['least']


def change_far(t, rng, count=3000):
    """how far the gap (1 - least / greatest) is off at most where no luma of now is within 1 % of one of before; how often it is off by more than 0.006 at all, and
    how often it is then the greater one. (AMD's walk steps past a pair of equals it has not met yet: a lists' five of now 3, 5, .. against 4, 5, .. never compares
    the fives. A difference of one unit of rounding, and it does: the gap is 0. So equals, or what is nearly equal, may go either way, in AMD's own passes too.)"""
    m = re.search(r'^#define NEXT (.*)$', t, re.M)
    t = t.replace(m[0], '')
    scale, less = [float(x) for x in TONE.search(text('fsr3_prepare_tone_ps')).groups()]
    lists = []
    for _ in range(4):  # (two pixels' lists of now, two of before)
        base = rng.random(count) ** rng.choice([1.0, 3.0], count)
        v = np.clip(base + (rng.random((5, count)) - 0.5) * rng.choice([0.0, 0.01, 0.3], count), 0, 1)
        lists.append(half(np.round(v * 255) / 255))
    same = rng.random(count) < 0.3
    for x in (0, 1):  # (the same picture, or a few of its lumas the same)
        keep = same | (rng.random((5, count)) < 0.3)
        lists[2 + x] = np.where(keep, lists[x][::-1], lists[2 + x])
    logs = [np.log2(np.maximum(v, 6.1e-5)) for v in lists]
    tone = [half(v / -scale - less) for v in logs]
    w = walk_half(t, m[1], [Word(tone[0][i], tone[1][i]) for i in range(5)], [Word(tone[2][i], tone[3][i]) for i in range(5)])
    worst, off, greater = 0.0, 0, 0
    for x, got in enumerate((w.x, w.y)):
        for k in range(count):
            met = walk_formula(list(logs[x][:, k]), list(logs[2 + x][:, k]))
            gap = lambda d: np.sign(d) * (1 - 2 ** -np.abs(d))
            g, h = np.abs(gap(met)).min(), abs(gap(got[k] * scale))
            apart = np.abs(logs[x][:, k][:, None] - logs[2 + x][:, k][None]).min() > 0.0145
            wrong = np.abs(gap(met[np.abs(gap(met)) < g + 0.006]) - gap(got[k] * scale)).min()  # (two of one size: either)
            worst = max(worst, wrong if apart else 0.0)
            off += wrong > 0.006
            greater += wrong > 0.006 and h > g + 0.006
    return worst, off / count / 2, greater / count / 2


# ---- the range of nine colours

def range_far(t, rng, count=4000):
    found, plain = macros(t)
    i = plain.index('o_sig = vec4(')
    s = plain[plain.index(';', i) + 1:plain.rindex('}')]
    base = rng.random((3, count))
    nine = [np.concatenate([tens(base + (rng.random((3, count)) - 0.5) * rng.choice([0.0, 0.02, 1.0], count)), np.zeros((1, count))]) for _ in range(9)]
    places = iter(nine)
    s = written_out(s, found)
    s = re.sub(r'textureLod\(t_ycc, vec2\([^()]*\), 0\.0\)', 'take()', s)
    s = s.replace('o_lo.xyz = vec3', 'o_lo = vec4').replace('o_hi.xyz = vec3', 'o_hi = vec4').replace('uint lop, hip, loq, hiq;', '')
    here = dict(NAMES, take=lambda: Four(*next(places)))
    exec(python(s), here)
    x = np.stack(nine)[:, :3]
    d = np.concatenate([np.round(np.stack(here['o_lo']) * 1023) - np.round(x.min(0) * 1023), np.round(np.stack(here['o_hi']) * 1023) - np.round(x.max(0) * 1023)])
    return np.abs(d).max(), float((d != 0).mean())


class Halves(unittest.TestCase):
    def test_rounding(self):
        # ties to the even, 11 bits; a difference held to 0..1 orders a pair
        self.assertEqual(half(1 + 2.0 ** -11), 1.0)
        self.assertEqual(half(1 + 3 * 2.0 ** -11), 1 + 2.0 ** -9)
        for a, b in ((0.25, 0.5), (0.5, 0.25), (0.5, 0.5)):
            d = h2op(0x10080, Word(b, b), Word(a, a), 0)
            self.assertEqual((h2op(0, Word(a, a), d, 0).x, h2op(0x80, Word(b, b), d, 0).x), (max(a, b), min(a, b)))
        # every number of ten bits comes back whole
        v = np.arange(1024) / 1023
        self.assertTrue((np.round(half(v) * 1023) == np.arange(1024)).all())

    def test_sharpen(self):
        far, differ, rim = sharpen_far(text('fsr3_sharpen_half_ps'), np.random.default_rng(1989))
        print('sharpening: outside the formula\'s own spread by at most %.2f of 255; more than one step from it: %.2f %%; at the rim %.3f' % (far, 100 * differ, rim))
        self.assertLess(far, 1.0)
        self.assertLess(differ, 0.02)
        self.assertLess(rim, 0.01)  # (as with a fetch outside the picture: not sharpened)

    def test_change(self):
        worst, off, greater = change_far(text('fsr3_change_half_ps'), np.random.default_rng(1990))
        print('change: a gap off by at most %.4f where nothing is nearly equal; by more than 0.006 at all: %.2f %%, greater %.2f %%' % (worst, 100 * off, 100 * greater))
        self.assertLess(worst, 0.003)
        self.assertLess(off, 0.02)
        self.assertEqual(greater, 0.0)  # (never more of a change than AMD's sees)

    def test_state(self):
        far, differ = range_far(text('fsr3_state_half_ps'), np.random.default_rng(1991))
        print('range: off by at most %d of 1023, at all %.2f %%' % (far, 100 * differ))
        self.assertLessEqual(far, 1)
        self.assertLess(differ, 0.05)

    def broken(self, stem, old, new):
        t = text(stem)
        self.assertEqual(t.count(old), 1, old)
        return t.replace(old, new)

    def test_finds_faults(self):
        rng = lambda: np.random.default_rng(7)
        for old, new in (('q_, TWO, ONE)', 'q_, ONE, ONE)'), ('v = SUB2(v, w);', 'v = SUB2(w, v);'), ('a = SUB2(a, OVER2(a, a1));', 'a = SUB2(a, OVER2(a1, a));'),
                         ('0x40B8u, s, s', '0x4038u, s, s'), ('* 0.125), 0.0', '* 0.5), 0.0')):
            far, differ, _ = sharpen_far(self.broken('fsr3_sharpen_half_ps', old, new), rng())
            self.assertTrue(far >= 1.0 or differ >= 0.02, old)
        for old, new in (('ORDER(l, r) ORDER(u, d)', 'ORDER(l, r)'), ('#define NEGATIVE2(a) dk_h2op(0x10051u', '#define NEGATIVE2(a) dk_h2op(0x10011u'),
                         ('#define FARTHER2(a, b) dk_h2op(0x380u', '#define FARTHER2(a, b) dk_h2op(0x80u')):
            worst, off, _ = change_far(self.broken('fsr3_change_half_ps', old, new), rng())
            self.assertTrue(worst >= 0.03 and off >= 0.02, (old, worst, off))
        for old, new in (('WIDEN(t4##k, t5##k) ', ''), ('lo_ = SUB2(lo, OVER2(lo, t8##k));', 'lo_ = lo;')):
            far, differ = range_far(self.broken('fsr3_state_half_ps', old, new), rng())
            self.assertTrue(far > 1 or differ >= 0.05, old)


class Texts(unittest.TestCase):
    def lines(self, stem):
        return [x for x in text(stem).split('\n') if not x.startswith('// Port 199') and x.strip()]

    def test_same_text(self):
        # the state pass: all but the range of the nine colours; the first pass: all but its fourth target
        a, b = self.lines('fsr3_state_ps'), self.lines('fsr3_state_half_ps')
        i, j = a.index('void main()'), b.index('void main()')
        k = next(n for n, x in enumerate(a) if x.startswith('    vec3 t = textureLod(t_ycc, uv'))
        self.assertEqual(a[i:k], b[j:j + k - i])
        head = [x for x in b[:j] if x not in a[:i]]
        self.assertTrue(all(x.startswith(('#define ', '// instructions at')) for x in head), head)
        self.assertEqual([x for x in a[:i] if x not in b[:j]], [])
        a, b = self.lines('fsr3_prepare_ps'), self.lines('fsr3_prepare_tone_ps')
        more = [x for x in b if x not in a]
        self.assertEqual(len(more), 4)
        self.assertEqual([x for x in a if x not in b], ['    o_luma = vec4(dot(t, vec3(0.2125999927520751953125, 0.715200006961822509765625, 0.072200000286102294921875)));'])
        self.assertIn('    float l = dot(t, vec3(0.2125999927520751953125, 0.715200006961822509765625, 0.072200000286102294921875));', more)
        self.assertIn('    o_luma = vec4(l);', more)

    def test_same_numbers(self):
        # the least luma of a logarithm, and its scale on both ways
        self.assertIn('const float E = 6.1e-5;', text('fsr3_change_ps'))
        t = text('fsr3_change_half_ps')
        scale, less = TONE.search(text('fsr3_prepare_tone_ps')).groups()
        self.assertEqual(float(less), 0.2)  # (its zero amid the lumas; at white, 0.0, the pictures had more worse spots)
        self.assertEqual(set(re.findall(r'TIMES\(w, ([\d.]+)\)', t)), {scale})
        self.assertEqual(half(-np.log2(6.1e-5) / float(scale)), 1.0)  # (a difference is held to 0..1)
        # the sharpening's shares, over 0.75
        a = [float(x) for x in re.search(r'lobe \*= min\(k1\.y \* \(1\.0 \+ ([\d.]+) \* e\.a\), ([\d.]+)\);', text('fsr3_sharpen_ps')).groups()]
        b = [float(x) for x in re.search(r'lobe \*= min\(k1\.y \* \(0\.75 \+ ([\d.]+) \* e\.a\), ([\d.]+)\);', text('fsr3_sharpen_half_ps')).groups()]
        self.assertAlmostEqual(b[0] / 0.75, a[0], 4)
        self.assertAlmostEqual(b[1] / 0.75, a[1], 3)
        self.assertLess(b[1], 0.83)  # (the filter's pole is at 1)
        # the second row of an odd height's last pair is held to the edge in both forms of the change
        self.assertIn('n = min(e, 1.0 - lr.zw) + j, middle = 0.5 * lr.zw - 0.5;', t)


if __name__ == '__main__':
    unittest.main()
