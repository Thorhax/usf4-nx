#!/usr/bin/env python3
"""Port 1498: sdk/src/core/cvar_args.h (the Switch's command line) does what CLI11 does for the settings' options.
Run: python tools/tests/cvar_args_test.py   (clang++ in the PATH)"""
import os, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
with tempfile.TemporaryDirectory() as tmp:
    exe = os.path.join(tmp, 't.exe')
    r = subprocess.run(['clang++', '-std=c++23', '-O1', '-w', '-static', '-I', os.path.join(ROOT, 'sdk/thirdparty/cli11/include'), os.path.join(ROOT, 'tools/tests/cvar_args_test.cpp'), '-o', exe], capture_output=True, text=True)
    if r.returncode: sys.exit(r.stderr[:4000])
    r = subprocess.run([exe], capture_output=True, text=True, encoding='utf-8', errors='replace'); print(r.stdout.strip()); sys.exit(r.returncode)
