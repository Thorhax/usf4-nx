"""Port 957 (hydro-thunder-nx 92606f50): street12_present_after_submit, the wiring.

With the key off nothing may change: the caller holds before Video::Present and passes no swap; with it on the hold is inside the present
(on the render thread before swap_chain->present, and on the command stage's thread before its present), once, and the caller does not hold.
Run: python tools/tests/present_after_submit_test.py
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8', newline='') as f:
        return f.read().replace('\r\n', '\n')


GPU = ('app', 'src', 'renut_engine', 'gpu')


class Wiring(unittest.TestCase):
    def test_key(self):
        t = read('app', 'src', 'renut_engine', 'display_sync.cpp')
        self.assertIn('REXCVAR_DEFINE_BOOL(street12_present_after_submit, false,', t)
        # needs the base key too: alone it does nothing
        self.assertIn('REXCVAR_GET(street12_present_two_refreshes) && REXCVAR_GET(street12_present_after_submit)', t)
        self.assertIn('CadenceFor(HoldPresentAtQueue(), refreshes, period, at, anchor)', t)
        self.assertIn('if (now > cadence.deadline)', t)

    def test_caller_holds_only_when_the_present_does_not(self):
        t = read(*GPU, 'd3d', 'hooks', 'device.cpp')
        # (port 1696: the switches are latched at the first Swap)
        self.assertIn('s.hold_at_queue = banjo::display_sync::HoldPresentAtQueue();', t)
        self.assertIn('s.hold = !s.hold_at_queue && banjo::display_sync::HoldsPresents();', t)
        self.assertIn('bool HoldsPresents() { return REXCVAR_GET(street12_present_two_refreshes); }',
                      read('app', 'src', 'renut_engine', 'display_sync.cpp'))
        a = t.index('hold_at_queue] = g_swap_switches;')
        blk = t[a:a + 1700]
        self.assertIn('if (hold)\n      banjo::display_sync::HoldPresentForCadence(swap_ordinal);', blk)
        self.assertIn('Video::Present(image.texture ? &image : nullptr, hold_at_queue ? swap_ordinal : 0);', blk)
        self.assertEqual(t.count('HoldPresentForCadence('), 1)

    def test_present_holds_once_per_path(self):
        t = read(*GPU, 'backend', 'present.cpp')
        self.assertEqual(t.count('HoldPresentForCadence('), 2)  # the render thread's present and the stage's
        a = t.index('if (swap)\n      banjo::display_sync::HoldPresentForCadence(swap);')
        self.assertLess(a, t.index('presented = s.swap_chain->present(image_index, waits, 1);'))
        self.assertGreater(a, t.index('render_thread::WaitScope wait("renderer: present");\n    if (swap)'))
        b = t.index('banjo::display_sync::HoldPresentForCadence(args.swap);')
        self.assertIn('if (args.swap) {', t[b - 200:b])  # (port 1696)
        self.assertLess(b, t.index('if (!args.swap_chain->present(args.image_index, waits, 1))'))
        # the stage's arguments carry it; the overlay-only present passes none
        self.assertIn('s.fences[submitted].get(), swap};', t)
        self.assertIn('PresentLocked(s, image.texture ? &image : nullptr, 0, true);', t)  # port 1117: a repaint, not held
        self.assertIn('uint64_t swap;                     // port 957', t)
        v = read(*GPU, 'backend', 'video.h')
        self.assertIn('static void Present(const PresentImage *image, uint64_t swap = 0);', v)

    def test_off_by_default_doc(self):
        self.assertIn('`street12_present_after_submit`', read('docs', 'off-by-default.md'))


if __name__ == '__main__':
    unittest.main()
