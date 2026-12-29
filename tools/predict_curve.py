"""How much of the whole game's stage variants a short sample plus tools/deko3d_variant_predict.py covers.
    python tools/predict_curve.py --sample LIST --truth LIST [--truth LIST] [--states N] [--neighbours K] [--extra]
Stage variants as the console compiles them (stage_spec, the shader's declared constants that differ from default).
Port 509 (ssasr-nx's eval/predict_curve.py, 2026-12-02): the base's folders by default; PREDICT_GLSL and PREDICT_TABLE
override them (docs/shader-variant-predictor.md, Part 1 step 3)."""
import argparse
import collections
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import deko3d_variant_cache as dvc  # noqa: E402
import deko3d_variant_predict as vp  # noqa: E402

GLSL = os.environ.get('PREDICT_GLSL', os.path.join(ROOT, 'out', 'deko3d_shaders', 'glsl_opt'))
TABLE = os.environ.get('PREDICT_TABLE', os.path.join(ROOT, 'out', 'deko3d_shaders', 'shader_cache_deko3d.cpp'))
ap = argparse.ArgumentParser()
ap.add_argument('--sample', action='append', required=True)
ap.add_argument('--truth', action='append', required=True)
ap.add_argument('--states', type=int, default=2)
ap.add_argument('--neighbours', type=int, default=10)
ap.add_argument('--extra', action='store_true')
ap.add_argument('--vs-groups', type=int, default=24)
ap.add_argument('--global-count', type=int, default=8)
ap.add_argument('--no-twins', action='store_true', help='without port 1983 (one word changed)')
ap.add_argument('--part', type=float, default=0.0,
                help='only the first part (0 to 1) of the sample lists: a recording against itself (--truth the same list)')
a = ap.parse_args()
glsl = {}


def shader(prefix, h):
    k = (prefix, h)
    if k not in glsl:
        p = os.path.join(GLSL, f'{prefix}_{h}.glsl')
        t = open(p, 'rb').read().decode('utf-8') if os.path.isfile(p) else None
        glsl[k] = (t, dvc.spec_defaults(t)) if t is not None else None
    return glsl[k]


def stage_variants(pipes):
    out = set()
    for (vs, ps), spec in pipes:
        vsh = shader('vs', vs)
        no_ps = ps == '0' * 16
        psh = None if no_ps else shader('ps', ps)
        for prefix, h in (('vs', vs), ('ps', ps)):
            sh = vsh if prefix == 'vs' else psh
            if h == '0' * 16 or sh is None:
                continue
            ss = dvc.stage_spec(prefix, spec, vsh[0] if vsh else None, psh[0] if psh else None, not no_ps)
            out.add((prefix, h, tuple((cid, ss[cid]) for cid, d in sh[1] if cid in ss and ss[cid] != d)))
    return out


sample = [p for path in a.sample for p in dvc.read_list(path, False, (), primary_only=True)]
if a.part:
    sample = sample[:int(len(sample) * a.part)]
truth = [p for path in a.truth for p in dvc.read_list(path, False, (), primary_only=True)]
pr = vp.Predictor(vp.read_table(TABLE), GLSL, a.neighbours, vs_groups=a.vs_groups)
pr.global_count = a.global_count
pr.fit(sample)
pred = pr.predict(True)
if not a.no_twins:
    pred += pr.predict_twins(sample, pred)
S, T = stage_variants(sample), stage_variants(truth)
score = {}
for h, spec, sc in pred:
    for v in stage_variants([(h, spec)]):
        if v not in S and sc > score.get(v, -1):
            score[v] = sc
need = T - S
base = len(T & S)
print(f'sample: {len(sample)} records, {len(S)} stage variants ({len({v[1] for v in S if v[0] == "ps"})} pixel shaders); '
      f'truth {len(T)} stage variants, the sample has {base} ({100 * base / len(T):.1f} %)')
print(f'predicted: {len(pred)} pipelines, {len(score)} new stage variants; the most they reach: '
      f'{100 * (base + len(need & set(score))) / len(T):.1f} % of the whole game')
order = sorted(score.items(), key=lambda x: -x[1])
got = 0
targets = [0.80, 0.85, 0.90, 0.92, 0.95, 0.97, 0.99]
ti = 0
KB = 15.2
for i, (v, sc) in enumerate(order, 1):
    got += v in need
    while ti < len(targets) and (base + got) / len(T) >= targets[ti]:
        print(f'  {100 * targets[ti]:.0f} % of the whole game: {i} predicted stage variants '
              f'({i * KB / 1024:.0f} MB on the card), score >= {sc:.4f}')
        ti += 1
for t_ in targets[ti:]:
    print(f'  {100 * t_:.0f} %: not reached')
