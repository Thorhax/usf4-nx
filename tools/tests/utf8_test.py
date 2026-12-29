#!/usr/bin/env python3
"""Port 1490: sdk/src/core/utf8.cpp against plain forms of its rules (every code point, 400,000 random texts, broken ones too).
Run: python tools/tests/utf8_test.py [another copy of utf8.cpp to compare every function with]"""
import os, re, shutil, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
cxx = next((p for p in (shutil.which('clang++'), 'C:/devkitPro/msys2/clang64/bin/clang++.exe') if p and os.path.exists(p)), None)
if not cxx: print('utf8_test: skipped (no clang++)'); sys.exit(0)
env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
with tempfile.TemporaryDirectory() as tmp:
    os.makedirs(os.path.join(tmp, 'rex'))
    # The two warnings of the file are all it wants of the logging.
    open(os.path.join(tmp, 'rex/logging.h'), 'w').write('#pragma once\n#include <vector>\n#define REXLOG_WARN(...) ((void)0)\n')
    more = []
    if len(sys.argv) > 1:
        t = open(sys.argv[1], encoding='utf-8').read()
        t = t.replace('namespace rex::string {', 'namespace other::string {').replace('}  // namespace rex::string', '}  // namespace other::string')
        i = t.index('using citer =')
        # Its own helpers in a namespace of their own, beside the ones of the tree's copy.
        t = t[:i] + 'namespace other {\n' + t[i:].replace('namespace other::string {', 'namespace string {') + '\n}\n'
        open(os.path.join(tmp, 'other.inc'), 'w', encoding='utf-8').write(t)
        more = ['-DOTHER="other.inc"']
    exe = os.path.join(tmp, 't.exe')
    r = subprocess.run([cxx, '-std=c++23', '-O2', '-static', '-w', '-I', tmp, '-I', os.path.join(ROOT, 'sdk/include'), *more,
                        os.path.join(ROOT, 'tools/tests/utf8_test.cpp'), '-o', exe], capture_output=True, text=True, env=env)
    if r.returncode: sys.exit(r.stderr[:4000])
    sys.exit(subprocess.run([exe]).returncode)
