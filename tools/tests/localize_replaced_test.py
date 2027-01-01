#!/usr/bin/env python3
"""Port 686 (independent audit): tools/localize_native.py's `replaced` line option. localized.txt's `off` keeps its meaning
(a hook that starts off); `replaced` is parsed as its own option, its hook also starts off, and a plain line starts on.
Reads and writes temp files only.
  python tools/tests/localize_replaced_test.py
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import localize_native as ln  # noqa: E402


class Replaced(unittest.TestCase):
    def test_options_and_hook_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            lst = os.path.join(d, 'localized.txt')
            with open(lst, 'w', encoding='utf-8') as f:
                f.write('82000010 a plain one\n82000020 off starts off\n82000030 replaced app hook\n'
                        '82000040 replaced key=my_key both words\n')
            entries = ln.list_entries(lst)
            self.assertEqual([e[0] for e in entries], ['sub_82000010', 'sub_82000020', 'sub_82000030', 'sub_82000040'])
            self.assertEqual([bool(e[1].get('off')) for e in entries], [False, True, False, False])
            self.assertEqual([bool(e[1].get('replaced')) for e in entries], [False, False, True, True])
            out = os.path.join(d, 'out')
            ln.write_list(entries, out)
            with open(os.path.join(out, 'banjo_hot_list.inc'), encoding='utf-8') as f:
                lines = [l for l in f.read().split('\n') if l.startswith('BANJO_HOT_HOOK(')]
            self.assertEqual([', true, ' in l for l in lines], [True, False, False, False])
            self.assertEqual([', false, ' in l for l in lines], [False, True, True, True])
            self.assertIn('my_key', lines[3])


if __name__ == '__main__':
    unittest.main()
