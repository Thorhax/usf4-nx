#!/usr/bin/env python3
"""Port 1134: tools/deko3d_variant_cache.py --layout-cross, --target-cross, --checkpoint and --export-all, and the vertex kill's
stand-ins of --generic, on made-up shaders and a made-up pipeline list (no game data, no uam: the compile is a stand-in).
  python tools/tests/variant_cache_cross_test.py
"""
import contextlib
import io
import os
import shutil
import struct
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
os.environ['RENUT_GENERIC_DROPS_WIDE'] = '1'
import deko3d_variant_cache as vc  # noqa: E402

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


def constant(i):
    return f'#ifndef SPIRV_CROSS_CONSTANT_ID_{i}\n#define SPIRV_CROSS_CONSTANT_ID_{i} 0u\n#endif\n'


def vertex_shader(locations, kill=False, note=''):
    return ('#version 460\n' + ''.join(constant(1430 + l) + f'const uint g_rv{l} = SPIRV_CROSS_CONSTANT_ID_{1430 + l};\n'
                                       for l in locations) + (constant(914) if kill else '') + f'// {note}\nvoid main() {{}}\n')


tmp = tempfile.mkdtemp(prefix='variant_cache_cross_')
try:
    root = os.path.join(tmp, 'root')
    types = os.path.join('app', 'thirdparty', 'plume', 'plume_render_interface_types.h')
    os.makedirs(os.path.dirname(os.path.join(root, types)))
    shutil.copy(os.path.join(REAL_ROOT, types), os.path.join(root, types))
    os.makedirs(os.path.join(root, 'out'))
    vc.ROOT = root
    vc._FNV = False  # the plain loop: no library built into the temporary tree
    numbers = {n: i for i, n in vc.render_formats().items()}

    glsl = os.path.join(tmp, 'glsl')
    os.makedirs(glsl)
    A, B, C, P, Q = 'A' * 16, 'B' * 16, 'C' * 16, 'D' * 16, 'E' * 16
    shaders = {f'vs_{A}': vertex_shader([0, 1, 2, 3], note='drawn'), f'vs_{B}': vertex_shader([0, 1, 2], kill=True, note='not'),
               f'vs_{C}': vertex_shader([0, 1, 9], note='reads what no layout feeds'),
               f'ps_{P}': '#version 460\n' + constant(924) + constant(925) + constant(927) + constant(903) + '// p\n',
               f'ps_{Q}': '#version 460\n' + constant(924) + '// q\n'}
    for name, text in shaders.items():
        open(os.path.join(glsl, name + '.glsl'), 'w', newline='').write(text)

    # one draw of A with P: position 3 floats, normal 4 bytes, uv 2 halves, colour 4 bytes in 24 bytes; target 0 with gamma
    key = bytearray(472)
    struct.pack_into('<QQ', key, 0, int(A, 16), int(P, 16))
    struct.pack_into('<I', key, vc.OFF_ALPHA_FUNC + 4, 1 << 4 | 8)
    record = bytes(key) + struct.pack('<BI', 1, 24) + struct.pack('<BI', 0, 0) * 15 + struct.pack('<I', 4)
    for location, fmt, offset in ((0, 'R32G32B32_FLOAT', 0), (1, 'R8G8B8A8_SNORM', 12), (2, 'R16G16_FLOAT', 16),
                                  (3, 'B8G8R8A8_UNORM', 20)):
        record += bytes([1]) + b'X' + struct.pack('<5I', 0, location, numbers[fmt], 0, offset)
    head = struct.pack('<4sIII', b'RNPL', 9, 472, 16)
    lst = os.path.join(tmp, 'list.bin')
    open(lst, 'wb').write(head + (struct.pack('<I', len(record)) + record) * 2)
    layouts = vc.read_layouts(lst)
    check(len(layouts) == 1 and layouts[0][0][0] == 24 and len(layouts[0][1]) == 4, 'one distinct layout read')

    compiled = []

    def fake_compile(item):
        k, stage, text = item
        text = text() if callable(text) else text
        compiled.append(k)
        check(vc.fnv1a64(text) == k, 'a variant compiled under its own key')
        return k, b'DKSH' + struct.pack('<Q', k) * 12, ''

    vc.compile_one = fake_compile

    def run(*args):
        compiled.clear()
        sys.argv = ['deko3d_variant_cache.py', '--glsl', glsl, '--jobs', '2'] + list(args)
        out = io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out):
            try:
                code = vc.main() or 0
            except SystemExit as e:
                code = e.code or 0
        return code, out.getvalue()

    def lines(path):
        return set(open(path, encoding='utf-8').read().split('\n')) - {''}

    def named(all_lines, name):
        return {l.split(' ')[1] if ' ' in l else '' for l in all_lines if l.split(' ')[0] == name}

    # the raw constants of A's own draw, as the renderer makes them (two 16-byte parts for four elements)
    raw_a = vc.raw_constants({0, 1, 2, 3}, layouts[0][0], layouts[0][1], vc.render_formats())
    raw_b = vc.raw_constants({0, 1, 2}, layouts[0][0], layouts[0][1], vc.render_formats())
    check(set(raw_a) == {1430, 1431, 1432, 1433, 1470, 1471} and set(raw_b) == {1430, 1431, 1432, 1470, 1471}, 'the layout packs')
    text_of = lambda raw, more={}: ','.join(f'{k}={v}' for k, v in sorted({**raw, **more}.items()) if k < 1470)  # noqa: E731

    everything = os.path.join(tmp, 'all.txt')
    code, out = run('--generic', '--layout-cross', lst, '--target-cross', lst, '--export-all', everything, '--dry-run')
    check(code == 0, f'the run: {code} {out}')
    got = lines(everything)
    check(named(got, f'vs_{A}') == {'', text_of(raw_a)}, f'A: the plain stand-in and its layout: {named(got, f"vs_{A}")}')
    check(named(got, f'vs_{B}') == {'', '914=1', text_of(raw_b), text_of(raw_b, {914: 1})},
          f'B, never drawn: the layout repacked for the inputs it reads, with and without the kill: {named(got, f"vs_{B}")}')
    check(named(got, f'vs_{C}') == {''}, 'C: no layout feeds location 9: the plain stand-in only')
    check(named(got, f'ps_{P}') == {'', '924=1'}, f'P: with the gamma target: {named(got, f"ps_{P}")}')
    check(named(got, f'ps_{Q}') == {'', '924=1'}, 'Q, never drawn: with it too')

    prepare = os.path.join(tmp, 'prepare.txt')
    code, out = run('--generic', '--layout-cross', lst, '--export-variants', prepare, '--dry-run')
    check(code != 0 and not os.path.exists(prepare), 'the crossed stand-ins are refused for the prepare list')

    # the checkpoint: a run stopped after some variants, a torn record at its end, then the rest only
    cp, result = os.path.join(tmp, 'cp.bin'), os.path.join(tmp, 'out.bin')
    want = ('--generic', '--layout-cross', lst, '--checkpoint', cp, '--out', result)
    code, out = run(*want)
    first = list(compiled)
    check(code == 0 and len(first) == len(set(first)) == len(vc.read_cache(cp)), f'every variant in the checkpoint: {code} {out}')
    whole = open(cp, 'rb').read()
    size = (len(whole) - 24) // len(first)
    open(cp, 'wb').write(whole[:24 + 3 * size + 20])  # three records and part of a fourth
    os.remove(result)
    code, out = run(*want)
    check(code == 0 and len(compiled) == len(first) - 3, f'the rest only: {len(compiled)} of {len(first)}')
    check(vc.read_cache(result) == vc.read_cache(cp) and len(vc.read_cache(result)) == len(first), 'the whole cache, and the checkpoint whole')
    open(cp, 'wb').write(b'BDKC' + struct.pack('<I', 1) + b'uam110-sw8-bnx1\0' + b'x' * 40)
    code, out = run(*want)
    check(code != 0 and open(cp, 'rb').read().endswith(b'x' * 40), "another compiler's checkpoint is refused, not overwritten")

    # without the new options nothing of them: the plain list run gives A's and P's own variants
    code, out = run('--list', lst, '--export-variants', prepare, '--dry-run')
    check(code == 0 and named(lines(prepare), f'vs_{B}') == set(), 'a list alone: its own shaders')
    broken = record[:-4]
    open(lst, 'wb').write(head + struct.pack('<I', len(broken)) + broken)
    try:
        vc.read_layouts(lst)
        check(False, 'a record cut inside its elements is refused')
    except SystemExit:
        pass
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print('variant_cache_cross_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
