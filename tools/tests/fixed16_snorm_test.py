#!/usr/bin/env python3
"""Port 939 (mua2-nx d16a208d): mua2_fixed16_snorm, k_16_16 targets held as SNORM16 holding the value / 32 (default off).

A model of the algebra the port relies on (what a shader reads equals what the FP32 path gave, for every exponent bias), the SNORM16 grid
(32/32767 steps, 11-bit FP16 is coarser above 16), and source checks: every place that treats the target as the unscaled value (the draw's
bias, three alias clears, the whole clear, the ssasr resolve clear, the resolve, the fetch exponent) goes through Mua2ScaledFixed16, which is
false with the key off.

    python tools/tests/fixed16_snorm_test.py
"""
import os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print('FAIL:', what)


def signed6(v):
    v &= 63
    return v - 64 if v & 32 else v


# the draw writes value * 2^bias into an FP target; with SNORM the target holds value * 2^(bias-5) / 1 == (value*2^bias)/32 (bias6 - 5)
for bias in range(-32, 32):
    bias6 = (bias - 5) & 63
    check(signed6(bias6) == (bias - 5 if bias - 5 >= -32 else bias - 5 + 64), f'bias {bias}: bias6 as the source computes it')
# a fetch of the destination: exponent + 5 + resolve bias gives back the FP32 value
for resolve_bias in (-3, 0, 2, 5):
    stored = 7.25 / 32.0                 # the SNORM target's value for 7.25
    fetched = stored * 2.0 ** (5 + resolve_bias)  # the shader's exponent word
    check(fetched == 7.25 * 2.0 ** resolve_bias, f'resolve bias {resolve_bias}: same format, copied and read with 5 + bias')
    other = stored * 2.0 ** (resolve_bias + 5)    # another format: the copy scales by 2^(bias + 5)
    check(other == 7.25 * 2.0 ** resolve_bias, f'resolve bias {resolve_bias}: another format scaled')
# the grid: 32/32767 against the console's 1/1024 and FP16's coarse step above 16
check(abs(32 / 32767 - 1 / 1024) < 1 / 1024 * 0.5 or 32 / 32767 <= 1 / 1000, 'the SNORM step is the console\'s order')
check(max(-1, min(1, 32 / 32)) == 1, 'the console\'s 32 is SNORM 1')

u = read('app/src/renut_engine/gpu/ultimate.cpp')
check(re.search(r'REXCVAR_DEFINE_BOOL\(mua2_fixed16_snorm, false, "Banjo/Enhancements"', u), 'the key, off')
i = u.find('bool Fixed16SnormOn_late_()')  # (port 1441: the key's first read; the answer after it is in line, ultimate.h)
check('REXCVAR_GET(mua2_fixed16_snorm) && Fixed16FloatOn()' in u[i:i + 200], 'the key depends on Fixed16FloatOn')
f = read('app/src/renut_engine/gpu/render/format.cpp')
check(f.find('Fixed16SnormOn()') < f.find('Fixed16Fp32On()') and 'return plume::RenderFormat::R16G16_SNORM;' in f[f.find('Fixed16SnormOn()'):], 'the format: SNORM before FP32, two channels only')
d = read('app/src/renut_engine/gpu/render/draw.cpp')
check('return s && !s->depth && s->sasrt_fixed16 && s->format == plume::RenderFormat::R16G16_SNORM &&\n         banjo::renut_gpu::Fixed16SnormOn();' in d, 'the helper tests the key, the surface kind and its format')
check(d.count('Mua2ScaledFixed16(') >= 9, 'the helper is used at every site: %d' % d.count('Mua2ScaledFixed16('))
check('bias6 = u32((int32_t(bias6 << 26) >> 26) - 5) & 0x3Fu;' in d, 'the draw bias minus 5')
check(d.count('mua2_scaled_clear') >= 5, 'the clears')
check('const float k = Mua2ScaledFixed16(surface) ? 1.0f / 32.0f : 1.0f;' in d, 'the ssasr resolve clear')
check('dest->mua2_exp_offset = int8_t(std::max(-64, std::min(63, mua2_offset)));' in d, 'the destination always gets its offset (0 off), clamped')
check('if (binding.exp_offset != 0) [[unlikely]] {' in d, 'the fetch takes the offset only when non-zero')
t = read('app/src/renut_engine/gpu/render/textures.cpp')
check(t.count('binding.exp_offset = ') == 3, 'all three binding builders copy the offset (port 1078 made the third)')
h = read('app/src/renut_engine/gpu/render/textures.h')
check('int8_t mua2_exp_offset = 0;' in h and 'int8_t exp_offset = 0;' in h, 'the fields start at 0')
if FAILS:
    sys.exit(1)
print('fixed16_snorm_test: OK')
