#!/usr/bin/env python3
"""Port 862 (watchdogs-nx 3c02292f): tools/deko3d_glsl_opt.py pass_pwl_exact replaces the Xenos PWL gamma decode and encode
blocks by branchless max / min of fma lines, bit for bit the same answer.  This checks
  1. the pass: a decode block and an encode block are replaced (helper functions added, the shader's other text kept); a
     block whose temporaries another statement reads is left alone; RENUT_GLSL_PWL_EXACT=0 leaves the shader as it was;
  2. the arithmetic, in float32 (numpy; fma of a power-of-two product is exact, so one rounding of the sum): the block's
     expression against the replacement for the 8-bit and 16-bit grids, 129 floats each side of every threshold, and every
     257th float of [0, 1] (--full: every float, 1,065,353,217 of them: a few minutes).
Run: python tools/tests/pwl_exact_check.py [--full]     (prints "0 failures")."""
import importlib.util
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
f32 = np.float32


def load(on):
    if on:
        os.environ.pop('RENUT_GLSL_PWL_EXACT', None)
    else:
        os.environ['RENUT_GLSL_PWL_EXACT'] = '0'
    os.environ.pop('DMC_GLSL_PWL_FAST', None)
    spec = importlib.util.spec_from_file_location('glslopt', os.path.join(HERE, '..', 'deko3d_glsl_opt.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


fails = 0


def check(what, ok):
    global fails
    if not ok:
        fails += 1
        print('FAIL', what)


DEC = ('    float _10 = clamp(_9.x, 0.0, 1.0);\n'
       '    bool _11 = _10 >= 0.3764705955982208251953125;\n'
       '    bool _12 = _10 >= 0.752941191196441650390625;\n'
       '    bool _13 = _10 >= 0.2509804069995880126953125;\n'
       '    float _14 = dk_sel(_11, (dk_sel(_12, 0.0078125, 0.00390625)), (dk_sel(_13, 0.001953125, 0.0009765625)));\n'
       '    float _15 = ((_10 * 261120.0) * _14) + (dk_sel(_11, (dk_sel(_12, (-1024.0), (-256.0))), '
       '(dk_sel(_13, (-64.0), 0.0))));\n'
       '    float _16 = ((_15 + trunc(_15 * _14)) * 0.000977517105638980865478515625);\n')
ENC = ('    vec3 _20 = clamp(_8, vec3(0.0), vec3(1.0)) * 1024.0;\n'
       '    vec3 _21 = mix(mix(mix(_20, (_20 + vec3(64.0)) * vec3(0.5), greaterThanEqual(_20, vec3(64.0))), '
       '(_20 + vec3(256.0)) * vec3(0.25), greaterThanEqual(_20, vec3(128.0))), '
       '(_20 + vec3(1024.0)) * vec3(0.125), greaterThanEqual(_20, vec3(512.0))) * '
       'vec3(0.0039215688593685626983642578125);\n')


def shader(body):
    return '#version 460\nfloat dk_sel(bool c, float a, float b) { return c ? a : b; }\nvoid main()\n{\n' + body + '}\n'


on = load(True)
check('on by default', on.PWL_EXACT)
src = shader(DEC + ENC + '    float _99 = _16 + _21.x;\n')
out = on.pass_pwl_exact(src)
check('decode replaced', 'float _15 = dk_pwl_dec_exact(_9.x);' in out and 'float _16 = _15;' in out)
check('encode replaced', 'vec3 _21 = dk_pwl_enc_exact(_8);' in out)
check('helpers added before main', out.index('float dk_pwl_dec_exact') < out.index('void main') and
      out.index('vec3 dk_pwl_enc_exact') < out.index('void main'))
check('other text kept', 'float _99 = _16 + _21.x;' in out and '261120.0' not in out)
check('idempotent', on.pass_pwl_exact(out) == out)
# a temporary read elsewhere: the block stays as it is
for what, extra in (('clamp read', '    float _90 = _10 * 2.0;\n'), ('bool read', '    bool _91 = _12;\n'),
                    ('scale read', '    float _92 = _14;\n'), ('encode temp read', '    vec3 _93 = _20;\n')):
    s = shader(DEC + ENC + extra)
    o = on.pass_pwl_exact(s)
    if what == 'encode temp read':
        check(what + ': encode left, decode taken', 'dk_pwl_enc_exact' not in o and 'dk_pwl_dec_exact(' in o)
    else:
        check(what + ': decode left alone', 'dk_pwl_dec_exact' not in o and '261120.0' in o)
check('no block: unchanged', on.pass_pwl_exact(shader('    float a = 1.0;\n')) == shader('    float a = 1.0;\n'))
off = load(False)
check('key off', not off.PWL_EXACT and off.pass_pwl_exact(src) == src)


def fma32(a, b, c):  # a * b is exact for a power of two b: one rounding of the sum
    return (a.astype(np.float64) * np.float64(b) + np.float64(c)).astype(f32)


def orig_dec(x):
    x = np.clip(x, f32(0), f32(1))
    b3 = x >= f32(0.3764705955982208251953125)
    b4 = x >= f32(0.752941191196441650390625)
    b5 = x >= f32(0.2509804069995880126953125)
    s = np.where(b3, np.where(b4, f32(0.0078125), f32(0.00390625)), np.where(b5, f32(0.001953125), f32(0.0009765625))).astype(f32)
    off = np.where(b3, np.where(b4, f32(-1024.0), f32(-256.0)), np.where(b5, f32(-64.0), f32(0.0))).astype(f32)
    ps = ((x * f32(261120.0)).astype(f32) * s).astype(f32)
    t = (ps.astype(np.float64) + off.astype(np.float64)).astype(f32)
    return ((t + np.trunc(t * s).astype(f32)).astype(f32) * f32(0.000977517105638980865478515625)).astype(f32)


def new_dec(x):
    x = np.clip(x, f32(0), f32(1))
    x255 = (x * f32(255.0)).astype(f32)
    t = np.maximum(np.maximum(x255, fma32(x255, 2.0, -64.0)), np.maximum(fma32(x255, 4.0, -256.0), fma32(x255, 8.0, -1024.0)))
    tr = np.where(t >= 512.0, np.trunc(t * f32(0.0078125)), np.where(t >= 256.0, f32(1.0), f32(0.0))).astype(f32)
    return ((t + tr).astype(f32) * f32(0.000977517105638980865478515625)).astype(f32)


def mix(a, b, c):
    return np.where(c, b, a).astype(f32)


def orig_enc(v):
    t = (np.clip(v, f32(0), f32(1)) * f32(1024.0)).astype(f32)
    a = mix(t, ((t + f32(64.0)).astype(f32) * f32(0.5)).astype(f32), t >= 64.0)
    b = mix(a, ((t + f32(256.0)).astype(f32) * f32(0.25)).astype(f32), t >= 128.0)
    c = mix(b, ((t + f32(1024.0)).astype(f32) * f32(0.125)).astype(f32), t >= 512.0)
    return (c * f32(0.0039215688593685626983642578125)).astype(f32)


def new_enc(v):
    t = (np.clip(v, f32(0), f32(1)) * f32(1024.0)).astype(f32)
    r = np.minimum(np.minimum(t, fma32(t, 0.5, 32.0)), np.minimum(fma32(t, 0.25, 64.0), fma32(t, 0.125, 128.0)))
    return (r * f32(0.0039215688593685626983642578125)).astype(f32)


def same(x, what):
    d = orig_dec(x).view(np.uint32) != new_dec(x).view(np.uint32)
    e = orig_enc(x).view(np.uint32) != new_enc(x).view(np.uint32)
    check('%s: decode bit-exact (%d differ, first %r)' % (what, int(d.sum()), x[d][:1]), not d.any())
    check('%s: encode bit-exact (%d differ, first %r)' % (what, int(e.sum()), x[e][:1]), not e.any())


grid8 = (np.arange(256, dtype=f32) / f32(255.0)).astype(f32)
grid16 = (np.arange(65536, dtype=f32) / f32(65535.0)).astype(f32)
same(grid8, '8-bit grid')
same(grid16, '16-bit grid')
edges = []
for th in (64.0 / 255.0, 96.0 / 255.0, 192.0 / 255.0, 0.2509804069995880126953125, 0.3764705955982208251953125,
           0.752941191196441650390625, 64.0 / 1024.0, 128.0 / 1024.0, 512.0 / 1024.0, 0.0, 1.0):
    b = int(np.array([th], dtype=f32).view(np.uint32)[0])
    edges += [b + k for k in range(-129, 130) if 0 <= b + k <= 0x3F800000]
same(np.array(edges, dtype=np.uint32).view(f32), 'thresholds +-129 floats')
full = '--full' in sys.argv
N, chunk, step = 0x3F800000 + 1, 1 << 24, 1 if '--full' in sys.argv else 257
for lo in range(0, N, chunk):
    same(np.arange(lo, min(lo + chunk, N), step, dtype=np.uint32).view(f32), 'floats from %08X' % lo)
    if fails:
        break
print('%d failures%s' % (fails, ' (every float of [0, 1])' if full else ''))
sys.exit(1 if fails else 0)
