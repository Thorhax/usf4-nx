"""Port 1148: the interpolators' locations agree wherever they are written down, and the lean point-sprite geometry shaders write
what the usual ones do.

  1. For every setting of renut_interpolators.h's switches: XenosRecomp's list (shader_recompiler.cpp INTERPOLATORS), the fields of
     both geometry shaders (in and out, all three forms) in the same order, and RENUT_LOCATION_FOG0 / _POINTCOORD the places of
     those two in it (SPIR-V matches the stages by location).
  2. With DXC and SPIRV-Cross at hand (--dxc, --spirv-cross; else skipped, and said): the lean forms' GLSL is the usual ones' less
     the outputs a pixel shader that reads the fog and the point coordinate does not take, for each setting.

    python tools/tests/point_lean_gs_test.py [--dxc dxc.exe] [--spirv-cross spirv-cross.exe]
"""
import argparse
import itertools
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RECOMP = os.path.join(ROOT, 'app/thirdparty/reblue-XenosRecomp/XenosRecomp')
HOST = os.path.join(ROOT, 'app/src/renut_engine/gpu/shaders/host')
SWITCHES = ('RENUT_INTERPOLATOR_POSITION1', 'RENUT_INTERPOLATOR_TANGENT1', 'RENUT_INTERPOLATOR_COLOR2_4')
bad = 0


def check(ok, what):
    global bad
    if not ok:
        bad += 1
        print('FAILED:', what)


def read(path):
    return open(path, encoding='utf-8').read().replace('\r\n', '\n')


def preprocess(text, defines):
    """#if / #ifdef / #ifndef / #elif / #else / #endif over plain names, defined(X), && and !: the lines that stay."""
    defines = dict(defines)
    out, stack = [], []

    def value(e):
        e = re.sub(r'//.*', '', e)
        e = re.sub(r'defined\((\w+)\)', lambda m: str(int(m.group(1) in defines)), e)
        e = re.sub(r'\b[A-Za-z_]\w*', lambda m: str(defines.get(m.group(0), 0)), e)
        return bool(eval(e.replace('&&', ' and ').replace('||', ' or ').replace('!', ' not ').strip()))

    for line in text.split('\n'):
        m = re.match(r'\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b(.*)', line)
        if not m:
            if all(s[0] for s in stack):
                out.append(line)
            continue
        kind, rest = m.groups()
        name = rest.split()[0] if rest.split() else ''
        if kind in ('if', 'ifdef', 'ifndef'):
            v = value(rest) if kind == 'if' else (name in defines) == (kind == 'ifdef')
            stack.append([v, v])
        elif kind == 'endif':
            stack.pop()
        else:
            v = not stack[-1][1] and (kind == 'else' or value(rest))
            stack[-1] = [v, stack[-1][1] or v]
    return '\n'.join(out)


def fields(text, struct):
    """[(semantic, index, location or None)] of a geometry shader's struct, built-ins left out."""
    body = re.search(r'struct ' + struct + r'\s*\{(.*?)\};', text, re.S).group(1)
    out = []
    for loc, count, semantic, index in re.findall(
            r'(?:\[\[vk::location\((\w+)\)\]\]\s*)?float\d?\s+\w+(?:\[(\d+)\])?\s*:\s*([A-Za-z_]+?)(\d*);', body):
        if semantic.startswith('SV_'):
            continue
        for k in range(int(count or 1)):
            out.append((semantic, int(index or 0) + k, loc or None))
    return out


def location(name, on):
    text = read(os.path.join(RECOMP, 'renut_interpolators.h')).replace('\\\n', ' ')
    expr = re.search(r'#define ' + name + r'\s+(.+)', text).group(1)
    return eval(re.sub(r'RENUT_\w+', lambda m: str(on[m.group(0)]), expr))


def glsl_of(args, tmp, stem, on):
    spv, out = os.path.join(tmp, 'g.spv'), os.path.join(tmp, 'g.glsl')
    subprocess.run([args.dxc, '-T', 'gs_6_0', '-E', 'main', '-HV', '2021', '-all-resources-bound', '-Wno-ignored-attributes',
                    '-spirv', '-fvk-use-dx-layout', '-DBANJO_DEKO3D', *[f'-D{k}={v}' for k, v in on.items()],
                    os.path.join(HOST, stem + '.hlsl'), '-Fo', spv], check=True, capture_output=True)
    subprocess.run([args.spirv_cross, spv, '--version', '460', '--vulkan-semantics', '--output', out], check=True,
                   capture_output=True)
    return read(out)


def renamed(lines):
    names = {}
    return [re.sub(r'\b_\d+(?=\b|_unrolled)', lambda m: names.setdefault(m.group(0), f't{len(names)}'), l) for l in lines]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dxc', default=os.path.join(ROOT, 'app/thirdparty/reblue-XenosRecomp/thirdparty/dxc-bin/bin/x64/dxc.exe'))
    ap.add_argument('--spirv-cross', default=os.path.join(ROOT, 'out/deko3d_tools/spirv-cross-build/spirv-cross.exe'))
    args = ap.parse_args()
    recomp = read(os.path.join(RECOMP, 'shader_recompiler.cpp'))
    listed = re.search(r'INTERPOLATORS\[\]\s*=\s*\{(.*?)\n\};', recomp, re.S).group(1)
    settings = [dict(zip(SWITCHES, v)) for v in itertools.product((0, 1), repeat=3)]
    for on in settings:
        order = [(u.upper(), int(i)) for u, i in re.findall(r'\{ DeclUsage::(\w+), (\d+) \}',
                                                           preprocess(listed, dict(on, RENUT_RECOMP=1)))]
        order += [('POINTCOORD', 0), ('POINTSIZE', 0)]  # shader_recompiler.cpp writes these two after the list
        for stem in ('point_sprite_gs', 'rectangle_list_gs'):
            text = read(os.path.join(HOST, stem + '.hlsl'))
            for form, extra in (('usual', {}), ('no clip', {'RENUT_GS_NO_CLIP': 1})):
                p = preprocess(text, dict(on, **extra))
                check([f[:2] for f in fields(p, 'Vertex')] == order, f'{stem} ({form}, {on}): what it takes')
                if extra:
                    check([f[:2] for f in fields(p, 'OutVertex')] == order, f'{stem} ({form}, {on}): what it writes')
        for name, semantic in (('RENUT_LOCATION_FOG0', 'FOG'), ('RENUT_LOCATION_POINTCOORD', 'POINTCOORD')):
            check(location(name, on) == order.index((semantic, 0)), f'{name} with {on}')
        for extra in ({}, {'RENUT_GS_NO_CLIP': 1}):
            p = preprocess(read(os.path.join(HOST, 'point_sprite_gs.hlsl')), dict(on, RENUT_GS_LEAN=1, **extra))
            check([(f[0], f[2]) for f in fields(p, 'OutVertex')] ==
                  [('FOG', 'RENUT_LOCATION_FOG0'), ('POINTCOORD', 'RENUT_LOCATION_POINTCOORD')], f'the lean form {extra}')
    if not (os.path.isfile(args.dxc) and os.path.isfile(args.spirv_cross)):
        print('(no DXC or SPIRV-Cross: the compiled texts were not compared)')
    else:
        with tempfile.TemporaryDirectory() as tmp:
            for on in settings:
                keep = {location('RENUT_LOCATION_FOG0', on), location('RENUT_LOCATION_POINTCOORD', on)}
                for tail in ('', '_noclip'):
                    usual = glsl_of(args, tmp, f'point_sprite{tail}_gs', on).split('\n')
                    lean = glsl_of(args, tmp, f'point_sprite_lean{tail}_gs', on).split('\n')
                    outs = {m.group(2): int(m.group(1)) for l in usual
                            if (m := re.match(r'layout\(location = (\d+)\) out \w+ (\w+)(?:\[\d+\])*;', l))}
                    dropped = [n for n, loc in outs.items() if loc not in keep]
                    rest = [l for l in usual if not any(re.search(r'\b' + n + r'\b', l) for n in dropped)]
                    # inputs only the dropped outputs took
                    used = '\n'.join(l for l in rest if ' in ' not in l)
                    rest = [l for l in rest if not (m := re.match(r'layout\(location = \d+\) in \w+ (\w+)\[', l)) or
                            re.search(r'\b' + m.group(1) + r'\b', used)]
                    check(len(dropped) >= 7 and renamed(rest) == renamed(lean),
                          f'point_sprite_lean{tail}_gs against the usual one, {on}')
    print('point_lean_gs_test:', 'FAILED' if bad else 'ok')
    sys.exit(bad != 0)


if __name__ == '__main__':
    main()
