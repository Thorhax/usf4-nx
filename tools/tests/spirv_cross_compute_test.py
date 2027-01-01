#!/usr/bin/env python3
"""Port 1496: SPIRV-Cross with its options and its stage as constants (SPIRV_CROSS_COMPUTE_450, thirdparty/spirv-cross/spirv_common.hpp)
makes the same GLSL, slots and errors of compute shaders as the one that reads them at run time.
  python tools/tests/spirv_cross_compute_test.py [Lossless.dll] [folder with .spv files ...]      (clang++ in the PATH)
Without a DLL of your own: the compute shaders of smol-v's collection (thirdparty/reblue-XenosRecomp) and damaged copies of them.
Both are built with clang's address sanitizer: SPIRV-Cross looks an id up without asking whether the module has so many, so a
damaged module can make it read past its table, constants or not. A case the usual SPIRV-Cross does not get through says
nothing and is only counted; every other one must come out the same."""
import glob, os, re, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
A = ROOT + '/app'; L = A + '/thirdparty/lsfg-deko3d'; X = A + '/thirdparty/spirv-cross'; B = A + '/src/renut_engine/gpu/backend'
files = []
for a in sys.argv[1:]: files += glob.glob(a + '/*.spv') if os.path.isdir(a) else [a]
collection = sorted(glob.glob(A + '/thirdparty/reblue-XenosRecomp/thirdparty/smol-v/tests/spirv-dumps/**/*.spv', recursive=True))

def compute(path):
    """Whether the module's entry point is a compute shader's (OpEntryPoint's first word: 5)."""
    b = open(path, 'rb').read(); w = [int.from_bytes(b[i:i + 4], 'little') for i in range(0, len(b) // 4 * 4, 4)]; i = 5
    while i < len(w) and w[i] >> 16:
        if w[i] & 0xffff == 15: return w[i + 1] == 5
        i += w[i] >> 16
    return False

cases = [(f, 12) for f in files if not f.endswith('.spv')] + [(f, 20) for f in files + collection if f.endswith('.spv') and compute(f)]
cases += [(f, 0) for f in [f for f in collection if not compute(f)][:20]]  # (another stage: refused before SPIRV-Cross sees it)

def run(exe, f, damaged):
    """{case: its text, or None where the program fell over}"""
    out = {}; first = 0
    while True:
        r = subprocess.run([exe, f, str(first), str(damaged)], capture_output=True)
        parts = re.split(rb'^== (?:case|end) (\d+)\r?\n', r.stdout, flags=re.M)
        for number, text in zip(parts[1::2], parts[2::2]): out[int(number)] = text
        if r.returncode in (0, 2, 3): out['how'] = r.returncode, parts[0]; return out
        if len(parts) < 3: sys.exit('%s: no case at all, %s' % (f, r.stderr[-400:]))
        last = int(parts[-2]); out[last] = None; first = last + 1

with tempfile.TemporaryDirectory() as tmp:
    exes = [os.environ.get('SPIRV_CROSS_TEST_KEEP', tmp) + '/a%d.exe' % flag for flag in (0, 1)]
    src = [ROOT + '/tools/tests/spirv_cross_compute_test.cpp', B + '/lsfg_dxbc.cpp', B + '/lsfg_translate.cpp', B + '/lsfg_prepare.cpp'] + glob.glob(X + '/spirv_*.cpp')
    src += [f for f in glob.glob(L + '/src/*.cpp') if 'cache_store' not in f and 'cache_load' not in f]
    for flag, exe in enumerate(exes):
        if os.path.exists(exe): continue
        r = subprocess.run(['clang++', '-std=c++20', '-O1', '-g', '-w', '-fsanitize=address', '-DSPIRV_CROSS_COMPUTE_450=%d' % flag, '-I' + L + '/include', '-I' + X, '-I' + B] + src + ['-o', exe], capture_output=True, text=True)
        if r.returncode: sys.exit(r.stderr[:4000])
    bad = made = refused = fell = 0
    for f, damaged in cases:
        old, new = [run(e, f, damaged) for e in exes]
        for case in old:
            if old[case] is None: fell += 1; continue
            if old[case] != new.get(case, b'missing'):
                bad += 1; print('DIFFERENT:', f, 'case', case, '' if new.get(case) is not None else '(fell over)')
            elif case != 'how':
                made += b'#version' in old[case]; refused += old[case].startswith(b'code ') and b'#version' not in old[case]
    ok = not bad and made > 20
    print('spirv_cross_compute_test: %d files, %d shaders made, %d refused, %d the usual SPIRV-Cross fell over: %s' % (len(cases), made, refused, fell, 'the same' if ok else 'FAILED'))
    sys.exit(not ok)
