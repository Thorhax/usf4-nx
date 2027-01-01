#!/usr/bin/env python3
"""ssasr-nx (2026-11-30, the shader census): one live variant of a pixel shader (a variant the console's own cache
holds, tools/deko3d_live_stats.py's rule), written as uam compiles it, with its TGSI (what survives Mesa's front end:
the constants folded, the dead code gone) and an opcode count of it.

    python tools/deko3d_live_variant.py ps_<hash> OUT_DIR [--tree DIR] [--base DIR] [--nth N] [--plain-hi]
        [--scale-guess N] [--spec "id=value,..."]

--tree: the GLSL tree to make the variant from (the constants of the live variant found with --base's text).
Game data: the build tree only.
"""
import argparse
import collections
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deko3d_variant_cache as dvc  # noqa: E402
import deko3d_live_stats as ls  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('shader')
    ap.add_argument('out')
    ap.add_argument('--base', default=os.path.join(ROOT, 'out', 'deko3d_shaders', 'glsl_opt'))
    ap.add_argument('--tree', default=None)
    ap.add_argument('--nth', type=int, default=0)
    ap.add_argument('--plain-hi', action='store_true')
    ap.add_argument('--scale-guess', type=int, default=None)
    ap.add_argument('--spec', default='')
    ap.add_argument('--list', default=os.path.join(ROOT, 'out', 'console_1.0.0', 'pipeline_list.bin'))
    ap.add_argument('--index', default=os.path.join(ROOT, 'out', 'console_1.0.0', 'deko3d_shaders.bin.idx'))
    a = ap.parse_args()
    keys = ls.index_keys(a.index)
    h = a.shader[3:]
    base = open(os.path.join(a.base, a.shader + '.glsl'), 'rb').read().decode('utf-8')  # port 722: bytes as hashed
    bdefaults = dvc.spec_defaults(base)
    tree = open(os.path.join(a.tree or a.base, a.shader + '.glsl'), 'rb').read().decode('utf-8')  # port 722
    tdefaults = dvc.spec_defaults(tree)
    found = []
    for (vs, ps), spec in dvc.read_list(a.list, False):
        if ps != h:
            continue
        vst = open(os.path.join(a.base, f'vs_{vs}.glsl'), 'rb').read().decode('utf-8') if vs != '0000000000000000' else None
        vspec = dvc.stage_spec('ps', spec, vst, base, True)
        key = dvc.fnv1a64(dvc.variant_text(base, dvc.variant_defines(bdefaults, vspec)).encode('utf-8'))
        if key in keys and all(key != k for k, _, _ in found):
            found.append((key, vspec, spec))
    if not found:
        sys.exit(f'{a.shader}: no live variant')
    key, vspec, spec = found[min(a.nth, len(found) - 1)]
    nspec = dict(vspec)
    if a.plain_hi:
        for r in range(8, 16):
            if spec.get(926, 0) >> r & 1:
                nspec[1300 + r], nspec[1316 + r], nspec[1332 + r] = 0x8000, 0x80, 0x80
    if a.scale_guess is not None:
        word = sum((8 | a.scale_guess) << (4 * k) for k in range(8))
        for i in range(6):
            nspec[1350 + i] = word
    nspec.update(ls.parse_spec(a.spec))
    text = dvc.variant_text(tree, dvc.variant_defines(tdefaults, nspec))
    os.makedirs(a.out, exist_ok=True)
    src = os.path.join(a.out, f'{a.shader}_{key:016X}.glsl')
    open(src, 'w', encoding='utf-8', newline='\n').write(text)
    tgsi = src[:-5] + '.tgsi'
    r = subprocess.run([dvc.UAM, '-s', 'frag', '-t', tgsi, '-o', src[:-5] + '.dksh', src], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stdout + r.stderr)
    ops = collections.Counter()
    for line in open(tgsi, encoding='utf-8', errors='replace'):
        m = re.match(r'\s*\d+:\s+([A-Z][A-Z0-9_]*)', line)
        if m:
            ops[m.group(1)] += 1
    print(f'{len(found)} live variants; #{min(a.nth, len(found) - 1)}: {src}')
    print('constants:', ', '.join(f'{k}={v}' for k, v in sorted(nspec.items())))
    print('TGSI opcodes:', sum(ops.values()), ':', ', '.join(f'{k} {v}' for k, v in ops.most_common(30)))


if __name__ == '__main__':
    main()
