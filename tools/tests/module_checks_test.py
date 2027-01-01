#!/usr/bin/env python3
"""Port 1044 (spongebob-nx F11, Enslaved-NX F11, 2026-12-26): app/src/cpu/banjo_module_checks.cpp (a game's other modules on the PC) defines
every counter and report of app/src/cpu/banjo_codegen_checks.cpp with the same type, and what the post-codegen steps' headers declare of them.
    python tools/tests/module_checks_test.py
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


def read(*path):
    return re.sub(r'//[^\n]*', '', open(os.path.join(ROOT, *path), encoding='utf-8').read())


def names(text):
    """{name: its type, or its arguments' types}"""
    out = {m[2]: (m[1], m[3]) for m in re.finditer(r'(?m)^(?:thread_local )?((?:volatile )?[a-z][a-z ]*?) (g_rex_\w+)(\[\d+\])? = ', text)}
    for m in re.finditer(r'(?m)^(?:extern "C" )?(?:\[\[gnu::noinline\]\] )?void (Rex\w+)\(([^)]*)\)(?: noexcept)? \{', text):
        types = [re.sub(r'(?<=[\w*]) ?\b(?!int\b|unsigned\b|long\b|void\b|const\b|uint)\w+$', '', re.sub(r'\s+', ' ', a.strip())) for a in m[2].split(',')]
        out[m[1]] = types
    return out


title = names(read('app', 'src', 'cpu', 'banjo_codegen_checks.cpp').split('\n#else  \n')[0])
module = names(read('app', 'src', 'cpu', 'banjo_module_checks.cpp'))
check(len(title) > 15, '%d names in the program' % len(title))
check(title == module, 'the module file has the same: %s' % sorted(k for k in title.keys() | module.keys() if title.get(k) != module.get(k)))
declared = set()
for path in glob.glob(os.path.join(ROOT, 'tools', '*.py')) + glob.glob(os.path.join(ROOT, 'sdk', 'include', 'rex', 'ppc', '*.h')):
    declared |= set(re.findall(r'(?m)^\s*extern "C" (?:volatile )?[a-z ]+ (g_rex_\w*(?:checked|calls|census)|Rex\w*(?:Mismatch|Census|StaleHit))\b',
                               open(path, encoding='utf-8').read()))
own = {'g_rex_diet_census', 'g_rex_nx_census'}
check(len(declared) > 10, '%d declared by the steps and the headers' % len(declared))
# (tools/stack_vectors.py's compare build is a program of its own: its names are defined in no source here either)
missing = sorted(n for n in declared if n not in module and n in title)
check(not missing, 'all that the program defines of them: %s' % missing)
check('src/cpu/banjo_module_checks.cpp' in open(os.path.join(ROOT, 'app', 'CMakeLists.txt'), encoding='utf-8').read(), 'app/CMakeLists.txt adds it')
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
