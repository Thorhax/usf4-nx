#!/usr/bin/env python3
"""Port 1493: rex/made_at_start.h: the same values at the same places, and no byte of the table in the program.
Run: python tools/tests/made_at_start_test.py   (needs a g++ or clang++ of the PC's: devkitPro's msys2 has one)"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
cxx = next((p for p in (shutil.which('g++'), 'C:/devkitPro/msys2/ucrt64/bin/g++.exe', 'C:/devkitPro/msys2/mingw64/bin/g++.exe', shutil.which('clang++'), 'C:/devkitPro/msys2/clang64/bin/clang++.exe') if p and os.path.exists(p)), None)
if not cxx: print('made_at_start_test: skipped (no compiler)'); sys.exit(0)
env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
inc = ['-std=c++20', '-O2', '-I', os.path.join(ROOT, 'sdk/include')]
with tempfile.TemporaryDirectory() as tmp:
    exe = os.path.join(tmp, 't.exe')
    r = subprocess.run([cxx] + inc + ['-static', os.path.join(ROOT, 'tools/tests/made_at_start_test.cpp'), '-o', exe], capture_output=True, text=True, env=env)
    if r.returncode: sys.exit(r.stderr[:4000])
    if subprocess.run([exe]).returncode: sys.exit(1)
    # an object with one 256 KB table of each kind: the plain one is in it, the other is not
    for made in (0, 1):
        src = os.path.join(tmp, 's%d.cpp' % made)
        open(src, 'w').write('#include <rex/made_at_start.h>\nstruct E { unsigned long long f = ~0ull; unsigned long long z[7] = {}; };\n%s g_t[4096];\n' % ('rex::MadeAtStart<E>' if made else 'E'))
        r = subprocess.run([cxx] + inc + ['-c', src, '-o', src + '.o'], capture_output=True, text=True, env=env)
        if r.returncode: sys.exit(r.stderr[:4000])
        size = os.path.getsize(src + '.o')
        if (size < 262144) != bool(made): sys.exit('made_at_start_test: FAILED, an object of %d bytes (made %d)' % (size, made))
print('made_at_start_test: the table is not in the program: ok')
