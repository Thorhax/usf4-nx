#!/usr/bin/env python3
"""Port 921 (evil_within-nx dbd9f88a): renut_format_565_xenos (default false).
Source checks and a model of the expansion tables (Xenos: 5 bits v*33/1024, 6 bits v*65/4096 of full scale, top = 1.0).
Run: python tools/tests/peers_tew_921_rgb565_xenos_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
R = os.path.join(ROOT, 'app/src/renut_engine/gpu/render')
f = open(os.path.join(R, 'format.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
h = open(os.path.join(R, 'format.h'), encoding='utf-8').read().replace('\r\n', '\n')
fails = 0


def check(ok, what):
    global fails
    if not ok:
        print('FAIL:', what)
        fails += 1


check('REXCVAR_DEFINE_BOOL(renut_format_565_xenos, false, "Banjo/Renut"' in f, 'key default false, kInitOnly')
case = f[f.index('case T::Fmt5_6_5:'):]
case = case[:case.index('case T::Fmt4_4_4_4:')]
check('Format565Xenos() && !is_signed' in case and case.index('Format565Xenos') < case.index('Native16Bit()'), 'key first, unsigned only, then the old line')
check('R5G6B5Xenos,' in h and h.index('R5G6B5Xenos') > h.index('DXT3A,'), 'new enum value appended last')
check('expand(F::R16G16B16A16_UNORM, C::R5G6B5Xenos, 2, 8)' in case, '8 bytes a texel')
check('case TexelConversion::R5G6B5:' in f, 'the old conversion stays')


def five(v):
    return 0xFFFF if v == 31 else (v * 33 * 65535 + 1023) // 1024


def six(v):
    return 0xFFFF if v == 63 else (v * 65 * 65535 + 4095) // 4096


check(five(0) == 0 and five(31) == 65535 and six(0) == 0 and six(63) == 65535, 'endpoints')
check(all(five(v) < five(v + 1) for v in range(31)) and all(six(v) < six(v + 1) for v in range(63)), 'monotonic')
check(abs(five(16) / 65535 - 16 * 33 / 1024) < 1e-4 and abs(six(32) / 65535 - 32 * 65 / 4096) < 1e-4, 'the Xenos values')
check(31 * 33 / 1024 < 1.0 and abs(31 * 33 / 1024 - 1) < 0.0010, 'why the top value is forced to 1.0 (1023/1024)')
if not fails:
    print('peers_tew_921_rgb565_xenos_test: ok')
sys.exit(1 if fails else 0)
