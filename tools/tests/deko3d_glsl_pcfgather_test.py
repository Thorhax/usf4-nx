#!/usr/bin/env python3
"""Port 1173 (mf2_nx, MasaGratoR): tools/deko3d_glsl_opt.py pass pcfgather.

1. The model. A tap (point filter) at C + O / S takes the texel floor of the float32 position times the size; a gather takes the
   footprint of its position less half a texel, that number rounded to 1/256 (Maxwell's sub-texel precision; the well-known seam of
   gathers whose weights the shader makes itself). Over many sizes, positions near the texels' edges and all over, and the
   wrap, mirror and clamp modes:
   - the pass's position (the footprint's centre) always gives the footprint its own floor names, with more than a quarter
     texel to spare on each side;
   - that footprint is the four taps', except within 2^-12 of a texel's edge (relative to the coordinate's own precision);
     and there the pixel's weights, fract(C * S - 0.5), belong to the gather's footprint;
   - the plain position C (mf2_nx's form) takes the next footprint for the last 1/512 of each texel: about 1 position in
     256 with two axes.
2. The text. The four taps become one gather behind the draw's bit, in the footprint's order; not when more than .x is read,
   an offset is missing, the coordinates are written in between, the taps lie in different blocks, the size is another texture's,
   or the shader names a linear filter.
3. Port 2056 (brazuca-nx, xsaja): sixteen taps of a 4x4 square are four gathers. The written text is run by the model: for each tap the
   gather and the component it takes are the texel the tap itself takes, but for the rounding at an edge that 1. allows.

Run: python tools/tests/deko3d_glsl_pcfgather_test.py
"""
import math
import os
import random
import re
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import deko3d_glsl_opt as opt  # noqa: E402

failures = 0


def check(ok, what):
    global failures
    if not ok:
        failures += 1
        print('FAIL:', what)


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def address(mode, i, n):
    if mode == 'wrap':
        return i % n
    if mode == 'mirror':
        i %= 2 * n
        return i if i < n else 2 * n - 1 - i
    return min(max(i, 0), n - 1)


def tap(c, o, s):
    """The texel a point fetch at C + O / S takes (one axis, before the address mode)."""
    return math.floor(f32(c + f32(o / s)) * s)  # the product is exact in double


def gather(p, s):
    """The first texel of the footprint a gather at p takes: p * s - 0.5 rounded to 1/256."""
    return math.floor(math.floor((p * s - 0.5) * 256.0 + 0.5) / 256.0)


def model():
    rng = random.Random(1173)
    seam = differ = near = total = 0
    for s in (1, 2, 3, 7, 64, 100, 511, 512, 640, 720, 1023, 1024, 2048, 4096, 8192):
        for k in range(6000):
            if k % 3 == 0:
                c = f32(rng.uniform(-0.5, 1.5))
            else:  # near a tap's edge: C * S - 0.5 about a whole number
                c = f32((rng.randrange(-2, s + 2) + 0.5 + rng.uniform(-1, 1) * 10.0 ** -rng.randrange(1, 6)) / s)
            x = f32(f32(c * s) - 0.5)
            base = math.floor(x)
            p = f32(f32(base + 1.0) / s)
            at = p * s - 0.5
            check(abs(at - (base + 0.5)) < 0.25, f'the footprint centre, size {s}, position {c}')
            check(gather(p, s) == base, f'the gather takes the footprint named, size {s}, position {c}')
            taps = (tap(c, -0.5, s), tap(c, 0.5, s))
            total += 1
            edge = abs(c * s - 0.5 - round(c * s - 0.5))
            if taps != (base, base + 1):
                differ += 1
                check(edge <= 2.0 ** -12 * max(1.0, s / 1024.0 * max(1.0, abs(c)) * 2), f'taps {taps} against {base}, size {s}, position {c!r}, edge {edge}')
                w = x - math.floor(x)
                check(min(w, 1.0 - w) <= 2.0 ** -10, 'and the weight is at its end there')
            if edge < 2.0 ** -9 and c * s - 0.5 < round(c * s - 0.5):
                near += 1
                seam += gather(c, s) != taps[0]
            for mode in ('wrap', 'mirror', 'clamp'):
                if taps == (base, base + 1):
                    check([address(mode, t, s) for t in taps] == [address(mode, base + i, s) for i in (0, 1)], mode)
    check(near > 1000 and seam > near * 0.95, f'the plain gather takes the next footprint in the last 1/512: {seam} of {near}')
    check(differ < total * 0.2, 'the taps differ from the footprint at edges only')
    print(f'model: {total} positions, {differ} at an edge where the taps\' own rounding differs; the plain gather is wrong at '
          f'{seam} of the {near} positions in the last 1/512 of a texel')


HEAD = ('#version 460\n// banjo-dk ubo=0x6 ssbo=0x0 tex=0 texb=0:4:388{variant},1:4:65535,2:8:65535\n'
        'layout(binding = 0) uniform sampler2D dk_tex_b0;\nlayout(binding = 1) uniform sampler2D dk_tex_b1;\n'
        'layout(binding = 2) uniform sampler2D dk_tex_b2;\nlayout(location = 0) in vec4 in_var_TEXCOORD0;\n'
        'layout(location = 0) out vec4 out_var_SV_Target0;\n\nvoid main()\n{{\n'
        '    vec2 _20 = vec2(uvec2(textureSize(dk_tex_b{size}, 0)));\n    vec2 _21 = in_var_TEXCOORD0.xy * vec2(2.0);\n')
OFFS = ['vec2(-0.5, 0.5)', 'vec2(0.5)', 'vec2(0.5, -0.5)', 'vec2(-0.5)']


def shader(order=(0, 1, 2, 3), between='', read='.x', coord='_21.xy', variant='', size=1, block=False, copy=False, fetch='texture'):
    t = HEAD.format(variant=variant, size=size)
    names = []
    for n, k in enumerate(order):
        lod = ', 0.0' if fetch == 'textureLod' else ''
        line = f'    vec4 _{30 + n} = {fetch}(dk_tex_b0, {coord} + ({OFFS[k]} / _20){lod});\n'
        if block and n == 3:
            line = '    vec4 _50;\n    if (_21.x > 0.0)\n    {\n    ' + line + '        _50 = _33;\n    }\n'
        t += line + (between if n == 1 else '')
        if copy:
            t += (f'    vec4 _{60 + n};\n    if (_21.y > 0.5)\n    {{\n        float _{80 + n} = _{30 + n}.x;\n'
                  f'        _{60 + n} = vec4(_{80 + n} * 2.0);\n    }}\n    else\n    {{\n        _{60 + n} = _{30 + n};\n    }}\n')
        names.append((f'_{60 + n}' if copy else '_50' if block and n == 3 else f'_{30 + n}') + read)
    return t + f'    out_var_SV_Target0 = vec4({" + ".join(names)});\n}}\n'


def text():
    want = {0: 'x', 1: 'y', 2: 'z', 3: 'w'}
    for order in ((0, 1, 2, 3), (3, 2, 1, 0), (1, 2, 3, 0)):
        for fetch in ('texture', 'textureLod'):
            for copy in (False, True):
                src = shader(order=order, fetch=fetch, copy=copy)
                out = opt.pass_pcfgather(src)
                check(out.count('textureGather(dk_tex_b0, (floor(((_21.xy) * ') == 1, 'one gather')
                g = [l.split(' = ')[0].strip() for l in out.split('\n') if ' = textureGather(' in l][0]
                for n, k in enumerate(order):
                    check(f'        _{30 + n} = vec4({g}.{want[k]}, 0.0, 0.0, 0.0);' in out, 'the footprint\'s order')
                check('#ifndef SPIRV_CROSS_CONSTANT_ID_951\n' in out and '(SPIRV_CROSS_CONSTANT_ID_951 & 49152u) == 49152u' in out,
                      'the word of fetch constant 1')
                check(out.count(f'{fetch}(dk_tex_b0, ') == 4, 'the taps stay for the draws without the bit')
                check(out.index(' = textureGather(') < out.index('vec4 _30;'), 'the gather is made first')
                check(opt.pass_pcfgather(out) == out, 'once only')
    same = [('more than .x', dict(read='.xy')), ('an offset twice', dict(order=(0, 1, 2, 2))),
            ('coordinates written in between', dict(between='    _21.x += 1.0;\n')), ('a tap in a branch', dict(block=True)),
            ('another texture\'s size', dict(size=2)), ('a linear filter named', dict(variant=':1')),
            ('a linear filter with point mips named', dict(variant=':4'))]
    for what, kw in same:
        src = shader(**kw)
        check(opt.pass_pcfgather(src) == src, what)
    for v in (':2', ':3'):
        check('textureGather' in opt.pass_pcfgather(shader(variant=v)), 'point filters the shader names')
    a = opt.optimise(shader(), 'pcfgather', 'vert')
    check('textureGather' not in a, 'pixel shaders only')


WIDE = [(x, y) for y in (-1.5, -0.5, 0.5, 1.5) for x in (-1.5, -0.5, 0.5, 1.5)]


def wide_shader(taps):
    t = HEAD.format(variant=':2', size=1)
    for n, (x, y) in enumerate(taps):
        t += f'    vec4 _{100 + n} = textureLod(dk_tex_b0, _21.xy + ({f"vec2({x})" if x == y else f"vec2({x}, {y})"} / _20), 0.0);\n'
    return t + f'    out_var_SV_Target0 = vec4({" + ".join(f"_{100 + n}.x" for n in range(len(taps)))});\n}}\n'


def wide():
    order = WIDE[:]
    random.Random(2056).shuffle(order)
    for taps in (WIDE, order):
        out = opt.pass_pcfgather(wide_shader(taps))
        check(out.count(' = textureGather(') == 4 and out.count('textureLod(') == 16, 'four gathers, and the taps for the draws without the bit')
        check(opt.pass_pcfgather(out) == out, 'once only (4x4)')
        corner = re.search(r'vec2 (_\d+) = floor\(\(\(_21\.xy\) \* (_\d+)\) - vec2\(0\.5\)\);', out)
        check(corner and f'vec2 {corner.group(2)} = _20;' in out, 'the footprint by the shader\'s own floor')
        at = {m[0]: (int(m[1]), int(m[2])) for m in re.findall(r'(_\d+) = textureGather\(dk_tex_b0, \(' + corner.group(1) + r' \+ vec2\((\d)\.0, (\d)\.0\)\) / ' + corner.group(2) + r'\);', out)}
        took = {}
        for n, xy in enumerate(taps):
            m = re.search(r'\n        _%d = vec4\((_\d+)\.([xyzw]), 0\.0, 0\.0, 0\.0\);' % (100 + n), out)
            took[xy] = (at[m.group(1)], {'x': (0, 1), 'y': (1, 1), 'z': (1, 0), 'w': (0, 0)}[m.group(2)])
        check(len(set(took.values())) == 16, 'sixteen different texels')
        rng = random.Random(2057)
        bad = total = 0
        for s in (3, 64, 511, 1024, 2048):
            for _ in range(2000):
                c = f32(rng.uniform(-0.2, 1.2) if rng.random() < 0.5 else (rng.randrange(0, s) + 0.5 + rng.uniform(-1, 1) * 10.0 ** -rng.randrange(1, 6)) / s)
                edge = abs(c * s - 0.5 - round(c * s - 0.5))
                base = math.floor(f32(f32(c * s) - 0.5))
                for (x, y), (quad, part) in took.items():
                    for axis, o in ((0, x), (1, y)):
                        p = f32(f32(base + float(quad[axis])) / s)
                        total += 1
                        if gather(p, s) + part[axis] != tap(c, o, s):
                            bad += 1
                            check(edge <= 2.0 ** -11 * max(1.0, s / 1024.0 * max(1.0, abs(c)) * 2), f'4x4: offset {o}, size {s}, position {c!r}, edge {edge}')
        check(bad < total * 0.2, 'the taps differ at edges only (4x4)')
    for what, taps in (('a tap twice', WIDE[:15] + WIDE[:1]), ('a tap missing', WIDE[:15]), ('the outer four alone', [t for t in WIDE if abs(t[0]) == abs(t[1]) == 1.5])):
        src = wide_shader(taps)
        check(opt.pass_pcfgather(src) == src, '4x4: ' + what)
    src = wide_shader(WIDE).replace('_107.x', '_107.w')
    check(opt.pass_pcfgather(src) == src, '4x4: more than .x')


model()
text()
wide()
print('all passed' if not failures else f'{failures} FAILED')
sys.exit(1 if failures else 0)
