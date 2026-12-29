"""i2020 / i2020b (tools/batch9/z.py): the loops that become one fill. A fill writes ONE value everywhere, so the register that is stored may not be one the loop steps:
`*p = (char)p; p++` (a debug build's filler does that) writes another byte on every turn. The loops below are run turn by turn; each one the rule takes must have written one value.

    python tools/tests/codegen_batch9_fill_loops_test.py
RENUT_B9_RULES=<folder>: other rules than tools/batch9."""
import importlib.util
import os
import re
import sys
import unittest

sys.dont_write_bytecode = True
D = os.environ.get('RENUT_B9_RULES') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'batch9')
sys.path.insert(0, os.path.dirname(os.path.abspath(D)))


def rules():
    s = importlib.util.spec_from_file_location('b9_fill_z', os.path.join(D, 'z.py'))
    g = importlib.util.module_from_spec(s)
    g.IDEAS = {}        # (the driver's)
    s.loader.exec_module(g)
    return g


COUNT = ['\tr10.s64 = r10.s64 + -1;', '\tcr6.compare<uint32_t>(r10.u32, 0, xer);', '\tif (!cr6.eq) goto loc_82000010;']
CTR = ['\t--ctr.u64;', '\tif (ctr.u32 != 0) goto loc_82000010;']
step = lambda r, k: '\t%s.s64 = %s.s64 + %d;' % (r, r, k)
LOOPS = [      # name, the turn, does every turn store the same value
    ('one value', ['\tBANJO_HOT_STORE_U8_C(r11.u32, r9.u8);', step('r11', 1)] + COUNT, True),
    ('one value, the count register', ['\tBANJO_HOT_STORE_U32_C(r11.u32, r9.u32);', step('r11', 4)] + CTR, True),
    ('two words side by side', ['\tBANJO_HOT_STORE_D_U32_C(r11.u32, 0, r9.u32);', '\tBANJO_HOT_STORE_D_U32_C(r11.u32, 4, r9.u32);', step('r11', 8)] + CTR, True),
    ('the pointer itself', ['\tBANJO_HOT_STORE_U8_C(r11.u32, r11.u8);', step('r11', 1)] + COUNT, False),
    ('the pointer itself, words', ['\tBANJO_HOT_STORE_U32_C(r11.u32, r11.u32);', step('r11', 4)] + CTR, False),
    ('a number that counts up', ['\tBANJO_HOT_STORE_U32_C(r11.u32, r9.u32);', step('r11', 4), step('r9', 1)] + CTR, False),
    ('the counter', ['\tBANJO_HOT_STORE_U32_C(r11.u32, r10.u32);', step('r11', 4)] + COUNT, False),
]


def run(turn, turns=5):
    """the values the loop stores"""
    v = {'r9': 0x11223344, 'r10': turns, 'r11': 0x40000100}
    out = []
    for _ in range(turns):
        for l in turn:
            m = re.search(r'STORE_\w+\(.*, (r\d+)\.u(\d+)\);', l)
            if m:
                out.append(v[m[1]] & ((1 << int(m[2])) - 1))
            m = re.match(r'\t(r\d+)\.s64 = \1\.s64 \+ (-?\d+);', l)
            if m:
                v[m[1]] += int(m[2])
    return out


class Fill(unittest.TestCase):
    def test_loops(self):
        z = rules()
        for name, turn, same in LOOPS:
            L = ['loc_82000010:', '\ts.Hit(1);'] + turn + ['\treturn;']
            q = z.counted_loop(L, 0, len(L))
            self.assertIsNotNone(q, name)
            taken = z.fill_make(q)
            self.assertEqual(len(set(run(turn))) == 1, same, name)
            self.assertEqual(taken is not None, same, '%s: %s' % (name, taken))


if __name__ == '__main__':
    unittest.main()
