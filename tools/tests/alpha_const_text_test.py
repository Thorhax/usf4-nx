#!/usr/bin/env python3
"""Port 1212 (fh1-nx, KazekiKitten): the translator's alpha test keeps the text plume_deko3d_alpha_const.h reads.
SPIRV-Cross's seven-way test of a constant and of a number, through the passes; and the renderer's places of the rule.
Run: python tools/tests/alpha_const_text_test.py   (tools/tests/alpha_const_test.cpp holds the rule itself)
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import deko3d_glsl_opt as opt  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    if not ok:
        print('FAIL:', what)
        fails += 1


def shader(alpha):
    f = 'g_UboShared.v[34u].w'
    t = 'true'
    for k, op in ((6, '>='), (5, '!='), (4, '>'), (3, '<='), (2, '=='), (1, '<')):
        t = f'(({f} == {k}u) ? ({alpha} {op} _99) : {t})'
    return ('#version 460\nlayout(std140, binding = 2) uniform type_g_UboPixel\n{\n    vec4 v[265];\n} g_UboPixel;\n'
            'layout(std140, binding = 3) uniform type_g_UboShared\n{\n    uvec4 v[97];\n} g_UboShared;\n'
            'layout(location = 0) in vec4 in_var_TEXCOORD0;\nlayout(location = 0) out vec4 out_var_SV_Target0;\n'
            'void main()\n{\n    vec4 _91 = in_var_TEXCOORD0;\n    float _99 = uintBitsToFloat(g_UboShared.v[34u].z);\n'
            f'    if (!(({f} == 0u) ? false : {t}))\n    {{\n        discard;\n    }}\n'
            '    out_var_SV_Target0 = _91;\n}\n')


for alpha in ('g_UboPixel.v[57u].x', 'g_UboPixel.v[57].x', '1.0', '_91.w'):
    text = shader(alpha)
    for name in ('alpha', 'sel', 'alphamask'):
        text = dict(opt.PASSES)[name](text) if not isinstance(opt.PASSES, dict) else opt.PASSES[name](text)
    calls = re.findall(r'dk_alpha_pass\(g_UboShared\.v\[34u\]\.w, ([^,]+), _99\)', text)
    check(calls == [alpha], f'{alpha}: the call names the operand itself ({calls})')

draw = open(os.path.join(ROOT, 'app/src/renut_engine/gpu/render/draw.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
check(draw.count('sc.alpha_test_func, fetch_spec)') == 0, 'every key is made from the pipeline\'s function')
# (port 1422: the fast path's two, its cache's miss and its verify, make their key in one function, FastKeyMake)
check(draw.count('key_alpha_func, fetch_spec)') == 2 and draw.count('a.key_alpha_func, a.fetch_spec)') == 1, 'three key makers')
asks = re.findall(r'FastKeyAsk\{device, [^}]*\}', draw)
check(len(asks) == 2 and all(re.search(r'\bkey_alpha_func\b', a) and re.search(r'\bfetch_spec\b', a) for a in asks),
      'the fast path names the function in both its asks')
check('key_alpha_func << 9' in draw and 'reuse.alpha_test_func == key_alpha_func' in draw,
      'the two places that keep a key compare the function it was made for')
check('(key.alpha_func ? key.alpha_func - 1u : alpha_test_func) << 9' in draw, 'the state a full draw leaves names it too')
print('alpha_const_text_test: OK' if not fails else f'alpha_const_text_test: {fails} failed')
sys.exit(1 if fails else 0)
