#!/usr/bin/env python3
"""Port 938 (mua2-nx d16a208d): mua2_fixed16_fp32, Xenos' 16-bit fixed-point colour targets as FP32 (default off).

A model of the format choice (the key only matters under sasrt_renut_fixed16_float; off = FP16 / SNORM as before) and the precision the key buys
(FP16 keeps 11 bits: above 16 its step is 1/64, the console's is 1/1024; FP32 holds every console value), plus source checks of the key,
its default, the dependency on Fixed16FloatOn and the unchanged fall-through.

    python tools/tests/fixed16_fp32_test.py
"""
import os, re, struct, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print('FAIL:', what)


def fmt(four_channels, float_on, fp32_key):
    fp32 = fp32_key and float_on  # Fixed16Fp32On()
    if fp32:
        return 'R32G32B32A32_FLOAT' if four_channels else 'R32G32_FLOAT'
    if float_on:
        return 'R16G16B16A16_FLOAT' if four_channels else 'R16G16_FLOAT'
    return 'R16G16B16A16_SNORM' if four_channels else 'R16G16_SNORM'


check(fmt(False, True, False) == 'R16G16_FLOAT', 'default (key off): FP16 as before')
check(fmt(True, True, False) == 'R16G16B16A16_FLOAT', 'default, four channels: FP16 as before')
check(fmt(False, True, True) == 'R32G32_FLOAT' and fmt(True, True, True) == 'R32G32B32A32_FLOAT', 'key on: FP32')
check(fmt(False, False, True) == 'R16G16_SNORM', 'key on without fixed16_float: SNORM (the key needs its parent)')


def to_half(x):
    return struct.unpack('<e', struct.pack('<e', x))[0]


# a console value on its 1/1024 grid, above 16: FP16 cannot hold it, FP32 can
v = 20 + 1 / 1024
check(to_half(v) != v, 'FP16 rounds a console value above 16')
check(struct.unpack('<f', struct.pack('<f', v))[0] == v, 'FP32 holds it')

u = read('app/src/renut_engine/gpu/ultimate.cpp')
check(re.search(r'REXCVAR_DEFINE_BOOL\(mua2_fixed16_fp32, false, "Banjo/Enhancements"', u), 'the key, off')
check('return on && Fixed16FloatOn();' in u[u.find('bool Fixed16Fp32On()'):u.find('bool Fixed16Fp32On()') + 200], 'the key depends on Fixed16FloatOn')
check('bool Fixed16Fp32On();' in read('app/src/renut_engine/gpu/ultimate.h'), 'declared in ultimate.h')
f = read('app/src/renut_engine/gpu/render/format.cpp')
i = f.find('case GpuColorFormat::Fmt16_16:')
blk = f[i:i + 800]
check('if (banjo::renut_gpu::Fixed16Fp32On())\n      return plume::RenderFormat::R32G32_FLOAT;' in blk, '16_16 to FP32')
check('R32G32B32A32_FLOAT' in blk, '16_16_16_16 to FP32')
check('Fixed16FloatOn() ? plume::RenderFormat::R16G16_FLOAT : plume::RenderFormat::R16G16_SNORM' in blk, 'the old choice is the fall-through')
if FAILS:
    sys.exit(1)
print('fixed16_fp32_test: OK')
