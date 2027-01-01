"""How well --res-copies predicts another internal height's variants: a race's list at 720 or 1080 lines against the
installer's set (the recorded list with its docked copies, the predicted pipelines at the 99 % score) without and with
the resolution copies. Stage variants as the console compiles them (the shipped configuration's).
    python tools/res_check.py <the race's pipeline list> [more lists...]
Port 509 (ssasr-nx's eval/res_check.py, 2026-12-02): the base's GLSL folder by default (RES_CHECK_GLSL overrides it);
RES_CHECK_LIST and RES_CHECK_PREDICTED name the installer's recorded list and its predictions."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import deko3d_variant_cache as dvc  # noqa: E402

GLSL = os.environ.get('RES_CHECK_GLSL', os.path.join(ROOT, 'out', 'deko3d_shaders', 'glsl_opt'))
REL = os.environ.get('RES_CHECK_LIST') or sys.exit('res_check: set RES_CHECK_LIST to the installer\'s recorded list')
PRED = os.environ.get('RES_CHECK_PREDICTED') or sys.exit('res_check: set RES_CHECK_PREDICTED to its predicted pipelines')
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


def code_copy(pipes, src=4, dst=6):
    added = []
    for h, sp in pipes:
        new, changed = dict(sp), False
        for k in range(1350, 1356):
            if k in sp:
                v = 0
                for n in range(8):
                    nib = (sp[k] >> (4 * n)) & 15
                    if nib == (8 | src):
                        nib, changed = 8 | dst, True
                    v |= nib << (4 * n)
                new[k] = v
        if changed:
            added.append((h, new))
    return added


base = dvc.read_list(REL, False, (), primary_only=True)
base += code_copy(base)
for line in open(PRED, encoding='utf-8'):
    parts = line.split()
    pairs = [p.partition('=') for p in parts[4:]]
    if float(next(v for k, _, v in pairs if k == 'score')) >= 0.0063:
        base.append(((parts[1], parts[3]), {int(k): int(v) for k, _, v in pairs if k != 'score'}))
B = stage_variants(base)
R = stage_variants([item for _, item in dvc.res_copies(base, False)])
O = stage_variants([item for _, item in dvc.res_copies(base, True)])
print(f'installer set (99 %): {len(B)} stage variants; resolution copies add {len(R - B)}, odd heights {len(O - B - R)} more')
for path in sys.argv[1:]:
    T = stage_variants(dvc.read_list(path, False, (), primary_only=True))
    miss0 = T - B
    miss1 = miss0 - R
    miss2 = miss1 - O
    print(f'{os.path.basename(path)}: {len(T)} stage variants; not in the set: {len(miss0)}; with --res-copies: '
          f'{len(miss1)} ({100 * (len(T) - len(miss1)) / len(T):.1f} % covered); with odd heights: {len(miss2)}')
    for v in list(miss1)[:4]:
        print('   e.g.', v[0], v[1], {k: hex(x) for k, x in v[2] if k in (926, 1350, 1351, 1352, 1353, 1354, 1355, 1401, 1402)})
