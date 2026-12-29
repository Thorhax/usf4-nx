#!/usr/bin/env python3
"""Port 670: test of tools/dcbz128.py on synthetic generated text (no game data).

    python tools/tests/dcbz128_test.py
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import dcbz128  # noqa: E402

OLD = [
    '\t// dcbz r0,r10',
    '\tea = (ctx.r10.u32) & ~31;',
    '\tmemset((void*)REX_RAW_ADDR(ea), 0, 32);',
    '\t// addi r3,r3,1',
    '\tctx.r3.s64 = ctx.r3.s64 + 1;',
]
OTHER = [
    '\t// dcbz128 r0,r10',
    '\tea = (ctx.r10.u32) & ~127;',
    '\tmemset((void*)REX_RAW_ADDR(ea), 0, 128);',
    '\t// dcbzl r0,r11',
    '\tea = (ctx.r11.u32) & ~127;',
    '\tmemset((void*)REX_RAW_ADDR(ea), 0, 128);',
    '\t// stw r4,0(r5)',
    '\tmemset((void*)REX_RAW_ADDR(ea), 0, 32);',  # not a dcbz: untouched
]


class Convert(unittest.TestCase):
    def test_plain_dcbz_becomes_whole_line(self):
        new, sites, changed, odd = dcbz128.convert(OLD)
        self.assertEqual((sites, changed, odd), (1, 1, []))
        self.assertEqual(new[1], '\tea = (ctx.r10.u32) & ~127;')
        self.assertEqual(new[2], '\tmemset((void*)REX_RAW_ADDR(ea), 0, 128);')
        self.assertEqual(new[3:], OLD[3:])

    def test_idempotent(self):
        once, *_ = dcbz128.convert(OLD)
        twice, sites, changed, odd = dcbz128.convert(once)
        self.assertEqual(twice, once)
        self.assertEqual((sites, changed, odd), (1, 0, []))

    def test_other_forms_untouched(self):
        new, sites, changed, odd = dcbz128.convert(OTHER)
        self.assertEqual(new, OTHER)
        self.assertEqual((sites, changed), (0, 0))

    def test_unrecognised_site_is_reported(self):
        lines = ['\t// dcbz r0,r10', '\tea = something_else;', '\t// blr']
        new, sites, changed, odd = dcbz128.convert(lines)
        self.assertEqual(new, lines)
        self.assertEqual((sites, changed, odd), (1, 0, [1]))


if __name__ == '__main__':
    unittest.main()
