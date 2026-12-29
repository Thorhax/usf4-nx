#!/usr/bin/env python3
"""Port 1228: tools/deko3d_glsl_opt.py's pass logclamp takes the upper bound off the logarithm of a value in 0..1, only there, and uam's
code of both texts gives the same bits (tools/nvir_equiv.py: NaN, infinities, -0 and denormals among the inputs).
  python tools/tests/glsl_logclamp_test.py [a folder of ps_*.glsl / vs_*.glsl (the translator's or the passes'), at most N of them]"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import deko3d_glsl_opt as opt  # noqa: E402

FLT_MAX = 'uintBitsToFloat(g_UboShared.v[83u].w)'
HEAD = '''#version 460
layout(std140, binding = 1) uniform type_g_UboPixel { vec4 v[256]; } g_UboPixel;
layout(std140, binding = 2) uniform type_g_UboShared { uvec4 v[97]; } g_UboShared;
layout(location = 0) in vec4 in_0;
layout(location = 1) in vec4 in_1;
layout(location = 0) out vec4 out_0;

void main()
{
    float _10 = uintBitsToFloat(g_UboShared.v[83u].w);
    float _11 = -_10;
'''
bad = []


def check(name, ok, seen=''):
    print('%-86s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


def shader(body):
    return HEAD + body + '}\n'


dot = 'clamp(dot(in_0.xyz, g_UboPixel.v[3u].xyz), 0.0, 1.0)'
CHANGED = {
    'the clamped value in the logarithm': '    out_0 = vec4(exp2(clamp(log2(%s), _11, _10) * g_UboPixel.v[4u].x));\n' % dot,
    'in a variable of its own': '    float _20 = %s;\n    out_0 = vec4(clamp(log2(_20), _11, _10), _20, in_1.xy);\n' % dot,
    'the bound negated in place': '    out_0 = vec4(clamp(log2(clamp(in_0.w, 0.0, 1.0)), -_10, _10));\n',
    'two of them, one inside the other': '    out_0 = vec4(clamp(log2(clamp(clamp(log2(%s), _11, _10) + 2.0, 0.0, 1.0)), _11, _10));\n' % dot,
}
KEPT = {
    'any value': '    out_0 = vec4(clamp(log2(in_0.x), _11, _10));\n',
    'its size alone': '    out_0 = vec4(clamp(log2(abs(in_0.x)), _11, _10));\n',
    'clamped to 0..2': '    out_0 = vec4(clamp(log2(clamp(in_0.x, 0.0, 2.0)), _11, _10));\n',
    'something added to it': '    out_0 = vec4(clamp(log2(clamp(in_0.x, 0.0, 1.0) + in_0.y), _11, _10));\n',
    'a product outside the logarithm': '    out_0 = vec4(clamp(log2(clamp(in_0.x, 0.0, 1.0)) * in_0.y, _11, _10));\n',
    'a variable written again': '    float _20 = clamp(in_0.x, 0.0, 1.0);\n    _20 += in_0.y;\n    out_0 = vec4(clamp(log2(_20), _11, _10));\n',
    'other bounds': '    out_0 = vec4(clamp(log2(clamp(in_0.x, 0.0, 1.0)), _11, 4.0));\n',
    'the reciprocal root (its NaN)': '    out_0 = vec4(clamp(inversesqrt(abs(in_0.x)), _11, _10));\n',
}
for name, body in CHANGED.items():
    t = shader(body)
    n = opt.pass_logclamp(t)
    check('taken: ' + name, n != t and re.search(r'max\(log2\(', n) and opt.pass_logclamp(n).count('max(') >= n.count('max('), n[len(HEAD):])
for name, body in KEPT.items():
    t = shader(body)
    check('kept: ' + name, opt.pass_logclamp(t) == t)
order = [n for n, _ in opt.PASSES]
check('before the passes that take these clamps', order.index('logclamp') < min(order.index(n) for n in ('preshader', 'clampcensus', 'fltneg')))

try:
    import nvir_equiv as ne
    ready = os.path.isfile(ne.UAM)
except ImportError:
    ready = False
if not ready:
    print('left out: uam (out/deko3d_tools/uam-build) or numpy is not here')
else:
    def same(a, b, stage):
        # the shared block's word is FLT_MAX in every draw; the runner would fill it with any word
        a, b = (x.replace(FLT_MAX, '3.4028234663852886e+38') for x in (a, b))
        return ne.compare_texts(a, b, stage, 2048)[0]

    for name, body in CHANGED.items():
        t = shader(body)
        check('the same bits: ' + name, same(t, opt.pass_logclamp(t), 'frag'))
    t = shader(KEPT['the reciprocal root (its NaN)'])
    check('and the runner sees the half left out', not same(t, t.replace('clamp(inversesqrt(abs(in_0.x)), _11, _10)', 'min(inversesqrt(abs(in_0.x)), _10)'), 'frag'))
    if len(sys.argv) > 1:
        most, seen, unread, wrong = int(sys.argv[2]) if len(sys.argv) > 2 else 40, 0, 0, []
        for f in sorted(os.listdir(sys.argv[1])):
            if seen >= most or not re.fullmatch(r'[pv]s_[0-9A-F]{16}\.glsl', f):
                continue
            t = open(os.path.join(sys.argv[1], f), encoding='utf-8').read()
            n = opt.pass_logclamp(t)
            if n != t:
                seen += 1
                try:
                    if not same(t, n, 'frag' if f[0] == 'p' else 'vert'):
                        wrong.append(f)
                except RuntimeError as e:  # an instruction the runner does not know
                    unread += 1
                    print('  %s not compared: %s' % (f, str(e)[:80]))
        check('%d of the folder\'s shaders changed, %d compared, the same bits' % (seen, seen - unread), seen > unread and not wrong, wrong[:5])
print('glsl_logclamp_test: %s' % ('WRONG: ' + ', '.join(bad) if bad else 'all ok'))
sys.exit(1 if bad else 0)
