#!/usr/bin/env python3
"""renut-ultimate (2026-12-18): uam's colour-output check after register allocation (nv50_ir_peephole.cpp
banjoFinalOutputsClobbered, nv50_ir.cpp, compiler_iface.cpp CompileBest), on a port's own pixel shaders (no game shader
is kept in this repository: give the GLSL folder a port's tools/deko3d_shaders.py made, e.g. out/deko3d_shaders/glsl_opt).

  python tools/tests/uam_final_check_test.py UAM_EXE GLSL_DIR [--jobs 8] [--limit N]

Each ps_*.glsl is compiled with the pressure passes on (flags 1471 + 2048 + 8192 + 65536; above 56 registers the rescue
adds rematerialisation, the texture sinks and PressureHoist):
  1. as shipped: the check must find nothing (UAM_FINAL_CHECK prints none), and turning it off (flags2 4) must give the
     same bytes: the check changes no shader that was right;
  2. with UAM_TEST_HOIST_FIXED (PressureHoist's and PressureSink's fixed-register guards taken away, as in the uam the
     user's report came from): every shader whose colour output is then overwritten (check off) must, with the check on,
     come out as the compile without the pressure passes (flags 1471), byte for byte, when it was the shader's first
     compile (uam says "compiled without them"). When only a later try was overwritten (compiler_iface.cpp ChooseBest's
     drops, TryRescue's sets), the check throws that try away and the first compile stays: the bytes as shipped.
Exit 0 when both hold. Part 2 reports how many shaders the missing guards broke; 0 there proves nothing about the check
(those shaders never take that path), so the test says so.
"""
import argparse
import concurrent.futures
import os
import subprocess
import sys
import tempfile

PRESSURE = str(1471 | 2048 | 8192 | 65536)


def compile_ps(uam, src, env_add):
    env = dict(os.environ)
    for k in ('UAM_TEST_HOIST_FIXED', 'UAM_FINAL_CHECK', 'UAM_BANJO_FLAGS', 'UAM_BANJO_FLAGS2'):
        env.pop(k, None)
    env['UAM_FINAL_CHECK'] = '1'
    env.update(env_add)
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, 'o.dksh')
        r = subprocess.run([uam, '-s', 'frag', '-o', out, src], env=env, capture_output=True, text=True, timeout=900)
        blob = open(out, 'rb').read() if r.returncode == 0 and os.path.isfile(out) else None
    said = r.stdout + r.stderr
    return blob, said.count('UAM_FINAL_CHECK:'), 'compiled without them' in said


def one(uam, src):
    on, on_hits, _ = compile_ps(uam, src, {'UAM_BANJO_FLAGS': PRESSURE})
    off, _, _ = compile_ps(uam, src, {'UAM_BANJO_FLAGS': PRESSURE, 'UAM_BANJO_FLAGS2': '4'})
    bug, bug_hits, _ = compile_ps(uam, src, {'UAM_BANJO_FLAGS': PRESSURE, 'UAM_BANJO_FLAGS2': '4', 'UAM_TEST_HOIST_FIXED': '1'})
    fixed = want = None
    first = False
    if bug_hits:
        fixed, _, first = compile_ps(uam, src, {'UAM_BANJO_FLAGS': PRESSURE, 'UAM_TEST_HOIST_FIXED': '1'})
        want = compile_ps(uam, src, {'UAM_BANJO_FLAGS': '1471'})[0] if first else on
    return os.path.basename(src), on, on_hits, off, bug_hits, fixed, want, first


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('uam')
    ap.add_argument('glsl')
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    a.uam = os.path.abspath(a.uam)  # Windows starts no relative path written with '/'
    if not os.path.isfile(a.uam):
        sys.exit('uam_final_check_test: no uam at ' + a.uam)
    files = sorted(os.path.join(a.glsl, f) for f in os.listdir(a.glsl) if f.startswith('ps_') and f.endswith('.glsl'))
    if a.limit:
        files = files[:a.limit]
    if not files:
        sys.exit('uam_final_check_test: no ps_*.glsl in ' + a.glsl)
    bad = []
    broken = plain_ok = try_ok = 0
    with concurrent.futures.ThreadPoolExecutor(a.jobs) as ex:
        for name, on, on_hits, off, bug_hits, fixed, want, first in ex.map(lambda s: one(a.uam, s), files):
            if on is None:
                bad.append('%s: failed to compile as shipped' % name)
            elif on_hits:
                bad.append('%s: %d colour-output overwrites as shipped' % (name, on_hits))
            elif off != on:
                bad.append('%s: the check changed a shader that was right' % name)
            if bug_hits:
                broken += 1
                if fixed is None or fixed != want:
                    bad.append('%s: guards away, %d overwrites, and the check did not give the %s' % (
                        name, bug_hits, 'plain compile' if first else 'compile as shipped'))
                elif first:
                    plain_ok += 1
                else:
                    try_ok += 1
    print('%d pixel shaders; as shipped: no overwrites, the check changes nothing: %s' % (
        len(files), 'yes' if not any('shipped' in b or 'right' in b for b in bad) else 'NO'))
    print('guards taken away: %d shaders overwritten, %d of them compiled without the pressure passes by the check, '
          '%d with the overwritten try thrown away' % (broken, plain_ok, try_ok))
    if not broken:
        print('(no shader here takes the overwriting path: part 2 is not shown by this set)')
    for b in bad:
        print('FAIL ' + b)
    print('OK' if not bad else 'FAILED')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
