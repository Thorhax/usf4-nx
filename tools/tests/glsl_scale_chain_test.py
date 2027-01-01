#!/usr/bin/env python3
"""Port 2007 (scconv-nx, by way of splatterhouse-nx, 2026-12-28): the shader forms of several taps of one texture. tools/deko3d_glsl_opt.py
  1. chaininline: a scale chain that SPIRV-Cross put into a variable gives the very text the shader has without the variable, after every pass;
  2. fetchconv: `_a = WORD >> 5u` shared by the integer field and a bit of it takes the known word, and only where every use is masked to the field;
  3. rcptab: any numerator over a texture's size takes the reciprocal the CPU pushed;
and, where uam and numpy are here, uam's code of the texts before and after gives the same bits (tools/nvir_equiv.py).
    python tools/tests/glsl_scale_chain_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import deko3d_glsl_opt as opt  # noqa: E402

bad = []


def check(ok, name, seen=''):
    print('%-4s  %s%s' % ('ok' if ok else 'FAIL', name, '' if ok else '  ' + str(seen)[:1500]))
    if not ok:
        bad.append(name)


HEAD = """#version 460
// banjo-dk ubo=0x6 ssbo=0x0 tex=0 texb=0:0:384,1:4:388
layout(binding = 0) uniform sampler2D dk_tex_b0;
layout(binding = 1) uniform sampler2D dk_tex_b1;
layout(binding = 1, std140) uniform type_ConstantBuffer_RenutUboFloat
{
    vec4 v[256];
} g_UboPixel;

layout(binding = 2, std140) uniform type_ConstantBuffer_RenutUboShared
{
    uvec4 v[97];
} g_UboShared;


layout(location = 0) in vec4 in_var_TEXCOORD0;
layout(location = 0) out vec4 out_var_SV_Target0;

void main()
{
"""


def chain(v):
    text = '1.0'
    for code, factor in reversed(list(enumerate(('0.666666686534881591796875', '1.5', '2.0', '3.0', '4.0', '6.0', '1.33333337306976318359375'), 1))):
        text = f'({v} == {code}u) ? {factor} : ' + (text if text == '1.0' else f'({text})')
    return f'vec2({text})'


SIZE = 'vec2(uvec2(textureSize(dk_tex_b0, 0)))'
OFFSETS = ('vec2(0.5)', 'vec2(-0.5, 0.5)', 'vec2(1.5)', 'vec2(0.0, 1.5)')


def taps(named, numerators=OFFSETS):
    """Several taps of texture 0 around a point; named: the scale chain in a variable, as SPIRV-Cross writes it"""
    body = '    uint _20 = g_UboShared.v[0u].x & 67108863u;\n    uint _21 = (g_UboShared.v[0u].x >> 26u) & 7u;\n'
    if named:
        body += '    vec2 _30 = %s;\n' % chain('_21')
    over = '_30' if named else chain('_21')
    for k, n in enumerate(numerators):
        body += f'    vec4 _{40 + k} = texture(dk_tex_b0, in_var_TEXCOORD0.xy + ({n} / vec2(uvec2(roundEven({SIZE} / {over})))));\n'
    return HEAD + body + '    out_var_SV_Target0 = ' + ' + '.join(f'_{40 + k}' for k in range(len(numerators))) + ';\n}\n'


def run(text, passes=opt.DEFAULT):
    out = opt.optimise(text, passes, 'frag', 'ps_0000000000000000')
    return out[0] if isinstance(out, tuple) else out


WITHOUT = ','.join(p for p in opt.DEFAULT.split(',') if p != 'chaininline')
plain, named = taps(False), taps(True)
want = run(plain)
check('g_ssasrStepRcp' in want and 'g_ssasrStepSize' in want and '_30' not in want, 'the shader without the variable takes the size and the reciprocal', want)
check(run(named) == want, 'a scale chain in a variable: the same text after all passes', run(named))
check(run(named, WITHOUT) != want, 'and not without the pass')
other = named.replace('    out_var_SV_Target0 = ', '    out_var_SV_Target0 = vec4(_30, _30) + ')
got = run(other)
check(len(re.findall(r'\b_30\b', got)) == 3 and got.count('g_ssasrStepRcp &&') == 4, 'a use beside the sizes keeps the variable, the sizes go all the same', got)
order = [n for n, _ in opt.PASSES]
check(order.index('onex') < order.index('chaininline') < min(order.index(n) for n in ('onexsize', 'sizert', 'scaledsize', 'rcptab')), 'the pass stands before those that read the chain')

ready = opt.optimise(named, 'sel,onex', 'frag', 'ps_0000000000000000')
ready = ready[0] if isinstance(ready, tuple) else ready
check(opt.pass_chaininline(ready) != ready, 'the form the pass takes')
for name, change in (('the variable written again', lambda t: t.replace('    vec4 _41', '    _30.x = 2.0;\n    vec4 _41')),
                     ('the scale code written again', lambda t: t.replace('    vec4 _41', '    _21 += 1u;\n    vec4 _41')),
                     ('a chain that is not 1 at code 0', lambda t: re.sub(r'1\.33333337306976318359375, 1\.0\)', '1.33333337306976318359375, 1.25)', t))):
    t = change(ready)
    check(t != ready and opt.pass_chaininline(t) == t, 'left alone: ' + name)


def fields(use):
    """The integer number format's field with its shift shared, as the compiler writes it where the first channel's bit is read"""
    return HEAD + f"""    vec4 _40 = texture(dk_tex_b0, in_var_TEXCOORD0.xy);
    uint _50 = g_UboShared.v[24u].x >> 5u;
    uint _51 = _50 & 255u;
    uint _54 = (g_UboShared.v[24u].x >> 16u) & 15u;
    float _52 = exp2(-float(((_51 >> 4u) & 15u) + 1u));
    float _53 = (_54 != 0u) ? 0.5 : ((_50 & 1u) != 0u) ? (1.0 - _52) : _52;
    out_var_SV_Target0 = mix(_40, _40 * _53, bvec4(_51 != 0u)){use};
}}
"""


t = fields('')
n = opt.pass_fetchconv(t)
check(re.search(r'uint _50 = g_sasrtConvKnown0 \? \(\(\(\(g_sasrtConv0 >> 13u\) & 1u\) != 0u\) \? \(g_UboShared\.v\[24u\]\.x >> 5u\) : 0u\) : ', n), 'a shared shift takes the known word', n)
for name, use in (('a use of the whole word', ' * float(_50)'), ('a mask past the field', ' * float(_50 & 511u)'), ('a further shift', ' * float((_50 >> 8u) & 255u)'),
                  ('a sum that is masked', ' * float(1u + _50 & 255u)')):
    t2 = fields(use)
    n2 = opt.pass_fetchconv(t2)
    check('    uint _50 = g_UboShared.v[24u].x >> 5u;\n' in n2 and 'uint _54 = g_sasrtConvKnown0 ?' in n2, 'left alone: ' + name, n2)

MORE = ('in_var_TEXCOORD0.zw', '(g_UboPixel.v[3u].xy * 2.0)', 'vec2(0.5)')
some = taps(False, MORE)
took = run(some)
check(took.count('g_ssasrStepRcp &&') == 3 and took.count('(vec2(1.0) / ') == 4, 'any numerator takes the reciprocal, a constant one as before', took)

try:
    import nvir_equiv as ne
    have = os.path.isfile(ne.UAM)
except ImportError:
    have = False
if not have:
    print('left out: uam (out/deko3d_tools/uam-build) or numpy is not here')
else:
    def defines(text, values):
        lines = text.split('\n')
        lines[1:1] = [f'#define SPIRV_CROSS_CONSTANT_ID_{c} {v}u' for c, v in values.items()]
        return '\n'.join(lines)

    def same(a, b, values={}):
        # the pushed reciprocals are what the GPU makes of the pushed sizes
        a, b = (re.sub(r'uintBitsToFloat\(g_UboTexSize\.v\[(\d+)u\]\.zw\)', r'(vec2(1.0) / uintBitsToFloat(g_UboTexSize.v[\1u].xy))', defines(x, values)) for x in (a, b))
        return ne.compare_texts(a, b, 'frag', 2048)

    STEP = {1401: 0xFFFFFFFF, 1402: 0xFFFFFFFF, 1404: 1, 1405: 1}
    MOST = {**STEP, 1405: 0}
    check(same(named, plain)[0], 'uam: the variable and the chain in its places are the same shader')
    check(same(run(some, ','.join(p for p in opt.DEFAULT.split(',') if p != 'rcptab')), took)[0], 'uam: nothing known, the same picture')
    check(same(defines(took, MOST), defines(took, STEP))[0], 'uam: X * (1 / size) is X / size')
    # bit 15 of the conversion word: known; bit 13 clear: the word has no integer format, so its field reads 0
    a, b = (x.replace('g_UboShared.v[24u].x', '(g_UboShared.v[24u].x & 0xfff0001fu)') for x in (t, n))
    check(same(a, b, {950: 0x8000})[0], 'uam: a word without signs and an integer format: the field is 0')
    check(same(t, n)[0], 'uam: nothing known, the word as it is')
print('%d wrong' % len(bad))
sys.exit(1 if bad else 0)
