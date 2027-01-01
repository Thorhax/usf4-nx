"""Port 1149: renut_quad_gradients.h (XenosRecomp, RENUT_RECOMP_QUAD_GRADIENTS) on random programs. Each is run as Xenos runs it, four
pixels of a quad with registers of their own, a fetch's differences taken from all four pixels' registers whatever each pixel's
predicate; then the rewritten text, whose fetches take the differences it wrote down. Every register, predicate and fetch (its
coordinate, differences and bias) of every pixel must agree. No game data, no DXC.

    python tools/tests/quad_gradients_test.py
"""
import os
import random
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xenos_recomp_build as xr  # noqa: E402

PROGRAMS, INPUTS = 600, 6
MAIN = r"""
#include <cstdio>
#include <iostream>
#include <iterator>
#include "renut_quad_gradients.h"
int main(int, char **argv) {
    const std::string all(std::istreambuf_iterator<char>(std::cin), {});
    size_t at = 0, end, count = 0;
    while ((end = all.find('\x01', at)) != std::string::npos) {
        std::string one = all.substr(at, end - at);
        at = end + 1;
        count += renut_quad_gradients::Rewrite(one, argv[1][0] - '0');
        std::fwrite(one.data(), 1, one.size(), stdout);
        std::putchar('\x01');
    }
    std::fprintf(stderr, "%zu", count);
}
"""


class Program:
    def __init__(self, seed):
        self.rng, self.lines, self.loops = random.Random(seed), [], 0

    def add(self, depth, text):
        self.lines.append('\t' * depth + text)

    def value(self, n):
        r = self.rng
        s = ''.join(r.choice('xyzw') for _ in range(n))
        t = f'r{r.randrange(5)}.{s}'
        return t if r.random() < 0.4 else f'({t} * {r.choice((0.5, 2.0, -1.5))} + r{r.randrange(5)}.{s[::-1]})'

    def fetch(self, depth):
        r = self.rng
        dim, n = r.choice((('2D', 2), ('2D', 2), ('3D', 3), ('Cube', 3)))
        bias = r.random() < 0.6
        args = [f'T_Texture{dim}DescriptorIndex', '(T_SamplerDescriptorIndex + 1)' if r.random() < 0.2 else 'T_SamplerDescriptorIndex']
        args.append(self.value(n) if r.random() < 0.7 or dim == 'Cube' else f'texelToUV{dim}(T_Texture{dim}DescriptorIndex, {self.value(n)})')
        args.append({'2D': 'float2(0, 0.5)', '3D': 'float3(0, 0, 0)', 'Cube': 'cubeMapData'}[dim])
        if bias:
            args.append(r.choice(('lod', '-0.7500', 'lod + (0.5000)')))
        mask = r.choice(('x', 'xy', 'xyz', 'yw', 'xyzw'))
        self.add(depth, f'r{r.randrange(5)}.{mask} = tfetch{dim}{"Bias" if bias else ""}({", ".join(args)}).{mask};')

    def block(self, depth, nest, loop):
        r = self.rng
        for _ in range(r.randrange(1, 6)):
            k = r.random()
            if k < 0.3:
                self.fetch(depth)
            elif k < 0.5:
                mask = r.choice(('x', 'xy', 'zw', 'xyzw'))
                self.add(depth, f'r{r.randrange(5)}.{mask} = {self.value(len(mask))};')
            elif k < 0.58:
                self.add(depth, f'p0 = r{r.randrange(5)}.x > r{r.randrange(5)}.y;')
            elif k < 0.64:
                self.add(depth, f'if ({r.choice(("", "!"))}p0) lod = r{r.randrange(5)}.z;')
            elif k < 0.68:
                self.add(depth, f'r{r.randrange(5)}.xyzw = cube(r{r.randrange(5)}.xyz, cubeMapData);')
            elif k < 0.7:
                self.add(depth, f'clip(r{r.randrange(5)}.x);')
            elif k < 0.72:
                self.add(depth, '// a comment')
            elif nest:
                kind = r.random()
                if kind < 0.75:
                    c = r.choice(('p0', '!p0', 'p0', '!p0', 'BOOL_BIT(3)', '!g_Flag', 'skipTo <= 2', 'r1.x > 0.0'))
                    self.add(depth, f'if ({c})')
                    self.body(depth, nest - 1, loop)
                    if r.random() < 0.3:
                        self.add(depth, 'else')
                        self.body(depth, nest - 1, loop)
                elif kind < 0.88 and not loop:
                    self.add(depth, f'for (int loopIteration{self.loops} = 0; loopIteration{self.loops} < 2; loopIteration{self.loops}++)')
                    self.loops += 1
                    self.body(depth, nest - 1, True)
                else:
                    self.body(depth, nest - 1, loop)

    def body(self, depth, nest, loop):
        self.add(depth, '{')
        self.block(depth + 1, nest, loop)
        self.add(depth, '}')

    def text(self):
        for _ in range(4):
            self.block(1, 3, False)
        return '// ahead\nvoid main(\n\tout float4 o)\n{\n' + '\n'.join(self.lines) + '\n'


def split_args(s):
    out, depth, at = [], 0, 0
    for i, c in enumerate(s):
        depth += c in '([' or -(c in ')]')
        if c == ',' and depth == 0:
            out.append(s[at:i].strip())
            at = i + 1
    return out + [s[at:].strip()]


class V(tuple):
    def __add__(self, o):
        return V(a + b for a, b in zip(self, o)) if isinstance(o, tuple) else V(a + o for a in self)

    def __mul__(self, o):
        return V(a * o for a in self)


class Lane:
    def __init__(self, rng):
        self.r = [[rng.uniform(-2, 2) for _ in range(4)] for _ in range(5)]
        self.p0, self.lod, self.skipTo, self.cube = rng.random() < 0.5, rng.uniform(-1, 1), rng.randrange(5), [(0.0, 0.0, 0.0)]
        self.names, self.trace = {}, []


FLAGS = {}
COMPILED = {}


def ev(lane, e):
    code = COMPILED.get(e)
    if code is None:
        t = re.sub(r'\br(\d)\.([xyzw]+)', lambda m: f'S({m.group(1)}, "{m.group(2)}")', e)
        t = re.sub(r'!(?!=)', ' not ', t).replace('g_Flag', 'FLAGS["g"]').replace('BOOL_BIT(3)', 'FLAGS["b"]')
        code = COMPILED[e] = compile(t.strip(), e, 'eval')

    def S(n, swizzle):
        v = V(lane.r[n]['xyzw'.index(c)] for c in swizzle)
        return v[0] if len(v) == 1 else v

    env = dict(S=S, FLAGS=FLAGS, p0=lane.p0, lod=lane.lod, skipTo=lane.skipTo, exp2=lambda x: 2.0 ** x,
               RENUT_CUBE_DIRECTION=lambda data, z: V(lane.cube[int(abs(z)) % len(lane.cube)]), cubeMapData=None,
               z_of=lambda v: v[2], **lane.names)
    for d in ('2D', '3D'):
        env['texelToUV' + d] = lambda t, v: v * 0.25
    env['T_Texture2DDescriptorIndex'] = env['T_Texture3DDescriptorIndex'] = 0
    return eval(code, env)


def direction(lane, args):
    return ev(lane, f'RENUT_CUBE_DIRECTION(cubeMapData, z_of({args[2]}))')


def differences(quad, k, value, bit):
    a, b = value(quad[k & ~bit]), value(quad[k | bit])
    return V(y - x for x, y in zip(a, b))


def run(lines, quad):
    """The lines on the four pixels; 'active' the pixels a statement is for."""
    end = {}
    stack = []
    for i, l in enumerate(lines):
        if l.strip() == '{':
            stack.append(i)
        elif l.strip() == '}':
            end[stack.pop()] = i

    def statement(t, active):
        if not t or t.startswith('//') or t.startswith('clip('):
            return
        m = re.match(r'const float[23] (\w+) = dd([xy])\((.*)\);$', t)
        if m:
            e = re.sub(r'RENUT_CUBE_DIRECTION\(cubeMapData, \((.*)\)\.z\)$', r'RENUT_CUBE_DIRECTION(cubeMapData, z_of(\1))', m.group(3))
            made = [differences(quad, k, lambda q: ev(q, e), 1 if m.group(2) == 'x' else 2) for k in range(4)]
            assert len(active) == 4, 'differences taken where the quad is split'
            for k in active:
                quad[k].names[m.group(1)] = made[k]
            return
        m = re.match(r'r(\d)\.(\w+) = tfetch(2D|3D|Cube)(Bias|Grad|)\((.*)\)\.\w+;$', t)
        if m:
            dim, form, args = m.group(3), m.group(4), split_args(m.group(5))
            where = (lambda q: direction(q, args)) if dim == 'Cube' else (lambda q: ev(q, args[2]))
            records = {}
            for k in active:
                q = quad[k]
                if form == 'Grad':
                    d = [ev(q, a) for a in args[4:6]]
                else:
                    scale = 2.0 ** ev(q, args[4]) if form == 'Bias' else None
                    d = [differences(quad, k, where, bit) for bit in (1, 2)]
                    if scale is not None:
                        d = [v * scale for v in d]
                records[k] = (dim, args[0], args[1], args[3], tuple(where(q)), tuple(d[0]), tuple(d[1]))
            for k, rec in records.items():
                quad[k].trace.append(rec)
                h = sum(rec[4]) * 0.37 + sum(rec[5]) * 0.11 - sum(rec[6]) * 0.05
                for c in m.group(2):
                    quad[k].r[int(m.group(1))]['xyzw'.index(c)] = h * 0.5 + 0.1 * 'xyzw'.index(c)
            return
        m = re.match(r'r(\d)\.xyzw = cube\((r\d\.xyz), cubeMapData\);$', t)
        if m:
            for k in active:
                v = ev(quad[k], m.group(2))
                quad[k].cube.append(tuple(v))
                quad[k].r[int(m.group(1))] = [v[0], v[1], float(len(quad[k].cube)), v[2]]
            return
        m = re.match(r'if \((!?p0)\) lod = (.*);$', t)
        if m:
            for k in active:
                if ev(quad[k], m.group(1)):
                    quad[k].lod = ev(quad[k], m.group(2)) % 3.0
            return
        m = re.match(r'p0 = (.*);$', t)
        if m:
            for k in active:
                quad[k].p0 = ev(quad[k], m.group(1))
            return
        m = re.match(r'r(\d)\.(\w+) = (.*);$', t)
        assert m, t
        for k in active:
            v = ev(quad[k], m.group(3))
            v = v if isinstance(v, tuple) else (v,)
            for c, x in zip(m.group(2), v):
                quad[k].r[int(m.group(1))]['xyzw'.index(c)] = max(-1e3, min(1e3, x))

    def block(a, b, active):
        i = a
        while i < b:
            t = lines[i].strip()
            following = lines[i + 1].strip() if i + 1 < b else ''
            if t == '{':
                block(i + 1, end[i], active)
                i = end[i] + 1
            elif t.startswith('if (') and t.endswith(')') and following == '{':
                yes = [k for k in active if ev(quad[k], t[4:-1])]
                no = [k for k in active if k not in yes]
                i += 1
                if yes:
                    block(i + 1, end[i], yes)
                i = end[i] + 1
                if i < b and lines[i].strip() == 'else':
                    if no:
                        block(i + 2, end[i + 1], no)
                    i = end[i + 1] + 1
            elif t.startswith('for ('):
                for _ in range(2):
                    block(i + 2, end[i + 1], active)
                i = end[i + 1] + 1
            else:
                statement(t, active)
                i += 1

    block(0, len(lines), [0, 1, 2, 3])


def body(text):
    return text.split('\n{\n', 1)[1].split('\n')


def main():
    if not xr.available():
        print('quad_gradients_test: skipped (no host compiler)')
        return 0
    programs = [Program(s).text() for s in range(PROGRAMS)]
    with tempfile.TemporaryDirectory() as tmp:
        source, exe = os.path.join(tmp, 'q.cpp'), os.path.join(tmp, 'q.exe')
        open(source, 'w').write(MAIN)
        env = dict(os.environ)
        if xr.CLANG:
            env['PATH'] = xr.CLANG + os.pathsep + env.get('PATH', '')
        subprocess.run([xr.CXX, '-std=c++20', '-O1', '-Wall', '-static', '-I', os.path.join(xr.RECOMP, 'XenosRecomp'), source, '-o', exe],
                       check=True, env=env)
        done = {}
        for mode in '012':
            r = subprocess.run([exe, mode], input=('\x01'.join(programs) + '\x01').encode(), capture_output=True, check=True)
            done[mode] = r.stdout.decode().replace('\r\n', '\n').split('\x01')[:-1], int(r.stderr)
    bad = []
    if done['0'] != (programs, 0):
        bad.append('off: not the same text')
    left = 0
    for mode in '12':
        texts, count = done[mode]
        if count < 200:
            bad.append(f'mode {mode}: only {count} fetches rewritten')
        for i, (a, b) in enumerate(zip(programs, texts)):
            if mode == '1' and len(re.findall(r'tfetch(?:2D|3D|Cube)\(', a)) != len(re.findall(r'tfetch(?:2D|3D|Cube)\(', b)):
                bad.append(f'program {i}: mode 1 took a fetch without a bias')
            left += len(re.findall(r'tfetch\w+Bias\(', b))
            for n in range(INPUTS):
                rng = random.Random(i * 1000 + n)
                FLAGS.update(g=rng.random() < 0.5, b=rng.random() < 0.5)
                state = rng.getstate()
                results = []
                for text in (a, b):
                    rng.setstate(state)
                    quad = [Lane(rng) for _ in range(4)]
                    run(body(text), quad)
                    results.append([(q.r, q.p0, q.lod, q.cube, q.trace) for q in quad])
                if results[0] != results[1]:
                    bad.append(f'program {i}, input {n}, mode {mode}: another result')
                    break
    for b in bad[:8]:
        print('FAILED:', b)
    print(f'quad_gradients_test: {"FAILED" if bad else "ok"} ({done["1"][1]} and {done["2"][1]} fetches rewritten in {PROGRAMS} '
          f'programs, {left} with a bias left)')
    return bool(bad)


if __name__ == '__main__':
    sys.exit(main())
