"""Port 958 (hydro-thunder-nx 92606f50): the whole-buffers line's "stream overlap" count.

The ranges' reasons (WholeWhy) were 15 and the report printed 14 of them: sasrt_whole_no_overlap's (port 513 and after) was counted but never
shown, so a game with the overlap rule on could not see how many draws it sent to ranges. The report's format string must have as many {} for
the reasons as arguments, and every enumerator of WholeWhy must be printed. Run: python tools/tests/whole_why_report_test.py
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class WholeWhy(unittest.TestCase):
    def test_every_reason_is_printed(self):
        with open(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'render', 'draw.cpp'), encoding='utf-8', newline='') as f:
            t = f.read().replace('\r\n', '\n')
        e = t[t.index('enum WholeWhy : u32 {'):]
        e = e[:e.index('};')]
        names = [n for n in re.findall(r'\bk(Why\w+)', re.sub(r'/\*.*?\*/', '', e)) if n != 'WhyCount']
        self.assertEqual(len(names), 15)
        a = t.index('"whole buffers (banjo_renut_whole_buffers)')
        b = t.index(') +', a)
        rep = t[a:b]
        fmt = ''.join(re.findall(r'"((?:[^"\\]|\\.)*)"', rep[:rep.index('whole, range')]))
        args = rep[rep.index('whole, range'):]
        # the reasons: w[0] .. w[13] and w[kWhyStreamOverlap] (the 15th, enumerated before kWhyCount)
        self.assertIn('w[13], w[kWhyStreamOverlap]', args)
        self.assertEqual(names.index('WhyStreamOverlap'), 14)
        self.assertIn('no memory {}, stream overlap {}', fmt)
        self.assertEqual(len(re.findall(r'w\[\d+\]', args)) + args.count('w[kWhyStreamOverlap]'), len(names))


if __name__ == '__main__':
    unittest.main()
