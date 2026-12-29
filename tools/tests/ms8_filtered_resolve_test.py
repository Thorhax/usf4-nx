#!/usr/bin/env python3
"""Port 1982 (renut_ms8_resolve_filtered): the two filtered reads of resolve_ms8_linear_ps.hlsl are the mean of a pixel's eight samples.

The shader's own positions, taken from its text, on a model of the linear filter (weights of 1/256, as the GPU's) over a target whose samples
lie 4 x 2 texels a pixel; every pixel, whole and with the resolve's rectangle moved. And the places a view of that kind must be let go of, and what
must not go this way (depth, a target too wide, formats the filter cannot mean)."""
import os
import random
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
GPU = os.path.join(ROOT, 'app/src/renut_engine/gpu')
bad = []


def check(ok, what):
    if not ok:
        bad.append(what)


def text(*path):
    with open(os.path.join(*path), encoding='utf-8') as f:
        return f.read()


def model(corner_scale, corner_add, second, width, height, move=(0, 0), size=None):
    """The largest difference from the mean of eight, over every pixel; positions as float32 would have them (relative 2^-24)."""
    w4, h2 = width * 4, height * 2
    rng = random.Random(width * 1000 + height)
    image = [[rng.randrange(256) for _ in range(w4)] for _ in range(h2)]

    def fetch(u, v):
        x, y = u * w4 - 0.5, v * h2 - 0.5
        x, y = round(x * 256) / 256, round(y * 256) / 256  # (the filter's fixed point)
        x0, y0 = int(x // 1), int(y // 1)
        fx, fy = x - x0, y - y0

        def at(i, j):
            return image[min(max(j, 0), h2 - 1)][min(max(i, 0), w4 - 1)]
        return ((at(x0, y0) * (1 - fx) + at(x0 + 1, y0) * fx) * (1 - fy) +
                (at(x0, y0 + 1) * (1 - fx) + at(x0 + 1, y0 + 1) * fx) * fy)

    tx, ty = 1.0 / w4, 1.0 / h2
    worst = 0.0
    for y in range(height - max(move[1], 0)):
        for x in range(width - max(move[0], 0)):
            px, py = x + move[0], y + move[1]
            cx, cy = px * corner_scale[0] + corner_add, py * corner_scale[1] + corner_add
            got = (fetch(cx * tx, cy * ty) + fetch((cx + second[0]) * tx, (cy + second[1]) * ty)) * 0.5
            want = sum(image[py * 2 + j][px * 4 + i] for j in range(2) for i in range(4)) / 8
            worst = max(worst, abs(got - want))
    return worst


shader = re.sub(r'//[^\n]*', '', text(GPU, 'shaders/host/resolve_ms8_linear_ps.hlsl'))
m = re.search(r'corner = \(floor\(position\.xy\) \+ g_Push\.translate\) \* float2\(([\d.]+), ([\d.]+)\) \+ ([\d.]+);', shader)
n = re.search(r'\(corner \+ float2\(([\d.]+), ([\d.]+)\)\) \* texel', shader)
check(m and n and 'texel = float2(g_Push.param0, g_Push.param1)' in shader and shader.rstrip().endswith('* 0.5;\n}'), 'the shader reads otherwise')
if m and n:
    scale, add, second = (float(m[1]), float(m[2])), float(m[3]), (float(n[1]), float(n[2]))
    for width, height, move in ((16, 8, (0, 0)), (61, 33, (0, 0)), (40, 40, (3, 5)), (1, 1, (0, 0))):
        worst = model(scale, add, second, width, height, move)
        check(worst < 1e-6, f'{width}x{height} moved by {move}: {worst} from the mean')
    # The model sees a fault: a corner half a texel off, a second read at the wrong place.
    check(model(scale, add - 0.5, second, 16, 8) > 1, 'a wrong corner is not seen')
    check(model(scale, add, (1.0, 0.0), 16, 8) > 1, 'a wrong second read is not seen')

draw, surfaces = text(GPU, 'render/draw.cpp'), text(GPU, 'render/surfaces.cpp')
plume = text(ROOT, 'app/thirdparty/plume/plume_deko3d.cpp')
check('push.param0 = 1.0f / float(surface->scale.Size(surface->width) * 4);' in draw and
      'push.param1 = 1.0f / float(surface->scale.Size(surface->height) * 2);' in draw, 'the size of a texel')
check('push.sampler_index = kLinearClampSamplerSlot;' in draw[draw.index('push.param0 = 1.0f / float(surface->scale.Size(surface->width) * 4)') - 120:][:160],
      'the filter')
formats = re.search(r'bool Ms8Filters\(plume::RenderFormat format\) \{(.*?)\n\}', draw, re.S)[1]
check(set(re.findall(r'RenderFormat::(\w+):', formats)) == {'R8G8B8A8_UNORM', 'B8G8R8A8_UNORM', 'R10G10B10A2_UNORM', 'R16G16B16A16_FLOAT',
                                                            'R11G11B10_FLOAT', 'R16G16_FLOAT'}, 'the formats that filter')
view = re.search(r'bool Deko3DViewSamplesAsTexels\(RenderTextureView \*view\) \{(.*?)\n    \}', plume, re.S)[1]
check('t->type != DkImageType_2DMS' in view and 'isDepthFormat(t->format)' in view and '* 4 > 16384' in view and '* 2 > 16384' in view and
      'sampledDescriptorReady' in view, 'what the view refuses')
check(plume.count('samplesAsTexels') == 3, 'both ways to write a descriptor ask the view')
# Its slot goes where the target's sample slot goes.
at = surfaces.index('  Video::RetireLocked(std::move(surface.sample_view));')
check('Video::FreeTextureSlotLocked(surface.texel_slot);' in surfaces[at:at + 420] and 'std::move(surface.texel_view)' in surfaces[at:at + 420],
      'the slot is given back with the image')

print('ms8_filtered_resolve_test:', 'PASS' if not bad else 'FAIL: ' + '; '.join(bad))
sys.exit(1 if bad else 0)
