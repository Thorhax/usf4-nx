"""Ports 2009 to 2011 (splatterhouse-nx, youlaX, 2026-12-26, its uam patches 22 to 31; the range folds are scconv-nx's): uam's passes
for translated Xbox 360 shaders (app/thirdparty/uam/PATCHES.md, patches 38 to 43). One compiler against itself with the passes
undone (UAM_BANJO_FLAGS2 = 2031616), as uam_exact_forms_test.py, some of whose helpers it uses:

  1. small shaders of each pass, that pass alone against none: the same outputs and discards on 8192 inputs
     (tools/nvir_equiv.py), the form the pass makes in the new code, every result waited for (tools/uam_hazards.py), and the
     registers uam gave it hold the same values as the code before (nvir_equiv.compare_registers: the shared outputs of patch 41);
  2. near misses: the same code as without the pass;
  3. the check of the registers finds a wrong one, and the simulator a derivative of another value;
  4. random shaders with the passes, and with those that are off by default too.

    python tools/tests/uam_light_passes_test.py <uam.exe> [--random 40]        (numpy)
"""
import argparse
import os
import random
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import nvir_equiv  # noqa: E402
import uam_hazards  # noqa: E402
from uam_exact_forms_test import FLAGS, FMAX, Random  # noqa: E402

RANGE, PHIS, PAIRS, WEIGHT, EXPORTS, KILL, SKIP, FETCH = (65536 << i for i in range(8))
UNDONE = RANGE | PHIS | PAIRS | WEIGHT | EXPORTS  # (each leaves its pass out; KILL, SKIP and FETCH make theirs)
nvir_equiv.FLT_MAX_WORDS = True  # patch 38 counts on the shared block's two words (c3, binding 2)

HEAD = '''#version 460
layout(location = 0) in vec4 v;
layout(location = 1) in vec4 w;
OUTS
layout(binding = 0) uniform sampler2D s;
layout(binding = 0, std140) uniform U { vec4 c[8]; uvec4 k[4]; uvec4 rows[240]; };
layout(binding = 2, std140) uniform S { uvec4 v[97]; } g;
float hi() { return uintBitsToFloat(g.v[83].w); }
float lo() { return uintBitsToFloat(g.v[94].w); }
'''
RECIPROCAL = 'float d = max(v.x, 1.0); o = vec4(clamp(1.0 / d, -' + FMAX + ', ' + FMAX + ') * v.y, d, 0.0, 1.0);'
ROW = 'uint i = uint(k[0].x) & 127u; uint m = uint(-int(floatBitsToUint(v.w) < k[1].x)); '
SKINNED = ROW + 'vec4 r = uintBitsToFloat(rows[i] & uvec4(m)); o0 = r * w.x; gl_Position = v;'
LIGHT = ('float l = clamp(dot(v.xyz, w.xyz), 0.0, 1.0); float a = 0.0; vec3 n = normalize(v.xyz + w.xyz); ' +
         ' '.join('a += exp2(log2(max(dot(n, c[%d].xyz), 0.01)) * 3.5) * dot(n, c[%d].yzw);' % (i, i) for i in range(5)))
TAPS = ' '.join('sh += step(v.z, texture(s, v.xy + c[%d].xy).x) * c[%d].z;' % (i, i) for i in range(8))
ALPHA = ('vec4 t = texture(s, v.xy); ' + LIGHT + ' if (t.w * v.w < c[7].x) discard; o = t * a;')
SAME = ('vec4 r = v; float q = w.x * c[1].x; float z; if (k[0].x == 3u) { z = q; r.x += texture(s, w.xy).x; } '
        'else { z = w.x * c[1].x; r.y *= 2.0; } o = r * z;')

# (a name, the passes made, stage, body, a pattern of the code, its count without them and with them; None: any)
CASES = [
    ('38 min(x, FLT_MAX), x <= 1', RANGE, 'frag', 'o = vec4(exp2(c[1].x * min(max(log2(clamp(dot(v.xyz, w.xyz), 0.0, 1.0)), lo()), hi())));',
     r'\bmin ', 1, 0),
    ('38 the clamps of 1 / max(x, 1)', RANGE, 'frag', RECIPROCAL, r'\bmin ', 1, 0),
    ('38 x < -x', RANGE, 'frag', 'float x = v.x + w.x; o = vec4(x < -x ? 1.0 : c[0].x, x, 0.0, 1.0);', r'neg', 1, 0),
    ('38 |x * +-1|', RANGE, 'frag', 'float x = v.x + w.x; float f = x * mix(-1.0, 1.0, gl_FrontFacing); o = vec4(abs(f) + v.y);',
     r'\bslct ', 1, 0),
    ('39 both ways the same value', PHIS, 'frag', SAME, r'\bphi ', 3, 2),
    ('40 a mask of a row', WEIGHT, 'vert', SKINNED, r'\band u32', 5, 2),
    ('41 two words a load', PAIRS, 'vert', SKINNED, r'\bld  ?u64', 0, 2),
    ('41 outputs of the same words', EXPORTS, 'vert', 'gl_Position = v; o0 = w; o1 = vec4(0.0); o2 = vec4(0.0); o3 = vec4(0.0); '
     'o4 = vec4(v.x, 0.0, 0.0, 1.0); o5 = vec4(v.x, 0.0, 0.0, 1.0);', r'\bexport ', 7, 7),
    ('42 the discard first', KILL, 'frag', ALPHA, r'\bdiscard ', 1, 1),
    ('43 a light out of reach', SKIP, 'frag', LIGHT + ' o = vec4(l * a) + c[7];', r'\bbra ', 0, 2),
    ('43 and its taps', SKIP | FETCH, 'frag', 'float l = clamp(dot(v.xyz, w.xyz), 0.0, 1.0); float sh = 0.0; ' + TAPS +
     ' o = vec4(l * sh) + c[7];', r'\bbra ', 0, 2),
    ('43 the light test before the taps', SKIP | FETCH, 'frag', 'float sh = 0.0; if (v.w > c[6].w) { ' + TAPS + ' } ' + LIGHT +
     ' o = vec4(l * (a * sh)) + c[7];', r'set and ', 0, 1),
]
# (the pass, stage, body): not its form
NEAR = [
    # no saturate: x can be above FLT_MAX; a NaN of the reciprocal's operand; a bound that does something
    (RANGE, 'frag', 'o = vec4(min(v.x * w.x, hi()));'),
    (RANGE, 'frag', RECIPROCAL.replace('max(v.x, 1.0)', 'v.x + 1.0')),
    (RANGE, 'frag', RECIPROCAL.replace(FMAX, '0.5')),
    # the other FLT_MAX word, another binding's word
    (RANGE, 'frag', 'o = vec4(min(clamp(v.x, 0.0, 1.0), uintBitsToFloat(g.v[83].z)));'),
    # +-2, and the sign read
    (RANGE, 'frag', 'float x = v.x + w.x; float f = x * mix(-1.0, 2.0, gl_FrontFacing); o = vec4(abs(f) + v.y);'),
    (RANGE, 'frag', 'float x = v.x + w.x; float f = x * mix(-1.0, 1.0, gl_FrontFacing); o = vec4(f + v.y);'),
    (PHIS, 'frag', SAME.replace('c[1].x; r.y', 'c[1].y; r.y')),
    # the row read as a number too; a mask that is no comparison's
    (WEIGHT, 'vert', SKINNED.replace('gl_Position = v;', 'gl_Position = v + r;')),
    (WEIGHT, 'vert', SKINNED.replace('uint(-int(floatBitsToUint(v.w) < k[1].x))', 'floatBitsToUint(v.w)')),
    # an address that is no multiple of 8
    (PAIRS, 'vert', 'uint i = floatBitsToUint(v.w) & 508u; o0 = uintBitsToFloat(uvec4(rows[i >> 2u][i & 3u])); gl_Position = v;'),
    # the last instructions, a test under a condition, a discard that needs a loop's value
    (KILL, 'frag', 'vec4 t = texture(s, v.xy); if (t.w * v.w < c[7].x) discard; o = t;'),
    (KILL, 'frag', ALPHA.replace('if (t.w', 'if (k[0].x == 1u && t.w').replace('discard;', '{ discard; }').replace('t.w * v.w', 'a')),
    # read elsewhere too, read by a sum, no saturate
    (SKIP, 'frag', LIGHT + ' o = vec4(l * a, a, 0.0, 0.0) + c[7];'),
    (SKIP, 'frag', LIGHT + ' o = vec4(l + a) + c[7];'),
    (SKIP, 'frag', LIGHT.replace('clamp(dot(v.xyz, w.xyz), 0.0, 1.0)', 'dot(v.xyz, w.xyz)') + ' o = vec4(l * a) + c[7];'),
]


def shader(body, stage):
    outs = 'layout(location = 0) out vec4 o;' if stage == 'frag' else '\n'.join(
        'layout(location = %d) out vec4 o%d;' % (i, i) for i in range(6))
    return HEAD.replace('OUTS', outs) + 'void main() { ' + body + ' }\n'


def dksh(uam, text, stage, flags2):
    with tempfile.TemporaryDirectory() as tmp:
        src, out = os.path.join(tmp, 'x.glsl'), os.path.join(tmp, 'x.dksh')
        with open(src, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        subprocess.run([uam, '-s', stage, '-o', out, src], check=True, capture_output=True,
                       env=dict(os.environ, UAM_BANJO_FLAGS=str(FLAGS), UAM_BANJO_FLAGS2=str(flags2)))
        with open(out, 'rb') as f:
            return f.read()


class Lights(Random):
    """uam_exact_forms_test's random shader with a light and an alpha test in it."""

    def body(self):
        r = self.r
        end = r.choice(['x += vec4(l * a);', 'x.x += l * a;', 'x += vec4(l * (a * x.y));', 'if (l > 0.0) x += vec4(a);'])
        kill = r.choice(['', 'if (x.w < c[7].x) discard;', 'if (texture(s, v.xy).w * v.w < c[7].x) discard;'])
        slope = r.choice(['', 'x.z += dFdx(v.x * w.y);', 'x.y += dFdy(x.w);'])
        return 'vec4 x = v; uint y = k[3].x; ' + self.block(0, False) + ' ' + LIGHT + ' ' + end + slope + ' ' + \
            self.block(1, False) + ' ' + kill + ' o = x + vec4(float(y & 1u));'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('uam')
    ap.add_argument('--random', type=int, default=40)
    a = ap.parse_args()
    bad = 0

    def ir(text, stage, flags2):
        return nvir_equiv.ir_of(text, stage, FLAGS, flags2, a.uam)

    def tell(ok, *what):
        nonlocal bad
        bad += not ok
        if not ok or what[0] != 'random':
            print('ok  ' if ok else 'BAD ', *what)

    def sound(text, stage, flags2):
        found, _, _, unknown = uam_hazards.check(dksh(a.uam, text, stage, flags2))
        same, detail = nvir_equiv.compare_registers(text, stage, 2048, FLAGS, flags2, a.uam)
        return (['a hazard: ' + str(found[:2])] if found or unknown else []) + ([] if same else ['registers: ' + detail])

    # Patch 38 reads c3[0x53c] and c3[0x5ec] as +-FLT_MAX: a uniform block at binding 2 is the game's shared constants, in no shader of ours.
    # (nfsmw_salida_rampa_gamma.frag is not made for deko3d: it has push constants and separate samplers.)
    others = []
    for folder, _, names in os.walk(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../app/src')):
        for n in names:
            if n.endswith(('.glsl', '.frag', '.vert', '.comp', '.hlsl', '.hlsli')) and n != 'nfsmw_salida_rampa_gamma.frag':
                t = open(os.path.join(folder, n), encoding='utf-8', errors='replace').read()
                if re.search(r'layout\([^)]*binding\s*=\s*2\b[^)]*\)\s*uniform\s+\w+\s*\{', t) or re.search(r'register\(b2\)', t):
                    others.append(n)
    tell(not others, 'patch 38 no host shader has a block at the shared constants\' place', others)
    for name, passes, stage, body, pattern, before, after in CASES:
        text, on = shader(body, stage), UNDONE ^ passes
        x, y = ir(text, stage, UNDONE), ir(text, stage, on)
        same, detail = nvir_equiv.compare_irs(x, y)
        counts = len(re.findall(pattern, x)), len(re.findall(pattern, y))
        wrong = sound(text, stage, on)
        tell(same and not wrong and before in (None, counts[0]) and after in (None, counts[1]) and (before is None) <= (counts[0] > 0),
             'patch', name, detail, counts, *wrong)
    # (a predicate as a register's word, uam's mov of one: with the passes there are more of these)
    tell(uam_hazards.operands(0x50880380e007200e) == ([14], [], [], [2], 'PSET', True), 'the hazard check knows PSET')
    counts = [len(uam_hazards.instructions(dksh(a.uam, shader(CASES[7][3], 'vert'), 'vert', f))) for f in (UNDONE, UNDONE ^ EXPORTS)]
    tell(counts[1] <= counts[0] - 8, 'patch 41 instructions with shared outputs', counts)
    x = ir(shader(ALPHA, 'frag'), 'frag', UNDONE ^ KILL)
    tell(x.index('discard') < x.index('rsq') < ir(shader(ALPHA, 'frag'), 'frag', UNDONE).index('discard'), 'patch 42 the discard stands first')
    for n, (one, stage, body) in enumerate(NEAR):
        text = shader(body, stage)
        tell(dksh(a.uam, text, stage, UNDONE) == dksh(a.uam, text, stage, UNDONE ^ one), 'near miss', n, 'the same code')

    # 3: the checks themselves
    text = shader(CASES[7][3], 'vert')
    regs = nvir_equiv.ir_of(text, 'vert', FLAGS, 0, a.uam, registers=True)[1]
    shared = re.findall(r'export b128 # o\[0x\w+\] (\$r\d+q)', regs)
    tell(len(set(shared)) < len(shared), 'outputs share registers', shared)
    zeros = next(r for r in shared if shared.count(r) > 1)
    other = next(r for r in shared if r != zeros and shared.index(r) > shared.index(zeros))

    def wrong_one(t):  # the last output of the shared words reads the registers of another
        at = t.rindex('] ' + zeros) + 2
        return t[:at] + other + t[at + len(zeros):]

    same, _ = nvir_equiv.compare_registers(text, 'vert', 1024, FLAGS, 0, a.uam, change=wrong_one)
    tell(not same, 'a wrong register is found')
    slope = shader('float x = v.x * w.y; o = vec4(dFdx(x), dFdy(x), x, 1.0);', 'frag')
    same, detail = nvir_equiv.compare_texts(slope, slope.replace('dFdx(x)', 'dFdx(x * 2.0)'), 'frag', 1024, FLAGS, FLAGS, 0, 0, a.uam, a.uam)
    tell(not same, 'another derivative is found')
    same, detail = nvir_equiv.compare_texts(slope, slope.replace('dFdx(x)', 'dFdx(x + 0.0)'), 'frag', 1024, FLAGS, FLAGS, 0, 0, a.uam, a.uam)
    tell(same, 'the same derivative is the same', detail)

    changed = shorter = skipped = 0
    for seed in range(a.random):
        text = shader(Lights(seed).body().replace('b[(', 'rows[(').replace(' & 63u)]', ' & 63u)].x').replace('n[1]', 'k[1]').replace('n[2]', 'k[2]'),
                      'frag')
        try:
            x = ir(text, 'frag', UNDONE)
        except RuntimeError as e:
            tell('uam failed' in str(e), 'random', seed, str(e)[:200])
            continue
        for on in (0, KILL | SKIP):  # (the taps of the random shaders have neither one level nor one filter in the simulator: no FETCH)
            y = ir(text, 'frag', on)
            same, detail = (True, '') if x == y else nvir_equiv.compare_irs(x, y, 2048)
            wrong = sound(text, 'frag', on)
            tell(same and not wrong, 'random', seed, on, detail, *wrong)
            changed += x != y
            shorter += (x.count('\n') - y.count('\n')) * (on == 0)
            skipped += on != 0 and y.count(' bra ') > x.count(' bra ')
    print(a.random, 'random shaders:', changed, 'of', 2 * a.random, 'changed,', shorter, 'lines fewer,', skipped, 'with a light skipped')
    tell(a.random < 20 or (changed > a.random and skipped > 0), 'the random shaders have the forms')
    print('FAILED' if bad else 'PASSED')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
