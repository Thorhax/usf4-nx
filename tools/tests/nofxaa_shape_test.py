#!/usr/bin/env python3
"""Port 518 (sasrt-nx's 2026-12-03 hand-off): deko3d_glsl_opt.py's pass_nofxaa finds FXAA's centre sample and result by
their shapes on a made-up shader, whatever their numbers.

With the old numbers (_277 / _1234) and the 12-02 regeneration's (_279 / _1236) alike: the result line becomes the
select under g_sasrtNoFxaa with the centre sample, and the constant's declaration goes before main; a second run changes
nothing; another shader's name, a second mix line of that shape or no centre fetch leave the text as it was.

  python tools/tests/nofxaa_shape_test.py   (exit 0: all pass)
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('opt', os.path.join(HERE, '..', 'deko3d_glsl_opt.py'))
opt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(opt)

NAME = next(iter(opt.NOFXAA_PS))


def shader(centre, fetch, out, a=1230, b=1231, c=509, extra_mix=False):
    lines = [
        '#version 460',
        'layout(binding = 0) uniform sampler2D dk_tex_b0;',
        '',
        'void main()',
        '{',
        f'    vec4 _{centre};',
        '    if (_10)',
        '    {',
        f'        _{centre} = vec4(1.0);',
        '    }',
        '    else',
        '    {',
        f'    vec4 _{fetch} = textureLod(dk_tex_b0, DK_IN_in_var_TEXCOORD0.xy, 0.0);',
        f'        _{centre} = _{fetch};',
        '    }',
        f'    vec4 _{out} = mix(_{a}, _{b}, bvec4(!_{c}));',
    ]
    if extra_mix:
        lines.append('    vec4 _900 = mix(_901, _902, bvec4(!_903));')
    lines += [f'    out_color = _{out};', '}', '']
    return '\n'.join(lines)


failures = 0


def check(ok, what):
    global failures
    if not ok:
        print('FAIL:', what)
        failures += 1


for centre, fetch, out in ((277, 276, 1234), (279, 278, 1236)):
    src = shader(centre, fetch, out)
    got = opt.pass_nofxaa(src, NAME)
    want = f'    vec4 _{out} = (g_sasrtNoFxaa != 0u) ? _{centre} : mix(_1230, _1231, bvec4(!_509));'
    check(want in got, f'numbers {centre}/{out}: the select with the centre sample')
    check(got.count('const uint g_sasrtNoFxaa') == 1, f'numbers {centre}/{out}: the constant declared once')
    check(got.index('const uint g_sasrtNoFxaa') < got.index('\nvoid main()'), f'numbers {centre}/{out}: before main')
    check(opt.pass_nofxaa(got, NAME) == got, f'numbers {centre}/{out}: a second run changes nothing')
    check(opt.pass_nofxaa(src, '0123456789ABCDEF') == src, f'numbers {centre}/{out}: another shader left alone')
    check(opt.pass_nofxaa(src, NAME.lower()) == got, f'numbers {centre}/{out}: the name in lower case too')

src = shader(279, 278, 1236, extra_mix=True)
check(opt.pass_nofxaa(src, NAME) == src, 'two mix lines of the shape: left alone')
src = shader(279, 278, 1236).replace('textureLod(dk_tex_b0', 'textureLod(dk_tex_b1')
check(opt.pass_nofxaa(src, NAME) == src, 'no centre fetch from b0: left alone')
check(opt.pass_nofxaa(shader(279, 278, 1236), None) == shader(279, 278, 1236), 'no name: left alone')

if failures:
    sys.exit(1)
print('nofxaa_shape: all pass')
