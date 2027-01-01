#!/usr/bin/env python3
"""ssasr-nx (2026-11-30, the shader census): what uam makes of a GLSL change on the variants the console actually runs.

tools/deko3d_shader_stats.py measures every variant tools/deko3d_variant_cache.py makes from a pipeline list, and that
tool deliberately makes more than the console draws with (the generic pipelines, the GPU rounds' A/B off halves, alpha
and plain-fetch guesses: for the installer's cache), so its per-shader means lean on the heavy generic variants. Here
only the live ones count: a variant whose key (FNV-1a 64 of its text from the BASE tree) is in the console's own cache
index. Each live variant is then made from the NEW tree with the same constants (plus --spec: the new constants a
change declares, as a draw would set them), and both are compiled by the PC build of uam.

    python tools/deko3d_live_stats.py --base out/deko3d_shaders/glsl_opt --new DIR [--shaders ps_A,ps_B | --all]
        [--spec "1312=32768,1353=2290649224"] [--plain-hi] [--list out/console_1.0.0/pipeline_list.bin]
        [--index out/console_1.0.0/deko3d_shaders.bin.idx] [--jobs N]

--plain-hi: for each live variant whose 926 says fetch constant r (8-15) is plain, the words a draw would give it
(1300 + r = 0x8000, 1316 + r = 0x80, 1332 + r = 0x80): exact for those draws. --scale-guess N: the scale codes of
every fetch 0-15 known as N (1350-1355; a guess: the console's version 8 lists give the real ones).
Game data: the build tree only.
"""
import argparse
import collections
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deko3d_variant_cache as dvc  # noqa: E402
import deko3d_shader_stats as st  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def index_keys(path):
    data = open(path, 'rb').read()
    head = struct.Struct('<4sI16sQQQQQQII')
    count = head.unpack_from(data, 0)[4]
    return {struct.unpack_from('<Q', data, head.size + 16 * i)[0] for i in range(count)}


def parse_spec(text):
    out = {}
    for item in (text or '').split(','):
        if '=' in item:
            k, v = item.split('=')
            out[int(k)] = int(v, 0)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=os.path.join(ROOT, 'out', 'deko3d_shaders', 'glsl_opt'))
    ap.add_argument('--new', required=True)
    ap.add_argument('--shaders', default='')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--spec', default='')
    ap.add_argument('--plain-hi', action='store_true')
    ap.add_argument('--scale-guess', type=int, default=None)
    ap.add_argument('--list', default=os.path.join(ROOT, 'out', 'console_1.0.0', 'pipeline_list.bin'))
    ap.add_argument('--index', default=os.path.join(ROOT, 'out', 'console_1.0.0', 'deko3d_shaders.bin.idx'))
    ap.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 4) - 4))
    ap.add_argument('--json', default='')
    ap.add_argument('--kind', default='all', choices=['all', 'specialised', 'scaled', 'onex', 'generic'],
                    help="the live variants to count: all; specialised (926 recorded); scaled (926 recorded without "
                         "bit 31: a draw not at 1x, as 612 / 837 lines are); onex (926 bit 31: a 1x draw); generic "
                         "(no 926: the fallbacks a draw uses while its own variant compiles)")
    a = ap.parse_args()
    keys = index_keys(a.index)
    want = {s.strip() for s in a.shaders.split(',') if s.strip()}
    extra = parse_spec(a.spec)
    base_texts, new_texts = {}, {}

    def text_of(tree, cache, name):
        if name not in cache:
            p = os.path.join(tree, name + '.glsl')
            t = open(p, encoding='utf-8').read() if os.path.isfile(p) else None
            cache[name] = (t, dvc.spec_defaults(t)) if t else None
        return cache[name]

    base_v, new_v = collections.defaultdict(list), collections.defaultdict(list)
    seen = set()
    for (vs, ps), spec in dvc.read_list(a.list, False):
        for prefix, h in (('ps', ps),):
            if h == '0000000000000000':
                continue
            name = f'{prefix}_{h}'
            if want and name not in want:
                continue
            if not want and not a.all:
                continue
            b = text_of(a.base, base_texts, name)
            n = text_of(a.new, new_texts, name)
            if not b or not n:
                continue
            vst = text_of(a.base, base_texts, f'vs_{vs}') if vs != '0000000000000000' else None
            vspec = dvc.stage_spec(prefix, spec, vst[0] if vst else None, b[0], True)
            bdef = dvc.variant_defines(b[1], vspec)
            btext = dvc.variant_text(b[0], bdef).encode('utf-8')
            bkey = dvc.fnv1a64(btext)
            if bkey not in keys or (name, bkey) in seen:
                continue
            p926 = spec.get(926, 0)
            kind = 'generic' if not p926 else 'onex' if p926 >> 31 else 'scaled'
            if a.kind != 'all' and not (a.kind == kind or (a.kind == 'specialised' and kind != 'generic')):
                continue
            seen.add((name, bkey))
            nspec = dict(vspec)
            if a.plain_hi:
                plain = spec.get(926, 0)
                for r in range(8, 16):
                    if plain >> r & 1:
                        nspec[1300 + r] = 0x8000
                        nspec[1316 + r] = 0x80
                        nspec[1332 + r] = 0x80
            if a.scale_guess is not None:
                code = 8 | a.scale_guess
                word = sum(code << (4 * k) for k in range(8))
                for i in range(6):
                    nspec[1350 + i] = word
            nspec.update(extra)
            ndef = dvc.variant_defines(n[1], nspec)
            ntext = dvc.variant_text(n[0], ndef).encode('utf-8')
            base_v[(prefix, h)].append((bkey, 'frag', btext))
            new_v[(prefix, h)].append((dvc.fnv1a64(ntext), 'frag', ntext))
    st.TABLE = st.opcode_table()  # what deko3d_shader_stats.py's main sets for its compile step
    cache = {}
    if os.path.isfile(st.CACHE):
        c = json.load(open(st.CACHE, encoding='utf-8'))
        if c.get('version') == st.CACHE_VERSION:
            cache = c['entries']
    before = st.measure(base_v, a.jobs, cache)
    after = st.measure(new_v, a.jobs, cache)
    json.dump({'version': st.CACHE_VERSION, 'entries': cache}, open(st.CACHE + '.tmp', 'w', encoding='utf-8'))
    os.replace(st.CACHE + '.tmp', st.CACHE)
    tot_b = tot_a = 0.0
    rows = []
    for k in sorted(before, key=lambda k: -before[k]['instr']):
        if k not in after:
            continue
        b, n = before[k], after[k]
        tot_b += b['instr'] * b['variants']
        tot_a += n['instr'] * n['variants']
        rows.append((k, b, n))
    for k, b, n in rows[:40]:
        print(f'  {k}  {b["variants"]:3} live  {b["instr"]:7.0f} -> {n["instr"]:7.0f} instr ({100.0 * (n["instr"] - b["instr"]) / max(b["instr"], 1):+5.1f} %)'
              f'  GPRs {b["gprs"]} -> {n["gprs"]}  tex {b["classes"].get("tex", 0):.0f} -> {n["classes"].get("tex", 0):.0f}')
    print(f'live variants: {sum(b["variants"] for _, b, _ in rows)} of {len(rows)} shaders; instructions '
          f'{tot_b:,.0f} -> {tot_a:,.0f} ({100.0 * (tot_a - tot_b) / max(tot_b, 1):+.1f} %), unweighted by GPU time')
    if a.json:
        json.dump({k: {'before': b, 'after': n} for k, b, n in rows}, open(a.json, 'w'), indent=1)


if __name__ == '__main__':
    main()
