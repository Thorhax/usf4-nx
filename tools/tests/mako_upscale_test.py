"""MAKO Scaler as the upscale's filter 6 (the user, 2026-12-18: "can we add mako spatial upscaling as an option to the base").

shaders/host/ui_upscale_mako_ps.hlsl is MAKO's spatial_scaling.comp (github.com/eugeniosegala/MAKO, GPL-3.0-or-later) as a
pixel pass. This test:
  - models the shader's arithmetic in numpy (nine bilinear samples, clamp to edge) and checks it against a plain reading of
    MAKO's filter (the 4x4 cubic of tension 0.8 over clamped texels), at several scales and sharpnesses;
  - checks what the arithmetic promises: a flat image stays flat, sharpness 0 stays inside the 2x2 range, the result
    stays inside MAKO's envelope and is never below 0;
  - checks the wiring: the shader's constants are MAKO's, the build makes it, filter 6 picks it with a bilinear fallback,
    the pipeline key has room for five filters, the key's range, the menu's choice in every language, the notice.
Run: python tools/tests/mako_upscale_test.py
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


TENSION = 0.8
LUMA = np.array([0.2126, 0.7152, 0.0722])


def cubic_weights(f):
    t = TENSION
    f2 = f * f
    f3 = f2 * f
    return np.stack([t * (-f + 2.0 * f2 - f3),
                     1.0 + (t - 3.0) * f2 + (2.0 - t) * f3,
                     t * f + (3.0 - 2.0 * t) * f2 + (t - 2.0) * f3,
                     t * (-f2 + f3)])


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def texel(img, x, y):
    h, w = img.shape[:2]
    return img[np.clip(y, 0, h - 1), np.clip(x, 0, w - 1)]


def bilinear_sample(img, u, v):
    """A linear, clamp-to-edge sample at normalised (u, v), as the GPU's (without its 8-bit weight steps)."""
    h, w = img.shape[:2]
    x = u * w - 0.5
    y = v * h - 0.5
    x0 = np.floor(x).astype(int)
    y0 = np.floor(y).astype(int)
    tx = (x - x0)[..., None]
    ty = (y - y0)[..., None]
    top = texel(img, x0, y0) * (1 - tx) + texel(img, x0 + 1, y0) * tx
    bottom = texel(img, x0, y0 + 1) * (1 - tx) + texel(img, x0 + 1, y0 + 1) * tx
    return top * (1 - ty) + bottom * ty


def finish(img, base_x, base_y, fx, fy, reconstructed, sharpness):
    """MAKO's steps after the reconstruction (the same text in the shader and in MAKO's compute form)."""
    c00 = texel(img, base_x, base_y)
    c10 = texel(img, base_x + 1, base_y)
    c01 = texel(img, base_x, base_y + 1)
    c11 = texel(img, base_x + 1, base_y + 1)
    fxe = fx[..., None]
    fye = fy[..., None]
    bilinear = (c00 * (1 - fxe) + c10 * fxe) * (1 - fye) + (c01 * (1 - fxe) + c11 * fxe) * fye
    lmin = np.minimum(np.minimum(c00, c10), np.minimum(c01, c11))
    lmax = np.maximum(np.maximum(c00, c10), np.maximum(c01, c11))
    reconstructed = np.clip(reconstructed, lmin, lmax)
    l00, l10, l01, l11 = (c[..., :3] @ LUMA for c in (c00, c10, c01, c11))
    contrast = np.maximum(np.maximum(l00, l10), np.maximum(l01, l11)) - np.minimum(np.minimum(l00, l10), np.minimum(l01, l11))
    risk = smoothstep(0.06, 0.30, contrast)
    base_color = reconstructed[..., :3] + (bilinear[..., :3] - reconstructed[..., :3]) * (risk * 0.22)[..., None]
    average = 0.25 * (c00 + c10 + c01 + c11)[..., :3]
    h_edge = np.abs(l10 - l00) + np.abs(l11 - l01)
    v_edge = np.abs(l01 - l00) + np.abs(l11 - l10)
    confidence = np.abs(h_edge - v_edge) / (h_edge + v_edge + 0.0001)
    gain = 3.0 * sharpness * (0.18 + (0.32 - 0.18) * confidence) * (1.0 + (0.55 - 1.0) * risk)
    sharpened = base_color + (base_color - average) * gain[..., None]
    envelope = (3.0 * (0.02 + contrast * 0.08))[..., None]
    sharpened = np.clip(sharpened, lmin[..., :3] - envelope, lmax[..., :3] + envelope)
    out = np.concatenate([np.maximum(sharpened, 0.0), np.clip(reconstructed[..., 3:], 0.0, 1.0)], axis=-1)
    return out, lmin, lmax, envelope


def positions(src_w, src_h, out_w, out_h):
    ox, oy = np.meshgrid(np.arange(out_w), np.arange(out_h))
    u = (ox + 0.5) / out_w  # the pixel pass's uv
    v = (oy + 0.5) / out_h
    px = u * src_w - 0.5
    py = v * src_h - 0.5
    bx = np.floor(px)
    by = np.floor(py)
    return bx, by, px - bx, py - by


def shader_model(img, out_w, out_h, sharpness):
    """ui_upscale_mako_ps.hlsl, line by line: the inner taps folded into one bilinear sample an axis (nine samples)."""
    h, w = img.shape[:2]
    bx, by, fx, fy = positions(w, h, out_w, out_h)
    wx = cubic_weights(fx)
    wy = cubic_weights(fy)
    hw = np.stack([wx[0], wx[1] + wx[2], wx[3]])
    vw = np.stack([wy[0], wy[1] + wy[2], wy[3]])
    hc = (np.stack([bx - 1.0, bx + wx[2] / hw[1], bx + 2.0]) + 0.5) / w
    vc = (np.stack([by - 1.0, by + wy[2] / vw[1], by + 2.0]) + 0.5) / h
    rec = 0.0
    for j in range(3):
        for i in range(3):
            rec = rec + bilinear_sample(img, hc[i], vc[j]) * (hw[i] * vw[j])[..., None]
    return finish(img, bx.astype(int), by.astype(int), fx, fy, rec, sharpness)


def fast_model(img, out_w, out_h, sharpness, flat):
    """The fast form (ui_upscale_mako_fast_ps.hlsl / .deko3d.glsl): the middle tap from the four loaded texels, the flat test."""
    h, w = img.shape[:2]
    bx, by, fx, fy = positions(w, h, out_w, out_h)
    ix, iy = bx.astype(int), by.astype(int)
    t00, t10, t01, t11 = texel(img, ix, iy), texel(img, ix + 1, iy), texel(img, ix, iy + 1), texel(img, ix + 1, iy + 1)
    wx = cubic_weights(fx)
    wy = cubic_weights(fy)
    hw = np.stack([wx[0], wx[1] + wx[2], wx[3]])
    vw = np.stack([wy[0], wy[1] + wy[2], wy[3]])
    tx = (wx[2] / hw[1])[..., None]
    ty = (wy[2] / vw[1])[..., None]
    centre = (t00 * (1 - tx) + t10 * tx) * (1 - ty) + (t01 * (1 - tx) + t11 * tx) * ty
    hc = (np.stack([bx - 1.0, bx + wx[2] / hw[1], bx + 2.0]) + 0.5) / w
    vc = (np.stack([by - 1.0, by + wy[2] / vw[1], by + 2.0]) + 0.5) / h
    rec = centre * (hw[1] * vw[1])[..., None]
    for j in range(3):
        for i in range(3):
            if i == 1 and j == 1:
                continue
            rec = rec + bilinear_sample(img, hc[i], vc[j]) * (hw[i] * vw[j])[..., None]
    out = finish(img, ix, iy, fx, fy, rec, sharpness)[0]
    fxe, fye = fx[..., None], fy[..., None]
    bil = (t00 * (1 - fxe) + t10 * fxe) * (1 - fye) + (t01 * (1 - fxe) + t11 * fxe) * fye
    lmin = np.minimum(np.minimum(t00, t10), np.minimum(t01, t11))
    lmax = np.maximum(np.maximum(t00, t10), np.maximum(t01, t11))
    is_flat = (lmax[..., :3] - lmin[..., :3]).max(axis=-1) < flat
    return np.where(is_flat[..., None], bil, out), is_flat


def mako_reference(img, out_w, out_h, sharpness):
    """MAKO's filter read plainly: the separable 4x4 cubic over the clamped texels base-1 .. base+2."""
    h, w = img.shape[:2]
    bx, by, fx, fy = positions(w, h, out_w, out_h)
    wx = cubic_weights(fx)
    wy = cubic_weights(fy)
    ix = bx.astype(int)
    iy = by.astype(int)
    rec = 0.0
    for j in range(4):
        for i in range(4):
            rec = rec + texel(img, ix - 1 + i, iy - 1 + j) * (wx[i] * wy[j])[..., None]
    return finish(img, ix, iy, fx, fy, rec, sharpness)[0]


class TestArithmetic(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(20261218)
        # A noisy image with hard edges, a gradient and an HDR corner (a half-float composite can hold values above 1).
        img = rng.random((27, 48, 4))
        img[:, 20:24, :3] = 0.0
        img[10:12, :, :3] = 1.0
        img[:, :, 3] = np.linspace(0.0, 1.0, 48)[None, :]
        img[:4, :4, :3] = 2.5
        self.img = img

    def test_nine_samples_equal_mako_filter(self):
        for out_w, out_h in ((80, 45), (64, 36), (128, 72), (48, 27), (37, 21)):
            for sharpness in (0.0, 0.8, 1.0):
                got = shader_model(self.img, out_w, out_h, sharpness)[0]
                want = mako_reference(self.img, out_w, out_h, sharpness)
                self.assertLess(np.abs(got - want).max(), 1e-9, (out_w, out_h, sharpness))

    def test_flat_image_stays_flat(self):
        img = np.full((18, 32, 4), 0.37)
        got = shader_model(img, 59, 33, 0.8)[0]
        self.assertLess(np.abs(got - 0.37).max(), 1e-12)

    def test_no_sharpening_stays_in_range(self):
        got, lmin, lmax, _ = shader_model(self.img, 80, 45, 0.0)
        self.assertTrue((got[..., :3] >= np.maximum(lmin[..., :3], 0.0) - 1e-12).all())
        self.assertTrue((got[..., :3] <= lmax[..., :3] + 1e-12).all())

    def test_envelope_and_floor(self):
        got, lmin, lmax, env = shader_model(self.img, 80, 45, 1.0)
        self.assertTrue((got >= 0.0).all())
        self.assertTrue((got[..., :3] <= lmax[..., :3] + env + 1e-12).all())
        self.assertTrue((got[..., 3] <= 1.0).all())

    def test_inner_weights_never_zero(self):
        # wx.z / (wx.y + wx.z): the sum is 1 + 0.8 f (1 - f), at least 1
        f = np.linspace(0.0, 1.0, 1001)
        w = cubic_weights(f)
        self.assertGreaterEqual((w[1] + w[2]).min(), 1.0 - 1e-12)
        self.assertLess(np.abs(w.sum(axis=0) - 1.0).max(), 1e-12)  # the weights sum to 1


class TestFastForm(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(1218)
        # a smooth gradient with noise of a few levels (flat pixels), hard edges and an HDR corner
        y, x = np.mgrid[0:45, 0:80]
        img = np.stack([x / 80.0, y / 45.0, 0.5 + 0.0 * x, 0.8 + 0.0 * x], axis=-1)
        img = img + rng.normal(0.0, 2.0 / 255.0, img.shape)
        img[:, 30:34, :3] = 0.05
        img[20:22, :, :3] = 0.95
        img[:3, :3, :3] = 3.0
        self.img = img

    def test_same_as_the_plain_form_without_the_flat_test(self):
        for out_w, out_h in ((128, 72), (107, 60), (160, 90)):
            for sharpness in (0.0, 0.8, 1.0):
                got = fast_model(self.img, out_w, out_h, sharpness, 0.0)[0]
                want = shader_model(self.img, out_w, out_h, sharpness)[0]
                self.assertLess(np.abs(got - want).max(), 1e-9, (out_w, out_h, sharpness))

    def test_flat_test_within_twice_the_threshold(self):
        for flat in (1.0 / 64.0, 1.0 / 32.0, 1.0 / 16.0):
            got, is_flat = fast_model(self.img, 128, 72, 1.0, flat)
            want = shader_model(self.img, 128, 72, 1.0)[0]
            self.assertTrue(is_flat.any() and not is_flat.all(), flat)
            self.assertLess(np.abs(got - want)[..., :3].max(), 2.0 * flat, flat)

    def test_console_form(self):
        g = read('app', 'src', 'renut_engine', 'gpu', 'shaders', 'host', 'ui_upscale_mako_fast_ps.deko3d.glsl')
        self.assertIn('// banjo-dk ubo=0x20 ssbo=0x0 tex=1', g)
        self.assertIn('layout(binding = 0) uniform sampler2D dk_src;', g)
        self.assertNotIn('dk_h2op(', g)  # FP16 measured: 362 instructions against 304 (the note in the file)
        self.assertEqual(g.count('textureLod(dk_src'), 8)
        self.assertEqual(g.count('texelFetch(dk_src'), 4)
        for text in ('const float t = 0.8;', 'vec3(0.2126, 0.7152, 0.0722)', 'smoothstep(0.06, 0.30, contrast)',
                     'ringingRisk * 0.22', 'mix(0.18, 0.32, confidence)', 'mix(1.0, 0.55, ringingRisk)', '3.0 * g_Push.param0',
                     '3.0 * (0.02 + contrast * 0.08)', '< g_Push.param1)', 'GPL-3.0-or-later'):
            self.assertIn(text, g)
        h = read('app', 'src', 'renut_engine', 'gpu', 'shaders', 'host', 'ui_upscale_mako_fast_ps.hlsl')
        self.assertEqual(h.count('source.SampleLevel(linearClamp'), 8)
        self.assertIn('return bilinear;  // the flat test (renut_mako_flat)', h)


class TestFp16Form(unittest.TestCase):
    def test_console_form(self):
        g = read('app', 'src', 'renut_engine', 'gpu', 'shaders', 'host', 'ui_upscale_mako_fp16_ps.deko3d.glsl')
        self.assertIn('// banjo-dk ubo=0x20 ssbo=0x0 tex=1', g)
        self.assertEqual(g.count('textureLod(dk_src'), 8)
        self.assertEqual(g.count('texelFetch(dk_src'), 4)
        self.assertEqual(g.count('dk_h2op(H2_PACK'), 16)  # each sample's RG and BA: uam patch 19 makes them TEXS.F16
        self.assertIn('vec4 rec = vec4(h2x(rg), h2y(rg), h2x(ba), h2y(ba)) + centre * (hw1 * vw1);', g)
        self.assertIn('rec = clamp(rec, lmin, lmax);', g)  # the clamps in f32
        # the same tail as the FP32 fast form, from "float l00" on
        f = read('app', 'src', 'renut_engine', 'gpu', 'shaders', 'host', 'ui_upscale_mako_fast_ps.deko3d.glsl')
        self.assertEqual(g[g.index('    float l00'):], f[f.index('    float l00'):])
        self.assertIn('#include "ui_upscale_mako_fast_ps.hlsl"',
                      read('app', 'src', 'renut_engine', 'gpu', 'shaders', 'host', 'ui_upscale_mako_fp16_ps.hlsl'))

    def test_uam_patch_19(self):
        cg = ('app', 'thirdparty', 'uam', 'mesa-imported', 'codegen')
        e = read(*cg, 'nv50_ir_emit_gm107.cpp')
        self.assertIn('emitInsn (insn->tex.f16 ? 0xd0000000 : 0xd8000000);', e)  # TEXS.F16: 1101000
        self.assertIn('emitInsn (insn->tex.f16 ? 0xd2000000 : 0xda000000);', e)  # TLDS.F16: 1101001
        self.assertIn('emitInsn (insn->tex.f16 ? 0xdf800000 : 0xdf000000);', e)  # TLD4S.F16 (patch 15) unchanged
        l = read(*cg, 'nv50_ir_lowering_gm107.cpp')
        i = l.index('h2GatherCanF16(const TexInstruction *tex)')
        body = l[i:i + 1200]
        for text in ('tex->tex.target.isShadow()', 'TEX_TARGET_2D && tex->tex.target != TEX_TARGET_RECT', 'case OP_TXG:',
                     'case OP_TEX:', 'case OP_TXL:', '!tex->tex.useOffsets && !(nv50_ir_get_banjo_flags2() & 2u)',
                     'case OP_TXF:', 'tex->tex.useOffsets <= 1 && !(nv50_ir_get_banjo_flags2() & 2u)'):
            self.assertIn(text, body, text)
        self.assertIn('extern "C" unsigned nv50_ir_get_banjo_flags2();', l)
        self.assertIn('19. **Packed halves from samples and texel loads**', read('app', 'thirdparty', 'uam', 'PATCHES.md'))


class TestWiring(unittest.TestCase):
    def test_shader_constants_are_makos(self):
        s = read('app', 'src', 'renut_engine', 'gpu', 'shaders', 'host', 'ui_upscale_mako_ps.hlsl')
        for text in ('const float t = 0.8;', 'float3(0.2126, 0.7152, 0.0722)', 'smoothstep(0.06, 0.30, contrast)',
                     'ringingRisk * 0.22', 'lerp(0.18, 0.32, edgeDirectionConfidence)', 'lerp(1.0, 0.55, ringingRisk)',
                     'const float sharpeningBaseline = 3.0;', '(0.02 + contrast * 0.08)', 'horizontalEdge + verticalEdge + 0.0001',
                     'g_Push.param0', 'GPL-3.0-or-later'):
            self.assertIn(text, s)
        self.assertEqual(s.count('source.SampleLevel(linearClamp'), 9)
        self.assertEqual(s.count('source.Load('), 4)

    def test_built_and_picked(self):
        self.assertIn('renut_host_shader(${TARGET} ui_upscale_mako_ps ps_6_0)', read('app', 'src', 'renut_engine', 'gpu', 'gpu.cmake'))
        s = read('app', 'src', 'renut_engine', 'gpu', 'render', 'ui_scale.cpp')
        for ext in ('spirv', 'deko3d', 'dxil'):
            self.assertIn('#include "host_shaders/ui_upscale_mako_ps.%s.h"' % ext, s)
        self.assertIn('constexpr uint32_t kMakoFilter = 4;', s)
        # five filters (ps[0..3] and MAKO's) need three bits of the pipeline key; two would let format N+1's filter 0 meet
        # format N's MAKO
        self.assertIn('p.pipelines[uint32_t(format) << 3 | filter]', s)
        self.assertNotIn('p.pipelines[uint32_t(format) << 2 | filter]', s)
        # its failure falls back to bilinear and leaves the other filters alone
        m = re.search(r'if \(!pipeline && filter == kMakoFilter\) \{\n\s+filter = 0u;\n\s+pipeline = Pipeline\(s, surface->format, filter\);', s)
        self.assertIsNotNone(m)
        self.assertIn('p.mako_failed = true;', s)
        self.assertIn('push.param0 = banjo::renut_gpu::MakoSharpness();', s)
        # the fast form (renut_mako_fast): picked first, then the plain form, then bilinear; its source bound on deko3d
        self.assertIn('constexpr uint32_t kMakoFastFilter = 5;', s)
        self.assertIn('constexpr uint32_t kMakoFp16Filter = 6;', s)
        self.assertIn('filter_key == 6   ? (!banjo::renut_gpu::MakoFastOn() ? kMakoFilter', s)
        self.assertIn(': banjo::renut_gpu::MakoFp16On() ? kMakoFp16Filter', s)
        # the chain: FP16, the FP32 fast form, the plain port, bilinear
        a = s.index('if (!pipeline && filter == kMakoFp16Filter) {\n    filter = kMakoFastFilter;')
        self.assertIn('if (!pipeline && filter == kMakoFastFilter) {\n    filter = kMakoFilter;', s)
        self.assertLess(a, s.index('if (!pipeline && filter == kMakoFastFilter) {\n    filter = kMakoFilter;'))
        self.assertIn('p.mako_fp16_failed = true;', s)
        self.assertIn('if (fxaa || smaa || filter == kMakoFastFilter || filter == kMakoFp16Filter)', s)
        self.assertIn('renut_host_shader(${TARGET} ui_upscale_mako_fp16_ps ps_6_0 ui_upscale_mako_fast_ps.hlsl)',
                      read('app', 'src', 'renut_engine', 'gpu', 'gpu.cmake'))
        self.assertLess(s.index('if (!pipeline && filter == kMakoFastFilter) {\n    filter = kMakoFilter;'),
                        s.index('if (!pipeline && filter == kMakoFilter) {\n    filter = 0u;'))
        self.assertIn('p.mako_fast_failed = true;', s)
        self.assertIn('push.param1 = banjo::renut_gpu::MakoFlat();', s)
        self.assertIn('if (fxaa || smaa || filter == kMakoFastFilter || filter == kMakoFp16Filter)\n      BindUtilityTextures(cmd, push, smaa ? 2 : 1);', s)
        for ext in ('spirv', 'deko3d', 'dxil'):
            self.assertIn('#include "host_shaders/ui_upscale_mako_fast_ps.%s.h"' % ext, s)
        self.assertIn('renut_host_shader(${TARGET} ui_upscale_mako_fast_ps ps_6_0)', read('app', 'src', 'renut_engine', 'gpu', 'gpu.cmake'))

    def test_keys(self):
        s = read('app', 'src', 'renut_engine', 'gpu', 'banjo_renut_tuning.cpp')
        i = s.index('REXCVAR_DEFINE_INT32(banjo_renut_upscale_filter, 0,')  # off by default: bilinear
        self.assertIn('.range(0, 7);', s[i:i + 2600])  # (7: port 1341, FSR 3.1)
        self.assertIn('REXCVAR_DEFINE_DOUBLE(renut_mako_sharpness, 0.8,', s)
        self.assertIn('case 6: return "MAKO";', s)
        self.assertIn('return v >= 0.0 && v <= 1.0 ? float(v) : 0.8f;', s)
        self.assertIn('REXCVAR_DEFINE_BOOL(renut_mako_fast, true,', s)
        self.assertIn('REXCVAR_DEFINE_BOOL(renut_mako_fp16, true,', s)
        self.assertIn('return b >= 0 ? b == 3 : REXCVAR_GET(renut_mako_fp16);', s)
        self.assertIn('REXCVAR_DEFINE_DOUBLE(renut_mako_flat, 1.0 / 32.0,', s)
        self.assertIn('return v >= 0.0 && v <= 0.25 ? float(v) : 0.0f;', s)
        self.assertIn('&g_bench_fxaa_copy, &g_bench_fsr_masked, &g_bench_mako};', s)  # (kind 7: the eighth of kBenchKeys and of slots)
        self.assertIn('kBenchKeys[8] = {"aa", "up", "msaa", "fu", "su", "fc", "fm", "mf"};', s)

    def test_menu_in_every_language(self):
        self.assertIn('C("MAKO", "6", "6")', read('app', 'src', 'game_menu.cpp'))
        text = read('app', 'src', 'game_menu_text.h')
        lines = [l for l in text.split('\n') if 'FSR Lite' in l and 'MAKO' in l]
        self.assertEqual(len(lines), 12)

    def test_sharpness_row(self):
        # the user (2026-12-18): "add an option to change mako sharpness in the config" (always shown)
        m = read('app', 'src', 'game_menu.cpp')
        self.assertIn('add(T_MAKO_SHARP, "renut_mako_sharpness", false, std::move(sharp), 8, Tr(H_MAKO_SHARP), false);', m)
        self.assertIn('if (s.key == "renut_mako_sharpness") {', m)  # its value as the row writes it (0.800000 -> 0.8)
        t = read('app', 'src', 'game_menu_text.h')
        self.assertIn('T_MAKO_SHARP, H_MAKO_SHARP,', t)
        self.assertEqual(t.count('// the user (2026-12-18): T_MAKO_SHARP, H_MAKO_SHARP'), 12)
        # every language's block: one string a text
        enum = re.sub(r'//[^\n]*', '', t[t.index('enum MenuText : int {'):t.index('kMenuTextCount')]).split('{', 1)[1]
        names = [x.strip() for x in enum.split(',') if x.strip()]
        tab = t[t.index('kMenuTextTable[kMenuLanguages][kMenuTextCount] = {'):]
        for b in re.split(r'\n    \{  // ', tab)[1:]:
            b = re.sub(r'//[^\n]*', '', b[:b.index('\n    },')])
            self.assertEqual(len(re.findall(r'"(?:[^"\\]|\\.)*"(?:\s*"(?:[^"\\]|\\.)*")*\s*,', b)), len(names))

    def test_notice(self):
        self.assertIn('**MAKO Scaler** (github.com/eugeniosegala/MAKO', read('THIRD_PARTY_NOTICES.md'))


if __name__ == '__main__':
    unittest.main()
