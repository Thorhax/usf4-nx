#!/usr/bin/env python3
"""Port 1182 (mf2_nx, MasaGratoR): tools/deko3d_glsl_opt.py pass maskgate.

Random pixel shaders in spirv-cross's text (fetches with their conversion blocks, variables written twice, products with a mask,
sums of them, discards, two outputs) are run by a small interpreter before and after the pass, with the pass's constant 0 and 1:
the same outputs and discards, whatever the mask. And the pass must do its work: where the mask is 0 fewer fetches are made.
Then an edge AA of Mafia II's shape, and shaders the pass must leave alone. With uam built (out/deko3d_tools), the edge AA is
compiled too, before and after.

Run: python tools/tests/deko3d_glsl_maskgate_test.py
"""
import math
import os
import random
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import deko3d_glsl_opt as opt  # noqa: E402

failures = 0


def check(ok, what):
    global failures
    if not ok:
        failures += 1
        print('FAIL:', what)
    return ok


# ---------------------------------------------------------------------------------------------------------------------
# the interpreter

class V:
    def __init__(self, *c):
        self.c = list(c)

    def __getattr__(self, name):
        if not re.fullmatch('[xyzw]+', name):
            raise AttributeError(name)
        got = [self.c['xyzw'.index(k)] for k in name]
        return got[0] if len(got) == 1 else V(*got)

    def op(self, other, f, swap=False):
        o = other.c if isinstance(other, V) else [other] * len(self.c)
        assert len(o) == len(self.c), 'widths'
        return V(*[f(b, a) if swap else f(a, b) for a, b in zip(self.c, o)])

    def __add__(self, o): return self.op(o, lambda a, b: a + b)
    def __radd__(self, o): return self.op(o, lambda a, b: a + b, True)
    def __sub__(self, o): return self.op(o, lambda a, b: a - b)
    def __rsub__(self, o): return self.op(o, lambda a, b: a - b, True)
    def __mul__(self, o): return self.op(o, lambda a, b: a * b)
    def __rmul__(self, o): return self.op(o, lambda a, b: a * b, True)
    def __neg__(self): return V(*[-a for a in self.c])
    def __repr__(self): return repr(self.c)


def lanes(f):
    def g(*args):
        n = max([len(a.c) for a in args if isinstance(a, V)], default=0)
        if not n:
            return f(*args)
        return V(*[f(*[(a.c[i] if isinstance(a, V) else a) for a in args]) for i in range(n)])
    return g


def vec(n):
    def g(*args):
        flat = [x for a in args for x in (a.c if isinstance(a, V) else [a])]
        return V(*(flat * n if len(flat) == 1 else flat[:n]))
    return g


class Discard(Exception):
    pass


class Machine:
    def __init__(self, seed, constant):
        self.fetches = 0
        r = random.Random(seed)
        look = [r.uniform(-1, 1) for _ in range(8)]

        def texture(slot, uv, *_):
            self.fetches += 1
            return V(*[math.sin(look[slot] * 9 + uv.x * (3 + k) + uv.y * (5 - k)) for k in range(4)])
        self.env = {
            'texture': texture, 'textureLod': texture, 'vec2': vec(2), 'vec3': vec(3), 'vec4': vec(4), 'float': lanes(float),
            'clamp': lanes(lambda x, a, b: min(max(x, a), b)), 'min': lanes(min), 'max': lanes(max), 'abs': lanes(abs),
            'dot': lambda a, b: sum(x * y for x, y in zip(a.c, b.c)), 'mix': lanes(lambda a, b, t: a + (b - a) * t),
            'exp2': lanes(lambda x: 2.0 ** min(max(x, -60), 60)), 'inversesqrt': lanes(lambda x: 1.0 / math.sqrt(x) if x > 0 else 1e30),
            'dk_sel': lambda c, a, b: a if c else b, 'g_banjoLightBranch': constant, 'g_conv': r.randrange(2)}
        for k in range(8):
            self.env[f'dk_tex_b{k}'] = k
        for k in range(4):
            self.env[f'IN{k}'] = V(*[r.uniform(-1, 1) for _ in range(4)])
            self.env[f'UBO{k}'] = V(*[r.choice([0.0, r.uniform(-1, 1)]) for _ in range(4)])

    code = {}

    def expr(self, text):
        code = Machine.code.get(text)
        if code is None:
            t = re.sub(r'!(?!=)', ' not ', text.replace('&&', ' and ').replace('||', ' or '))
            code = Machine.code[text] = compile(re.sub(r'\b(\d+)u\b', r'\1', t).strip(), '<glsl>', 'eval')
        return eval(code, {'__builtins__': {}}, self.env)

    def block(self, lines, i, run):
        """Runs the lines from i up to the closing brace of this block; the next line's index."""
        while i < len(lines):
            s = lines[i].strip()
            if s == '}':
                return i + 1
            if s.startswith('if ('):
                yes = run and bool(self.expr(s[4:-1]))
                assert lines[i + 1].strip() == '{'
                i = self.block(lines, i + 2, run and yes)
                if i < len(lines) and lines[i].strip() == 'else':
                    i = self.block(lines, i + 2, run and not yes)
                continue
            i += 1
            if not run or not s or s == 'SPIRV_CROSS_BRANCH':
                continue
            if s == 'discard;':
                raise Discard()
            m = re.match(r'^(?:(float|int|uint|bool|vec[234]) )?(\w+)(?:\.([xyzw]+))?(?: = (.*))?;$', s)
            assert m, s
            if m.group(4) is None:
                self.env.pop(m.group(2), None)  # not written yet: a read of it is an error
                continue
            value = self.expr(m.group(4))
            if m.group(3):
                old = self.env.setdefault(m.group(2), V(0.0, 0.0, 0.0, 0.0))
                new = list(old.c)
                for k, c in enumerate(m.group(3)):
                    new['xyzw'.index(c)] = value.c[k] if isinstance(value, V) else value
                value = V(*new)
            self.env[m.group(2)] = value
        return i

    def run(self, text):
        a, b = opt.main_span(text)
        try:
            self.block(text[a:b].split('\n'), 0, True)
        except Discard:
            return 'discard'
        return [self.env[k].c for k in sorted(self.env) if k.startswith('out_var')]


def same(x, y):
    if isinstance(x, str) or isinstance(y, str):
        return x == y
    return all(p == q for a, b in zip(x, y) for p, q in zip(a, b))


# ---------------------------------------------------------------------------------------------------------------------
# random shaders

def shader(body):
    return ('#version 460\n\nlayout(location = 0) out vec4 out_var_SV_Target0;\nlayout(location = 1) out vec4 out_var_SV_Target1;\n\n'
            'void main()\n{\n' + '\n'.join('    ' + ln for ln in body) + '\n}\n')


class Maker:
    def __init__(self, seed):
        self.r, self.n, self.body = random.Random(seed), 100, []
        self.vars = {'float': [], 'vec3': [], 'vec4': []}

    def new(self, t):
        self.n += self.r.randrange(1, 4)
        self.vars[t].append(f'_{self.n}')
        return f'_{self.n}'

    def value(self, t, depth=0):
        r = self.r
        n = {'float': 1, 'vec3': 3, 'vec4': 4}[t]

        def leaf():
            kind = r.randrange(5)
            sw = ''.join(r.choice('xyzw') for _ in range(n))
            if kind == 0 and self.vars['vec4']:
                return f'{r.choice(self.vars["vec4"][-4:])}.{sw}'
            if kind == 1:
                return f'IN{r.randrange(4)}.{sw}'
            if kind == 2:
                return f'UBO{r.randrange(4)}.{sw}'
            return r.choice(self.vars[t][-5:]) if self.vars[t] else f'UBO{r.randrange(4)}.{sw}'
        if depth > 2:
            return leaf()
        k = r.randrange(12)
        a = self.value(t, depth + 1)
        if k < 3:
            return leaf()
        b = self.value(t, depth + 1)
        if k < 6:
            return f'({a} * {b})'
        if k < 8:
            return f'({a} {r.choice("+-")} {b})'
        if k == 8:
            return f'clamp({a}, {"0.0" if n == 1 else t + "(0.0)"}, {"1.0" if n == 1 else t + "(1.0)"})'
        if k == 9:
            return f'max({a}, {b})' if r.random() < 0.5 else f'abs({a})'
        if k == 10:
            return f'({a} * {self.value("float", depth + 1)})' if n > 1 else f'dot({self.value("vec3", depth + 1)}, {self.value("vec3", depth + 1)})'
        return f'inversesqrt({a})' if r.random() < 0.4 else f'dk_sel({self.value("float", depth + 1)} > 0.25, {a}, {b})'

    def fetch(self):
        uv = f'(IN{self.r.randrange(4)}.xy + {self.value("vec4", 2)}.xy)' if self.r.random() < 0.5 else f'IN{self.r.randrange(4)}.xy'
        v = self.new('vec4')
        text = f'vec4 {v} = textureLod(dk_tex_b{self.r.randrange(8)}, {uv}, 0.0);'
        if self.r.random() < 0.5:
            self.body.append(text)
            return
        c = self.new('vec4')
        self.body += [text, f'vec4 {c};', 'SPIRV_CROSS_BRANCH', 'if (g_conv != 0u)', '{', f'    {c} = ({v} * 2.0) - vec4(1.0);', '}', 'else',
                      '{', f'    {c} = {v};', '}']
        if self.r.random() < 0.3:
            self.body.append(f'{c} = {c} * {self.value("float", 2)};')

    def make(self):
        r = self.r
        for _ in range(r.randrange(2)):
            self.fetch()
        if r.random() < 0.3:
            self.body += [f'if ({self.value("float")} > 1.5)', '{', '    discard;', '}']
        early = r.random() < 0.6
        mask = None

        def make_mask():
            a, b = self.value('float', 1), self.value('float', 2)
            m = self.new('float')
            self.vars['float'].remove(m)
            self.body.append(f'float {m} = float({a} > {b});')
            return m
        if early:
            mask = make_mask()
        terms = []
        for _ in range(r.randrange(2, 6)):
            for _ in range(r.randrange(1, 4)):
                self.fetch()
            for _ in range(r.randrange(4)):
                t = r.choice(['float', 'vec3', 'vec4'])
                e = self.value(t)
                self.body.append(f'{t} {self.new(t)} = {e};')
            if r.random() < 0.8:
                terms.append(self.value('vec3', 1))
                e = terms.pop()
                v = self.new('vec3')
                self.vars['vec3'].remove(v)
                terms.append(v)
                self.body.append(f'vec3 {v} = {e};')
        if not early:
            mask = make_mask()
        total = None
        for e in terms:
            v = self.new('vec3')
            self.vars['vec3'].remove(v)
            m = r.random()
            product = f'({e} * {mask})' if m < 0.8 else f'({e} * ({mask} * {self.value("float", 2)}))' if m < 0.95 else e
            plus = f' + {total}' if total else '' if r.random() < 0.6 else f' + {self.value("vec3", 2)}'
            self.body.append(f'vec3 {v} = {product}{plus};')
            total = v
        alpha = self.value('float')
        self.body.append(f'out_var_SV_Target0 = vec4({total or self.value("vec3")}, {alpha});')
        self.body.append(f'out_var_SV_Target1 = vec4({self.value("vec3", 2)}, 1.0);' if r.random() < 0.3 else 'out_var_SV_Target1 = vec4(0.0);')
        return shader(self.body), mask


SHADERS = 600


def random_shaders():
    taken = less = runs = zero_runs = 0
    for seed in range(SHADERS):
        text, mask = Maker(seed).make()
        got = opt.pass_maskgate(text, 'X', ('', False))
        if got == text:
            continue
        taken += 1
        Machine.code.clear()
        for k in range(6):
            before = Machine(k * 7919 + seed, 0)
            want = before.run(text)
            for constant in (0, 1):
                after = Machine(k * 7919 + seed, constant)
                try:
                    out = after.run(got)
                except (NameError, KeyError) as e:
                    check(False, f'shader {seed}: {e}\n{text}\n{got}')
                    return
                runs += 1
                if not check(same(out, want), f'shader {seed} run {k} constant {constant}: {out} not {want}\n{text}\n{got}'):
                    return
            if want != 'discard' and before.env.get(mask) == 0.0:
                zero_runs += 1
                less += after.fetches < before.fetches
    check(taken > SHADERS // 2, f'the pass took {taken} of {SHADERS} shaders')
    check(less > zero_runs * 0.5, f'fewer fetches in {less} of {zero_runs} runs whose mask is 0')
    print(f'{taken} of {SHADERS} random shaders gated, {runs} runs the same; mask 0: fewer fetches in {less} of {zero_runs}')


# ---------------------------------------------------------------------------------------------------------------------
# Mafia II's edge AA: the centre's fetch, an edge test, the 3x3 neighbourhood's sum blended in by the test

def edge_aa(fetch='textureLod', masked='(_90 * _70)', test='UBO0.x > _30.w'):
    body = [f'vec4 _30 = {fetch}(dk_tex_b0, IN0.xy, 0.0);']
    for k in range(8):
        body.append(f'vec4 _{40 + k} = {fetch}(dk_tex_b0, (IN0.xy + (UBO1.xy * {float(k)})), 0.0);')
    body.append(f'float _70 = float({test});')
    s = '_40.xyz'
    for k in range(1, 8):
        body.append(f'vec3 _{80 + k} = {s} + _{40 + k}.xyz;')
        s = f'_{80 + k}'
    body += [f'vec3 _90 = ({s} * 0.125) - _30.xyz;', f'vec3 _95 = {masked} + _30.xyz;', 'out_var_SV_Target0 = vec4(_95, _30.w);',
             'out_var_SV_Target1 = vec4(0.0);']
    return shader(body)


def shapes():
    text = edge_aa()
    got = opt.pass_maskgate(text, 'X', ('', False))
    check(got != text and 'if (g_banjoLightBranch == 0u || _70 != 0.0)' in got, 'the edge AA is gated')
    check('SPIRV_CROSS_CONSTANT_ID_911' in got, 'the constant is declared')
    inside = got[got.index('_70 != 0.0)'):got.index('vec3 _95')]
    check(inside.count('textureLod(') == 8, 'its eight neighbours are in the branch')
    for seed in range(50):
        a, b, c = Machine(seed, 0), Machine(seed, 0), Machine(seed, 1)
        want = a.run(text)
        check(same(b.run(got), want) and same(c.run(got), want), 'the edge AA is the same')
        check(b.fetches == 9 and c.fetches == (9 if a.env['_70'] else 1), 'the fetches made')
    alone = lambda t, why, config=('', False): check(opt.pass_maskgate(t, 'X', config) == t, why)  # noqa: E731
    check(opt.pass_maskgate(text, '0' * 16) == text, 'a shader not listed stays')
    alone(edge_aa(masked='_90'), 'nothing masked')
    alone(edge_aa(masked='(inversesqrt(_90) * _70)'), 'a function that is infinite at 0')
    alone(edge_aa(masked='(_90 * (_70 + 0.5))'), 'a factor that is not 0')
    alone(edge_aa('texture'), 'fetches that take their level from the quad')
    check(opt.pass_maskgate(edge_aa('texture'), 'X', ('', True)) != edge_aa('texture'), 'the same with level0')
    alone(edge_aa(test='UBO0.x > _44.w'), 'the mask itself needs a neighbour, the others', ('nothere', False))
    check(opt.pass_maskgate(edge_aa(test='UBO0.x > _44.w'), 'X', ('UBO0.x>_44.w', False)).count('textureLod(') == 9, 'a mask from a neighbour')
    alone(text.replace('    vec3 _90', '    out_var_SV_Target1 = _43;\n    vec3 _90').replace('_40.xyz + _41', '_43.xyz + _43')
          .replace(' + _42.xyz', ' + _43.xyz').replace(' + _44.xyz', ' + _43.xyz').replace(' + _45.xyz', ' + _43.xyz')
          .replace(' + _46.xyz', ' + _43.xyz').replace(' + _47.xyz', ' + _43.xyz').replace('textureLod(dk_tex_b0, (', 'vec4((')
          .replace(')), 0.0);', ')), 0.0, 0.0);'), 'no fetch and few statements')
    # the list file
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'l.txt')
        open(path, 'w', encoding='utf-8').write('# a comment\n0123456789abcdef  # any mask\nFEDCBA9876543210 level0 float(UBO0.x > _30.w)\n')
        got = opt._mg_list(path)
    check(got == {'0123456789ABCDEF': ('', False), 'FEDCBA9876543210': ('float(UBO0.x>_30.w)', True)}, f'the list: {got}')
    check(opt._MASKGATE == {}, "the base's list is empty")
    if not os.path.isfile(opt.UAM):
        print('uam is not built here: the edge AA is not compiled')
        return
    decl = ('layout(location = 0) in vec4 IN0;\nlayout(binding = 0) uniform sampler2D dk_tex_b0;\nlayout(binding = 1, std140) uniform U\n{\n'
            '    vec4 u0;\n    vec4 u1;\n};\n#define UBO0 u0\n#define UBO1 u1\n')
    with tempfile.TemporaryDirectory() as d:
        for k, t in enumerate((text, opt.pass_maskgate(text, 'X', ('', False)))):
            src, dst = os.path.join(d, f'{k}.glsl'), os.path.join(d, f'{k}.dksh')
            t = t.replace('layout(location = 0) out', decl + 'layout(location = 0) out', 1).replace(
                '#version 460\n', '#version 460\n#define SPIRV_CROSS_CONSTANT_ID_911 1u\n')
            open(src, 'w', encoding='utf-8', newline='\n').write(t)
            r = subprocess.run([opt.UAM, '-s', 'frag', '-o', dst, src], capture_output=True, text=True)
            check(r.returncode == 0 and os.path.isfile(dst), 'uam compiles it: ' + (r.stderr or r.stdout)[-300:])


random_shaders()
shapes()
print('deko3d_glsl_maskgate_test: ' + ('ok' if not failures else f'{failures} failures'))
sys.exit(1 if failures else 0)
