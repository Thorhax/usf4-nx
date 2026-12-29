#!/usr/bin/env python3
"""Port 794 (pgr3-nx's GPU round, uam patches 16-18): with the PC tool (tools/deko3d_build_tools.sh: out/deko3d_tools/uam-build/uam.exe)
and a game's shader texts (default: out/deko3d_shaders/glsl_opt, Beautiful Katamari's):

  - patches 16 (the vertex fetch's address and conversions) and 18 (the instruction order) on against off (banjo flags 1073741824 |
    2147483648 and 16777216): tools/nvir_equiv.py says every shader writes the same bits on random inputs, fragment and vertex;
  - patch 18's own check (UAM_SCHED_CHECK): no two instructions that depend on one another change their order;
  - patch 16 never makes a shader longer (DKSH bytes);
  - patch 17: a dFdy reads no constant buffer (the GPU's derivative); with the second flags word's bit 1 (UAM_BANJO_FLAGS2=1, the key
    renut_deko3d_uam_dfdy_exact = false) it multiplies by c0[0] again, as before.

    python tools/tests/uam_pgr3_gpu_round_test.py [GLSL_DIR] [--max N]
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import nvir_equiv as ne  # noqa: E402

UAM = ne.UAM
DEFAULT = 1471
FOLDS_OFF = 1073741824 | 2147483648
SCHED_OFF = 16777216
bad = 0


def check(what, ok):
    global bad
    print('  %s  %s' % ('ok  ' if ok else 'FAIL', what))
    if not ok:
        bad += 1


def dksh(text, stage, flags, extra=None):
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = os.path.join(tmp, 'v.glsl'), os.path.join(tmp, 'v.dksh')
        open(src, 'w', encoding='utf-8', newline='\n').write(text)
        env = dict(os.environ, UAM_BANJO_FLAGS=str(flags), **(extra or {}))
        r = subprocess.run([UAM, '-s', stage, '-o', dst, src], capture_output=True, text=True, env=env)
        if r.returncode or not os.path.isfile(dst):
            raise RuntimeError('uam failed: ' + (r.stderr or r.stdout)[-300:])
        return open(dst, 'rb').read(), r.stdout + r.stderr


def main():
    if not os.path.isfile(UAM):
        print('        (no uam.exe: tools/deko3d_build_tools.sh first)')
        return 0
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    most = int(sys.argv[sys.argv.index('--max') + 1]) if '--max' in sys.argv else 1000
    folder = args[0] if args and os.path.isdir(args[0]) else os.path.join(ROOT, 'out', 'deko3d_shaders', 'glsl_opt')

    # patch 17, on its own text
    text = ('#version 460\nlayout(location = 0) in vec4 v;\nlayout(location = 0) out vec4 o;\n'
            'void main() { o = vec4(dFdy(v.x), dFdx(v.y), dFdy(v.z * v.w), 1.0); }\n')
    ir_new = ne.ir_of(text, 'frag', DEFAULT)
    env_old = dict(os.environ)
    os.environ['UAM_BANJO_FLAGS2'] = '1'
    try:
        ir_old = ne.ir_of(text, 'frag', DEFAULT)
    finally:
        os.environ.clear()
        os.environ.update(env_old)
    reads = lambda ir: len(re.findall(r'\bc0\[', ir))
    check('patch 17: dFdy reads no constant buffer (%d reads), the old form multiplies by c0[0] (%d reads)' % (reads(ir_new), reads(ir_old)),
          reads(ir_new) == 0 and reads(ir_old) > 0)

    if not os.path.isdir(folder):
        print('        (no shader texts in %s: patches 16 and 18 not compared)' % folder)
        return 0
    names = sorted(n for n in os.listdir(folder) if n.endswith('.glsl'))[:most]
    same = differ = failed = longer = shorter = wrong_order = scheduled = 0
    for n in names:
        stage = 'frag' if n.startswith('ps_') else 'vert'
        text = open(os.path.join(folder, n), encoding='utf-8').read()
        try:
            ok, why = ne.compare_texts(text, text, stage, 1024, DEFAULT, DEFAULT | FOLDS_OFF | SCHED_OFF)
        except Exception as e:  # a shader the checker cannot run (loops): left out, counted
            failed += 1
            continue
        if ok:
            same += 1
        else:
            differ += 1
            print('        %s: %s' % (n, why))
        on, log = dksh(text, stage, DEFAULT, {'UAM_SCHED_CHECK': '1'})
        off, _ = dksh(text, stage, DEFAULT | FOLDS_OFF)
        longer += len(on) > len(off)
        shorter += len(on) < len(off)
        for m in re.finditer(r'SCHED (\d+) instructions, (\d+) wrong', log):
            scheduled += 1
            wrong_order += int(m.group(2))
    print('        %d shaders: %d the same, %d differ, %d the checker cannot run; with patch 16 %d shorter, %d longer; %d stretches '
          'scheduled, %d pairs out of order' % (len(names), same, differ, failed, shorter, longer, scheduled, wrong_order))
    check('patches 16 and 18 on against off: the same bits in every shader the checker runs', differ == 0 and same > 0)
    check('patch 18 keeps every dependence in order', scheduled > 0 and wrong_order == 0)
    check('patch 16 makes no shader longer', longer == 0)
    return 0


main()
print('ALL OK' if not bad else 'FAILED: %d' % bad)
sys.exit(1 if bad else 0)
