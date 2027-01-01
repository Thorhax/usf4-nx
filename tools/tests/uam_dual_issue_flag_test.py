#!/usr/bin/env python3
"""Port 567: uam's banjo flag 268435456 (banjo_deko3d_uam_dual_issue_pass = false) skips PostRADualIssue on Maxwell.

Every GLSL file in a folder (vs_*.glsl / ps_*.glsl, as tools/deko3d_package_extract.py writes them) is compiled by the
PC uam twice, with the default flags (1471) and with the flag added: both must compile, and the run says how many DKSH
files differ (the pass only reorders, so a difference is an order, not a result: uam prints its IR before register
allocation, so tools/nvir_equiv.py cannot see this pass) and the two compile times (the PC's, a guide only).

    python tools/tests/uam_dual_issue_flag_test.py <glsl folder> [--every N]
Build the PC uam first: ninja -C out/deko3d_tools/uam-build uam_tool (clang64's bin on PATH).
"""
import argparse
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UAM = os.path.join(ROOT, 'out', 'deko3d_tools', 'uam-build', 'uam.exe')
DEFAULT_FLAGS = 1471
SKIP_FLAG = 268435456


def compile_one(src, stage, flags, out):
    env = dict(os.environ, UAM_BANJO_FLAGS=str(flags))
    t0 = time.perf_counter()
    r = subprocess.run([UAM, '-s', stage, '-o', out, src], capture_output=True, text=True, env=env)
    dt = time.perf_counter() - t0
    ok = r.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 0
    return ok, dt, (r.stderr or r.stdout)[-300:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('folder')
    ap.add_argument('--every', type=int, default=1)
    a = ap.parse_args()
    if not os.path.isfile(UAM):
        sys.exit('no PC uam at ' + UAM)
    files = sorted(f for f in os.listdir(a.folder) if f.endswith('.glsl') and f[:3] in ('vs_', 'ps_'))[::a.every]
    if not files:
        sys.exit('no vs_/ps_ GLSL files in ' + a.folder)
    failures, differ, t_on, t_off = 0, 0, 0.0, 0.0
    with tempfile.TemporaryDirectory() as tmp:
        for name in files:
            src = os.path.abspath(os.path.join(a.folder, name))
            stage = 'vert' if name.startswith('vs_') else 'frag'
            on, off = os.path.join(tmp, 'on.dksh'), os.path.join(tmp, 'off.dksh')
            ok_on, dt_on, log_on = compile_one(src, stage, DEFAULT_FLAGS, on)
            ok_off, dt_off, log_off = compile_one(src, stage, DEFAULT_FLAGS | SKIP_FLAG, off)
            t_on += dt_on
            t_off += dt_off
            if ok_on != ok_off:
                failures += 1
                print('FAIL: %s compiles %s with the pass and %s without: %s' %
                      (name, ok_on, ok_off, log_off if ok_on else log_on))
                continue
            if not ok_on:
                continue  # neither compiles (not this flag's doing)
            if open(on, 'rb').read() != open(off, 'rb').read():
                differ += 1
            os.remove(on)
            os.remove(off)
    print('uam_dual_issue_flag_test: %s: %d shaders, %d with another instruction order, compile %.1f s with the pass, '
          '%.1f s without (PC)' % ('FAILED' if failures else 'all pass', len(files), differ, t_on, t_off))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
