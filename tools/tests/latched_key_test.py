"""Port 1441 (2026-12-27): every switch that says itself whether it was latched (latched_key.h) is written by its struct's
latch function: a read goes back to its beginning after that function, so one it left out would never end.

    python tools/tests/latched_key_test.py

How a switch reads (first ask, copies, a change by the menu) is latched_key_test.cpp's."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = 'app/src/renut_engine/gpu/'


def read(name):
    with open(os.path.join(ROOT, GPU + name), encoding='utf-8') as f:
        return re.sub(r'//[^\n]*', '', f.read())


def body(text, head):
    at = text.index(head)
    depth = 0
    for i in range(text.index('{', at), len(text)):
        depth += {'{': 1, '}': -1}.get(text[i], 0)
        if not depth:
            return text[at:i]
    raise AssertionError(head)


class Latched(unittest.TestCase):
    def test_tuning(self):
        keys = re.findall(r'\b(?:On|Off) (\w+);', body(read('banjo_renut_tuning.h'), 'struct Latched {'))
        latch = body(read('banjo_renut_tuning.cpp'), '\nvoid LatchTuning() {')
        self.assertGreater(len(keys), 60)
        self.assertEqual([k for k in keys if f'g_latched.{k} = ' not in latch], [])

    def test_ultimate(self):
        keys = re.findall(r'LatchedKey<[^>]*> (\w+);', body(read('ultimate.h'), 'struct UltLatched {'))
        latch = body(read('ultimate.cpp'), '\nvoid LatchUltimateSwitches() {')
        self.assertGreater(len(keys), 3)
        self.assertEqual([k for k in keys if f'g_ult.{k} = ' not in latch], [])

    def test_host_batch(self):
        items = re.findall(r'\b(k\w+),', body(read('host_batch.h'), 'enum Item : uint32_t {'))
        latch = body(read('banjo_renut_tuning.cpp'), '\nvoid LatchSwitches() {')
        self.assertGreater(len(items), 9)
        self.assertEqual([k for k in items if f's.on[{k}] = ' not in latch], [])
        self.assertIn('s.verify = ', latch)
        self.assertEqual(read('host_batch.h').count(' LatchedKey<'), 2)

    def test_host50(self):
        keys = re.findall(r'LatchedKey<[^>]*> (\w+);', body(read('ssasr_host50.h'), 'struct Switches {'))
        latch = body(read('ssasr_host50.cpp'), '\nvoid LatchSwitches() {')
        self.assertIn('for (int i = 0; i < kItems; ++i)\n    g_switches.on[i] = s_on[i];', latch)
        self.assertEqual([k for k in keys if f'g_switches.{k} = ' not in latch], [])
        self.assertEqual(keys, ['verify', 'census', 'marks_checked'])

    def test_gpu_round(self):
        text = read('sasrt_gpu_round.cpp')
        self.assertIn('for (int i = 0; i < kCount; ++i) {', body(text, 'void RefreshEffective() {'))
        self.assertIn('g_effective[i] = on ? 2 : 1;', body(text, 'void RefreshEffective() {'))
        self.assertIn('RefreshEffective();', body(text, 'void LatchNow() {'))

    def test_counters(self):  # port 1444: a body that is called before the counts are latched asks itself
        names = re.findall(r'\nRENUT_COUNTED\((\w+),', read('banjo_renut_tuning.h'))
        text = read('banjo_renut_tuning.cpp')
        self.assertEqual(len(names), 26)  # (port 1613: CountTextureCardsClean)
        for n in names:
            self.assertRegex(text, r'\nvoid %sNow\([^\n]*\) \{\s*if \(!Latch\(\)\.counts\)\s*return;' % n)


if __name__ == '__main__':
    unittest.main()
