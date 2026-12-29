#!/usr/bin/env python3
"""Port 687: test of tools/pack2101010_neon.py on synthetic copy text in the form sdk/src/codegen/builders/vector.cpp
writes a vpkd3d128 type 2, and a model of renut_pack.h's NEON select against the scalar clamp for every kind of lane.

    python tools/tests/pack2101010_neon_test.py
"""
import os
import random
import struct
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import pack2101010_neon as pk  # noqa: E402


def block(src, dst, k):
    c10 = ('\ttemp.f32 = %s.f32[{i}] < kPack2101010_Min10 ? kPack2101010_Min10 : (%s.f32[{i}] > kPack2101010_Max10 ? '
           'kPack2101010_Max10 : %s.f32[{i}]);\n') % (src, src, src)
    return ('\tvTemp.u32[0] = 0;\n' + c10.format(i=3) + '\tvTemp.u32[0] = temp.u32 & 0x3FF;\n' + c10.format(i=2) +
            '\tvTemp.u32[0] |= (temp.u32 & 0x3FF) << 10;\n' + c10.format(i=1) +
            '\tvTemp.u32[0] |= (temp.u32 & 0x3FF) << 20;\n' +
            ('\ttemp.f32 = %s.f32[0] < kPack2101010_Min2 ? kPack2101010_Min2 : (%s.f32[0] > kPack2101010_Max2 ? '
             'kPack2101010_Max2 : %s.f32[0]);\n') % (src, src, src) +
            '\tvTemp.u32[0] |= (temp.u32 & 0x3) << 30;\n' + '\t%s.u32[%d] = vTemp.u32[0];\n' % (dst, k))


class Rewrite(unittest.TestCase):
    def test_block_becomes_call(self):
        text = '\tctx.r3.u32 = 1;\n' + block('l_v12', 'l_v13', 2) + '\ttemp.f32 = 1.0f;\n'
        new, n, kept = pk.rewrite(text)
        self.assertEqual((n, kept), (1, 0))
        self.assertIn('vTemp.u32[0] = renut::pack::Pack2101010(l_v12.f32);\n\tl_v13.u32[2] = vTemp.u32[0];\n', new)
        self.assertNotIn('kPack2101010_Min10', new)

    def test_idempotent_and_other_shapes_untouched(self):
        text = block('ctx.v1', 'ctx.v2', 0)
        once, _, _ = pk.rewrite(text)
        twice, n, _ = pk.rewrite(once)
        self.assertEqual((once, n), (twice, 0))
        odd = text.replace('<< 20', '<< 21')  # a block of another shape stays
        same, n, _ = pk.rewrite(odd)
        self.assertEqual((same, n), (odd, 0))

    def test_a_read_of_temp_afterwards_keeps_the_block(self):
        text = block('l_v1', 'l_v2', 1) + '\tctx.r4.u32 = temp.u32;\n'
        new, n, kept = pk.rewrite(text)
        self.assertEqual((new, n, kept), (text, 0, 1))


def scalar(f):
    def clamp(v, lo, hi):
        return lo if v < lo else (hi if v > hi else v)
    def bits(v):
        return struct.unpack('<I', struct.pack('<f', v))[0]
    mn10, mx10 = struct.unpack('<ff', struct.pack('<II', 0x403FFE01, 0x404001FF))
    mn2, mx2 = struct.unpack('<ff', struct.pack('<II', 0x40400000, 0x40400003))
    w = bits(clamp(f[3], mn10, mx10)) & 0x3FF
    w |= (bits(clamp(f[2], mn10, mx10)) & 0x3FF) << 10
    w |= (bits(clamp(f[1], mn10, mx10)) & 0x3FF) << 20
    w |= (bits(clamp(f[0], mn2, mx2)) & 0x3) << 30
    return w


def neon_model(f):
    """vbslq(vcgt(x, hi), hi, x) then vbslq(vclt(x, lo), lo, t): the compares are false for a NaN."""
    mn10, mx10 = struct.unpack('<ff', struct.pack('<II', 0x403FFE01, 0x404001FF))
    mn2, mx2 = struct.unpack('<ff', struct.pack('<II', 0x40400000, 0x40400003))
    lo = [mn2, mn10, mn10, mn10]
    hi = [mx2, mx10, mx10, mx10]
    mask = [0x3, 0x3FF, 0x3FF, 0x3FF]
    shift = [30, 20, 10, 0]
    total = 0
    for i in range(4):
        t = hi[i] if f[i] > hi[i] else f[i]
        t = lo[i] if f[i] < lo[i] else t
        total += ((struct.unpack('<I', struct.pack('<f', t))[0] & mask[i]) << shift[i]) & 0xFFFFFFFF
    return total & 0xFFFFFFFF


class Model(unittest.TestCase):
    def test_same_word(self):
        rnd = random.Random(3)
        special = [0.0, -0.0, 1.0, -1.0, 3.0, 3.9999, 4.0, 2.9999, float('inf'), float('-inf'), float('nan'), 1e-40, 1e30]
        for _ in range(4000):
            f = [rnd.choice(special) if rnd.random() < 0.4 else rnd.uniform(-5, 6) for _ in range(4)]
            self.assertEqual(scalar(f), neon_model(f), f)


if __name__ == '__main__':
    unittest.main()
