#!/usr/bin/env python3
"""Port 1496: SPIRV-Cross with its join() / statement() made of pieces writes the same GLSL as the one that came (Khronos' commit
of README-renut.md). The other one is given as a folder; with no folder only that the new one runs is looked at.
  python tools/tests/spirv_cross_text_test.py [folder with the old spirv-cross] [folder with .spv files ...]   (clang++ in the PATH)
The shaders are smol-v's collection (thirdparty/reblue-XenosRecomp), and those of the folders given."""
import glob, os, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
files = glob.glob(ROOT + '/app/thirdparty/reblue-XenosRecomp/thirdparty/smol-v/tests/spirv-dumps/**/*.spv', recursive=True)
for d in sys.argv[2:]: files += glob.glob(d + '/*.spv')
with tempfile.TemporaryDirectory() as tmp:
    exes = []
    for n, folder in enumerate([ROOT + '/app/thirdparty/spirv-cross'] + sys.argv[1:2]):
        exes.append('%s/t%d.exe' % (tmp, n))
        r = subprocess.run(['clang++', '-std=c++20', '-O1', '-w', '-static', '-DSPIRV_CROSS_COMPUTE_450=0', '-I', folder, ROOT + '/tools/tests/spirv_cross_text_test.cpp'] + glob.glob(folder + '/spirv_*.cpp') + ['-o', exes[-1]], capture_output=True, text=True)
        if r.returncode: sys.exit(r.stderr[:4000])
    bad = made = size = stopped = 0
    for f in files:  # a program a shader: SPIRV-Cross itself falls over a few of the collection's (both must, then, at the same place)
        r = [subprocess.run([e, f], capture_output=True) for e in exes]
        if any(x.stdout != r[0].stdout or x.returncode != r[0].returncode for x in r): bad += 1; print('DIFFERENT:', f)
        stopped += r[0].returncode != 0; made += r[0].stdout.count(b'\n== made'); size += len(r[0].stdout)
    ok = len(files) > 100 and not bad and made > 300 and stopped < 10
    print('spirv_cross_text_test: %d shaders, %d texts, %d bytes, %d the translator stops at: %s' % (len(files), made, size, stopped, ('the same' if len(exes) > 1 else 'made') if ok else 'FAILED')); sys.exit(not ok)
