#!/usr/bin/env python3
"""Port 1135: tools/deko3d_factory_variants.py on made-up shaders and a made-up pipeline list: the variants of a drawn shader, of
one never drawn that reads the same inputs, and of one that reads fewer; and that tools/deko3d_variant_cache.py --runtime-log
takes every line it writes. No game data, no uam.
  python tools/tests/factory_variants_test.py
"""
import contextlib
import io
import os
import re
import shutil
import struct
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import deko3d_factory_variants as fv  # noqa: E402

vc = fv.cache
failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


def constant(i):
    return f'#ifndef SPIRV_CROSS_CONSTANT_ID_{i}\n#define SPIRV_CROSS_CONSTANT_ID_{i} 0u\n#endif\n'


def vertex_shader(locations, outs, note):
    return ('#version 460\n' + ''.join(constant(1430 + l) + f'const uint g_rv{l} = SPIRV_CROSS_CONSTANT_ID_{1430 + l};\n'
                                       for l in locations) + constant(905) + constant(929) +
            ''.join(f'layout(location = {o}) out vec4 o{o};\n' for o in outs) + f'// {note}\nvoid main() {{}}\n')


def pixel_shader(ins, early):
    return ('#version 460\n' + constant(901) + (constant(909) if early else '') +
            ''.join(f'layout(location = {i}) in vec4 i{i};\n' for i in ins) + 'void main() {}\n')


tmp = tempfile.mkdtemp(prefix='factory_variants_')
try:
    root = os.path.join(tmp, 'root')
    types = os.path.join('app', 'thirdparty', 'plume', 'plume_render_interface_types.h')
    os.makedirs(os.path.dirname(os.path.join(root, types)))
    shutil.copy(os.path.join(REAL_ROOT, types), os.path.join(root, types))
    os.makedirs(os.path.join(root, 'out'))
    vc.ROOT = root
    vc._FNV = False
    numbers = {n: i for i, n in vc.render_formats().items()}
    glsl = os.path.join(tmp, 'glsl')
    os.makedirs(glsl)
    A, B, C, D, P, Q = 'A' * 16, 'B' * 16, 'C' * 16, '1' * 16, 'D' * 16, 'E' * 16
    texts = {f'vs_{A}': vertex_shader([0, 1, 2, 3], [0, 1], 'drawn'), f'vs_{B}': vertex_shader([0, 1, 2, 3], [0, 1, 2], 'same inputs'),
             f'vs_{C}': vertex_shader([0, 1, 2], [0], 'fewer inputs'), f'vs_{D}': vertex_shader([0, 1, 9], [0], 'other inputs'),
             f'ps_{P}': pixel_shader([0], True), f'ps_{Q}': pixel_shader([0, 1], False)}
    for name, t in texts.items():
        open(os.path.join(glsl, name + '.glsl'), 'w', newline='').write(t)
    key = bytearray(472)
    struct.pack_into('<QQ', key, 0, int(A, 16), int(P, 16))
    struct.pack_into('<I', key, vc.OFF_OUTPUT_TRIM, 8)
    record = bytes(key) + struct.pack('<BI', 1, 24) + struct.pack('<BI', 0, 0) * 15 + struct.pack('<I', 4)
    for location, fmt, offset in ((0, 'R32G32B32_FLOAT', 0), (1, 'R8G8B8A8_SNORM', 12), (2, 'R16G16_FLOAT', 16),
                                  (3, 'B8G8R8A8_UNORM', 20)):
        record += bytes([1]) + b'X' + struct.pack('<5I', 0, location, numbers[fmt], 0, offset)
    lst = os.path.join(tmp, 'list.bin')
    open(lst, 'wb').write(struct.pack('<4sIII', b'RNPL', 9, 472, 16) + struct.pack('<I', len(record)) + record)

    strides, elements = vc.read_layouts(lst)[0]
    raw = lambda locations: tuple(sorted((k, v) for k, v in vc.raw_constants(  # noqa: E731
        locations, strides, elements, vc.render_formats()).items() if k < 1470))
    wanted, figures = fv.factory_variants(texts, [lst], glsl, 12, False)
    a, b, c, d = (wanted[f'vs_{h}'] for h in (A, B, C, D))
    # 929 = 0 is the draw's (no clip plane): in the lists, but not a constant other than its default here
    strip = lambda s: {tuple((k, v) for k, v in x if k != 929) for x in s}  # noqa: E731
    check(raw({0, 1, 2, 3}) in a and raw({0, 1, 2, 3}) in b, 'the same inputs: the same layout')
    check(strip(a) == {raw({0, 1, 2, 3}), ((905, 0),) + raw({0, 1, 2, 3}), ((905, 1),) + raw({0, 1, 2, 3})},
          f'A: alone, for a depth-only draw, and what P reads (Q reads all of it): {a}')
    check(((905, 3),) + raw({0, 1, 2, 3}) in strip(b), 'B: what Q reads of its three outputs')
    check(raw({0, 1, 2}) in c and all(dict(x).get(1433) is None for x in c), 'C: the layout repacked for the inputs it reads')
    check(all(k < 1430 for x in d for k, _ in x), 'D: no layout feeds it: no raw inputs')
    check(wanted[f'ps_{P}'] == {((901, 8),), ((901, 8), (909, 1))} and wanted[f'ps_{Q}'] == {((901, 8),)}, 'the pixel shaders')
    small, _ = fv.factory_variants(texts, [lst], glsl, 12, True)
    check(small[f'vs_{A}'] == {raw({0, 1, 2, 3})} and not small[f'ps_{P}'], '--layouts-only')

    log = os.path.join(tmp, 'factory.log')
    out = io.StringIO()
    sys.argv = ['x', '--list', lst, '--glsl', glsl, '--out', log, '--check', log]
    with contextlib.redirect_stdout(out):
        fv.main()
    n = sum(len(s) for s in wanted.values())
    check(f'{n} of {n} in the set' in out.getvalue(), 'its own log is wholly in the set')
    out = io.StringIO()
    sys.argv = ['x', '--glsl', glsl, '--runtime-log', log, '--dry-run']
    with contextlib.redirect_stdout(out):
        vc.main()
    m = re.search(r'run-time log variants: (\d+) added, (\d+) the lists had already, (\d+) without', out.getvalue())
    check(m and int(m[1]) == n and int(m[3]) == 0, f'the cache tool takes all {n}: {m and m[0]}')
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print('factory_variants_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
