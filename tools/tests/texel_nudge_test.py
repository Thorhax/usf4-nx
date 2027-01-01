#!/usr/bin/env python3
"""Port 1141: shader_common.h's RENUT_TEXEL_NUDGE. A texel-addressed fetch's whole coordinate stays in its own texel after the
division by the size and a GPU's multiplication back, each a bit off in its last place, where the plain division loses it; and the
nudge is too small to move a coordinate the shader put anywhere from a texel's edge to its last 1/512. No GPU, no game data."""
import math
import os
import re
import struct
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEADER = os.path.join(os.path.dirname(TOOLS), 'app', 'thirdparty', 'reblue-XenosRecomp', 'XenosRecomp', 'shader_common.h')


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def ulps(x, n):
    """The float n steps away (x > 0)."""
    return struct.unpack('<f', struct.pack('<I', struct.unpack('<I', struct.pack('<f', x))[0] + n))[0] if x > 0 else x


def texels(t, size, nudge):
    """The texels a nearest fetch at texel coordinate t can land on: 1 / size, the product and the way back within one step."""
    found = set()
    for a in (-1, 0, 1):
        u = f32(f32(t + nudge) * ulps(f32(1.0 / size), a))
        for b in (-1, 0, 1):
            found.add(math.floor(ulps(f32(ulps(u, b) * size), 0)))
    return found


def main():
    text = open(HEADER, encoding='utf-8').read()
    m = re.search(r'#ifndef RENUT_TEXEL_NUDGE\s+#define RENUT_TEXEL_NUDGE\(texCoord\) \(\(texCoord\) \+ ([0-9.]+) / ([0-9.]+)\)\s+#endif', text)
    errors = []
    if not m:
        print('RENUT_TEXEL_NUDGE is not defined as expected in shader_common.h')
        return 1
    nudge = float(m.group(1)) / float(m.group(2))
    for name, uses in (('texelToUV1D', 1), ('texelToUV2D', 1), ('texelToUV3D', 2)):
        body = text[text.index(' ' + name + '('):]
        body = body[:body.index('\n}')]
        if body.count('RENUT_TEXEL_NUDGE(texCoord)') != uses:
            errors.append(f'{name}: {uses} nudged coordinates expected')
    if not nudge < 0.5 / 256:
        errors.append('the nudge moves a filter weight by more than half a step')
    sizes = sorted(set(range(1, 130)) | {(1 << k) + d for k in range(7, 12) for d in (-1, 0, 1) if (1 << k) + d <= 2048} | {640, 720, 1280, 1920})
    lost = 0
    for size in sizes:
        for t in (range(size) if size < 300 else list(range(0, size, 7)) + [size - 1]):
            lost += texels(float(t), size, 0.0) != {t}
            for part in (0.0, 0.25, 0.5, 0.75, 1.0 - 1.0 / 256):
                if texels(t + part, size, nudge) != {t}:
                    errors.append(f'{t + part} of {size}: {texels(t + part, size, nudge)}')
    if not lost:
        errors.append('the plain division never loses a texel: this test proves nothing')
    for e in errors[:20]:
        print('FAILED:', e)
    print('texel_nudge_test:', 'ok' if not errors else f'{len(errors)} failures', f'({lost} whole coordinates could land elsewhere without the nudge)')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
