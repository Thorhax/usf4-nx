#!/usr/bin/env python3
"""Port 672: the index maths of simde_mm_vslo / simde_mm_vsro's AArch64 table lookup (sdk/include/rex/ppc/intrinsics.h),
modelled byte by byte against the memcpy form it replaces, for every shift 1..15. The lookup is simde's
simde_mm_shuffle_epi8 on NEON: vqtbl1q_s8(a, index & 0x8F), zero for an index of 16 or more (bit 7 set after the mask
included); on x86 pshufb: zero when bit 7 is set. Both give the same here, and the model uses the NEON rule.

    python tools/tests/vslo_vsro_model_test.py
"""
import random
import unittest


def tbl(a, idx):
    """vqtbl1q_s8(a, idx & 0x8F): an index past 15 gives 0."""
    out = []
    for i in idx:
        i &= 0x8F
        out.append(a[i] if i < 16 else 0)
    return out


def sbyte(v):
    return v & 0xFF


def vslo_new(a, s):
    idx = [sbyte(j - s) for j in range(16)]
    return tbl(a, idx)


def vslo_old(a, s):
    dst = [0] * 16
    dst[s:] = a[:16 - s]
    return dst


def vsro_new(a, s):
    idx = [sbyte(j + s) for j in range(16)]
    idx = [sbyte(i | (0xFF if (i if i < 128 else i - 256) > 15 else 0)) for i in idx]  # or with cmpgt_epi8(idx, 15)
    return tbl(a, idx)


def vsro_old(a, s):
    dst = [0] * 16
    dst[:16 - s] = a[s:]
    return dst


class Model(unittest.TestCase):
    def test_all_shifts(self):
        rnd = random.Random(7)
        vectors = [list(range(1, 17)), [0xFF] * 16] + [[rnd.randrange(256) for _ in range(16)] for _ in range(200)]
        for a in vectors:
            for s in range(1, 16):
                self.assertEqual(vslo_new(a, s), vslo_old(a, s), f'vslo {s}')
                self.assertEqual(vsro_new(a, s), vsro_old(a, s), f'vsro {s}')


if __name__ == '__main__':
    unittest.main()
