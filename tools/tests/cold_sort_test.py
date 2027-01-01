#!/usr/bin/env python3
"""Port 1499: rex/cold_sort.h against libstdc++'s std::sort (the Switch's library): same order, same comparisons in the same order.
Run: python tools/tests/cold_sort_test.py   (needs a g++ of the PC's: devkitPro's msys2 has one)"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
gxx = next((p for p in (shutil.which('g++'), 'C:/devkitPro/msys2/ucrt64/bin/g++.exe', 'C:/devkitPro/msys2/mingw64/bin/g++.exe') if p and os.path.exists(p)), None)
if not gxx: print('cold_sort_test: skipped (no g++)'); sys.exit(0)
env = dict(os.environ, PATH=os.path.dirname(gxx) + os.pathsep + os.environ['PATH'])
with tempfile.TemporaryDirectory() as tmp:
    exe = os.path.join(tmp, 't.exe')
    r = subprocess.run([gxx, '-std=c++20', '-O2', '-static', '-I', os.path.join(ROOT, 'sdk/include'), os.path.join(ROOT, 'tools/tests/cold_sort_test.cpp'), '-o', exe], capture_output=True, text=True, env=env)
    if r.returncode: sys.exit(r.stderr[:4000])
    sys.exit(subprocess.run([exe]).returncode)
