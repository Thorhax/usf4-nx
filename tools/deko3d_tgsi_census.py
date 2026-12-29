#!/usr/bin/env python3
"""ssasr-nx (2026-11-30, the shader census): what survives Mesa's front end in the live specialised pixel shader
variants, across many shaders: uam's TGSI of a sample of them (tools/deko3d_live_stats.py's live rule, the specialised
kinds), its opcodes summed, and a few patterns counted at the GLSL level of the same variants.

    python tools/deko3d_tgsi_census.py OUT_DIR [--sample 300] [--kind specialised|onex|scaled] [--tree DIR] [--seed 1]

Game data: the build tree only.
"""
import argparse
import collections
import concurrent.futures
import os
import random
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deko3d_variant_cache as dvc  # noqa: E402
import deko3d_live_stats as ls  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATTERNS = {
    'size round trip (vec2(uvec2(roundEven(vec2(..)/vec2(..)))))': r'vec2\(uvec2\(roundEven\(vec2\(',
    'half-texel step (vec2(0.5) / ...)': r'vec2\(0\.5\) / vec2\(',
    'scale-code select chain': r'dk_sel\(\(_\d+ == 1u\), 0\.666666686534881591796875',
    'stacked layer floor': r'floor\(_\d+ - 0\.5\)|_\d+ = floor\(_\d+\);',
    'texture()': r'\btexture\(',
    'textureLod()': r'\btextureLod\(',
    'texelFetch()': r'\btexelFetch\(',
    'textureSize()': r'\btextureSize\(',
    'discard': r'\bdiscard;',
    'mix(': r'\bmix\(',
    'exp2(': r'\bexp2\(',
    'pow(': r'\bpow\(',
    'inversesqrt(': r'\binversesqrt\(',
    'dk_sel(': r'\bdk_sel\(',
}


def one(item):
    src, tgsi = item
    r = subprocess.run([dvc.UAM, '-s', 'frag', '-t', tgsi, '-o', tgsi[:-5] + '.dksh', src], capture_output=True, text=True)
    ops = collections.Counter()
    if r.returncode == 0:
        for line in open(tgsi, encoding='utf-8', errors='replace'):
            m = re.match(r'\s*\d+:\s+([A-Z][A-Z0-9_]*)', line)
            if m:
                ops[m.group(1)] += 1
    return src, ops


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('--sample', type=int, default=300)
    ap.add_argument('--kind', default='specialised', choices=['specialised', 'onex', 'scaled'])
    ap.add_argument('--tree', default=os.path.join(ROOT, 'out', 'deko3d_shaders', 'glsl_opt'))
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 4) - 4))
    ap.add_argument('--list', default=os.path.join(ROOT, 'out', 'console_1.0.0', 'pipeline_list.bin'))
    ap.add_argument('--index', default=os.path.join(ROOT, 'out', 'console_1.0.0', 'deko3d_shaders.bin.idx'))
    a = ap.parse_args()
    keys = ls.index_keys(a.index)
    texts = {}
    by_shader = collections.defaultdict(list)
    for (vs, ps), spec in dvc.read_list(a.list, False):
        if ps == '0000000000000000':
            continue
        p = spec.get(926, 0)
        kind = 'generic' if not p else 'onex' if p >> 31 else 'scaled'
        if kind == 'generic' or (a.kind != 'specialised' and kind != a.kind):
            continue
        by_shader[ps].append((vs, spec))
    random.seed(a.seed)
    names = sorted(by_shader)
    random.shuffle(names)
    os.makedirs(a.out, exist_ok=True)
    work, pats = [], collections.Counter()
    for ps in names:
        if len(work) >= a.sample:
            break
        name = f'ps_{ps}'
        p = os.path.join(a.tree, name + '.glsl')
        if not os.path.isfile(p):
            continue
        if name not in texts:
            t = open(p, encoding='utf-8').read()
            texts[name] = (t, dvc.spec_defaults(t))
        t, d = texts[name]
        for vs, spec in by_shader[ps]:
            vp = os.path.join(a.tree, f'vs_{vs}.glsl')
            vst = open(vp, encoding='utf-8').read() if vs != '0000000000000000' and os.path.isfile(vp) else None
            vspec = dvc.stage_spec('ps', spec, vst, t, True)
            text = dvc.variant_text(t, dvc.variant_defines(d, vspec))
            key = dvc.fnv1a64(text.encode('utf-8'))
            if key not in keys:
                continue
            src = os.path.join(a.out, f'{name}_{key:016X}.glsl')
            open(src, 'w', encoding='utf-8', newline='\n').write(text)
            work.append((src, src[:-5] + '.tgsi'))
            for label, rx in PATTERNS.items():
                pats[label] += len(re.findall(rx, t))
            break  # one live variant a shader
    total = collections.Counter()
    per = []
    with concurrent.futures.ThreadPoolExecutor(a.jobs) as ex:
        for src, ops in ex.map(one, work):
            total.update(ops)
            per.append((sum(ops.values()), os.path.basename(src)))
    n = len(work)
    print(f'{n} live {a.kind} variants (one a shader); TGSI opcodes a variant: {sum(total.values()) / max(n, 1):.0f}')
    print('  ' + ', '.join(f'{k} {v / max(n, 1):.1f}' for k, v in total.most_common(32)))
    print('the base GLSL of those shaders, a shader:')
    for label, v in pats.most_common():
        print(f'  {label}: {v / max(n, 1):.1f}')
    per.sort(reverse=True)
    print('largest:', ', '.join(f'{b} ({c})' for c, b in per[:8]))


if __name__ == '__main__':
    main()
