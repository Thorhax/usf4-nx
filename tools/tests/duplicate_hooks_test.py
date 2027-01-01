#!/usr/bin/env python3
"""Port 1244 (nfsmw-nx, StevensND): no guest function is hooked twice in the files of one build. The Switch links with
--allow-multiple-definition (for NVK's Rust libraries): a second REX_HOOK / REX_HOOK_RAW of a function in another file is dropped
without a word, and which one runs depends on the link order. The files are those the CMake lists name (comments aside), so a file kept
in the tree for reading (src/me/banjo_me_hooks.cpp) does not count. A pair in exclusive #if branches of one file goes in ALLOWED.
  python tools/tests/duplicate_hooks_test.py"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = os.path.join(ROOT, 'app')
ALLOWED = set()  # {'sub_XXXXXXXX'}: with the reason beside it
HOOK = re.compile(r'^[ \t]*REX_HOOK(?:_RAW)?\(\s*(\w+)', re.M)


def code(text):
    return re.sub(r'//[^\n]*', '', re.sub(r'/\*.*?\*/', ' ', text, flags=re.S))


def built():
    out = set()
    for d, ds, fs in os.walk(APP):
        ds[:] = [x for x in ds if x not in ('out', 'generated', 'thirdparty')]
        for f in fs:
            if f == 'CMakeLists.txt' or f.endswith('.cmake'):
                t = re.sub(r'#[^\n]*', '', open(os.path.join(d, f), encoding='utf-8', errors='replace').read())
                for m in re.finditer(r'[\w./*-]+\.cpp', t):  # a path after ${..}, or a pattern of file(GLOB)
                    for base in (d, APP, os.path.join(APP, 'src')):
                        for p in glob.glob(os.path.join(base, m.group(0).lstrip('/'))):
                            if os.path.normpath(p).startswith(APP):
                                out.add(os.path.normpath(p))
    return out


def twice(files):
    where = {}
    for p in sorted(files):
        for m in HOOK.finditer(code(open(p, encoding='utf-8', errors='replace').read())):
            where.setdefault(m.group(1), []).append(os.path.relpath(p, ROOT).replace(os.sep, '/'))
    return {k: v for k, v in where.items() if len(v) > 1 and k not in ALLOWED}, len(where)


files = built()
bad, n = twice(files)
every = {os.path.join(d, f) for d, _, fs in os.walk(os.path.join(APP, 'src')) for f in fs if f.endswith('.cpp')}
control, _ = twice(every)  # the tree holds a pair not built together: the search finds pairs at all
for k, v in sorted(bad.items()):
    print('FAIL: %s is hooked in %s' % (k, ' and '.join(v)))
if len(files) < 50 or n < 1:
    print('FAIL: only %d files and %d hooks found in the CMake lists' % (len(files), n))
    bad = True
print('duplicate_hooks_test:', 'FAIL' if bad else 'ok', '(%d files, %d hooked functions, %d pairs in files not built together)'
      % (len(files), n, len(control)))
sys.exit(1 if bad else 0)
