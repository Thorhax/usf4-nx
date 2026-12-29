#!/usr/bin/env python3
"""Ports 1201 and 1202: tools/translator_census.py reads the lines main.cpp prints (their format strings, from the source)."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import translator_census as tc  # noqa: E402

src = open(os.path.join(ROOT, 'app/thirdparty/reblue-XenosRecomp/XenosRecomp/main.cpp'), encoding='utf-8').read()
bad = 0
for kind, _ in tc.KINDS:
    if not re.search(r'fmt::format\("%s \{\}_\{:016X\}' % re.escape(kind), src):
        print('FAIL: main.cpp does not print', kind)
        bad += 1
log = ('vfetch index latched vs_6E099F7CC5089164: 2 mini fetches read an index\nrenut_cube_slots: 1 cube ops\n'
       'cube directions wrapped ps_00000000000000AB\ncube directions wrapped ps_00000000000000AB\ncube values ps_00000000000000AC\n')
got = tc.count(log)
if got != {'vfetch index latched': ['vs_6E099F7CC5089164'], 'cube directions wrapped': ['ps_00000000000000AB']}:
    print('FAIL:', got)
    bad += 1
print('translator_census_test:', 'FAILED' if bad else 'ok')
sys.exit(bool(bad))
