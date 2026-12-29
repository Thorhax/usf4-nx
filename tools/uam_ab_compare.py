#!/usr/bin/env python3
"""pgr3-nx (2026-12-01): two builds of uam on the same shaders, their DKSH compared byte for byte (a compiler fix that
must not change what the compiler gives where it already worked). Each GLSL file (and any extra variant texts) is
compiled by both with a time limit; the report says per file: same, different, or how each failed.

  python tools/uam_ab_compare.py OLD_UAM NEW_UAM GLSL_DIR [--extra FILE.glsl ...] [--jobs 8] [--timeout 600]

Port 1207 (2026-12-26): --flags-a / --flags-b and --flags2-a / --flags2-b give each side its UAM_BANJO_FLAGS and
UAM_BANJO_FLAGS2 (one compiler against itself with a patch undone); --hazards also asks tools/uam_hazards.py whether each
side's code waits for every result; --equal (numpy) runs both sides' final code of each differing shader on random inputs
(tools/nvir_equiv.py) and says whether they give the same bits.
"""
import argparse
import concurrent.futures
import os
import subprocess
import sys
import tempfile


def compile_one(uam, src, stage, timeout, flags=None, flags2=None):
    env = dict(os.environ)
    if flags is not None:
        env['UAM_BANJO_FLAGS'] = str(flags)
    if flags2 is not None:
        env['UAM_BANJO_FLAGS2'] = str(flags2)
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, 'v.dksh')
        try:
            r = subprocess.run([uam, '-s', stage, '-o', out, src], capture_output=True, text=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            return None, 'timeout'
        if r.returncode != 0 or not os.path.isfile(out):
            return None, f'failed (exit {r.returncode})'
        return open(out, 'rb').read(), ''


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('old')
    ap.add_argument('new')
    ap.add_argument('glsl')
    ap.add_argument('--extra', action='append', default=[])
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--timeout', type=int, default=600)
    for side in 'ab':
        ap.add_argument('--flags-' + side, type=int)
        ap.add_argument('--flags2-' + side, type=int)
    ap.add_argument('--hazards', action='store_true')
    ap.add_argument('--equal', action='store_true')
    a = ap.parse_args()
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if a.hazards:
        import uam_hazards
    if a.equal:
        import nvir_equiv
    files = sorted(os.path.join(a.glsl, f) for f in os.listdir(a.glsl) if f.endswith('.glsl')) + a.extra

    def job(src):
        name = os.path.basename(src)
        stage = 'vert' if name.startswith('vs_') else 'frag'
        old, why_old = compile_one(a.old, src, stage, a.timeout, a.flags_a, a.flags2_a)
        new, why_new = compile_one(a.new, src, stage, a.timeout, a.flags_b, a.flags2_b)
        if old is not None and new is not None:
            what = 'same' if old == new else 'DIFFERENT'
            if a.equal and old != new:
                text = open(src, encoding='utf-8').read()
                try:
                    equal, _ = nvir_equiv.compare_texts(text, text, stage, 2048, a.flags_a, a.flags_b, a.flags2_a, a.flags2_b,
                                                        a.old, a.new)
                    what += ', the same results' if equal else ', OTHER RESULTS'
                except RuntimeError as e:  # (an instruction the tool does not know)
                    what += ', not compared: ' + str(e)[:60]
            if a.hazards:
                for side, blob in (('old', old), ('new', new)):
                    if uam_hazards.check(blob)[0]:
                        what += f', HAZARDS in the {side} code'
            return name, what
        return name, f'old {why_old or "ok"}, new {why_new or "ok"}'

    counts = {}
    with concurrent.futures.ThreadPoolExecutor(a.jobs) as ex:
        for name, what in ex.map(job, files):
            counts[what] = counts.get(what, 0) + 1
            if what != 'same':
                print(f'{name}: {what}', flush=True)
    print(f'uam_ab_compare: {len(files)} files: ' + ', '.join(f'{v} {k}' for k, v in sorted(counts.items())))


if __name__ == '__main__':
    main()
