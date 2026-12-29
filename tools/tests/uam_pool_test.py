#!/usr/bin/env python3
"""Port 1186 (mf2_nx, MasaGratoR): uam's pools change where nv50_ir's objects are, never the code it makes.

    python tools/tests/uam_pool_test.py OLD_UAM [NEW_UAM] [GLSL_FOLDER]

OLD_UAM: a uam built without the pool (-DNV50_IR_NO_POOL, or from before the port). Compiles every shader of
out/deko3d_shaders/glsl_opt (names vs_*, ps_*) with both and compares the DKSH bytes. (The pool alone: uam_pool_test.cpp.)
"""
import concurrent.futures
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXE = '.exe' if os.name == 'nt' else ''


def compile_one(uam, src, out):
    stage = 'frag' if os.path.basename(src).startswith('ps_') else 'vert'
    r = subprocess.run([uam, '-s', stage, '-o', out, src], capture_output=True, text=True)
    if r.returncode:
        return None, r.stderr[:200]
    with open(out, 'rb') as f:
        return f.read(), ''


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    old = os.path.abspath(sys.argv[1])
    new = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, 'out', 'deko3d_tools', 'uam-build', 'uam' + EXE)
    new = os.path.abspath(new)
    folder = sys.argv[3] if len(sys.argv) > 3 else os.path.join(ROOT, 'out', 'deko3d_shaders', 'glsl_opt')
    names = sorted(n for n in os.listdir(folder) if n.endswith('.glsl') and n[:3] in ('vs_', 'ps_'))
    same = differ = failed = 0
    with tempfile.TemporaryDirectory() as tmp, concurrent.futures.ThreadPoolExecutor(8) as pool:
        def both(n):
            src = os.path.join(folder, n)
            return n, compile_one(old, src, os.path.join(tmp, n + '.a')), compile_one(new, src, os.path.join(tmp, n + '.b'))
        for n, (a, ea), (b, eb) in pool.map(both, names):
            if a is None and b is None:
                failed += 1
            elif a == b:
                same += 1
            else:
                differ += 1
                print(f'DIFFERENT: {n} {ea} {eb}')
    ok = differ == 0 and same > 0
    print(f'uam_pool_test: {same} shaders the same, {differ} different, {failed} neither compiles: {"OK" if ok else "FAILED"}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
