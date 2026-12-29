"""Standalone RCAS at the scan-out (port 952, hydro-thunder-nx 2026-12-15; AMD FidelityFX FSR 1's RCAS, MIT).

shaders/host/present_ps.hlsl's Rcas() modelled in numpy over a random image and a few structured ones. Checks what the filter
promises: a flat image and a flat area stay as they are, the output never leaves the input's range by more than the filter's own
overshoot allowance (the lobe is limited so an 8-bit image stays inside 0..1), a weaker scale is closer to the input, a lone bright
pixel is sharpened (its neighbours darkened, itself brightened), and the border is clamped (no tap outside the image).
Then the wiring: the shader's sentinels are the rule header's, present.cpp calls the rule and writes the push block the shader
reads, the keys exist with their defaults and range, the texel-load shortcut for the gamma table cannot be reached by an RCAS frame.
Run: python tools/tests/rcas_present_test.py
"""
import os
import re
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu')


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8', newline='') as f:
        return f.read().replace('\r\n', '\n')


def rcas(img, scale, flat):
    """present_ps.hlsl Rcas(), every pixel (img: H x W x 3, floats in 0..1)."""
    h, w, _ = img.shape
    pad = np.pad(img, ((1, 1), (1, 1), (0, 0)), mode='edge')  # clamped taps
    e = img
    b, d, f, hh = pad[0:h, 1:w + 1], pad[1:h + 1, 0:w], pad[1:h + 1, 2:w + 2], pad[2:h + 2, 1:w + 1]
    lo = np.minimum(np.minimum(b, d), np.minimum(f, hh))
    hi = np.maximum(np.maximum(b, d), np.maximum(f, hh))
    flat_px = (np.maximum(hi[..., 1], e[..., 1]) - np.minimum(lo[..., 1], e[..., 1])) < flat
    black = np.minimum(lo, e) / np.maximum(4.0 * hi, 1e-6)
    white = (1.0 - np.maximum(hi, e)) / np.maximum(4.0 * (1.0 - lo), 1e-6)
    limit = np.minimum(black, white)
    weight = np.clip(limit.min(axis=-1), 0.0, 0.1875) * scale
    out = (e - weight[..., None] * (b + d + f + hh)) / (1.0 - 4.0 * weight[..., None])
    return np.where(flat_px[..., None], e, out)


class Model(unittest.TestCase):
    def test_flat_image_unchanged(self):
        for v in (0.0, 0.25, 1.0):
            img = np.full((8, 9, 3), v)
            np.testing.assert_allclose(rcas(img, 1.0, 0.0), img, atol=1e-12)

    def test_flat_area_takes_the_early_out(self):
        rng = np.random.default_rng(1)
        img = 0.5 + 0.001 * rng.standard_normal((16, 16, 3))
        np.testing.assert_array_equal(rcas(img, 1.0, 1.0 / 32.0), img)

    def test_range_and_finite(self):
        rng = np.random.default_rng(2)
        for _ in range(20):
            img = rng.random((24, 24, 3))
            img[rng.random((24, 24)) < 0.2] = 0.0
            img[rng.random((24, 24)) < 0.2] = 1.0
            for scale in (1.0, 0.5, 0.25):
                out = rcas(img, scale, 0.0)
                self.assertTrue(np.isfinite(out).all())
                # RCAS limits its lobe so that no channel leaves 0..1 of the image
                self.assertGreaterEqual(out.min(), -1e-9)
                self.assertLessEqual(out.max(), 1.0 + 1e-9)

    def test_weaker_scale_is_closer(self):
        rng = np.random.default_rng(3)
        img = rng.random((24, 24, 3))
        d = [np.abs(rcas(img, s, 0.0) - img).mean() for s in (1.0, 0.5, 0.25)]
        self.assertGreater(d[0], d[1])
        self.assertGreater(d[1], d[2])

    def test_lone_bright_pixel_is_sharpened(self):
        img = np.full((9, 9, 3), 0.3)
        img[4, 4] = 0.6
        out = rcas(img, 1.0, 0.0)
        self.assertGreater(out[4, 4, 0], 0.6)           # the pixel brightens
        self.assertLess(out[4, 3, 0], 0.3)              # its neighbours darken
        self.assertLess(out[3, 4, 0], 0.3)
        self.assertAlmostEqual(out[0, 0, 0], 0.3)       # far away, unchanged

    def test_border_is_clamped(self):
        rng = np.random.default_rng(4)
        img = rng.random((6, 7, 3))
        out = rcas(img, 1.0, 0.0)
        self.assertEqual(out.shape, img.shape)
        self.assertTrue(np.isfinite(out).all())


class Wiring(unittest.TestCase):
    def test_sentinels(self):
        rule = read('app', 'src', 'renut_engine', 'gpu', 'backend', 'rcas_rule.h')
        ps = read('app', 'src', 'renut_engine', 'gpu', 'shaders', 'host', 'present_ps.hlsl')
        self.assertIn('kPresentTexelLoadSampler = 0xFFFFFFFFu', rule)
        self.assertIn('kPresentRcasSampler = 0xFFFFFFFEu', rule)
        self.assertEqual(len(re.findall(r'samplerIndex == 0xFFFFFFFEu', ps)), 1)
        self.assertEqual(len(re.findall(r'samplerIndex == 0xFFFFFFFFu', ps)), 1)
        # the push block's fields the shader reads: scale = the last texel, translate = weight scale and flat test
        self.assertIn('int2 last = int2(g_Push.scale);', ps)
        self.assertIn('g_Push.translate.y', ps)
        self.assertIn('* g_Push.translate.x;', ps)

    def test_present_cpp(self):
        t = read('app', 'src', 'renut_engine', 'gpu', 'backend', 'present.cpp')
        self.assertIn('REXCVAR_DEFINE_BOOL(renut_rcas, false,', t)
        self.assertRegex(t, r'REXCVAR_DEFINE_DOUBLE\(renut_rcas_stops, 1\.0,[^;]*\.range\(0\.0, 2\.0\);')
        a = t.index('banjo::renut_gpu::RcasApplies(')
        lut = t.index('plan.pipeline = s.present_pipeline.get();')
        self.assertLess(a, lut)  # RCAS decides before the gamma table's shortcut, which needs the plain texel load
        self.assertIn('PlanRcas(push, src_w, src_h);', t[a:lut])
        rcas = t[t.index('void PlanRcas('):]  # port 1445: its push block's fields, out of the plan's usual way
        blk = t[a:lut] + rcas[:rcas.index('\n}')]
        for needle in ('kPresentRcasSampler', 'float(src_w - 1)', 'float(src_h - 1)', 'RcasScale(REXCVAR_GET(renut_rcas_stops))',
                       'RcasFlat(banjo::renut_gpu::FsrFlat())', 'image.gamma > 0.0f', 'UpscaleFilter()'):
            self.assertIn(needle, blk)
        self.assertIn('push.sampler_index == UINT32_MAX', t[lut:lut + 800])  # the table's own condition, unchanged

    def test_off_by_default_doc(self):
        self.assertIn('`renut_rcas`', read('docs', 'off-by-default.md'))


if __name__ == '__main__':
    unittest.main()
