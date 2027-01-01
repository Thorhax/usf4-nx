#!/usr/bin/env python3
"""Port 2076 (tabletennis-nx, 2026-12-29): what a port changes stands in one place.
  - The device's masks of changes (m_Pending) are at another offset on other XDKs: outside d3d.h's Device and d3d_native.h's PendingAt nobody
    works out where they stand.
  - The toml tools take what sets a key from tools/toml_keys.py, not from Katamari's generator, and it keeps a key above the first table.
  python tools/tests/port_places_test.py
"""
import glob
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import toml_keys  # noqa: E402

BY_HAND = re.compile(r'bytes \+ (?:8 \* (?:kPending\w+|word)|(?:kPending\w+|word) \* 8)|\b(?:Q|SetQ)\((?:8 \* )?(?:kPending\w+|word)\b(?! \*\s*4)')


class Masks(unittest.TestCase):
    def test_one_place(self):
        self.assertTrue(BY_HAND.search('LoadRaw<u64>(device.bytes + word * 8)') and BY_HAND.search('LoadRaw<u64>(d.bytes + 8 * kPendingFetch)') and
                        BY_HAND.search('return Q(word * 8);'))
        hits = []
        for p in glob.glob(ROOT + '/app/src/renut_engine/gpu/**/*', recursive=True):
            if p.endswith(('.h', '.cpp')):
                for k, line in enumerate(open(p, encoding='utf-8', errors='replace'), 1):
                    if BY_HAND.search(line.split('//')[0]): hits.append(f'{os.path.relpath(p, ROOT)}:{k}: {line.strip()}')
        self.assertEqual(hits, [])

    def test_readers_ask(self):
        s = open(ROOT + '/app/src/renut_engine/gpu/d3d/d3d_native_state.cpp', encoding='utf-8').read()
        reset = s[s.index('void ResetAllState(Device device) {'):][:700]
        plain = s[s.index('inline void PlainPacketsOut('):][:500]
        self.assertIn('Device::PendingAt(word)', reset)
        self.assertEqual(plain.count('Device::PendingAt('), 3)
        h = open(ROOT + '/app/src/renut_engine/gpu/d3d/d3d_native.h', encoding='utf-8').read()
        self.assertIn('offsetof(d3d::Device, m_Pending)) + word * 8', h)


class TomlKeys(unittest.TestCase):
    def test_tools(self):
        for n in ('emu_toml_check.py', 'make_emu_toml.py', 'make_test_toml.py'):
            s = open(ROOT + '/tools/' + n, encoding='utf-8').read()
            self.assertIn('from toml_keys import apply', s, n)
            self.assertNotIn('import make_katamari', s, n)

    def test_apply(self):
        t = 'a = 1\nb = 2\n\n[input_p1]\na = "x"\n'
        r = toml_keys.apply(t, {'b': '3', 'new_key': 'true', 'a': '9'})
        self.assertEqual(r.split('[input_p1]')[1], '\na = "x"\n')
        top = r.split('[input_p1]')[0]
        self.assertIn('a = 9\nb = 3\n', top)
        self.assertEqual(top.count('new_key = true'), 1)
        self.assertEqual(toml_keys.apply('a = 1\n', {'a': '2'}), 'a = 2\n')


if __name__ == '__main__':
    unittest.main()
